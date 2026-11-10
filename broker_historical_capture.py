"""Capture one approved, protected historical broker read outside daily collection."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import re
import time
from types import SimpleNamespace

from broker_collection_plan import KST
from broker_collection_sources import (
    MAX_HISTORICAL_RECHECK_DAYS, _window, fetch_partitioned, fetch_window, verify_partition,
)
from broker_collection_state import _hash, _pin, _read_bound
from broker_readonly_transport import ReadOnlySession
from broker_review_store import OUTPUT_ROOT
from broker_toss_readonly import discover_accounts
from probe_broker_readonly import _PrivateWriter, _Recorder
from run_broker_collection import _launch, account_scope_pin, source_scope_pin


EVIDENCE_CONTRACT = "chronos.broker_historical_evidence.v1"
EVIDENCE_NAME = "historical_recheck.json"
MAX_EVIDENCE_BYTES = 16_000_000
_FAILED = "HISTORICAL_SCOPE_OR_READ_FAILED"
_RUN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,119}")
_RESERVED = re.compile(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", re.IGNORECASE)


class HistoricalCaptureError(ValueError):
    """Fixed diagnostic codes, without private broker content or paths."""


def _utcnow():
    return datetime.now(timezone.utc)


def _fetch(window, credential_pin, folder, writer, attempted):
    provider = window["scope"]["resource"].split(".", 1)[0]
    context = SimpleNamespace(credential_envelope_sha256=credential_pin)
    with _launch(context) as (_, credentials, sessions, _, _, _):
        session = sessions[provider] = ReadOnlySession(
            provider, credentials[provider], max_seconds=150, max_calls=45,
            max_total_bytes=8_000_000, retry_connect=True,
        )
        recorder = _Recorder(session, provider, str(folder), writer)
        next_read = time.monotonic()

        def read(path, params, *, headers=None):
            nonlocal next_read
            delay = next_read - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            next_read = time.monotonic() + 1.05
            attempted()
            return recorder(path, params, headers=headers)

        account = None
        if provider == "toss":
            discovered = discover_accounts(read, max_seconds=25)["accounts"]
            brokerage = [row for row in discovered if row["accountType"] == "BROKERAGE"]
            if len(brokerage) != 1:
                raise HistoricalCaptureError(_FAILED)
            account = brokerage[0]["accountSeq"]
        if window["scope"]["account_scope_sha256"] != account_scope_pin(
            provider, credential_pin, account_seq=account,
        ):
            raise HistoricalCaptureError(_FAILED)
        reply = fetch_partitioned(
            window, lambda part: fetch_window(part, call=read, account_seq=account, allow_historical=True),
            allow_historical=True,
        )
        if recorder.storage_failed or reply["window"] != window:
            raise HistoricalCaptureError(_FAILED)
        verify_partition(reply, allow_historical=True)
        return reply


def _failed(window):
    reasons = [_FAILED]
    return {"window": window, "status": "FAILED", "reason_codes": reasons,
            "result": {"status": "FAILED", "row_count": 0, "reason_codes": reasons}}


def capture(plan, credential_pin, output_name, *, now=None):
    """Execute one reviewed historical plan, writing only a new private evidence folder."""
    try:
        started = _utcnow() if now is None else now
        if not isinstance(started, datetime) or started.utcoffset() is None:
            raise HistoricalCaptureError("HISTORICAL_CAPTURE_CLOCK")
        _pin(credential_pin)
        if (type(output_name) is not str or not _RUN_NAME.fullmatch(output_name)
                or _RESERVED.fullmatch(output_name)):
            raise HistoricalCaptureError("HISTORICAL_CAPTURE_OUTPUT")
        plan = deepcopy(plan)
        window = plan["window"]
        resource, _, end = _window(window, allow_historical=True)
        recent = started.astimezone(KST).date() - timedelta(days=MAX_HISTORICAL_RECHECK_DAYS)
        if end >= recent or window["scope"]["source_sha256"] != source_scope_pin(resource):
            raise HistoricalCaptureError("HISTORICAL_CAPTURE_WINDOW")
    except (TypeError, ValueError, KeyError, OverflowError, RecursionError):
        raise HistoricalCaptureError("HISTORICAL_CAPTURE_PLAN") from None

    folder = OUTPUT_ROOT / output_name
    writer = _PrivateWriter()
    network_attempted = False

    def attempted():
        nonlocal network_attempted
        network_attempted = True

    try:
        # Claim and protect the new folder before credentials or provider calls.
        writer(str(folder), "historical_started.json", {"started_at": started.isoformat()})
        try:
            reply = _fetch(window, credential_pin, folder, writer, attempted)
        except Exception:
            reply = _failed(window)
        finished = _utcnow()
        if finished < started:
            raise HistoricalCaptureError("HISTORICAL_CAPTURE_CLOCK")
        payload = {"contract": EVIDENCE_CONTRACT, "plan": plan, "started_at": started.isoformat(),
                   "finished_at": finished.isoformat(), "source_reply": reply}
        raw = (json.dumps(payload, ensure_ascii=True, allow_nan=False, sort_keys=True) + "\n").encode("ascii")
        if len(raw) > MAX_EVIDENCE_BYTES:
            raise HistoricalCaptureError("HISTORICAL_CAPTURE_SIZE")
        writer(str(folder), EVIDENCE_NAME, payload)
        if _read_bound(folder / EVIDENCE_NAME, limit=MAX_EVIDENCE_BYTES, inherited=True) != raw:
            raise HistoricalCaptureError("HISTORICAL_CAPTURE_READBACK")
        summary = reply["result"].get("summary", reply["result"])
        return {"status": reply["status"], "row_count": summary["row_count"], "evidence_sha256": _hash(raw),
                "network_attempted": network_attempted, "financial_import_allowed": False}
    except Exception:
        raise HistoricalCaptureError("HISTORICAL_CAPTURE_NOT_VERIFIED") from None
