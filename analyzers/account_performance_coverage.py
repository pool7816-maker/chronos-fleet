"""Bounded, caller-owned RO evidence inventory; never an account return certificate.

No connections, files, network, writes, ledger inference or source-date repair.
Known price dates reuse the existing Annex classifier; a date is not provenance.
"""
from collections import Counter
from datetime import date, timedelta
import hashlib
import json
import math

from annex_price_provenance import classify_price
from analyzers.execution_lineage import _is_xnys_session
from record_taxonomy import TRADE_LEG_LABELS

CONTRACT = "chronos.account_performance_coverage.v1"
MAX_ROWS = 50_000
MAX_BYTES = 8_000_000
MAX_WINDOW_DAYS = 3660
COLUMNS = {
    "trades": ("date", "ticker", "action", "quantity", "price", "amount_krw", "trade_group_id", "leg_type"),
    "position_checkpoint": ("ticker", "as_of_date", "quantity", "cost_krw", "cost_usd"),
    "portfolio_etf": ("id", "date", "ticker", "price", "price_asof"),
}
REQUIREMENTS = {
    "LEDGER": "거래·현금 기록",
    "OPENING_BALANCES": "시작 보유·현금 기준점",
    "CASH_NAV": "유휴 현금 포함 일별 계좌 평가",
    "EXTERNAL_FLOWS": "외부 입출금과 내부 매매 구분",
    "DIVIDENDS": "배당·분배금과 원천징수",
    "COSTS": "실제 수수료·세금",
    "FX": "환전과 원화 평가 환율",
    "CORPORATE_ACTIONS": "분할·배당과 가격 조정 방식",
    "FLOW_TIMING": "입출금 시각·일말 배치 가정",
    "SETTLEMENT": "매매 결제·미수금",
    "PRICES": "가격일·연속성·원본 근거",
    "QQQ_MATCH": "QQQ 동일 자본·입출금·비용 기준",
}
_USD_REQUIREMENTS = tuple(k for k in REQUIREMENTS if k not in ("FX", "QQQ_MATCH"))
METRICS = {
    "USD_ACCOUNT_TWR": ("달러 계좌 시간가중 수익률", _USD_REQUIREMENTS),
    "USD_ACCOUNT_MWR": ("달러 계좌 금액가중 수익률", _USD_REQUIREMENTS),
    "QQQ_SAME_FLOW": ("동일 입출금 QQQ 비교", _USD_REQUIREMENTS + ("QQQ_MATCH",)),
    "KRW_ACCOUNT_RETURN": ("원화 계좌 수익률", _USD_REQUIREMENTS + ("FX",)),
    "PNL_ATTRIBUTION": ("실현·미실현·분배·비용 기여", ("LEDGER", "OPENING_BALANCES", "CASH_NAV", "DIVIDENDS", "COSTS", "CORPORATE_ACTIONS", "PRICES")),
}


class CoverageUnavailable(ValueError):
    pass


def _day(value):
    if not isinstance(value, str) or len(value) != 10:
        raise ValueError("ISO date required")
    result = date.fromisoformat(value)
    if result.isoformat() != value:
        raise ValueError("ISO date required")
    return result


def _positive(value):
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value) and value > 0


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _fingerprint(value):
    return hashlib.sha256(_encode(value)).hexdigest()


def _window(start, end):
    try:
        begin, finish = _day(start), _day(end)
    except (ValueError, TypeError):
        raise CoverageUnavailable("COVERAGE_INVALID_WINDOW") from None
    if begin > finish or (finish - begin).days > MAX_WINDOW_DAYS:
        raise CoverageUnavailable("COVERAGE_WINDOW_LIMIT")
    return begin, finish


def capture_raw(con, start, end):
    """Read only projected columns in the owner's existing transaction.

    Absent/older optional schemas are reported, not silently treated as no facts.
    Operational read errors propagate. Size and invalid-number failures are closed.
    """
    if not con.in_transaction:
        raise CoverageUnavailable("COVERAGE_OWNER_TRANSACTION_REQUIRED")
    _, finish = _window(start, end)
    raw = {"schemas": {}, "rows": {}}
    for table, columns in COLUMNS.items():
        schema = {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
        raw["schemas"][table] = "AVAILABLE" if set(columns) <= schema else "UNAVAILABLE_SCHEMA"
        raw["rows"][table] = []
        if not set(columns) <= schema:
            continue
        size_sql = "+".join(f"COALESCE(length({c}),0)" for c in columns)
        count, size = con.execute(f"SELECT COUNT(*),COALESCE(SUM({size_sql}),0) FROM {table}").fetchone()
        if count > MAX_ROWS or size > MAX_BYTES:
            raise CoverageUnavailable("COVERAGE_SOURCE_SIZE_LIMIT")
        rows = [list(row) for row in con.execute(
            f"SELECT {','.join(columns)} FROM {table} ORDER BY rowid LIMIT ?", (MAX_ROWS + 1,))]
        if len(rows) > MAX_ROWS:
            raise CoverageUnavailable("COVERAGE_ROW_LIMIT")
        # Preserve malformed dates for diagnostics; exclude known future records.
        index = columns.index("as_of_date" if table == "position_checkpoint" else "date")
        for row in rows:
            try:
                if _day(row[index]) > finish:
                    continue
            except (ValueError, TypeError):
                pass
            raw["rows"][table].append(row)
        try:
            if len(_encode(raw)) > MAX_BYTES:
                raise CoverageUnavailable("COVERAGE_BYTE_LIMIT")
        except (ValueError, TypeError):
            raise CoverageUnavailable("COVERAGE_INVALID_NUMBER_OR_TYPE") from None
    return raw


def capture(con, start, end):
    return review(capture_raw(con, start, end), start, end)


def read_coverage(con, start, end):
    """Keep existing partial references usable when this bounded inventory cannot run."""
    try:
        return capture(con, start, end)
    except CoverageUnavailable as exc:
        return {"contract": CONTRACT, "requested_start": start, "requested_end": end,
                "state": "UNAVAILABLE", "reason": str(exc), "scope": "SOURCE_INVENTORY_NOT_ACCOUNT_RETURN",
                "account_return_certified": False, "metrics": [], "requirements": [],
                "db_writes": False, "external_network_used": False,
                "limitations": ["이번 근거 점검을 완료하지 못했습니다. 계좌 전체 수익률은 미검증입니다."]}


def review(raw, start, end):
    """Pure inventory. V1 cannot promote any complete-account metric to READY."""
    begin, finish = _window(start, end)
    if (not isinstance(raw, dict) or set(raw) != {"schemas", "rows"}
            or set(raw["schemas"]) != set(COLUMNS) or set(raw["rows"]) != set(COLUMNS)):
        raise CoverageUnavailable("COVERAGE_INPUT_CONTRACT")
    for table, columns in COLUMNS.items():
        rows = raw["rows"][table]
        if (raw["schemas"][table] not in ("AVAILABLE", "UNAVAILABLE_SCHEMA")
                or not isinstance(rows, list) or len(rows) > MAX_ROWS
                or any(not isinstance(r, list) or len(r) != len(columns) for r in rows)
                or any(v is not None and type(v) not in (str, int, float) for r in rows for v in r)
                or raw["schemas"][table] != "AVAILABLE" and rows):
            raise CoverageUnavailable("COVERAGE_INPUT_CONTRACT")
    try:
        if len(_encode(raw)) > MAX_BYTES:
            raise CoverageUnavailable("COVERAGE_BYTE_LIMIT")
    except (ValueError, TypeError):
        raise CoverageUnavailable("COVERAGE_INVALID_NUMBER_OR_TYPE") from None
    selected, malformed = {}, {}
    for table, columns in COLUMNS.items():
        selected[table], malformed[table] = [], 0
        field = "as_of_date" if table == "position_checkpoint" else "date"
        for row in raw["rows"][table]:
            item = dict(zip(columns, row))
            try:
                observed = _day(item[field])
            except (ValueError, TypeError):
                malformed[table] += 1
                continue
            if observed <= finish:
                selected[table].append(item)
    trades = selected["trades"]  # includes pre-window history; never synthesize an opening lot
    period = [r for r in trades if r["date"] >= start]
    cash = [r for r in trades if r["ticker"] == "CASH"]
    counts = Counter(r["leg_type"] if r["leg_type"] in TRADE_LEG_LABELS else "UNCLASSIFIED" for r in trades)
    invalid = sum(not _positive(r["quantity"]) or not _positive(r["price"])
                  or r["action"] not in ("BUY", "SELL") or not isinstance(r["ticker"], str) or not r["ticker"]
                  or (r["leg_type"] in TRADE_LEG_LABELS and (r["leg_type"] == "ASSET") == (r["ticker"] == "CASH"))
                  for r in trades)
    cash_unknown = sum(r["leg_type"] not in TRADE_LEG_LABELS for r in cash)
    tickers = sorted({r["ticker"] for r in trades if isinstance(r["ticker"], str) and r["ticker"] != "CASH"}
                     | {r["ticker"] for r in selected["position_checkpoint"] if isinstance(r["ticker"], str) and r["ticker"] != "CASH"}
                     | {"QQQ"})
    if len(tickers) > 200 or any(len(t) > 64 for t in tickers):
        raise CoverageUnavailable("COVERAGE_TICKER_LIMIT")
    sessions, current = [], begin
    while current <= finish:
        if _is_xnys_session(current):
            sessions.append(current.isoformat())
        current += timedelta(days=1)
    price_rows = selected["portfolio_etf"]
    prices = []
    for ticker in tickers:
        rows = [r for r in price_rows if r["ticker"] == ticker and r["date"] >= start]
        states, by_date = Counter(), {}
        for r in rows:
            state, observed = classify_price([r[k] for k in COLUMNS["portfolio_etf"]], finish)
            states[state] += 1
            if observed is not None and begin <= observed <= finish:
                by_date.setdefault(observed.isoformat(), []).append(r["price"])
        known = sorted(by_date)
        prices.append({"ticker": ticker, "stored_rows": len(rows), "classifications": dict(sorted(states.items())),
                       "known_price_date_start": known[0] if known else None,
                       "known_price_date_end": known[-1] if known else None,
                       "unique_known_sessions": len(known),
                       "missing_window_sessions": sum(s not in by_date for s in sessions),
                       "duplicate_price_dates": sum(len(v) > 1 for v in by_date.values()),
                       "conflicting_price_dates": sum(len(set(v)) > 1 for v in by_date.values()),
                       "original_lineage_certified": False})
    facts = {
        "LEDGER": {"rows_through_end": len(trades), "rows_in_window": len(period),
                   "pre_window_rows": len(trades)-len(period), "leg_counts": dict(sorted(counts.items())),
                   "first_recorded_date": min((r["date"] for r in trades), default=None),
                   "last_recorded_date": max((r["date"] for r in trades), default=None),
                   "invalid_trade_rows": invalid, "unclassified_cash_rows": cash_unknown},
        "OPENING_BALANCES": {"checkpoint_rows_through_end": len(selected["position_checkpoint"]),
                             "checkpoint_rows_at_or_before_start": sum(r["as_of_date"] <= start for r in selected["position_checkpoint"])},
        "CASH_NAV": {"cash_event_rows": len(cash)},
        "EXTERNAL_FLOWS": {"explicit_rows": counts["EXTERNAL_CASH"],
                           "reconciliation_rows": counts["RECONCILIATION"]+counts["RECONCILIATION_EXTERNAL"],
                           "auto_cash_is_external_flow": False},
        "DIVIDENDS": {"net_cash_rows": counts["DIVIDEND"]},
        "FX": {"rows_with_positive_krw_amount": sum(_positive(r["amount_krw"]) for r in trades)},
        "PRICES": {"ticker_coverage": prices, "expected_window_sessions": len(sessions),
                   "price_date_is_retrieval_or_vintage_proof": False,
                   "ticker_scope": "ALL_LEDGER_AND_CHECKPOINT_TICKERS_NOT_HELD_INTERVAL_REQUIREMENTS"},
    }
    reasons = {
        "LEDGER": "매매 연결·분류·누락 원장 대사 전입니다.",
        "OPENING_BALANCES": "과거 거래·기준점의 존재는 시작 보유와 현금의 완전성 인증이 아닙니다.",
        "CASH_NAV": "현금 사건에서 유휴 현금·미수금을 포함한 일별 평가를 아직 재구성하지 않았습니다.",
        "EXTERNAL_FLOWS": "외부 입출금 표시는 관측만 했습니다. 연결 현금을 외부 흐름으로 중복 합산하지 않습니다.",
        "DIVIDENDS": "순입금만 관측하며 감사 원문의 총액·원천징수와 가격 조정 중복 여부는 미대조입니다.",
        "COSTS": "명령 감사·브로커 원본의 실제 비용·세금은 이번 점검에서 읽지 않았습니다.",
        "FX": "거래 원화 금액의 존재만 확인하며 일별 환율과 환전 비용은 미검증입니다.",
        "CORPORATE_ACTIONS": "기업행사와 조정·비조정 가격의 일관성은 이번 점검에서 대조하지 않았습니다.",
        "FLOW_TIMING": "기록 생성 시각을 실제 입출금 시각으로 사용하지 않습니다. 계산 배치 가정은 미정입니다.",
        "SETTLEMENT": "거래 날짜를 결제 날짜로 바꾸거나 미결제 매도금을 추정하지 않았습니다.",
        "PRICES": "알려진 가격일의 전체 기간 재고입니다. 보유 기간별 필요 가격·조정 방식·당시 확보 원본은 미검증입니다.",
        "QQQ_MATCH": "동일 초기 자본·외부 입출금·비용·평가 기준의 QQQ 경로를 아직 만들지 않았습니다.",
    }
    source_tables = {"LEDGER": "trades", "OPENING_BALANCES": "position_checkpoint",
                     "CASH_NAV": "trades", "EXTERNAL_FLOWS": "trades", "DIVIDENDS": "trades",
                     "FX": "trades", "PRICES": "portfolio_etf"}
    requirements = []
    for code, label in REQUIREMENTS.items():
        table = source_tables.get(code)
        unavailable = table and raw["schemas"][table] != "AVAILABLE"
        observation = ("UNAVAILABLE_SCHEMA" if unavailable else
                       "NOT_REVIEWED" if table is None else
                       "OBSERVED_PARTIAL" if selected[table] else "NO_ROWS_OBSERVED")
        requirements.append({"code": code, "label": label, "state": "UNVERIFIED",
                             "observation_state": observation,
                             "detail": ("저장 구조가 없어 자료 유무도 미확인입니다. " if unavailable else "") + reasons[code],
                             "observed": {} if unavailable else facts.get(code, {})})
    return {"contract": CONTRACT, "requested_start": start, "requested_end": end,
            "state": "BLOCKED", "scope": "SOURCE_INVENTORY_NOT_ACCOUNT_RETURN",
            "source_schemas": dict(raw["schemas"]), "malformed_date_rows": malformed,
            "source_sha256": _fingerprint(raw), "requirements": requirements,
            "metrics": [{"code": code, "label": label, "state": "BLOCKED", "value": None,
                         "unverified_requirements": list(needs)} for code, (label, needs) in METRICS.items()],
            "account_return_certified": False, "db_writes": False, "external_network_used": False,
            "limitations": ["관측 행이 없다는 사실은 거래·입출금·배당·비용이 없었다는 증거가 아닙니다.",
                            "기존 스냅샷 참고 곡선과 투자자산 재생 계산은 유지하며 계좌 전체 성과로 승격하지 않습니다.",
                            "가격일 공백은 요청 전 기간 기준이며 보유하지 않은 기간과 전량 매도한 과거 종목도 포함할 수 있습니다."]}
