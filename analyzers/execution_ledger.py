# ══════════════════════════════════════════════════════════════════════
# analyzers/execution_ledger.py — P29-K1 집행 원장 (2026-07-09)
#
# rule_attribution.executed 예비 컬럼(P23 "action_log 대조 (후속 배선)")의
# 후속 배선. BUY/SELL 에피소드를 trades 실체결과 대조:
#   pending : 발행 후 매칭 윈도(영업일) 내 — 배너 없음 (지시서 표시로 충분)
#   overdue : 윈도 초과 + 신호 지속 중     — 대시보드 빨간 배너
#   lapsed  : 신호 소멸까지 미집행          — 박제 (기각 박제의 집행 버전)
#
# 원칙 (PHASE29 §K1):
#   - 정보성 전용 — 신규 격발 룰 0, 자동 매매 연결 ❌
#   - forward-only — 소급 배선 없음 (윈도 밖 과거 에피소드는 그대로 미이행)
#   - 수량/금액 미검증 — 부분 집행도 이행 인정 (정직 표시가 목적, 검수 아님)
#   - 호출부(collect_all non-critical 스테이지 / 페이지 try)가 실패를 삼킨다
# ══════════════════════════════════════════════════════════════════════

from datetime import date, timedelta

from config import EXECUTION_LEDGER, PORTFOLIO_TICKERS, RULE_TAXONOMY, SHADOW_LEDGER
from database import get_connection


# ── 영업일 헬퍼 (R7 휴장일 제외 — portfolio_state 와 동일 규약) ─────────

def _bd_between(d0: str, d1: str) -> int | None:
    from analyzers.portfolio_state import _bdays_between
    return _bdays_between(d0, d1)


def _bd_add(d0: str, n_bd: int) -> str:
    """d0 에서 영업일 n_bd 뒤 날짜 (주말 + US 휴장 제외)."""
    try:
        from config import US_MARKET_HOLIDAYS as _hol
    except Exception:
        _hol = set()
    cur = date.fromisoformat(str(d0)[:10])
    while n_bd > 0:
        cur += timedelta(days=1)
        if cur.weekday() < 5 and cur.isoformat() not in _hol:
            n_bd -= 1
    return cur.isoformat()


# ── 티커 해석 ────────────────────────────────────────────────────────

def _resolve_tickers(ticker: str | None) -> set[str] | None:
    """지시 ticker → 매칭 대상 실물 티커 집합. 해석 불가는 None (매칭 제외)."""
    if not ticker:
        return None
    rule = EXECUTION_LEDGER["abstract_tickers"].get(ticker)
    if rule == "CORE":
        return {t["ticker"] for t in PORTFOLIO_TICKERS if t.get("weight", 0) > 0}
    if isinstance(rule, (list, tuple, set)):
        return set(rule)
    return {ticker}


# ── 대조 (executed=0 → 1 배선) ──────────────────────────────────────

def match_executions(as_of: str | None = None, verbose: bool = False) -> dict:
    """미이행 BUY/SELL 에피소드를 trades 와 대조해 executed=1 UPDATE.

    매칭: fired_date ≤ trade.date ≤ last_seen + match_window_bd(영업일),
    동일 방향 + 해석된 티커 집합, CASH/배당/자동현금동기화 행 제외
    (reconcile_trades 와 동일 제외 규약).
    """
    as_of = as_of or date.today().isoformat()
    window = EXECUTION_LEDGER["match_window_bd"]
    out = {"checked": 0, "matched": 0}
    con = get_connection()
    try:
        eps = con.execute(
            """SELECT id, fired_date, COALESCE(last_seen_date, fired_date),
                      action, ticker
               FROM rule_attribution
               WHERE executed = 0 AND action IN ('BUY', 'SELL')""").fetchall()
        if not eps:
            return out
        min_fired = min(str(e[1])[:10] for e in eps)
        trades = con.execute(
            """SELECT date, ticker, action FROM trades
               WHERE ticker != 'CASH' AND action IN ('BUY', 'SELL')
                 AND COALESCE(leg_type,'') NOT IN ('DIVIDEND', 'AUTO_CASH')
                 AND date >= ?""", (min_fired,)).fetchall()
        for eid, fired, last_seen, act, ticker in eps:
            out["checked"] += 1
            targets = _resolve_tickers(ticker)
            if not targets:
                continue
            fired = str(fired)[:10]
            deadline = min(_bd_add(str(last_seen)[:10], window), as_of)
            hit = any(
                fired <= str(td)[:10] <= deadline
                and ta == act and tt in targets
                for td, tt, ta in trades)
            if hit:
                con.execute(
                    "UPDATE rule_attribution SET executed = 1 WHERE id = ?",
                    (eid,))
                out["matched"] += 1
        con.commit()
        if verbose:
            print(f"  [집행 원장] 대조 {out['checked']}건 → 이행 확인 "
                  f"{out['matched']}건")
        return out
    finally:
        con.close()


# ── 미이행 분류 ──────────────────────────────────────────────────────

def pending_directives(as_of: str | None = None) -> list[dict]:
    """executed=0 인 BUY/SELL 에피소드의 3분류 목록 (overdue 우선 정렬).

    반환 dict: rule_id/label/ticker/action/fired_date/elapsed_bd/state
    state ∈ pending(윈도 내) / overdue(윈도 초과+신호 지속) / lapsed(신호 소멸).
    """
    as_of = as_of or date.today().isoformat()
    window = EXECUTION_LEDGER["match_window_bd"]
    # 신호 지속 판정 — record_attributions 의 에피소드 gap 과 동일 근사
    alive_gap_days = SHADOW_LEDGER["episode_gap_bd"] + 4
    out = []
    con = get_connection()
    try:
        eps = con.execute(
            """SELECT fired_date, COALESCE(last_seen_date, fired_date),
                      rule_id, action, ticker
               FROM rule_attribution
               WHERE executed = 0 AND action IN ('BUY', 'SELL')
               ORDER BY fired_date""").fetchall()
    finally:
        con.close()
    for fired, last_seen, rid, act, ticker in eps:
        fired, last_seen = str(fired)[:10], str(last_seen)[:10]
        elapsed = _bd_between(fired, as_of)
        if elapsed is None:
            continue
        if elapsed <= window:
            state = "pending"
        else:
            try:
                gap = (date.fromisoformat(as_of)
                       - date.fromisoformat(last_seen)).days
            except ValueError:
                gap = 10 ** 6
            state = "overdue" if gap <= alive_gap_days else "lapsed"
        out.append({
            "rule_id": rid,
            "label": RULE_TAXONOMY.get(rid, rid),
            "ticker": ticker, "action": act,
            "fired_date": fired, "elapsed_bd": elapsed, "state": state,
        })
    _rank = {"overdue": 0, "pending": 1, "lapsed": 2}
    out.sort(key=lambda d: (_rank[d["state"]], -d["elapsed_bd"]))
    return out


def execution_rate_summary() -> list[dict]:
    """rule_id 별 BUY/SELL 에피소드 이행률 — 분기 룰 재판 표의 '집행' 열.

    반환 dict: rule_id/label/episodes/executed/lapsed (lapsed 는
    pending_directives 기준 확정 미이행만 — 진행 중(pending/overdue)은 미포함).
    """
    con = get_connection()
    try:
        rows = con.execute(
            """SELECT rule_id, COUNT(*), SUM(executed)
               FROM rule_attribution
               WHERE action IN ('BUY', 'SELL')
               GROUP BY rule_id ORDER BY rule_id""").fetchall()
    finally:
        con.close()
    lapsed_by_rule: dict[str, int] = {}
    for d in pending_directives():
        if d["state"] == "lapsed":
            lapsed_by_rule[d["rule_id"]] = lapsed_by_rule.get(d["rule_id"], 0) + 1
    return [{
        "rule_id": rid,
        "label": RULE_TAXONOMY.get(rid, rid),
        "episodes": int(n), "executed": int(ex or 0),
        "lapsed": lapsed_by_rule.get(rid, 0),
    } for rid, n, ex in rows]


def run_execution_ledger(as_of: str | None = None, verbose: bool = False) -> dict:
    """collect_all 스테이지 진입점: 대조 → 분류 요약."""
    as_of = as_of or date.today().isoformat()
    res = match_executions(as_of, verbose=verbose)
    states = {"pending": 0, "overdue": 0, "lapsed": 0}
    for d in pending_directives(as_of):
        states[d["state"]] += 1
    if verbose and (states["overdue"] or states["lapsed"]):
        print(f"  [집행 원장] ⚠️ overdue {states['overdue']}건 / "
              f"lapsed {states['lapsed']}건 (대시보드 배너 확인)")
    return {**res, **states}
