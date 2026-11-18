"""Read-only closure of a configured broker recovery snapshot.

The two mutable pointers and the administrator-pinned config/seed are sampled
before traversal and checked again at the end. Only explicitly known immutable
files reached through their manifest hashes can enter the inventory.
"""
from pathlib import Path
import re

import broker_collection_state as collection
from broker_collection_plan import HISTORY_DATE_BASIS
import broker_rollforward_baseline as baseline
from broker_rollforward_merge import CONTRACT as MERGE_CONTRACT
import broker_rollforward_store as review
from broker_service_storage import EVIDENCE_ROOT, STATE_ROOT


CONTRACT = "chronos.broker_recovery_inventory.v1"
MAX_RUNS = 512
MAX_FILES = 20_000
MAX_FILE_BYTES = 20_000_000
MAX_TOTAL_BYTES = 8 * 1024**3
STOCK_MASTER_NAME = "official_meritz_overseas_stock_master.mst"
ARCHIVE_MANIFESTS = {"meritz_history": "partition_manifest.json", "toss_history": "history_manifest.json",
                     "meritz_fx": "fx_manifest.json", "toss_fx": "fx_manifest.json"}
_RUN_NAME = re.compile(r"broker-collection-[0-9]{8}-[0-9a-f]{12}")
_STATE_LIMITS = {"seed.json": collection._MAX_SEED, review.CONFIG_NAME: review._MAX_CONFIG,
                 collection.POINTER_NAME: collection._MAX_POINTER, review.POINTER_NAME: 2048}
_GET = r"(?:meritz|toss)_get_[0-9]{3}\.json"
_COLLECTION_FILE = re.compile(
    rf"(?:collection_(?:manifest|result|started)\.json|previous_pointer\.json|window_[0-9]{{2}}\.json|{_GET})"
)
_ARCHIVE_FILES = {
    "meritz_history": re.compile(r"(?:partition_(?:manifest|result|started)|(?:orders|transactions|meritz_get)_[0-9]{3})\.json"),
    "toss_history": re.compile(r"(?:history_(?:manifest|result|started)|toss_snapshot|toss_get_[0-9]{3})\.json"),
    "meritz_fx": re.compile(r"(?:fx_(?:manifest|history|result|started)|meritz_get_[0-9]{3})\.json"),
    "toss_fx": re.compile(r"(?:fx_(?:manifest|history|result|started)|toss_get_[0-9]{3})\.json"),
    "meritz_stock_master": re.compile(re.escape(STOCK_MASTER_NAME)),
}
_HEAD_NAMES = {"seed.json": "seed_sha256", review.CONFIG_NAME: "config_sha256",
               collection.POINTER_NAME: "collection_pointer_sha256", review.POINTER_NAME: "review_pointer_sha256"}


class BrokerRecoveryInventoryError(ValueError):
    """A fixed diagnostic without account or private path values."""


def validate_logical_path(value):
    """Allow only exact broker evidence naming conventions inside the bundle."""
    if type(value) is not str or len(value) > 160:
        raise BrokerRecoveryInventoryError("BROKER_RECOVERY_LOGICAL_PATH")
    parts = value.split("/")
    root = parts[0]
    if root == "state" and len(parts) == 2:
        if parts[1] in _STATE_LIMITS or review._GENERATION_NAME.fullmatch(parts[1]):
            return value
    if root == "evidence" and len(parts) == 3:
        if _RUN_NAME.fullmatch(parts[1]) and _COLLECTION_FILE.fullmatch(parts[2]):
            return value
    if root == "archives" and len(parts) == 3:
        policy = _ARCHIVE_FILES.get(parts[1])
        if policy is not None and policy.fullmatch(parts[2]):
            return value
    if root == "imports":
        if len(parts) == 3 and parts[1] in {"meritz", "toss", "toss-trades", "fx"} and parts[2] == "enrollment.json":
            return value
        if len(parts) == 3 and parts[1] == "review-index" and re.fullmatch(r"[0-9a-f]{32}_(started|finished)\.json", parts[2]):
            return value
        if (len(parts) == 4 and parts[1] == "review-source" and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", parts[2])
                and re.fullmatch(r"[a-z0-9_]{1,70}\.json", parts[3])):
            return value
    raise BrokerRecoveryInventoryError("BROKER_RECOVERY_LOGICAL_PATH")


def _head_files(root):
    return {name: collection._read_bound(root / name, limit=limit) for name, limit in _STATE_LIMITS.items()}


def verify_snapshot(inventory, *, state_root=STATE_ROOT):
    """Check that a captured inventory still names the exact four current files."""
    try:
        if inventory["contract"] != CONTRACT:
            raise BrokerRecoveryInventoryError("BROKER_RECOVERY_INVENTORY_CONTRACT")
        root = collection._root(state_root, private=True)
        actual = _head_files(root)
        if any(collection._hash(raw) != collection._pin(inventory[_HEAD_NAMES[name]])
               for name, raw in actual.items()):
            raise BrokerRecoveryInventoryError("BROKER_RECOVERY_HEAD_CHANGED")
        if root == STATE_ROOT:
            expected = {item["logical_path"]: (item["size"], item["sha256"]) for item in inventory["files"]
                        if item["logical_path"].startswith("imports/")}
            actual = {name: (size, pin) for name, _, size, pin in _import_entries()}
            if actual != expected:
                raise BrokerRecoveryInventoryError("BROKER_RECOVERY_IMPORTS_CHANGED")
    except BrokerRecoveryInventoryError:
        raise
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        raise BrokerRecoveryInventoryError("BROKER_RECOVERY_HEAD_UNAVAILABLE") from None


def _archive_entries(config):
    for role, manifest_name in ARCHIVE_MANIFESTS.items():
        folder, pin = baseline._folder(config["archives"][role])
        path = folder / manifest_name
        raw = collection._read_bound(path, limit=65_536, inherited=True)
        if collection._hash(raw) != pin:
            raise BrokerRecoveryInventoryError("BROKER_RECOVERY_ARCHIVE_PIN")
        yield f"archives/{role}/{manifest_name}", path, len(raw), pin
        for name, metadata in collection._parse(raw)["files"].items():
            yield f"archives/{role}/{name}", folder / name, metadata["bytes"], metadata["sha256"]
    folder, pin = baseline._folder(config["archives"]["meritz_stock_master"], stock_master=True)
    path = folder / STOCK_MASTER_NAME
    raw = collection._read_bound(path, limit=3_000_000, inherited=True)
    if collection._hash(raw) != pin:
        raise BrokerRecoveryInventoryError("BROKER_RECOVERY_ARCHIVE_PIN")
    yield f"archives/meritz_stock_master/{STOCK_MASTER_NAME}", path, len(raw), pin


def _import_entries():
    """Exact protected enrollments and the original manifest required by v16."""
    import platform_broker_trades as trades
    import platform_broker_dividends as dividends
    import platform_broker_toss_trades as toss_trades
    import platform_broker_fx as fx
    import broker_review_store as original
    selected = []
    for name, module, validate in (("meritz", trades, trades.read_enrollment),
                                    ("toss", dividends, dividends._enrollment),
                                    ("toss-trades", toss_trades, toss_trades.read_enrollment),
                                    ('fx',fx,fx.read_enrollment)):
        if not module.CONFIG.exists():
            continue
        validate()
        raw = collection._read_bound(module.CONFIG, limit=65536)
        selected.append((f"imports/{name}/enrollment.json", module.CONFIG, len(raw), collection._hash(raw)))
    if not trades.CONFIG.exists():
        return selected
    pin, _ = original._read_latest_sources()
    folder = original.OUTPUT_ROOT / pin["source_folder"]
    for suffix in ("started", "finished"):
        path = original.INDEX_ROOT / f"{pin['attempt_id']}_{suffix}.json"
        raw = collection._read_bound(path, limit=8192)
        selected.append((f"imports/review-index/{path.name}", path, len(raw), collection._hash(raw)))
    manifest = folder / "review_manifest.json"
    raw = collection._read_bound(manifest, limit=65536, inherited=True)
    if collection._hash(raw) != pin["manifest_sha256"]:
        raise BrokerRecoveryInventoryError("BROKER_RECOVERY_IMPORTS_CHANGED")
    selected.append((f"imports/review-source/{folder.name}/{manifest.name}", manifest, len(raw), collection._hash(raw)))
    for name, info in collection._parse(raw)["files"].items():
        selected.append((f"imports/review-source/{folder.name}/{name}", folder/name, info["bytes"], info["sha256"]))
    return selected


def _committed_entries(pointer_raw, seed_sha256, requests, evidence_root):
    visited = set()
    while pointer_raw is not None:
        pointer = collection._parse_pointer(pointer_raw, seed_sha256)
        name = pointer["run_folder"]
        if not _RUN_NAME.fullmatch(name) or name in visited or len(visited) >= MAX_RUNS:
            raise BrokerRecoveryInventoryError("BROKER_RECOVERY_CHAIN")
        visited.add(name)
        folder = evidence_root / name
        manifest_pin = pointer["manifest_sha256"]
        result, previous, _ = collection._bundle(folder, evidence_root, manifest_pin, seed_sha256)
        collection._same_scopes(requests, collection._requests(result["next_requests"]))
        manifest_path = folder / collection.MANIFEST_NAME
        raw = collection._read_bound(manifest_path, limit=collection._MAX_MANIFEST, inherited=True)
        if collection._hash(raw) != manifest_pin:
            raise BrokerRecoveryInventoryError("BROKER_RECOVERY_CHAIN")
        prefix = f"evidence/{name}"
        yield f"{prefix}/{collection.MANIFEST_NAME}", manifest_path, len(raw), manifest_pin
        for member, metadata in collection._parse(raw)["files"].items():
            yield f"{prefix}/{member}", folder / member, metadata["bytes"], metadata["sha256"]
        pointer_raw = previous


def _verified_baseline(config, credential_sha256, requests):
    history = [row for row in requests if row["scope"]["resource"] in HISTORY_DATE_BASIS]
    scopes = {item["scope"]["resource"]: item["scope"] for item in history}
    if (set(scopes) != set(HISTORY_DATE_BASIS) or len(scopes) != len(history)
            or any(item["checkpoint"] is None
                   or item["checkpoint"]["coverage_start"] != config["from_day"]
                   or item["checkpoint"]["last_covered_day"] != config["baseline_through"]
                   or item["checkpoint"]["evidence_sha256"] != config["archives"][
                       review._BASELINE_ARCHIVES[item["scope"]["resource"]]]["sha256"]
                   for item in history)):
        raise BrokerRecoveryInventoryError("BROKER_RECOVERY_BASELINE_SCOPE")
    baseline.load_baseline(config["archives"], expected_scopes=scopes, from_day=config["from_day"],
                           through_day=config["baseline_through"], credential_sha256=credential_sha256)
    return scopes


def capture_inventory(*, expected_seed_sha256, expected_config_sha256, state_root=STATE_ROOT,
                      evidence_root=EVIDENCE_ROOT):
    """Capture verified source paths and their logical names without creating files."""
    try:
        root = collection._root(state_root, private=True)
        evidence_root = collection._root(evidence_root, private=False)
        heads = _head_files(root)
        head_sha = {_HEAD_NAMES[name]: collection._hash(raw) for name, raw in heads.items()}
        if (head_sha["seed_sha256"] != collection._pin(expected_seed_sha256)
                or head_sha["config_sha256"] != collection._pin(expected_config_sha256)):
            raise BrokerRecoveryInventoryError("BROKER_RECOVERY_CONFIG_PIN")
        config_raw = heads[review.CONFIG_NAME]
        config = review._config(config_raw, expected_seed_sha256)
        credential_sha256, requests = collection._load_seed(root / "seed.json", expected_seed_sha256, root)
        generation, review_raw = review._load_generation(root, config_raw)
        if review_raw != heads[review.POINTER_NAME] or generation is None:
            raise BrokerRecoveryInventoryError("BROKER_RECOVERY_HEAD_CHANGED")
        if generation["collection_pointer_sha256"] != head_sha["collection_pointer_sha256"]:
            raise BrokerRecoveryInventoryError("BROKER_RECOVERY_PUBLICATION_STALE")
        scopes = _verified_baseline(config, credential_sha256, requests)
        merged = generation["merged"]
        if (merged["contract"] != MERGE_CONTRACT or merged["from_day"] != config["from_day"]
                or review._day(merged["to_day"]) < config["baseline_through"]
                or len(merged["scopes"]) != len(scopes)
                or {item["resource"]: item for item in merged["scopes"]} != scopes):
            raise BrokerRecoveryInventoryError("BROKER_RECOVERY_REVIEW_SCOPE")

        files, paths, total = {}, set(), 0

        def add(logical, path, size, pin):
            nonlocal total
            validate_logical_path(logical)
            if (type(size) is not int or not 1 <= size <= MAX_FILE_BYTES or logical in files
                    or path in paths or len(files) >= MAX_FILES or total + size > MAX_TOTAL_BYTES):
                raise BrokerRecoveryInventoryError("BROKER_RECOVERY_INVENTORY_LIMIT")
            files[logical] = {"logical_path": logical, "source_path": path, "size": size,
                              "sha256": collection._pin(pin)}
            paths.add(path)
            total += size

        for name, raw in heads.items():
            add(f"state/{name}", root / name, len(raw), collection._hash(raw))
        pointer = collection._parse(review_raw)
        generation_path = root / pointer["generation"]
        raw = collection._read_bound(generation_path, limit=review.MAX_COMPRESSED)
        if collection._hash(raw) != pointer["sha256"]:
            raise BrokerRecoveryInventoryError("BROKER_RECOVERY_REVIEW_PIN")
        add(f"state/{generation_path.name}", generation_path, len(raw), pointer["sha256"])
        for entry in _archive_entries(config):
            add(*entry)
        if root == STATE_ROOT:
            for entry in _import_entries():
                add(*entry)
        runs = set()
        for entry in _committed_entries(heads[collection.POINTER_NAME], expected_seed_sha256, requests, evidence_root):
            add(*entry)
            runs.add(entry[0].split("/")[1])
        if _head_files(root) != heads:
            raise BrokerRecoveryInventoryError("BROKER_RECOVERY_HEAD_CHANGED")
        return {"contract": CONTRACT, **head_sha, "files": [files[name] for name in sorted(files)],
                "run_count": len(runs)}
    except BrokerRecoveryInventoryError:
        raise
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        raise BrokerRecoveryInventoryError("BROKER_RECOVERY_INVENTORY_UNAVAILABLE") from None
