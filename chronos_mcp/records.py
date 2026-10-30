"""Allowlisted history/profile reads: SQLite mode=ro, bounded, no provider or writes."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from chronos_mcp.research import PART_CHARS, RecordChanged, _date, normalize_company

DB_KINDS = ("TRADE", "JOURNAL", "PERIOD_REVIEW", "EXTERNAL_ANALYSIS", "MARKET_HISTORY", "ACTION_HISTORY", "ANNUAL_TAX", "SNAPSHOT_PERFORMANCE", "TRADE_PERFORMANCE", "DECISION_EVENT", "DECISION_EVIDENCE")
MAX_ROWS = 1_000
MAX_ROW_CHARS = 2_000_000
MAX_SCAN_CHARS = 16_000_000
TRADE_COLUMNS = "id,date,ticker,action,quantity,price,amount_krw,memo,created_at,trade_group_id,leg_type"
PERIOD_COLUMNS = "id,period_type,period_key,start_date,end_date,commander_note,summary,self_evaluation,key_events,fleet_state,snapshot_count,generated_at,updated_at"
EXTERNAL_COLUMNS = "id,date,source,report_type,raw_text,claude_summary,conflict_flag,conflict_reason,regime_snapshot,created_at"
MARKET_COLUMNS = "rowid,date,priority,label,active_rule,qqq_mdd,vix,vix_ma5,move,hy_spread,ig_spread,sahm,real_rate,t10y2y,tnx,skew,pc_equity,fear_greed,usdkrw_zscore,qqq_sma20_status,qqq_sma60_status,macro_light,action_items,created_at"
ACTION_COLUMNS = "rowid,date,suggested_action,executed,reason,memo"
POINT_KINDS = ("TRADE", "EXTERNAL_ANALYSIS", "MARKET_HISTORY", "ACTION_HISTORY", "DECISION_EVENT", "DECISION_EVIDENCE")


def _decision_records(con, filters, read_id):
    from decision_journal import read_optional_events, JournalUnavailable
    try:
        result = read_optional_events(con, date_from=filters["date_from"], date_to=filters["date_to"],
                                      ticker=filters["ticker"], limit=MAX_ROWS)
    except JournalUnavailable:
        raise RecordsUnavailable("DECISION_EVENT_INTEGRITY_OR_SIZE_ERROR") from None
    if result["state"] in ("OPTIONAL_MIGRATION_REQUIRED", "INCOMPATIBLE_SCHEMA"):
        raise RecordsUnavailable("DECISION_EVENT_" + result["state"])
    records, body = [], None
    for event in result["events"]:
        record_id = "db_decision_event_" + event["event_id"]
        content = _json(event)
        meta = {"record_id": record_id, "kind": "DECISION_EVENT", "source_table": "decision_event+decision_trade_link+decision_review+trades",
                "title": f"{event['decision_date']} {event['ticker'] or '전체'} {event['intention']}",
                "date": event["decision_date"], "recorded_at": event["recorded_at"], "timing": event["timing"],
                "authority": "USER_RESEARCH_JOURNAL_NOT_POLICY_OR_BROKER_FILL", "execution_proof": False,
                "sha256": _hash(event), "hash_basis": "IMMUTABLE_EVENT_ALL_LINK_AND_REVIEW_HISTORY_CURRENT_LEDGER_STATE",
                "may_override_canonical_calculator_inputs": False, "body_read": False, "total_chars": len(content)}
        records.append(StoredRecord(meta))
        if read_id == record_id:
            body = content
    return records, result["matched_count"], body


def _bounded_report_input(con, table, columns):
    lengths = "+".join(f"COALESCE(length({name}),0)" for name in columns.split(","))
    size, count = con.execute(f"SELECT COALESCE(SUM({lengths}),0),COUNT(*) FROM {table}").fetchone()
    if count > 50_000 or size > MAX_SCAN_CHARS:
        raise RecordsUnavailable("REPORT_INPUT_SIZE_LIMIT")


def _performance_record(con, filters):
    from analyzers.performance import load_fleet_returns, cumulative
    from analyzers.account_performance_coverage import read_coverage
    _bounded_report_input(con, "portfolio_daily_state", "date,weight_pct,daily_ret_pct")
    inputs = [list(row) for row in con.execute(
        "SELECT date,weight_pct,daily_ret_pct FROM portfolio_daily_state ORDER BY date,rowid")]
    series = load_fleet_returns(con=con)
    series = series.loc[filters["date_from"]:filters["date_to"]]
    curve = cumulative(series)
    payload = {"scope": "LOCAL_WEIGHTED_DAILY_SNAPSHOTS_NOT_LONG_TERM_ACCOUNT_TWR",
               "engine": "analyzers.performance.load_fleet_returns+cumulative",
               "state": "AVAILABLE" if not series.empty else "EMPTY",
               "input_sha256": _hash(inputs), "source_row_count": len(inputs),
               "selected_return_days": len(series), "start": str(series.index.min().date()) if len(series) else None,
               "end": str(series.index.max().date()) if len(series) else None,
               "series": [{"date": str(day.date()), "daily_return_decimal": float(value),
                           "cumulative_index_base_100": float(curve.loc[day])} for day, value in series.items()],
               "limitations": ["WEIGHT_NORMALIZED", "ZERO_RETURN_DAYS_REMOVED_BY_EXISTING_ENGINE",
                               "MISSING_COMPONENTS_NOT_FULLY_CERTIFIED", "NOT_BROKER_ACCOUNT_RETURN",
                               "LONG_TERM_ADJUSTED_PRICES_NOT_LOADED", "NO_NETWORK_REQUEST"]}
    payload["account_coverage"] = read_coverage(con, filters["date_from"], filters["date_to"])
    content = _json(payload)
    meta = {"record_id": "snapshot_performance", "kind": "SNAPSHOT_PERFORMANCE",
            "title": "저장 스냅샷 성과", "source_table": "portfolio_daily_state+trades+position_checkpoint+portfolio_etf", "status": payload["state"],
            "authority": "INTERNAL_SNAPSHOT_PERFORMANCE_NOT_ACCOUNT_RETURN_OR_ORDER_AUTHORITY",
            "sha256": _hash(payload), "hash_basis": "ENGINE_RESULT_ALL_INPUT_ROWS_AND_COVERAGE_SOURCE_HASH",
            "body_read": False, "total_chars": len(content)}
    return [StoredRecord(meta)], 1, content


def _trade_performance_record(con, filters):
    import pandas as pd
    from analyzers.adjusted_price_snapshot import load_snapshot, PriceSnapshotError
    from analyzers.performance import calculate_trade_twr, required_price_tickers
    from analyzers.position_checkpoint import load_checkpoints
    from analyzers.account_performance_coverage import read_coverage

    _bounded_report_input(con, "trades", TRADE_COLUMNS)
    _bounded_report_input(con, "position_checkpoint", "ticker,as_of_date,quantity,cost_krw,cost_usd")
    rows = [dict(r) for r in con.execute(
        "SELECT rowid AS trade_id,date,ticker,action,quantity,price,amount_krw,memo,leg_type FROM trades ORDER BY date,rowid")]
    trades = pd.DataFrame(rows, columns=["trade_id","date","ticker","action","quantity","price","amount_krw","memo","leg_type"])
    trades = trades[trades["date"] <= filters["date_to"]]
    checkpoints = load_checkpoints(con=con)
    try:
        prices, source, price_sha = load_snapshot()
    except PriceSnapshotError as exc:
        raise RecordsUnavailable(str(exc)) from None
    start, end = filters["date_from"], filters["date_to"]
    needed = required_price_tickers(trades, start)
    affected = sorted(t for t in needed if any(c["as_of_date"] <= end for c in checkpoints.get(t, [])))
    payload = {"scope": "TRADE_REPLAY_INVESTED_ASSETS_NOT_BROKER_ACCOUNT_TWR",
               "engine": "analyzers.performance.calculate_trade_twr", "state": "BLOCKED",
               "price_source": source, "price_file_sha256": price_sha,
               "input_sha256": _hash([rows, checkpoints, price_sha]), "required_tickers": needed,
               "requested_start": start, "requested_end": end,
               "source_authenticity_verified": False, "execution_authority": False,
               "curve": [], "limitations": ["EXCLUDES_IDLE_CASH_TAX_AND_FEES",
                   "EXISTING_ENGINE_FORWARD_FILLS_PRICES", "CORPORATE_ACTION_AND_LEDGER_COMPLETENESS_NOT_CERTIFIED",
                   "NOT_BROKER_ACCOUNT_RETURN", "LOCAL_SNAPSHOT_NOT_CURRENT_MARKET", "NO_NETWORK_REQUEST"]}
    if affected:
        payload.update(reason="CHECKPOINTS_NOT_SUPPORTED_BY_EXISTING_TWR_ENGINE", affected_tickers=affected)
    elif start < source["requested_start"]:
        payload["reason"] = "SAVED_PRICE_REQUEST_START_TOO_LATE"
    else:
        result = calculate_trade_twr(trades, prices.loc[:end], start)
        curve = result.pop("curve")
        payload["engine_diagnostics"] = result
        if result["available"]:
            payload.update(state="PARTIAL_REFERENCE", reason="INVESTED_ASSET_REPLAY_ONLY",
                           actual_start=str(curve.index.min().date()), actual_end=str(curve.index.max().date()),
                           end_coverage_complete=str(curve.index.max().date()) >= end,
                           curve=[{"date": str(day.date()), "index_base_100": float(value)} for day, value in curve.items()])
        else:
            payload["reason"] = result["reason"]
    payload["account_coverage"] = read_coverage(con, start, end)
    content = _json(payload)
    meta = {"record_id": "trade_performance", "kind": "TRADE_PERFORMANCE", "title": "조정가격 기반 투자자산 원장 재생",
            "source_table": "trades+position_checkpoint+portfolio_etf+local_adjusted_price_file",
            "status": payload["state"], "authority": "RESEARCH_ONLY_NOT_ACCOUNT_RETURN_OR_ORDER_AUTHORITY",
            "sha256": _hash(payload), "hash_basis": "ENGINE_RESULT_ALL_INPUT_ROWS_PRICE_FILE_AND_COVERAGE_SOURCE_HASH",
            "body_read": False, "total_chars": len(content)}
    return [StoredRecord(meta)], 1, content


def _tax_record(con, filters):
    from database import kst_today
    from analyzers.tax_estimator import load_trades_for_tax, build_tax_estimate
    from analyzers.position_checkpoint import load_checkpoints

    # Never run the engine on a truncated prefix of its all-years input history.
    _bounded_report_input(con, "trades", "date,action,ticker,quantity,price,amount_krw,trade_group_id,leg_type")
    _bounded_report_input(con, "position_checkpoint", "ticker,as_of_date,quantity,cost_krw,cost_usd")
    trades = load_trades_for_tax(con=con)
    checkpoints = load_checkpoints(con=con)
    inputs = _json([trades, checkpoints])
    if len(inputs) > MAX_SCAN_CHARS:
        raise RecordsUnavailable("TAX_INPUT_SIZE_LIMIT")
    year = int(filters["date_from"][:4])
    estimate = build_tax_estimate(year, trades, checkpoints=checkpoints)
    payload = {"estimate": asdict(estimate), "tax_available": estimate.tax_available and bool(trades),
               "scope": "ANNUAL_CAPITAL_GAINS_INTERNAL_ESTIMATE_NOT_TAX_RETURN_OR_FINAL_TAX_DUE",
               "engine": "analyzers.tax_estimator.build_tax_estimate",
               "input_sha256": _hash([trades, checkpoints]), "as_of_date": kst_today().isoformat(),
               "year_in_progress": year == kst_today().year,
               "source_trade_count": len(trades),
               "source_checkpoint_count": sum(len(v) for v in checkpoints.values()),
               "empty_trade_ledger": not trades,
               "broker_statement_required": True,
               "upper_gain_is_taxable_gain": False}
    content = _json(payload)
    meta = {"record_id": f"tax_{year}", "kind": "ANNUAL_TAX", "title": f"{year}년 양도손익 내부 추정",
            "source_table": "trades+position_checkpoint", "year": year, "status": estimate.status if trades else "EMPTY_INPUT",
            "authority": "INTERNAL_ESTIMATE_NOT_FILING_OR_ORDER_AUTHORITY",
            "sha256": _hash(payload), "hash_basis": "ENGINE_RESULT_AND_ALL_INPUT_ROWS",
            "body_read": False, "total_chars": len(content),
            "may_override_canonical_calculator_inputs": False}
    return [StoredRecord(meta)], 1, content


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
        if kind == "DECISION_EVIDENCE":
            from decision_evidence import capability, read as read_evidence
            if not capability(con):
                raise RecordsUnavailable("OPTIONAL_EVIDENCE_MIGRATION_REQUIRED")
            clauses, args = [], []
            for key, expression in (("ticker", "UPPER(e.ticker)=?"), ("date_from", "e.decision_date>=?"), ("date_to", "e.decision_date<=?")):
                if filters[key]:
                    clauses.append(expression)
                    args.append(filters[key])
            where = " WHERE " + " AND ".join(clauses) if clauses else ""
            base = " FROM decision_evidence v JOIN decision_event e ON e.event_id=v.event_id" + where
            total = con.execute("SELECT COUNT(*)" + base, args).fetchone()[0]
            rows = con.execute("SELECT v.event_id,e.decision_date,e.ticker,v.recorded_at,v.packet_id,v.plan_id,v.sha256,length(v.payload_json)" +
                               base + " ORDER BY v.recorded_at DESC,v.event_id DESC LIMIT 100", args)
            records, body = [], None
            for event_id, day, ticker, stamp, packet_id, plan_id, sha, size in rows:
                record_id = "evidence_" + event_id
                meta = dict(record_id=record_id, kind=kind, title=day + " 판단 근거", event_id=event_id,
                            date=day, ticker=ticker, recorded_at=stamp, packet_id=packet_id, plan_id=plan_id,
                            sha256=sha, body_read=False, total_chars=size, execution_authority=False,
                            authority="RECORDING_TIME_EVIDENCE_NOT_CURRENT_POLICY")
                records.append(StoredRecord(meta))
                if record_id == read_id:
                    body = _json(read_evidence(con, event_id))
            if total > 100:
                raise RecordsUnavailable("EVIDENCE_LIMIT_NARROW_DATE_RANGE")
            return records, total, body
        if kind == "DECISION_EVENT":
            return _decision_records(con, filters, read_id)
        if kind == "ANNUAL_TAX":
            return _tax_record(con, filters)
        if kind == "SNAPSHOT_PERFORMANCE":
            return _performance_record(con, filters)
        if kind == "TRADE_PERFORMANCE":
            return _trade_performance_record(con, filters)
        clauses, args = [], []
        if kind == "TRADE":
            table, columns, start, end = "trades", TRADE_COLUMNS, "date", "date"
            if filters["ticker"]:
                clauses.append("UPPER(ticker)=?")
                args.append(filters["ticker"])
        elif kind == "EXTERNAL_ANALYSIS":
            table, columns, start, end = "external_intelligence", EXTERNAL_COLUMNS, "date", "date"
        elif kind in ("MARKET_HISTORY", "ACTION_HISTORY"):
            table, columns = ("regime_log", MARKET_COLUMNS) if kind == "MARKET_HISTORY" else ("action_log", ACTION_COLUMNS)
            start = end = "date"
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
            f"ORDER BY {end} DESC,rowid DESC LIMIT ?", [MAX_ROW_CHARS, *args, MAX_ROWS])
        records, body, consumed = [], None, 0
        for row in rows:
            if row[0] is None:
                raise RecordsUnavailable("RECORD_BODY_SIZE_LIMIT: narrow the date range")
            consumed += len(row[0])
            if consumed > MAX_SCAN_CHARS:
                raise RecordsUnavailable("RECORD_SCAN_SIZE_LIMIT: narrow the date range")
            item = json.loads(row[0])
            record_id = f"db_{kind.lower()}_{item.get('id', item.get('rowid'))}"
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
            elif kind in ("MARKET_HISTORY", "ACTION_HISTORY"):
                content = _json(item)
                meta = {"title": f"{item['date']} {'시장 판단' if kind == 'MARKET_HISTORY' else '행동 메모'}",
                        "date": item["date"], "authority": "HISTORICAL_LOG_NOT_CURRENT_POLICY_OR_TRADE_PROOF",
                        "date_basis": "STORED_LOG_DATE_NOT_EACH_INDICATOR_OBSERVATION_DATE",
                        "execution_proof": False, "may_override_canonical_calculator_inputs": False,
                        "interpretation": "RECORDED_JUDGMENT_MAY_USE_LEGACY_POLICY" if kind == "MARKET_HISTORY"
                        else "EXECUTED_FLAG_IS_USER_LOG_NOT_BROKER_FILL_OR_TRADE_LEDGER"}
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
        if kind in ("EXTERNAL_ANALYSIS", "MARKET_HISTORY", "ACTION_HISTORY", "ANNUAL_TAX", "SNAPSHOT_PERFORMANCE", "TRADE_PERFORMANCE", "DECISION_EVENT", "DECISION_EVIDENCE") and cadence not in ("daily", "all"):
            raise ValueError("this record kind accepts default cadence or all; use date filters")
        if count != 3 or compare_previous:
            raise ValueError("count/compare_previous are research-only; omit for DB records")
        company = normalize_company(ticker) if ticker else ""
        if company and (kind not in ("TRADE", "DECISION_EVENT", "DECISION_EVIDENCE") or not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", company)):
            raise ValueError("ticker is only supported for TRADE/DECISION_EVENT and must be a ticker or known alias")
        begin, finish = _date(date_from), _date(date_to)
        if begin and finish and begin > finish:
            raise ValueError("date_from must not exceed date_to")
        if kind == "ANNUAL_TAX":
            from database import kst_today
            if (not begin or not finish or begin.month != 1 or begin.day != 1 or
                    finish.isoformat() != f"{begin.year}-12-31" or not 1900 <= begin.year <= kst_today().year):
                raise ValueError("ANNUAL_TAX requires Jan 1 to Dec 31 of one nonfuture year")
        if kind in ("SNAPSHOT_PERFORMANCE", "TRADE_PERFORMANCE") and (not begin or not finish):
            raise ValueError("performance reports require explicit date_from/date_to")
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
            "date_filter_semantics": "REQUESTED_REPLAY_PERIOD_ALL_PRIOR_TRADES" if kind == "TRADE_PERFORMANCE" else "ANNUAL_ESTIMATE_USING_ALL_YEARS_INPUTS" if kind == "ANNUAL_TAX" else "INCLUSIVE_SNAPSHOT_DATE" if kind == "SNAPSHOT_PERFORMANCE" else "INCLUSIVE_TRADE_DATE" if kind == "TRADE" else "DECLARED_DECISION_DATE_NOT_RECORDED_AT" if kind in ("DECISION_EVENT", "DECISION_EVIDENCE") else "INCLUSIVE_STORED_RECORD_DATE" if kind in POINT_KINDS else "OVERLAPPING_PERIOD",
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

    def profile(self, *, expected_revision=None, part=0, check_packet_revision=True) -> dict:
        from analyzers.user_constraints import COST_FIELDS, RISK_FIELDS, normalize_user_constraints
        from database import (load_latest_user_investment_constraints, _USER_CONSTRAINT_KEYS,
                              _USER_CONSTRAINT_MODE_KEYS, kst_today)

        with self._open() as (con, source_key):
            revision = self._revision(con)
            if check_packet_revision:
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
            # Include incomplete newer bundles and every memo, not only the first
            # memo selected by the effective-bundle loader. No unbounded history scan.
            source_rows = []
            consumed = 0
            seen = set()
            for row in con.execute(
                "SELECT date,keyword,value,memo,created_at FROM manual_indicators WHERE keyword IN (" +
                ",".join("?" for _ in keys) + ") AND date>=? AND date<=? ORDER BY date,keyword,rowid LIMIT 50001",
                (*keys, raw.get("as_of_date") or "0001-01-01", kst_today().isoformat())):
                item = list(row)
                consumed += len(_json(item))
                if len(source_rows) >= 50_000 or consumed > MAX_SCAN_CHARS:
                    raise RecordsUnavailable("PROFILE_SOURCE_SIZE_LIMIT")
                identity = (item[0], item[1])
                if identity in seen:
                    raise RecordsUnavailable("PROFILE_DUPLICATE_SOURCE_ROWS")
                seen.add(identity)
                source_rows.append(item)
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
            "trade_revision": revision, "sha256": _hash([source_key, revision, raw, normalized, latest, source_rows]),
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
