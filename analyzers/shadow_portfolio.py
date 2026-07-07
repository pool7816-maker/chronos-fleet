# ══════════════════════════════════════════════════════════════════════
# analyzers/shadow_portfolio.py — P23 반사실 그림자 원장 (결재 2026-07-04)
#
# "룰 없는 크로노스" 그림자 2종(B0_hold/B1_band)을 일별 전진 + 룰 격발
# 귀속(rule_attribution). 관찰 전용 — 격발 미연결, streamlit-free.
#
# 원칙:
#   - 가격은 portfolio_daily_state/portfolio_etf 재사용 (yfinance 재호출 금지)
#   - no-lookahead: 모든 조회는 date <= 기준일
#   - forward-only: D0(첫 실행일) 이전 소급 없음 (결재 #3)
#   - fail-closed: 가격 이월 stale_max_bd 초과 시 그 날 발행 차단 (N2 계약)
#
# 사용:
#   from analyzers.shadow_portfolio import step_shadow, mature_attributions
#   step_shadow()            # collect_all 스테이지 (스냅샷 이후)
#   mature_attributions()    # 30/90 영업일 경과 귀속 채움
# ══════════════════════════════════════════════════════════════════════

import json
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import PORTFOLIO_TICKERS, SHADOW_LEDGER, RULE_TAXONOMY
from database import (
    get_connection, save_shadow_state, save_shadow_cashflow,
    upsert_rule_attribution,
)
from numeric_utils import finite_or_none


# ──────────────────────────────────────────────
# 룰 계보 분류 — action_items 사후 태깅 (regime.py 무손상)
# ──────────────────────────────────────────────

def classify_rule_id(item: dict) -> str | None:
    """action_item → RULE_TAXONOMY 키. 매핑 불가(순수 정보성)는 None.

    reason 문자열 앵커는 골든/시나리오 리플레이 핀이 지키는 텍스트 —
    앵커 변경 시 tests/test_shadow_ledger.py 분류 핀이 적발한다.
    """
    if not isinstance(item, dict):
        return None
    action = item.get("action", "")
    ticker = item.get("ticker") or ""
    reason = (item.get("reason") or "") + " " + (item.get("label") or "")

    # 순서 중요 — 구체적 앵커 먼저
    if "컷로스 2차" in reason or "120일선 붕괴" in reason:
        return "QLD_CUTLOSS_2"
    if "컷로스" in reason:
        return "QLD_CUTLOSS_1"
    if "Hard Cap" in reason:
        return "QLD_HARD_CAP"
    if "역VIX" in reason or "역 VIX" in reason:
        return "REVERSE_VIX"
    if ticker == "SEMI" or "SEMI 신호" in reason:
        return "SEMI_SIGNAL"
    if "SKEW" in reason:
        return "SKEW_BRAKE"
    if "모래시계" in reason:
        return "HOURGLASS"
    if "팩터 순환" in reason:
        return "FACTOR_ROT"
    if ticker == "RSSB" and "MOVE" in reason:
        return "MOVE_OVERRIDE"
    if "위기 알파 수확" in reason or ticker == "수익권자산":
        return "DEEPBUY_SELL"
    if "선발대" in reason and action == "BUY":
        return "GEAR_SCOUT"
    if "본대 1차" in reason and action == "BUY":
        return "GEAR_MAIN1"
    if "본대 2차" in reason and action == "BUY":
        return "GEAR_MAIN2"
    if ("상한 복귀" in reason or "목표 비중 복귀" in reason) \
            and action in ("BUY", "SELL"):
        return "BAND_REBALANCE"
    if "VIX 태풍" in reason:
        return "VIX_STORM"
    return None


def record_attributions(date_str: str, action_items: list) -> dict:
    """분류 가능한 action_items 를 rule_attribution 에피소드로 기록.

    Δw = target_pct − current_pct (둘 다 있을 때만 — WATCH 류는 NULL).
    호출부(run_regime save=True)가 실패해도 판정을 막지 않도록 예외 삼킴 금지 —
    호출부 try 가 감싼다.
    """
    gap_days = SHADOW_LEDGER["episode_gap_bd"] + 4      # 영업일→달력 근사(주말)
    out = {"new": 0, "continued": 0, "skipped": 0}
    for it in (action_items or []):
        rid = it.get("rule_id") if isinstance(it, dict) else None
        if not rid or rid not in RULE_TAXONOMY:
            out["skipped"] += 1
            continue
        delta = None
        tgt, cur = it.get("target_pct"), it.get("current_pct")
        if isinstance(tgt, (int, float)) and isinstance(cur, (int, float)):
            delta = finite_or_none(tgt - cur)
        res = upsert_rule_attribution(
            date_str, rid, it.get("action"), it.get("ticker"), delta,
            episode_gap_days=gap_days)
        out["new" if res == "new" else
            "continued" if res == "continued" else "skipped"] += 1
    return out


# ──────────────────────────────────────────────
# 내부 헬퍼 (no-lookahead — 전부 date <= 기준)
# ──────────────────────────────────────────────

def _core_targets() -> list[dict]:
    return [t for t in PORTFOLIO_TICKERS if t.get("weight", 0) > 0]


def _bd_offset(d: date, n_back: int) -> date:
    """d 에서 영업일 n_back 만큼 과거."""
    cur = d
    while n_back > 0:
        cur -= timedelta(days=1)
        if cur.weekday() < 5:
            n_back -= 1
    return cur


def _price_map(con, date_str: str, tickers: list[str]) -> dict:
    """기준일 종가 — portfolio_daily_state 우선, portfolio_etf 보강.

    둘 다 그 날 행이 없으면 키 없음 (호출부가 이월/차단 처리).
    """
    prices: dict = {}
    for tk in tickers:
        row = con.execute(
            """SELECT current_price FROM portfolio_daily_state
               WHERE ticker = ? AND date = ? AND current_price IS NOT NULL""",
            (tk, date_str)).fetchone()
        if not row:
            row = con.execute(
                """SELECT price FROM portfolio_etf
                   WHERE ticker = ? AND date = ? AND price IS NOT NULL""",
                (tk, date_str)).fetchone()
        p = finite_or_none(row[0]) if row else None
        if p and p > 0:
            prices[tk] = p
    return prices


def _etf_price_asof(con, ticker: str, date_str: str) -> float | None:
    """기준일 이하 최신 종가 (귀속 수익률용 — no-lookahead)."""
    row = con.execute(
        """SELECT price FROM portfolio_etf
           WHERE ticker = ? AND date <= ? AND price IS NOT NULL
           ORDER BY date DESC LIMIT 1""", (ticker, date_str)).fetchone()
    p = finite_or_none(row[0]) if row else None
    return p if p and p > 0 else None


def _cum_flow_usd(con, upto_date: str) -> float:
    """trades 누적 순유입 USD = Σ(BUY qty×price) − Σ(SELL qty×price), date <= upto.

    코어 8 + SGOV 만 (위성 제외 — 그림자 범위 밖). qty/price 결측 행 제외.
    """
    core = {t["ticker"] for t in _core_targets()} | {"SGOV"}
    q = ",".join("?" * len(core))
    row = con.execute(
        f"""SELECT COALESCE(SUM(CASE WHEN action='BUY'  THEN quantity*price END),0)
                 - COALESCE(SUM(CASE WHEN action='SELL' THEN quantity*price END),0)
            FROM trades
            WHERE date <= ? AND ticker IN ({q})
              AND quantity IS NOT NULL AND price IS NOT NULL
              AND COALESCE(leg_type, '') != 'DIVIDEND'""",
        (upto_date, *sorted(core))).fetchone()
    return float(row[0] or 0.0)


def _mirrored_flow_sum(con, variant: str, exclude_date: str | None = None) -> float:
    """이미 미러한 유입 합 (D0 seed 행 제외 — inflow NULL)."""
    sql = ("SELECT COALESCE(SUM(inflow_usd),0) FROM shadow_cashflow_log "
           "WHERE variant = ? AND inflow_usd IS NOT NULL")
    args: list = [variant]
    if exclude_date:
        sql += " AND date != ?"
        args.append(exclude_date)
    return float(con.execute(sql, args).fetchone()[0] or 0.0)


def _seed_baseline(con, variant: str) -> tuple[str, float] | None:
    """D0 seed 행 → (D0 날짜, D0 시점 누적 flow 기준값)."""
    row = con.execute(
        """SELECT date, allocation_json FROM shadow_cashflow_log
           WHERE variant = ? AND inflow_usd IS NULL
           ORDER BY date ASC LIMIT 1""", (variant,)).fetchone()
    if not row:
        return None
    try:
        meta = json.loads(row[1])
        return row[0], float(meta["baseline_flow_usd"])
    except (ValueError, KeyError, TypeError):
        return row[0], 0.0


def _load_prev_state(con, variant: str, before_date: str) -> tuple[str, dict] | None:
    """기준일 미만 최신 그림자 상태 → (날짜, {ticker: {shares, price, stale}})."""
    row = con.execute(
        """SELECT MAX(date) FROM shadow_portfolio_state
           WHERE variant = ? AND date < ?""", (variant, before_date)).fetchone()
    if not row or not row[0]:
        return None
    prev_date = row[0]
    state = {}
    for tk, sh, pr, st in con.execute(
            """SELECT ticker, shares, price, stale_price
               FROM shadow_portfolio_state
               WHERE variant = ? AND date = ?""", (variant, prev_date)):
        state[tk] = {"shares": sh or 0.0, "price": pr, "stale": int(st or 0)}
    return prev_date, state


# ──────────────────────────────────────────────
# 본체 — 1일 전진
# ──────────────────────────────────────────────

def step_shadow(target_date: str | None = None, verbose: bool = False) -> dict:
    """B0/B1 그림자 1일 전진 (collect_all 스냅샷 스테이지 이후 호출).

    반환: {"date", "published": n, "blocked": [...], "flows": {...}}
    """
    today = target_date or date.today().isoformat()
    targets = _core_targets()
    tickers = [t["ticker"] for t in targets]
    out = {"date": today, "published": 0, "blocked": [], "flows": {}}

    con = get_connection()
    try:
        prices_today = _price_map(con, today, tickers)

        for variant in SHADOW_LEDGER["variants"]:
            prev = _load_prev_state(con, variant, today)

            # ── D0 초기화: 실제 함대 총액(위성 제외)을 목표비중 배분 ──
            if prev is None:
                row = con.execute(
                    """SELECT COALESCE(SUM(market_value_usd),0)
                       FROM portfolio_daily_state
                       WHERE date = ? AND is_satellite = 0
                         AND market_value_usd IS NOT NULL""",
                    (today,)).fetchone()
                total = float(row[0] or 0.0)
                if total <= 0 or len(prices_today) < len(tickers):
                    out["blocked"].append(
                        (variant, "D0 초기화 불가 — 함대 총액/가격 미비"))
                    continue
                delay = SHADOW_LEDGER["flow_delay_bd"]
                baseline = _cum_flow_usd(
                    con, _bd_offset(date.fromisoformat(today), delay).isoformat())
                rows = []
                for t in targets:
                    p = prices_today[t["ticker"]]
                    mv = total * t["weight"]
                    rows.append({"ticker": t["ticker"], "shares": mv / p,
                                 "price": p, "market_value_usd": mv,
                                 "weight_pct": t["weight"] * 100,
                                 "stale_price": 0})
                if save_shadow_state(today, variant, rows):
                    save_shadow_cashflow(
                        today, variant, None,
                        json.dumps({"event": "D0_seed", "total_usd": total,
                                    "baseline_flow_usd": baseline}))
                    out["published"] += 1
                    if verbose:
                        print(f"  [shadow] {variant} D0 시딩 ${total:,.0f} "
                              f"(baseline flow ${baseline:,.0f})")
                continue

            prev_date, state = prev

            # ── 가격 갱신 (결측 = 전일가 이월 + stale, 연속 초과 = 차단) ──
            stale_max = SHADOW_LEDGER["stale_max_bd"]
            blocked_reason = None
            cur_prices, stale_flags = {}, {}
            for tk in tickers:
                if tk in prices_today:
                    cur_prices[tk] = prices_today[tk]
                    stale_flags[tk] = 0
                else:
                    prev_row = state.get(tk)
                    if not prev_row or not prev_row.get("price"):
                        blocked_reason = f"{tk} 가격 없음 (이월 불가)"
                        break
                    streak = prev_row.get("stale", 0) + 1
                    if streak > stale_max:
                        blocked_reason = f"{tk} 가격 {streak}영업일 연속 이월"
                        break
                    cur_prices[tk] = prev_row["price"]
                    stale_flags[tk] = streak
            if blocked_reason:
                out["blocked"].append((variant, blocked_reason))
                continue

            shares = {tk: state.get(tk, {}).get("shares", 0.0) for tk in tickers}

            # ── 현금흐름 미러: 누적 조정 방식 (지연 flow_delay_bd, 자기 치유) ──
            seed = _seed_baseline(con, variant)
            baseline_flow = seed[1] if seed else 0.0
            delay = SHADOW_LEDGER["flow_delay_bd"]
            cutoff = _bd_offset(date.fromisoformat(today), delay).isoformat()
            target_cum = _cum_flow_usd(con, cutoff) - baseline_flow
            mirrored = _mirrored_flow_sum(con, variant, exclude_date=today)
            delta = round(target_cum - mirrored, 2)

            if abs(delta) >= 0.01:
                alloc = {}
                if delta > 0:
                    # 유입 → 목표비중 배분 매수
                    for t in targets:
                        add = delta * t["weight"]
                        shares[t["ticker"]] += add / cur_prices[t["ticker"]]
                        alloc[t["ticker"]] = round(add, 2)
                else:
                    # 인출 → 현재 평가액 비례 매도
                    mv = {tk: shares[tk] * cur_prices[tk] for tk in tickers}
                    tot = sum(mv.values())
                    if tot > 0:
                        for tk in tickers:
                            cut = delta * (mv[tk] / tot)       # 음수
                            shares[tk] += cut / cur_prices[tk]
                            alloc[tk] = round(cut, 2)
                save_shadow_cashflow(today, variant, delta, json.dumps(alloc))
                out["flows"][variant] = delta
            else:
                save_shadow_cashflow(today, variant, 0.0, "{}")

            # ── B1: 밴드 이탈 시 전체 목표비중 복귀 (룰 없는 크로노스) ──
            mv = {tk: shares[tk] * cur_prices[tk] for tk in tickers}
            total = sum(mv.values())
            if variant == "B1_band" and total > 0:
                breach = any(
                    not (t["min"] <= mv[t["ticker"]] / total <= t["max"])
                    for t in targets if "min" in t and "max" in t)
                if breach:
                    for t in targets:
                        shares[t["ticker"]] = (total * t["weight"]
                                               / cur_prices[t["ticker"]])
                    mv = {tk: shares[tk] * cur_prices[tk] for tk in tickers}

            rows = [{"ticker": tk, "shares": shares[tk],
                     "price": cur_prices[tk], "market_value_usd": mv[tk],
                     "weight_pct": (mv[tk] / total * 100) if total else None,
                     "stale_price": stale_flags[tk]} for tk in tickers]
            if save_shadow_state(today, variant, rows):
                out["published"] += 1
                if verbose:
                    print(f"  [shadow] {variant} {today} 발행 "
                          f"(총 ${total:,.0f}, flow {out['flows'].get(variant, 0):+,.0f})")
    finally:
        con.close()
    return out


# ──────────────────────────────────────────────
# 귀속 성숙 배치 — 30/90 영업일 경과분 채움
# ──────────────────────────────────────────────

def mature_attributions(target_date: str | None = None,
                        verbose: bool = False) -> dict:
    """open/measured_30 레코드 중 지평 경과분의 pnl 채움.

    pnl(h) = Δw × (r_ticker − r_replaced) [NAV %p] — 1차 근사 (경로 재구성
    아님, 대시보드 캡션 의무). Δw NULL(WATCH 류)·집단 라벨(방어자산 등)
    가격 불가 → 'unpriceable' 로 종결(발동 횟수 집계는 유지).
    """
    today = target_date or date.today().isoformat()
    h30, h90 = SHADOW_LEDGER["horizons_bd"]
    out = {"measured_30": 0, "measured_90": 0, "unpriceable": 0}

    con = get_connection()
    try:
        rows = con.execute(
            """SELECT id, fired_date, ticker, replaced_ticker,
                      delta_weight_pct, status
               FROM rule_attribution
               WHERE status IN ('open', 'measured_30')""").fetchall()

        def _ret(tk: str, d0: str, d1: str) -> float | None:
            p0 = _etf_price_asof(con, tk, d0)
            p1 = _etf_price_asof(con, tk, d1)
            if not p0 or not p1:
                return None
            return p1 / p0 - 1.0

        for rid, fired, ticker, repl, delta, status in rows:
            fired_d = date.fromisoformat(fired[:10])
            # 지평 도달 판정: fired + h 영업일 <= today
            def _due(h_bd: int) -> bool:
                due, n = fired_d, h_bd
                while n > 0:
                    due += timedelta(days=1)
                    if due.weekday() < 5:
                        n -= 1
                return due.isoformat() <= today

            if delta is None or not ticker:
                # Δw 산정 불가 — 90일 지평 도달 시 종결 (횟수 집계용 보존)
                if _due(h90):
                    con.execute("UPDATE rule_attribution SET status='unpriceable' "
                                "WHERE id=?", (rid,))
                    out["unpriceable"] += 1
                continue

            for h_bd, col, next_status, key in (
                    (h30, "pnl_30d_pctp", "measured_30", "measured_30"),
                    (h90, "pnl_90d_pctp", "measured_90", "measured_90")):
                if status == "measured_30" and next_status == "measured_30":
                    continue
                if not _due(h_bd):
                    break
                due = fired_d
                n = h_bd
                while n > 0:
                    due += timedelta(days=1)
                    if due.weekday() < 5:
                        n -= 1
                r_t = _ret(ticker, fired, due.isoformat())
                r_b = _ret(repl or "SGOV", fired, due.isoformat())
                if r_t is None or r_b is None:
                    con.execute("UPDATE rule_attribution SET status='unpriceable' "
                                "WHERE id=?", (rid,))
                    out["unpriceable"] += 1
                    break
                pnl = round(delta * (r_t - r_b), 4)     # %p of NAV
                con.execute(
                    f"UPDATE rule_attribution SET {col}=?, status=? WHERE id=?",
                    (pnl, next_status, rid))
                status = next_status
                out[key] += 1
        con.commit()
    finally:
        con.close()
    if verbose and any(out.values()):
        print(f"  [shadow] 귀속 성숙: {out}")
    return out


# ──────────────────────────────────────────────
# 23-④ 노출용 집계 — 05_comparison 곡선 + 분기 문서 룰 P&L
# ──────────────────────────────────────────────

def load_shadow_curves():
    """그림자 일별 flow-조정 수익률 (pd.DataFrame — 컬럼: B0_hold/B1_band).

    r(d) = (V(d) − inflow(d)) / V(d−1) − 1  — 유입/인출이 수익률로 왜곡되지
    않도록 조정 (performance.load_fleet_returns 와 비교 가능한 시계열).
    """
    import pandas as pd
    con = get_connection()
    try:
        df = pd.read_sql_query(
            """SELECT date, variant, SUM(market_value_usd) AS total
               FROM shadow_portfolio_state
               GROUP BY date, variant ORDER BY date""", con)
        fl = pd.read_sql_query(
            """SELECT date, variant, COALESCE(inflow_usd, 0) AS inflow
               FROM shadow_cashflow_log""", con)
    finally:
        con.close()
    if df.empty:
        return pd.DataFrame()
    out = {}
    for v, g in df.groupby("variant"):
        tot = g.set_index("date")["total"].sort_index()
        infl = (fl[fl["variant"] == v].set_index("date")["inflow"]
                if not fl.empty else pd.Series(dtype=float))
        flow = infl.reindex(tot.index).fillna(0.0)
        r = (tot - flow) / tot.shift(1) - 1.0
        out[v] = r.dropna()
    return pd.DataFrame(out).dropna(how="all")


def compute_rule_pnl_summary(start_date: str | None = None,
                             end_date: str | None = None) -> dict:
    """rule_attribution 집계 — 분기 문서(se["rule_pnl"]) / UI 공용.

    검정불가 게이트: 룰당 measured n<5 → sample_ok=False ("표본 부족" 라벨,
    수치는 참고 표시). ⚠️ pnl 은 1차 근사 — 캡션 표기 의무.
    """
    con = get_connection()
    try:
        sql = ("SELECT rule_id, delta_weight_pct, pnl_30d_pctp, pnl_90d_pctp, "
               "status FROM rule_attribution")
        args: list = []
        if start_date and end_date:
            sql += " WHERE fired_date BETWEEN ? AND ?"
            args = [start_date, end_date]
        rows = con.execute(sql, args).fetchall()
    finally:
        con.close()
    if not rows:
        return {"available": False, "n": 0}
    agg: dict = {}
    for rid, delta, p30, p90, status in rows:
        a = agg.setdefault(rid, {
            "rule_id": rid, "label": RULE_TAXONOMY.get(rid, rid),
            "episodes": 0, "measured": 0, "unpriceable": 0,
            "sum_pnl_30": 0.0, "sum_pnl_90": 0.0})
        a["episodes"] += 1
        if status == "unpriceable":
            a["unpriceable"] += 1
        if p30 is not None:
            a["measured"] += 1
            a["sum_pnl_30"] += p30
        if p90 is not None:
            a["sum_pnl_90"] += p90
    rules = []
    for a in agg.values():
        a["sample_ok"] = a["measured"] >= 5
        a["sum_pnl_30"] = round(a["sum_pnl_30"], 3)
        a["sum_pnl_90"] = round(a["sum_pnl_90"], 3)
        rules.append(a)
    rules.sort(key=lambda x: (-abs(x["sum_pnl_90"]), -x["episodes"]))
    return {"available": True, "n": len(rows), "rules": rules,
            "caption": ("1차 근사 — Δw×(자산−SGOV 상대수익). 경로 재구성 아님, "
                        "룰 연쇄/부분 이행 미반영")}
