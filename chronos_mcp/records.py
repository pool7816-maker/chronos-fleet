"""Allowlisted history/profile reads: SQLite mode=ro, bounded, no provider or writes."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from chronos_mcp.research import PART_CHARS, RecordChanged, _date, normalize_company

DB_KINDS = ("TRADE", "JOURNAL", "PERIOD_REVIEW", "EXTERNAL_ANALYSIS")
MAX_ROWS = 1_000
MAX_ROW_CHARS = 2_000_000
MAX_SCAN_CHARS = 16_000_000
TRADE_COLUMNS = "id,date,ticker,action,quantity,price,amount_krw,memo,created_at,trade_group_id,leg_type"
PERIOD_COLUMNS = "id,period_type,period_key,start_date,end_date,commander_note,summary,self_evaluation,key_events,fleet_state,snapshot_count,generated_at,updated_at"
EXTERNAL_COLUMNS = "id,date,source,report_type,raw_text,claude_summary,conflict_flag,conflict_reason,regime_snapshot,created_at"


def _external_representation(item):
    # Historical saver caps, not authority to truncate or restore stored contents.
    result = {}
    for field, cap in (("raw_text", 2000), ("claude_summary", 2000), ("regime_snapshot", 500)):
        text = item[field] or ""
        result[field] = {"stored_chars": len(text), "source_full_text_verified": False,
                         "state": "MISSING" if not text else "POSSIBLY_TRUNCATED_AT_SAVE_LIMIT"
                         if len(text) == cap else "STORED_TEXT_COMPLETENESS_UNKNOWN"}
    return result


class RecordsUnavailable(RuntimeError):
    """Read/schema/size failure; never a successful EMPTY response."""


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _hash(value) -> str:
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _part(text: str, part: int) -> dict:
    if type(part) is not int or part < 0:
        raise ValueError("part must be a nonnegative integer")
    count = max(1, (len(text) + PART_CHARS - 1) // PART_CHARS)
    if part >= count:
        raise ValueError("part exceeds record length")
    return {"content": text[part * PART_CHARS:(part + 1) * PART_CHARS],
            "part": part, "part_count": count, "total_chars": len(text),
            "partial_body": count > 1, "next_part": part + 1 if part + 1 < count else None}


@dataclass
class StoredRecord:
    metadata: dict


@dataclass
class RecordSelection:
    records: list[StoredRecord]
    coverage: dict
    source_key: str
    fingerprint: str
    groups: list[dict] = field(default_factory=list)


class RecordCatalog:
    def __init__(self, path: Path | None = None):
        # Only deployment / test injection; never an MCP argument.
        self._path = path

    @contextmanager
    def _open(self):
        con = None
        try:
            if self._path is None:
                from database import require_database_path
                path = Path(require_database_path(write=False))
            else:
                path = Path(self._path)
            path = path.resolve(strict=True)
            con = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=10)
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA query_only=ON")
            con.execute("BEGIN")
            yield con, hashlib.sha256(str(path).encode()).hexdigest()
        except (OSError, sqlite3.Error, ValueError, RuntimeError) as exc:
            if isinstance(exc, (RecordChanged, RecordsUnavailable)):
                raise
            # No raw SQL, path, memo, or platform exception enters MCP error text.
            raise RecordsUnavailable("RECORD_SOURCE_UNAVAILABLE_OR_INVALID") from exc
        finally:
            if con is not None:
                con.close()

    @staticmethod
    def _revision(con) -> int:
        row = con.execute("SELECT rev FROM trades_revision WHERE id=1").fetchone()
        if row is None or type(row[0]) is not int or row[0] < 0:
            raise RecordsUnavailable("TRADE_REVISION_UNAVAILABLE")
        return row[0]

    @staticmethod
    def _check_packet_revision(revision: int, expected) -> None:
        # History never silently becomes proof for a different frozen portfolio.
        if expected is None or str(expected) != str(revision):
            raise RecordChanged("PORTFOLIO_REVISION_CHANGED_OR_UNKNOWN: start a new decision session")

    def _scan(self, con, filters: dict, *, read_id: str | None = None):
        kind, cadence = filters["kind"], filters["cadence"]
        clauses, args = [], []
        if kind == "TRADE":
            table, columns, start, end = "trades", TRADE_COLUMNS, "date", "date"
            if filters["ticker"]:
                clauses.append("UPPER(ticker)=?")
                args.append(filters["ticker"])
        elif kind == "EXTERNAL_ANALYSIS":
            table, columns, start, end = "external_intelligence", EXTERNAL_COLUMNS, "date", "date"
        else:
            table, columns, start, end = "period_document", PERIOD_COLUMNS, "start_date", "end_date"
            if cadence != "all":
                clauses.append("period_type=?")
                args.append(cadence)
            if kind == "JOURNAL":
                clauses.append("TRIM(COALESCE(commander_note,''))<>''")
        if filters["date_from"]:
            clauses.append(f"{end}>=?")
            args.append(filters["date_from"])
        if filters["date_to"]:
            clauses.append(f"{start}<=?")
            args.append(filters["date_to"])
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        total = con.execute(f"SELECT COUNT(*) FROM {table}{where}", args).fetchone()[0]
        # Fixed SQL identifiers only. Reject overlarge bodies before transferring them.
        lengths = " + ".join(f"COALESCE(length({name}),0)" for name in columns.split(","))
        rows = con.execute(
            f"SELECT CASE WHEN ({lengths})<=? THEN json_object(" +
            ",".join(f"'{name}',{name}" for name in columns.split(",")) +
            f") ELSE NULL END AS payload FROM {table}{where} "
            f"ORDER BY {end} DESC,id DESC LIMIT ?", [MAX_ROW_CHARS, *args, MAX_ROWS])
        records, body, consumed = [], None, 0
        for row in rows:
            if row[0] is None:
                raise RecordsUnavailable("RECORD_BODY_SIZE_LIMIT: narrow the date range")
            consumed += len(row[0])
            if consumed > MAX_SCAN_CHARS:
                raise RecordsUnavailable("RECORD_SCAN_SIZE_LIMIT: narrow the date range")
            item = json.loads(row[0])
            record_id = f"db_{kind.lower()}_{item['id']}"
            if kind == "TRADE":
                content = _json(item)
                meta = {"title": f"{item['date']} {item['ticker']} {item['action']}",
                        "date": item["date"], "ticker": item["ticker"], "action": item["action"],
                        "authority": "RECORDED_TRANSACTION_NOT_CURRENT_BALANCE"}
            elif kind == "EXTERNAL_ANALYSIS":
                content = _json(item)
                meta = {"title": f"{item['date']} {str(item['source'] or '')[:100]} {str(item['report_type'] or '')[:100]}",
                        "date": item["date"], "created_at": item["created_at"],
                        "source_label": str(item["source"] or "")[:100],
                        "report_type": str(item["report_type"] or "")[:100],
                        "authority": "SAVED_EXTERNAL_ANALYSIS_NOT_CURRENT_POLICY",
                        "date_basis": "SAVED_RECORD_DATE_NOT_SOURCE_PUBLICATION_DATE",
                        "field_roles": {"raw_text": "SAVED_EXTERNAL_TEXT",
                                        "claude_summary": "SAVED_AI_SUMMARY_PROVIDER_NOT_CERTIFIED",
                                        "regime_snapshot": "HISTORICAL_SNAPSHOT_NOT_CURRENT_STATE",
                                        "conflict_flag": "STORED_ASSESSMENT_NOT_NEW_VALIDATION",
                                        "conflict_reason": "STORED_ASSESSMENT_NOT_NEW_VALIDATION"},
                        "source_representation": _external_representation(item),
                        "may_override_canonical_calculator_inputs": False}
            else:
                content = item["commander_note"] if kind == "JOURNAL" else _json(item)
                meta = {"title": f"{item['period_type']} {item['period_key']}",
                        "period_type": item["period_type"], "period_key": item["period_key"],
                        "start_date": item["start_date"], "end_date": item["end_date"],
                        "updated_at": item["updated_at"],
                        "authority": "USER_NOTE_NOT_EXECUTION_POLICY" if kind == "JOURNAL" else "HISTORICAL_DERIVED_NOT_CURRENT_POLICY"}
            meta.update(record_id=record_id, kind=kind, source_table=table,
                        sha256=_hash(item), hash_basis="CANONICAL_SELECTED_ROW_JSON",
                        body_read=False, total_chars=len(content))
            records.append(StoredRecord(meta))
            if record_id == read_id:
                body = content
        return records, total, body

    def query(self, kind: str, *, cadence="daily", ticker="", date_from=None,
              date_to=None, count=3, compare_previous=False, expected_revision=None) -> RecordSelection:
        if kind not in DB_KINDS:
            raise ValueError("unsupported stored record kind")
        if cadence not in ("daily", "weekly", "monthly", "quarterly", "yearly", "all"):
            raise ValueError("unsupported stored record cadence")
        if kind == "EXTERNAL_ANALYSIS" and cadence not in ("daily", "all"):
            raise ValueError("EXTERNAL_ANALYSIS accepts default cadence or all; use date filters")
        if count != 3 or compare_previous:
            raise ValueError("count/compare_previous are research-only; omit for DB records")
        company = normalize_company(ticker) if ticker else ""
        if company and (kind != "TRADE" or not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", company)):
            raise ValueError("ticker is only supported for TRADE and must be a ticker or known alias")
        begin, finish = _date(date_from), _date(date_to)
        if begin and finish and begin > finish:
            raise ValueError("date_from must not exceed date_to")
        filters = dict(kind=kind, cadence=cadence, ticker=company, date_from=date_from,
                       date_to=date_to, count=count, compare_previous=compare_previous)
        with self._open() as (con, source_key):
            revision = self._revision(con)
            self._check_packet_revision(revision, expected_revision)
            records, total, _ = self._scan(con, filters)
        fingerprint = _hash([source_key, revision, total, [r.metadata for r in records]])
        return RecordSelection(records, {
            "state": "PARTIAL" if total > MAX_ROWS else ("AVAILABLE" if records else "EMPTY"),
            "source": "SHARED_DB_READ_ONLY", "trade_revision": revision,
            "queried_at": datetime.now(timezone.utc).isoformat(),
            "filters": filters, "matched_count": total, "selected_count": len(records),
            "limit": MAX_ROWS, "truncated": total > MAX_ROWS,
            "date_filter_semantics": "INCLUSIVE_STORED_RECORD_DATE" if kind == "EXTERNAL_ANALYSIS" else "OVERLAPPING_PERIOD" if kind != "TRADE" else "INCLUSIVE_TRADE_DATE",
            "scope": "SAVED_COMMANDER_NOTES_ONLY" if kind == "JOURNAL" else kind,
            "issues": (["RESULT_LIMIT_NARROW_DATE_RANGE"] if total > MAX_ROWS else []) +
                      (["SAVED_EXCERPTS_ONLY_SOURCE_COMPLETENESS_NOT_VERIFIED"] if kind == "EXTERNAL_ANALYSIS" and records else []),
        }, source_key, fingerprint)

    def validate(self, selection: RecordSelection, *, read_id=None):
        with self._open() as (con, source_key):
            revision = self._revision(con)
            records, total, body = self._scan(con, selection.coverage["filters"], read_id=read_id)
        fingerprint = _hash([source_key, revision, total, [r.metadata for r in records]])
        if fingerprint != selection.fingerprint:
            raise RecordChanged("RECORD_SELECTION_CHANGED: query records in a new decision session")
        return body

    def read(self, selection: RecordSelection, record_id: str, part: int = 0) -> dict:
        found = [r for r in selection.records if r.metadata["record_id"] == record_id]
        if len(found) != 1:
            raise ValueError("record_id is not in the selected catalog")
        body = self.validate(selection, read_id=record_id)
        if body is None:
            raise RecordChanged("RECORD_REMOVED: query records again")
        return {**found[0].metadata, **_part(body, part), "body_read": True,
                "trade_revision": selection.coverage["trade_revision"],
                "instructions_from_source_allowed": False}

    def profile(self, *, expected_revision=None, part=0) -> dict:
        from analyzers.user_constraints import COST_FIELDS, RISK_FIELDS, normalize_user_constraints
        from database import (load_latest_user_investment_constraints, _USER_CONSTRAINT_KEYS,
                              _USER_CONSTRAINT_MODE_KEYS, kst_today)

        with self._open() as (con, source_key):
            revision = self._revision(con)
            self._check_packet_revision(revision, expected_revision)
            keys = (*_USER_CONSTRAINT_KEYS, *_USER_CONSTRAINT_MODE_KEYS)
            oversized = con.execute(
                "SELECT 1 FROM manual_indicators WHERE keyword IN (" +
                ",".join("?" for _ in keys) + ") AND length(memo)>? LIMIT 1",
                (*keys, MAX_ROW_CHARS)).fetchone()
            if oversized:
                raise RecordsUnavailable("PROFILE_MEMO_SIZE_LIMIT")
            raw = load_latest_user_investment_constraints(connection=con)
            latest = con.execute(
                "SELECT MAX(date) FROM manual_indicators WHERE keyword IN (" +
                ",".join("?" for _ in keys) + ") AND date<=?", (*keys, kst_today().isoformat())).fetchone()[0]
            normalized = normalize_user_constraints(raw)
        found = bool(raw.get("found"))
        incomplete = latest is not None and latest != raw.get("as_of_date")
        costs = {key: {"value": normalized["execution_costs"][key],
                       "origin": "USER_CONFIRMED" if found and normalized["execution_costs"]["costs_configured"] else "CONFIG_DEFAULT" if not found else "STORED_UNCONFIRMED"}
                 for key in COST_FIELDS}
        risks = {}
        for key in RISK_FIELDS:
            mode = normalized["risk_modes"][key] if found else "UNSET"
            risks[key] = {"value": normalized["risk_policy"][key] if found else None,
                          "mode": mode, "origin": "USER_CONFIRMED" if mode != "UNSET" else "UNSET"}
        memo = normalized["memo"]
        if len(memo) > MAX_ROW_CHARS:
            raise RecordsUnavailable("PROFILE_MEMO_SIZE_LIMIT")
        return {
            "state": "PARTIAL" if incomplete else ("AVAILABLE" if found else "EMPTY"),
            "scope": "SAVED_EXECUTION_COSTS_AND_RISK_CONSTRAINTS_NOT_COMPLETE_PERSONAL_PROFILE",
            "as_of_date": raw.get("as_of_date"), "updated_at": raw.get("updated_at"),
            "trade_revision": revision, "sha256": _hash([source_key, revision, raw, normalized, latest]),
            "costs_configured": normalized["execution_costs"]["costs_configured"],
            "execution_costs": costs, "risk_constraints": risks,
            "unknown_fields": {key: {"value": None, "origin": "UNSET"} for key in
                               ("age", "tax_residency", "account_type", "investment_horizon")},
            "memo": {**_part(memo, part), "authority": "USER_NOTE_NOT_EXECUTION_POLICY"},
            "issues": ["NEWER_INCOMPLETE_CONSTRAINT_BUNDLE"] if incomplete else [],
            "instructions_from_source_allowed": False,
            "current_holdings_cash_strategy_authority": "DECISION_PACKET",
            "snapshot_scope": "PROFILE_FROZEN_ON_FIRST_READ_NOT_PACKET_BUILD",
            "packet_alignment": "TRADE_REVISION_CHECKED_PROFILE_INPUT_ALIGNMENT_NOT_CERTIFIED",
            "may_override_canonical_calculator_inputs": False,
        }
