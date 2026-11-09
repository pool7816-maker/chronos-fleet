"""Publish verified broker day selections without accessing the financial DB."""
from datetime import date, datetime, timezone
import gzip
import io
import json
import os
from pathlib import Path
import re
import uuid

import broker_collection_state as collection
from broker_collection_plan import HISTORY_DATE_BASIS, KST
from broker_review_store import _secure_new
from broker_rollforward_merge import merge_windows
from broker_rollforward_sources import load_daily_windows
from broker_service_storage import EVIDENCE_ROOT, STATE_ROOT


CONFIG_NAME = "rollforward-config.json"
POINTER_NAME = "rollforward-current.json"
CONFIG_CONTRACT = "chronos.broker_rollforward_config.v1"
GENERATION_CONTRACT = "chronos.broker_rollforward_generation.v1"
MAX_COMPRESSED = 8_000_000
MAX_EXPANDED = 24_000_000
_MAX_CONFIG = 65_536
_GENERATION_NAME = re.compile(r"rollforward-[0-9a-f]{32}\.json\.gz")
_BASELINE_ARCHIVES = {"meritz.transactions": "meritz_history", "meritz.overseas_orders": "meritz_history",
                      "toss.transactions": "toss_history", "meritz.fx": "meritz_fx", "toss.fx": "toss_fx"}


class RollforwardError(ValueError):
    """Fixed diagnostics with no account, ledger or path values."""


def _json(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n").encode("ascii")


def _optional(path, limit):
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    return collection._read_bound(path, limit=limit)


def _day(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise RollforwardError("ROLLFORWARD_DAY")
    return value


def _config(raw, seed_sha256=None):
    value = collection._parse(raw)
    if (not isinstance(value, dict)
            or set(value) != {"contract", "seed_sha256", "from_day", "baseline_through", "archives"}
            or value["contract"] != CONFIG_CONTRACT or not isinstance(value["archives"], dict)
            or _day(value["baseline_through"]) < _day(value["from_day"])
            or (seed_sha256 is not None and value["seed_sha256"] != seed_sha256)):
        raise RollforwardError("ROLLFORWARD_CONFIG")
    collection._pin(value["seed_sha256"])
    return value


def _load_generation(root, config_raw):
    pointer_raw = _optional(root / POINTER_NAME, 2048)
    if pointer_raw is None:
        return None, None
    pointer = collection._parse(pointer_raw)
    if (not isinstance(pointer, dict)
            or set(pointer) != {"generation", "sha256", "config_sha256"}
            or not isinstance(pointer["generation"], str)
            or not _GENERATION_NAME.fullmatch(pointer["generation"])
            or pointer["config_sha256"] != collection._hash(config_raw)):
        raise RollforwardError("ROLLFORWARD_POINTER")
    raw = collection._read_bound(root / pointer["generation"], limit=MAX_COMPRESSED)
    if collection._hash(raw) != collection._pin(pointer["sha256"]):
        raise RollforwardError("ROLLFORWARD_GENERATION_PIN")
    return _decode_generation(raw, pointer["config_sha256"]), pointer_raw


def _decode_generation(raw, config_sha):
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw), mode="rb") as stream:
            expanded = stream.read(MAX_EXPANDED + 1)
        if len(expanded) > MAX_EXPANDED:
            raise RollforwardError("ROLLFORWARD_LIMIT")
        generation = collection._parse(expanded)
        if (generation["contract"] != GENERATION_CONTRACT or generation["config_sha256"] != config_sha
                or generation["financial_import_allowed"] is not False):
            raise RollforwardError("ROLLFORWARD_GENERATION")
        if generation["collection_pointer_sha256"] is not None:
            collection._pin(generation["collection_pointer_sha256"])
        return generation
    except (OSError, EOFError, TypeError, KeyError, ValueError, RecursionError):
        raise RollforwardError("ROLLFORWARD_GENERATION") from None


def _write_exclusive(path, raw, *, admin_read_only=False):
    with path.open("xb") as stream:
        if admin_read_only:
            _secure_new(path, directory=False)
        else:
            collection._verify_new_state_file(path)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def _store_generation(root, generation, prior, source_pointer, lock):
    raw = _json(generation)
    if len(raw) > MAX_EXPANDED:
        raise RollforwardError("ROLLFORWARD_LIMIT")
    encoded = gzip.compress(raw, compresslevel=6, mtime=0)
    if len(encoded) > MAX_COMPRESSED:
        raise RollforwardError("ROLLFORWARD_LIMIT")
    path = root / ("rollforward-" + uuid.uuid4().hex + ".json.gz")
    _write_exclusive(path, encoded)
    if collection._read_bound(path, limit=MAX_COMPRESSED) != encoded:
        raise RollforwardError("ROLLFORWARD_READBACK")
    pointer = _json({"generation": path.name, "sha256": collection._hash(encoded),
                     "config_sha256": generation["config_sha256"]})
    staged = root / (".rollforward-" + uuid.uuid4().hex + ".tmp")
    _write_exclusive(staged, pointer)
    if collection._read_bound(staged, limit=2048) != pointer:
        raise RollforwardError("ROLLFORWARD_READBACK")
    collection._assert_lock(lock)
    if (_optional(root / POINTER_NAME, 2048) != prior
            or collection._read_pointer(root) != source_pointer):
        raise RollforwardError("ROLLFORWARD_CAS")
    os.replace(staged, root / POINTER_NAME)
    if collection._read_bound(root / POINTER_NAME, limit=2048) != pointer:
        raise RollforwardError("ROLLFORWARD_READBACK")


def _publish(raw, lock, *, seed_sha256, state_root, evidence_root, now):
    root = collection._root(state_root, private=True)
    collection._assert_lock(lock)
    if lock.path.parent != root:
        raise RollforwardError("ROLLFORWARD_LOCK_SCOPE")
    config = _config(raw, seed_sha256)
    credential_sha256, requests = collection._load_seed(root / "seed.json", seed_sha256, root)
    history = [row for row in requests if row["scope"]["resource"] in HISTORY_DATE_BASIS]
    if ({row["scope"]["resource"] for row in history} != set(HISTORY_DATE_BASIS)
            or any(row["checkpoint"] is None or row["checkpoint"]["last_covered_day"] is None
                   or row["checkpoint"]["coverage_start"] != config["from_day"]
                   or row["checkpoint"]["last_covered_day"] != config["baseline_through"]
                   or row["checkpoint"]["evidence_sha256"] != config["archives"][
                       _BASELINE_ARCHIVES[row["scope"]["resource"]]]["sha256"] for row in history)):
        raise RollforwardError("ROLLFORWARD_BASELINE_SCOPE")
    expected = [row["scope"] for row in history]
    prior, prior_pointer = _load_generation(root, raw)
    source_pointer = collection._read_pointer(root)
    source_sha = None if source_pointer is None else collection._hash(source_pointer)
    if prior is not None and source_sha == prior["collection_pointer_sha256"]:
        return {"status": "CURRENT", "daily_windows": 0}
    if prior is None:
        from broker_rollforward_baseline import load_baseline
        base = load_baseline(config["archives"], expected_scopes={item["resource"]: item for item in expected},
                             from_day=config["from_day"],
                             through_day=config["baseline_through"], credential_sha256=credential_sha256)
        windows, symbols, orders = base["windows"], base["meritz_symbols"], base["toss_closed_orders"]
    else:
        windows, symbols, orders = [], prior["meritz_symbols"], prior["toss_closed_orders"]
    daily = load_daily_windows(state_root=root, evidence_root=evidence_root, now=now, meritz_symbols=symbols,
                               prior_pointer_sha256=None if prior is None else prior["collection_pointer_sha256"])
    if (daily["seed_sha256"] != seed_sha256 or daily["current_pointer_sha256"] != source_sha
            or daily["chain_limited"] or (prior is not None and prior["collection_pointer_sha256"] is not None
                                         and not daily["reached_prior"])):
        raise RollforwardError("ROLLFORWARD_SOURCE_CHAIN")
    latest = max([config["baseline_through"], *(row["to_day"] for row in daily["windows"]),
                  *([prior["merged"]["to_day"]] if prior is not None else [])])
    merged = merge_windows([*windows, *daily["windows"]], expected_scopes=expected, from_day=config["from_day"],
                           to_day=latest, previous=None if prior is None else prior["merged"])
    generation = {"contract": GENERATION_CONTRACT, "config_sha256": collection._hash(raw),
                  "collection_pointer_sha256": source_sha, "published_at": now.astimezone(KST).isoformat(),
                  "merged": merged, "meritz_symbols": symbols, "toss_closed_orders": orders,
                  "financial_import_allowed": False}
    _store_generation(root, generation, prior_pointer, source_pointer, lock)
    return {"status": "PUBLISHED", "daily_windows": len(daily["windows"]), "changes": len(merged["changes"])}


def publish_rollforward(lock, *, seed_sha256, state_root=STATE_ROOT, evidence_root=EVIDENCE_ROOT, now=None):
    """Refresh after a collection cycle. Missing activation leaves existing installs unchanged."""
    root = collection._root(state_root, private=True)
    raw = _optional(root / CONFIG_NAME, _MAX_CONFIG)
    if raw is None:
        return {"status": "NOT_CONFIGURED"}
    return _publish(raw, lock, seed_sha256=seed_sha256, state_root=root, evidence_root=evidence_root,
                    now=datetime.now(timezone.utc) if now is None else now)


def activate_rollforward(raw, *, expected_config_sha256, seed_sha256, lock, state_root=STATE_ROOT,
                         evidence_root=EVIDENCE_ROOT, now=None):
    """Verify the baseline before exclusively activating ongoing local publication."""
    root = collection._root(state_root, private=True)
    target = root / CONFIG_NAME
    if (type(raw) is not bytes or not 1 <= len(raw) <= _MAX_CONFIG
            or collection._hash(raw) != collection._pin(expected_config_sha256)
            or _optional(target, _MAX_CONFIG) is not None):
        raise RollforwardError("ROLLFORWARD_ACTIVATION")
    result = _publish(raw, lock, seed_sha256=seed_sha256, state_root=root, evidence_root=evidence_root,
                      now=datetime.now(timezone.utc) if now is None else now)
    staged = root / (".rollforward-config-" + uuid.uuid4().hex + ".tmp")
    _write_exclusive(staged, raw, admin_read_only=True)
    collection._assert_lock(lock)
    os.rename(staged, target)  # Windows refuses to replace an existing activation.
    if collection._read_bound(target, limit=_MAX_CONFIG) != raw:
        raise RollforwardError("ROLLFORWARD_ACTIVATION_READBACK")
    return result


def load_published(*, state_root=STATE_ROOT):
    """Read one verified local generation and compare it with the current collector pointer."""
    try:
        Path(state_root).lstat()
    except FileNotFoundError:
        return None, None, False
    root = collection._root(state_root, private=True)
    raw = _optional(root / CONFIG_NAME, _MAX_CONFIG)
    if raw is None:
        return None, None, False
    config = _config(raw)
    generation, _ = _load_generation(root, raw)
    if generation is None:
        return config, None, False
    source = collection._read_pointer(root)
    source_sha = None if source is None else collection._hash(source)
    return config, generation, source_sha == generation["collection_pointer_sha256"]


def load_latest_fx_review():
    from broker_rollforward_views import load_fx_view
    return load_fx_view(*load_published())


def load_latest_history_review():
    from broker_rollforward_views import load_history_view
    return load_history_view(*load_published())
