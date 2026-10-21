# ══════════════════════════════════════════════════════════════════════
# analyzers/snapshot_engine.py
#
# 크로노스 함대 — Phase 9-② 누적 문서 생성 엔진
#
# 목적:
#   period_snapshot(일별 4분면 + 거품 캐시) + regime_log(레짐 라벨 시계열)
#   → period_document(주/월/분기/연간 누적 회고 문서) UPSERT
#
# 흐름:
#   1) build_*_document(year, week/month/quarter) — 기간 식별
#   2) compute_period_aggregate(start_date, end_date) — 핵심 집계
#   3) _build_summary_markdown(doc) — 자동 요약
#   4) database.save_period_document(period_type, period_key, doc)
#
# 사용:
#   from analyzers.snapshot_engine import (
#       build_weekly_document, build_monthly_document,
#       build_quarterly_document, build_yearly_document,
#       rebuild_recent,
#   )
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations
from datetime import date, datetime, timedelta
from typing import Optional

from numeric_utils import finite_or_none  # N2-c: 집계 경계 NaN/inf 격리
from analyzers.ai_context import fmt_number  # N2-c: None-안전 마크다운 포맷
from database import (
    load_period_snapshots, save_period_document, load_period_document,
    get_connection,
)
from analyzers.period_analytics import (
    get_iso_week, get_week_range, get_prev_week,
    get_month_range, get_prev_month,
    get_quarter_range, get_prev_quarter,
    get_year_range,
)


# ──────────────────────────────────────────────────────────────────────
# §22 백테스트 분면 빈도 기준 (분기 백테 대조용 — Phase 9-⑥)
# ──────────────────────────────────────────────────────────────────────
# 핸드오버 §22 결론 기반 추정치 (정밀화는 백테 데이터 누적 후)
# Q1 인플레 호황(Reflation), Q2 골디락스(Goldilocks),
# Q3 디스인플레(Disinflation), Q4 스태그플레이션(Stagflation)
BACKTEST_QUADRANT_DIST = {
    "Q1": 0.30,    # 성장+인플레: 호황기 30%
    "Q2": 0.30,    # 성장+디스인플레: 골디락스 30%
    "Q3": 0.25,    # 저성장+디스인플레: 디스인플레 25%
    "Q4": 0.15,    # 저성장+인플레: 스태그플레이션 15%
}


# ──────────────────────────────────────────────────────────────────────
# 핵심 헬퍼
# ──────────────────────────────────────────────────────────────────────

def _safe_avg(vals: list[float]) -> Optional[float]:
    # N2-c: 한 행의 NaN/inf 가 sum/len·max 전체를 오염시키던 것 차단(유한값만 집계).
    vals = [f for f in (finite_or_none(v) for v in vals) if f is not None]
    if not vals:
        return None
    return round(sum(vals) / len(vals), 4)


def _safe_max(vals: list[float]) -> Optional[float]:
    vals = [f for f in (finite_or_none(v) for v in vals) if f is not None]
    return round(max(vals), 4) if vals else None


def _dominant(seq: list[str | None]) -> tuple[Optional[str], dict]:
    """최다 빈도 + 분포 dict 반환 (None 제외)"""
    freq: dict[str, int] = {}
    for v in seq:
        if v is None or v == "":
            continue
        freq[v] = freq.get(v, 0) + 1
    if not freq:
        return None, {}
    dominant = max(freq.items(), key=lambda kv: kv[1])[0]
    return dominant, freq


def _count_transitions(seq: list[str | None]) -> int:
    """연속 시계열에서 라벨 변경 횟수 (None 무시, 인접 동일값 제외)"""
    last = None
    cnt = 0
    for v in seq:
        if v is None or v == "":
            continue
        if last is not None and v != last:
            cnt += 1
        last = v
    return cnt


def _aggregate_fleet_state(start_date: str, end_date: str) -> dict:
    """
    (Phase 10-C) portfolio_daily_state 기반 함대 상태 집계.

    Returns:
        {
          "n_days":         int,          # 집계된 일수
          "total_value_start": float,     # 시작일 평가금액 USD
          "total_value_end":   float,     # 종료일 평가금액
          "total_value_pct":   float,     # 변화율 %
          "asset_summary": [{ticker, weight_avg, drift_avg, pnl_pct_end,
                              daily_ret_avg, mdd_min, ...}, ...],
          "fleet_mdd_min": float,         # 기간 중 함대 평균 MDD 최저
          "weight_drift_max": [{ticker, drift}, ...],   # 가장 큰 drift TOP 3
        }
    """
    con = get_connection()
    try:
        rows = con.execute("""
            SELECT date, ticker, market_value_usd, weight_pct, target_weight_pct,
                   drift_pct, pnl_pct, daily_ret_pct, mdd_from_peak, is_satellite
            FROM portfolio_daily_state
            WHERE date >= ? AND date <= ?
            ORDER BY date ASC, ticker ASC
        """, (start_date, end_date)).fetchall()
    finally:
        con.close()

    if not rows:
        return {
            "n_days": 0,
            "total_value_start": None, "total_value_end": None,
            "total_value_pct": None, "asset_summary": [],
            "fleet_mdd_min": None, "weight_drift_max": [],
            "excluded_days": [], "invalid_rows": [],
        }

    # 일별 총 평가 — N2-c complete-day 정책: 그날 한 종목이라도 비유한 mv 면
    # 그 날짜 전체 제외(오염 종목만 빼면 과소계상 → '잘못된 정상값'). 시작/종료는
    # 가장 가까운 complete day. 제외/오염 사실은 반환해 문서가 완전 데이터로 위장 못 함.
    by_day: dict[str, list] = {}
    for r in rows:
        by_day.setdefault(r[0], []).append(r)
    daily_total: dict[str, float] = {}
    excluded_days: list = []
    invalid_rows: list = []
    for d in sorted(by_day.keys()):
        mvs, bad = [], False
        for r in by_day[d]:
            mv = finite_or_none(r[2])           # market_value_usd
            if mv is None:
                bad = True
                invalid_rows.append({"date": d, "ticker": r[1],
                                     "field": "market_value_usd", "raw": repr(r[2])})
            else:
                mvs.append(mv)
        if bad:
            excluded_days.append(d)             # 부분합 금지 — 그날 전체 제외
            continue
        daily_total[d] = sum(mvs)
    sorted_days = sorted(daily_total.keys())    # complete day 만

    # 자산별 집계 (자산 평균은 해당 값만 제외 가능 — 부분 격리 OK)
    by_ticker: dict[str, list] = {}
    for r in rows:
        d, t, mv, w, tw, drift, pnl, dret, mdd, sat = r
        by_ticker.setdefault(t, []).append({
            "date": d, "mv": mv, "weight": w, "target": tw, "drift": drift,
            "pnl": pnl, "daily_ret": dret, "mdd": mdd, "sat": sat,
        })

    def _fin_list(lst, key):
        return [f for f in (finite_or_none(x[key]) for x in lst) if f is not None]

    asset_summary = []
    for t, lst in by_ticker.items():
        lst.sort(key=lambda x: x["date"])
        weights = _fin_list(lst, "weight")
        drifts = _fin_list(lst, "drift")
        rets = _fin_list(lst, "daily_ret")
        mdds = _fin_list(lst, "mdd")
        last = lst[-1]
        asset_summary.append({
            "ticker": t,
            "weight_avg": round(sum(weights) / len(weights), 2) if weights else None,
            "weight_end": finite_or_none(last["weight"]),
            "target_weight": finite_or_none(last["target"]),
            "drift_avg": round(sum(drifts) / len(drifts), 2) if drifts else None,
            "drift_end": finite_or_none(last["drift"]),
            "pnl_pct_end": finite_or_none(last["pnl"]),
            "daily_ret_avg": round(sum(rets) / len(rets), 4) if rets else None,
            "mdd_min": round(min(mdds), 2) if mdds else None,
            "is_satellite": last["sat"],
        })

    # 정렬 (비중 큰 순)
    asset_summary.sort(key=lambda a: -(a.get("weight_end") or 0))

    # 가장 큰 drift TOP 3 (절댓값)
    drift_max = sorted(
        [a for a in asset_summary if a.get("drift_end") is not None],
        key=lambda a: -abs(a["drift_end"]),
    )[:3]
    drift_max_compact = [
        {"ticker": a["ticker"], "drift": a["drift_end"]}
        for a in drift_max
    ]

    # 기간 중 mdd 평균 최저 (단순 — 자산별 mdd_min 의 가중평균)
    fleet_mdds = [
        a["mdd_min"] for a in asset_summary
        if a.get("mdd_min") is not None and not a.get("is_satellite")
    ]
    fleet_mdd_min = (sum(fleet_mdds) / len(fleet_mdds)) if fleet_mdds else None

    if not sorted_days:
        # complete day 가 하나도 없음 — 총평가 신뢰 불가(제외 사실은 노출)
        return {
            "n_days": 0,
            "total_value_start": None, "total_value_end": None,
            "total_value_pct": None, "asset_summary": asset_summary,
            "fleet_mdd_min": round(fleet_mdd_min, 2) if fleet_mdd_min else None,
            "weight_drift_max": drift_max_compact,
            "excluded_days": excluded_days, "invalid_rows": invalid_rows,
        }

    tv_start = daily_total[sorted_days[0]]
    tv_end = daily_total[sorted_days[-1]]
    tv_pct = ((tv_end - tv_start) / tv_start * 100) if tv_start else None

    return {
        "n_days":           len(sorted_days),
        "total_value_start": round(tv_start, 2),
        "total_value_end":   round(tv_end, 2),
        "total_value_pct":   round(tv_pct, 2) if tv_pct is not None else None,
        "asset_summary":     asset_summary,
        "fleet_mdd_min":     round(fleet_mdd_min, 2) if fleet_mdd_min else None,
        "weight_drift_max":  drift_max_compact,
        "excluded_days":     excluded_days,
        "invalid_rows":      invalid_rows,
    }


# ──────────────────────────────────────────────────────────────────────
# Phase 9-④/⑤/⑥/⑦ — 시간 단위별 비교/분석 함수
# ──────────────────────────────────────────────────────────────────────

def _prev_period_key(period_type: str, period_key: str) -> Optional[str]:
    """현재 period_key 의 직전 기간 key 반환."""
    try:
        if period_type == "weekly":
            y, w = period_key.split("-W")
            py, pw = get_prev_week(int(y), int(w))
            return f"{py}-W{pw:02d}"
        if period_type == "monthly":
            y, m = period_key.split("-")
            py, pm = get_prev_month(int(y), int(m))
            return f"{py}-{pm:02d}"
        if period_type == "quarterly":
            y, q = period_key.split("-Q")
            py, pq = get_prev_quarter(int(y), int(q))
            return f"{py}-Q{pq}"
        if period_type == "yearly":
            return f"{int(period_key) - 1}"
    except Exception:
        pass
    return None


def _delta(now: Optional[float], prev: Optional[float]) -> Optional[float]:
    """단순 차이 계산 (None 안전)."""
    if now is None or prev is None:
        return None
    return round(now - prev, 4)


def _delta_pct(now: Optional[float], prev: Optional[float]) -> Optional[float]:
    """변화율 % (None 또는 0 분모 안전)."""
    if now is None or prev is None or not prev:
        return None
    return round((now - prev) / abs(prev) * 100, 2)


def compute_period_comparison(period_type: str,
                                period_key: str,
                                cur_doc: dict) -> dict:
    """
    (Phase 9-④/⑤/⑥/⑦) 직전 동급 기간과 비교.

    Returns:
        {
          "prev_key": "2026-W18",
          "available": True/False,
          "growth_delta", "inflation_delta",
          "bubble_z_delta", "vix_delta", "move_delta", "hy_delta",
          "regime_changes_delta", "snapshot_count_delta",
          "fleet_value_delta_pct", "fleet_mdd_delta",
          "observations": [str, str, ...],   # 자동 관찰 노트
        }
    """
    prev_key = _prev_period_key(period_type, period_key)
    if not prev_key:
        return {"available": False, "prev_key": None}

    prev = load_period_document(period_type, prev_key)
    if not prev:
        return {"available": False, "prev_key": prev_key}

    cur_fs = cur_doc.get("fleet_state") or {}
    prev_fs = prev.get("fleet_state") or {}

    cmp = {
        "prev_key":   prev_key,
        "available":  True,
        "growth_delta":    _delta(cur_doc.get("growth_avg"), prev.get("growth_avg")),
        "inflation_delta": _delta(cur_doc.get("inflation_avg"), prev.get("inflation_avg")),
        "bubble_z_delta":  _delta(cur_doc.get("bubble_z_avg"), prev.get("bubble_z_avg")),
        "vix_delta":       _delta(cur_doc.get("vix_avg"), prev.get("vix_avg")),
        "move_delta":      _delta(cur_doc.get("move_avg"), prev.get("move_avg")),
        "hy_delta":        _delta(cur_doc.get("hy_avg"), prev.get("hy_avg")),
        "regime_changes_delta":
            _delta(cur_doc.get("regime_changes"), prev.get("regime_changes")),
        "snapshot_count_delta":
            _delta(cur_doc.get("snapshot_count"), prev.get("snapshot_count")),
        "fleet_value_delta_pct":
            _delta_pct(cur_fs.get("total_value_end"),
                       prev_fs.get("total_value_end")),
        "fleet_mdd_delta":
            _delta(cur_fs.get("fleet_mdd_min"), prev_fs.get("fleet_mdd_min")),
    }

    # 자동 관찰 노트 (운영 1주 이상 누적 시 의미 있어짐)
    obs: list[str] = []
    bd = cmp["bubble_z_delta"]
    if bd is not None and abs(bd) >= 0.3:
        obs.append(f"거품 Z {bd:+.2f} 급변 — 위험 모니터링 필요"
                   if bd > 0 else f"거품 Z {bd:+.2f} 급락 — 정상화 진전")
    vd = cmp["vix_delta"]
    if vd is not None and abs(vd) >= 5.0:
        obs.append(f"VIX 평균 {vd:+.2f} 급변")
    qd = cmp["regime_changes_delta"]
    if qd is not None and qd >= 2:
        obs.append(f"레짐 전환 +{int(qd)}회 — 변동성 체제 의심")
    fv = cmp["fleet_value_delta_pct"]
    if fv is not None and abs(fv) >= 2.0:
        obs.append(
            f"함대 평가 {fv:+.2f}% "
            f"({'알파' if fv > 0 else 'MDD 진행'} 신호)"
        )
    if not obs:
        obs.append("주요 변동 없음 — 안정 추세 유지")
    cmp["observations"] = obs

    return cmp


def compute_trade_activity(start_date: str, end_date: str) -> dict:
    """
    (Phase 9-⑤) 기간 내 매매 활동 집계 (월간 이상에서 의미).
    trades 테이블 GROUP BY action.

    Returns:
        {
          "n_trades": int,
          "n_buy": int, "n_sell": int, "n_replace": int,
          "buy_amount_krw": float, "sell_amount_krw": float,
          "tickers": [str, ...] (매매 발생 ticker 목록),
          "rebalance_days": int,    # 매매 발생 거래일 수
        }
    """
    con = get_connection()
    try:
        rows = con.execute("""
            SELECT date, ticker, action, quantity, price, amount_krw
            FROM trades
            WHERE date >= ? AND date <= ?
              AND ticker != 'CASH'
            ORDER BY date ASC
        """, (start_date, end_date)).fetchall()
    except Exception:
        rows = []
    finally:
        con.close()

    if not rows:
        return {
            "n_trades": 0, "n_buy": 0, "n_sell": 0, "n_replace": 0,
            "buy_amount_krw": 0.0, "sell_amount_krw": 0.0,
            "tickers": [], "rebalance_days": 0,
        }

    n_buy = n_sell = 0
    buy_amt = sell_amt = 0.0
    ticker_set = set()
    days = set()
    for d, t, action, q, p, amt in rows:
        days.add(d)
        ticker_set.add(t)
        if action == "BUY":
            n_buy += 1
            buy_amt += amt or 0
        elif action == "SELL":
            n_sell += 1
            sell_amt += amt or 0
    n_replace = sum(1 for r in rows if r[2] == "REPLACE")
    return {
        "n_trades":       len(rows),
        "n_buy":          n_buy,
        "n_sell":         n_sell,
        "n_replace":      n_replace,
        "buy_amount_krw": round(buy_amt, 0),
        "sell_amount_krw": round(sell_amt, 0),
        "tickers":        sorted(ticker_set),
        "rebalance_days": len(days),
    }


def compute_backtest_match(quadrant_distribution: dict) -> dict:
    """
    (Phase 9-⑥) 분기 분면 빈도 vs §22 백테 기준 비교.

    Args:
        quadrant_distribution : {"Q1": n1, "Q2": n2, ...} 일수 빈도

    Returns:
        {
          "actual_dist": {Q1: pct, ...},
          "expected_dist": {Q1: pct, ...},
          "absolute_diff": {Q1: diff, ...},
          "match_score": 0~100,    # 일치율 (1 - sum(abs(diff))/2 * 100)
          "biggest_deviation": {"quadrant": "Q1", "diff": +0.15},
          "interpretation": "일치 양호/Q1 과대/Q3 결핍 등",
        }
    """
    if not quadrant_distribution:
        return {"available": False}

    total = sum(quadrant_distribution.values())
    if total <= 0:
        return {"available": False}

    actual_pct = {k: v / total for k, v in quadrant_distribution.items()}

    # 모든 Q1~Q4 표시 (없으면 0)
    full_actual = {q: actual_pct.get(q, 0.0) for q in ("Q1", "Q2", "Q3", "Q4")}
    full_expected = BACKTEST_QUADRANT_DIST.copy()

    diffs = {q: round(full_actual[q] - full_expected[q], 4)
             for q in ("Q1", "Q2", "Q3", "Q4")}

    # 일치율: 1 - 0.5 * sum(|diff|) (TVD ∈ [0,1])
    tvd = 0.5 * sum(abs(d) for d in diffs.values())
    match_score = round((1 - tvd) * 100, 1)

    # 가장 큰 편차
    biggest_q = max(diffs.items(), key=lambda kv: abs(kv[1]))
    biggest = {"quadrant": biggest_q[0], "diff": biggest_q[1]}

    if abs(biggest_q[1]) < 0.05:
        interp = "백테 기준 분면 분포와 거의 일치"
    elif biggest_q[1] > 0:
        interp = f"{biggest_q[0]} 과대 출현 (+{biggest_q[1]*100:.1f}%p) — 분면 편향"
    else:
        interp = f"{biggest_q[0]} 결핍 ({biggest_q[1]*100:.1f}%p) — 분면 누락"

    return {
        "available":         True,
        "actual_dist":       {k: round(v, 4) for k, v in full_actual.items()},
        "expected_dist":     full_expected,
        "absolute_diff":     diffs,
        "match_score":       match_score,
        "biggest_deviation": biggest,
        "interpretation":    interp,
    }


def compute_phase_transitions(start_date: str, end_date: str) -> dict:
    """
    (Phase 9-⑦) 8-Phase 전이 매트릭스 + 평균 체류 일수.

    Returns:
        {
          "n_unique_phases": int,
          "phase_dwell": {phase: days, ...},
          "transition_count": int,
          "transitions": [{from, to, date, run_days}, ...],
          "avg_dwell_days": float,
        }
    """
    snaps = load_period_snapshots(start_date=start_date, end_date=end_date)
    phase_seq = [(s["date"], s["phase_primary"]) for s in snaps
                 if s.get("phase_primary")]
    if not phase_seq:
        return {
            "n_unique_phases": 0, "phase_dwell": {},
            "transition_count": 0, "transitions": [],
            "avg_dwell_days": None,
        }

    transitions = []
    phase_dwell: dict[str, int] = {}
    last_phase = None
    run_start = None
    run_days = 0
    for d, p in phase_seq:
        if last_phase is None:
            last_phase = p
            run_start = d
            run_days = 1
            continue
        if p != last_phase:
            # 전환 발생 — 기존 phase 체류 종료
            phase_dwell[last_phase] = phase_dwell.get(last_phase, 0) + run_days
            transitions.append({
                "from":     last_phase,
                "to":       p,
                "date":     d,
                "run_days": run_days,
            })
            last_phase = p
            run_start = d
            run_days = 1
        else:
            run_days += 1
    # 마지막 phase 체류 합산
    if last_phase is not None:
        phase_dwell[last_phase] = phase_dwell.get(last_phase, 0) + run_days

    avg_dwell = (sum(phase_dwell.values()) / len(phase_dwell)
                 if phase_dwell else None)

    return {
        "n_unique_phases":  len(phase_dwell),
        "phase_dwell":      phase_dwell,
        "transition_count": len(transitions),
        "transitions":      transitions,
        "avg_dwell_days":   round(avg_dwell, 1) if avg_dwell else None,
    }


def _load_regime_labels(start_date: str, end_date: str) -> list[tuple[str, str]]:
    """regime_log 에서 (date, label) 시계열 (오름차순)"""
    con = get_connection()
    try:
        rows = con.execute("""
            SELECT date, label FROM regime_log
            WHERE date >= ? AND date <= ?
            ORDER BY date ASC
        """, (start_date, end_date)).fetchall()
        return [(r[0], r[1]) for r in rows]
    except Exception:
        return []
    finally:
        con.close()


# ──────────────────────────────────────────────────────────────────────
# 핵심 집계
# ──────────────────────────────────────────────────────────────────────

def compute_rule_activation_stats(start_date: str, end_date: str) -> dict:
    """Phase 19-⑤d — 기간 내 룰 발동 통계 (외부 조언 '룰 감사' 부분 채택).

    hysteresis_state: 지표(룰)별 ACTIVE 일수 + INACTIVE→ACTIVE 전환 횟수.
    regime_log: Phase 13 격발 컬럼 4종(패닉해소/골든/§4-2/§4-3) 발동 일수.
    ※ '제거 시 성과 변화'는 룰별 토글 백테 인프라 부재로 제외 (Phase 19 설계 §0).
    """
    out = {"available": False, "rules": [], "phase13": {}, "monthly": []}
    con = get_connection()
    try:
        rows = con.execute("""
            SELECT indicator, date, state FROM hysteresis_state
            WHERE date >= ? AND date <= ?
            ORDER BY indicator ASC, date ASC
        """, (start_date, end_date)).fetchall()
        by_ind: dict[str, list[tuple[str, str]]] = {}
        for ind, d, s in rows:
            by_ind.setdefault(ind, []).append((str(d)[:10], s))
        # PHASE30-T3 — 월별 축 (계절성 자기진단 재료. 전환은 전환일의 월 귀속)
        monthly: dict[str, dict] = {}

        def _m(month: str) -> dict:
            return monthly.setdefault(
                month, {"month": month, "activations": 0,
                        "active_days": 0, "phase13_days": 0})

        for ind, seq in sorted(by_ind.items()):
            states = [s for _, s in seq]
            active_days = sum(1 for s in states if s == "ACTIVE")
            activations = sum(
                1 for i in range(1, len(states))
                if states[i] == "ACTIVE" and states[i - 1] != "ACTIVE")
            out["rules"].append({"rule": ind,
                                  "active_days": active_days,
                                  "activations": activations,
                                  "n_days": len(states)})
            for i, (d, s) in enumerate(seq):
                if s != "ACTIVE":
                    continue
                _m(d[:7])["active_days"] += 1
                if i > 0 and seq[i - 1][1] != "ACTIVE":
                    _m(d[:7])["activations"] += 1
        for col in ("panic_release", "golden_signal",
                    "skew_divergence", "vix_move_joint"):
            try:
                r = con.execute(
                    f"SELECT COUNT(*) FROM regime_log "
                    f"WHERE date >= ? AND date <= ? AND {col} = 1",
                    (start_date, end_date)).fetchone()
                out["phase13"][col] = r[0] if r else 0
                mrows = con.execute(
                    f"SELECT substr(date, 1, 7), COUNT(*) FROM regime_log "
                    f"WHERE date >= ? AND date <= ? AND {col} = 1 "
                    f"GROUP BY substr(date, 1, 7)",
                    (start_date, end_date)).fetchall()
                for mo, cnt in mrows:
                    _m(mo)["phase13_days"] += cnt
            except Exception:
                out["phase13"][col] = None
        out["monthly"] = [monthly[k] for k in sorted(monthly)]
        out["available"] = bool(out["rules"]
                                or any(v for v in out["phase13"].values() if v))
    except Exception:
        pass
    finally:
        con.close()
    return out


def compute_smart_split_observation(start_date: str, end_date: str) -> dict:
    """Phase 20-② — 기간 내 스마트 적립 관찰 통계 (2027-04 전환 판단 재료)."""
    out = {"available": False}
    con = get_connection()
    try:
        row = con.execute("""
            SELECT COUNT(*), SUM(differs), AVG(smart_w1)
            FROM smart_split_log WHERE date >= ? AND date <= ?
        """, (start_date, end_date)).fetchone()
        if row and row[0]:
            n, n_diff, avg_w1 = row[0], row[1] or 0, row[2]
            out = {"available": True, "n_days": n,
                   "differ_pct": round(n_diff / n * 100, 1),
                   "avg_smart_w1": round(avg_w1, 3) if avg_w1 is not None else None}
    except Exception:
        pass
    finally:
        con.close()
    return out


def compute_period_aggregate(start_date: str,
                              end_date: str,
                              period_type: Optional[str] = None,
                              period_key: Optional[str] = None) -> dict:
    """
    [start_date, end_date] 구간 period_snapshot 행을 집계하여
    period_document 의 자동 필드 dict 를 만든다.

    결측 시 None 값 채움 (DB UPSERT 가 처리).
    """
    snaps = load_period_snapshots(start_date=start_date, end_date=end_date)

    # 좌표 시계열
    growth_seq    = [s["growth_score"]    for s in snaps]
    inflation_seq = [s["inflation_score"] for s in snaps]
    quadrant_seq  = [s["quadrant"]        for s in snaps]
    bubble_z_seq  = [s["bubble_z"]        for s in snaps]
    bubble_t_seq  = [s["bubble_tier"]     for s in snaps]
    bubble_q_seq  = [s["bubble_qld_max"]  for s in snaps]
    vix_seq       = [s["vix"]             for s in snaps]
    move_seq      = [s["move"]            for s in snaps]
    hy_seq        = [s["hy"]              for s in snaps]
    credit_seq    = [s["credit_state"]    for s in snaps]
    weather_seq   = [s["vix_weather"]     for s in snaps]
    phase_seq     = [s["phase_primary"]   for s in snaps]

    # 분면 dominant + 분포
    quadrant_dominant, quadrant_dist = _dominant(quadrant_seq)
    quadrant_changes = _count_transitions(quadrant_seq)

    # 좌표 시작/끝 — N2-c: 유한값 기준(NaN/inf 가 growth_end 등에 잔존하던 것 차단).
    def _first_non_none(seq):
        for v in seq:
            f = finite_or_none(v)
            if f is not None:
                return f
        return None

    def _last_non_none(seq):
        for v in reversed(seq):
            f = finite_or_none(v)
            if f is not None:
                return f
        return None

    growth_start    = _first_non_none(growth_seq)
    growth_end      = _last_non_none(growth_seq)
    inflation_start = _first_non_none(inflation_seq)
    inflation_end   = _last_non_none(inflation_seq)

    growth_change = (
        round(growth_end - growth_start, 4)
        if (growth_start is not None and growth_end is not None) else None
    )
    inflation_change = (
        round(inflation_end - inflation_start, 4)
        if (inflation_start is not None and inflation_end is not None) else None
    )

    # 거품
    bubble_z_avg = _safe_avg(bubble_z_seq)
    bubble_z_max = _safe_max(bubble_z_seq)
    bubble_z_end = _last_non_none(bubble_z_seq)
    bubble_tier_dominant, _ = _dominant(bubble_t_seq)
    bubble_qld_max_end = _last_non_none(bubble_q_seq)

    # 변동성/신용
    vix_avg = _safe_avg(vix_seq)
    vix_max = _safe_max(vix_seq)
    move_avg = _safe_avg(move_seq)
    move_max = _safe_max(move_seq)
    hy_avg = _safe_avg(hy_seq)
    hy_max = _safe_max(hy_seq)
    credit_dominant, _ = _dominant(credit_seq)
    weather_dominant, _ = _dominant(weather_seq)
    phase_dominant, _ = _dominant(phase_seq)

    # 레짐 전환 횟수 (regime_log)
    regime_rows = _load_regime_labels(start_date, end_date)
    regime_label_seq = [r[1] for r in regime_rows]
    regime_changes = _count_transitions(regime_label_seq)

    # 결과 dict
    doc = {
        "start_date": start_date,
        "end_date":   end_date,

        "quadrant_dominant":     quadrant_dominant,
        "quadrant_distribution": quadrant_dist,
        "growth_avg":     _safe_avg(growth_seq),
        "growth_start":   growth_start,
        "growth_end":     growth_end,
        "growth_change":  growth_change,
        "inflation_avg":     _safe_avg(inflation_seq),
        "inflation_start":   inflation_start,
        "inflation_end":     inflation_end,
        "inflation_change":  inflation_change,
        "quadrant_changes":  quadrant_changes,

        "bubble_z_avg":         bubble_z_avg,
        "bubble_z_max":         bubble_z_max,
        "bubble_z_end":         bubble_z_end,
        "bubble_tier_dominant": bubble_tier_dominant,
        "bubble_qld_max_end":   bubble_qld_max_end,

        "vix_avg": vix_avg,   "vix_max":  vix_max,
        "move_avg": move_avg, "move_max": move_max,
        "hy_avg":  hy_avg,    "hy_max":   hy_max,
        "credit_state_dominant": credit_dominant,
        "vix_weather_dominant":  weather_dominant,

        "regime_changes":  regime_changes,
        "phase_dominant":  phase_dominant,

        "snapshot_count": len(snaps),
    }

    # (Phase 10-C) 함대 상태 집계 추가
    doc["fleet_state"] = _aggregate_fleet_state(start_date, end_date)

    # 자가평가 + key_events + 요약 추가
    doc["self_evaluation"] = _build_self_evaluation(snaps, regime_rows)
    doc["key_events"]      = _detect_key_events(snaps, regime_rows)

    # ── (Phase 9-④/⑤/⑥/⑦) period_type 별 시간 단위 분석 ──
    se = doc["self_evaluation"]
    if period_type and period_key:
        # 9-④/⑤/⑥/⑦ 공통: 직전 동급 기간 비교
        se["comparison"] = compute_period_comparison(period_type, period_key, doc)

        # 9-⑤ 월간 이상: 매매 활동 집계
        if period_type in ("monthly", "quarterly", "yearly"):
            se["trade_activity"] = compute_trade_activity(start_date, end_date)

        # 9-⑥ 분기: §22 백테 분면 일치율
        if period_type == "quarterly":
            se["backtest_match"] = compute_backtest_match(
                doc.get("quadrant_distribution") or {}
            )
            # Phase 19-⑤d — 분기 룰 감사 재료 (발동 통계)
            se["rule_activation"] = compute_rule_activation_stats(
                start_date, end_date
            )
            # Phase 20-② — 스마트 적립 관찰 통계
            se["smart_split_obs"] = compute_smart_split_observation(
                start_date, end_date
            )
            # P23 — 룰 격발 P&L 귀속 (반사실 원장 미시층 — 분기 룰 재판 재료)
            try:
                from analyzers.shadow_portfolio import compute_rule_pnl_summary
                se["rule_pnl"] = compute_rule_pnl_summary(start_date, end_date)
            except Exception:
                se["rule_pnl"] = {"available": False, "n": 0}

        # 9-⑦ 연간: 8-Phase 전이 매트릭스
        if period_type == "yearly":
            se["phase_transitions"] = compute_phase_transitions(
                start_date, end_date
            )

    doc["summary"] = _build_summary_markdown(doc)
    return doc


# ──────────────────────────────────────────────────────────────────────
# 자가 평가 / 핵심 이벤트
# ──────────────────────────────────────────────────────────────────────

def _build_self_evaluation(snaps: list[dict],
                            regime_rows: list[tuple[str, str]]) -> dict:
    """
    회고 자가 평가 dict 생성.

    decision_quality:
      - quadrant 빈번 전환(>=3회) → "혼조"
      - 주요 좌표 일관(전환 0-1회) → "안정"
      - 그 외 "보통"
    bubble_alert:
      - bubble_z 최대 >= 0.65 → "위험 진입"
      - >= 0.39 → "주의"
      - 그 외 "정상"
    vol_regime:
      - VIX 평균 >= 25 → "스톰"
      - 20~25 → "위험"
      - 17~20 → "주의"
      - <17 → "순항"
    """
    n = len(snaps)
    if n == 0:
        return {"insufficient": True}

    quadrant_seq = [s["quadrant"] for s in snaps]
    qcnt = _count_transitions(quadrant_seq)
    decision_quality = (
        "안정" if qcnt <= 1 else
        "혼조" if qcnt >= 3 else
        "보통"
    )

    bz = [s["bubble_z"] for s in snaps if s["bubble_z"] is not None]
    bz_max = max(bz) if bz else None
    if bz_max is None:
        bubble_alert = "데이터 없음"
    elif bz_max >= 1.26:
        bubble_alert = "거품정점 진입"
    elif bz_max >= 0.65:
        bubble_alert = "위험 진입"
    elif bz_max >= 0.39:
        bubble_alert = "주의"
    else:
        bubble_alert = "정상"

    vx = [s["vix"] for s in snaps if s["vix"] is not None]
    vx_avg = sum(vx) / len(vx) if vx else None
    if vx_avg is None:
        vol_regime = "데이터 없음"
    elif vx_avg >= 25:
        vol_regime = "스톰"
    elif vx_avg >= 20:
        vol_regime = "위험"
    elif vx_avg >= 17:
        vol_regime = "주의"
    else:
        vol_regime = "순항"

    # 레짐 라벨 빈도
    label_freq: dict[str, int] = {}
    for _, lab in regime_rows:
        if lab:
            label_freq[lab] = label_freq.get(lab, 0) + 1

    return {
        "decision_quality":  decision_quality,
        "quadrant_changes":  qcnt,
        "bubble_alert":      bubble_alert,
        "bubble_z_max":      round(bz_max, 4) if bz_max is not None else None,
        "vol_regime":        vol_regime,
        "vix_avg":           round(vx_avg, 2) if vx_avg is not None else None,
        "regime_label_freq": label_freq,
        "snapshot_count":    n,
    }


def _detect_key_events(snaps: list[dict],
                        regime_rows: list[tuple[str, str]]) -> list[dict]:
    """
    핵심 이벤트 탐지:
      ① 분면 전환 → "분면 Q1→Q2"
      ② 거품 tier 전환 (정상→주의 등)
      ③ 레짐 라벨 전환
      ④ VIX > 25 일자
    각 이벤트는 {date, type, event} 형태.
    """
    events: list[dict] = []

    # ① 분면 전환
    last_q = None
    for s in snaps:
        q = s["quadrant"]
        if q is None:
            continue
        if last_q is not None and q != last_q:
            events.append({"date": s["date"], "type": "quadrant",
                           "event": f"분면 {last_q}→{q}"})
        last_q = q

    # ② 거품 tier 전환
    last_t = None
    for s in snaps:
        t = s["bubble_tier"]
        if t is None or t == "":
            continue
        if last_t is not None and t != last_t:
            events.append({"date": s["date"], "type": "bubble",
                           "event": f"거품 {last_t}→{t}"})
        last_t = t

    # ③ 레짐 라벨 전환
    last_l = None
    for d, lab in regime_rows:
        if lab is None or lab == "":
            continue
        if last_l is not None and lab != last_l:
            events.append({"date": d, "type": "regime",
                           "event": f"레짐 {last_l}→{lab}"})
        last_l = lab

    # ④ VIX > 25 (스톰 진입)
    for s in snaps:
        v = s["vix"]
        if v is not None and v >= 25:
            events.append({"date": s["date"], "type": "vol",
                           "event": f"VIX 스톰 {v:.1f}"})

    # 날짜 오름차순 정렬
    events.sort(key=lambda e: (e["date"], e["type"]))
    return events


# ──────────────────────────────────────────────────────────────────────
# 자동 요약 markdown
# ──────────────────────────────────────────────────────────────────────

def _fmt_pm(v: Optional[float], fmt: str = "+.2f") -> str:
    if v is None:
        return "—"
    return format(v, fmt)


def _fmt(v: Optional[float], fmt: str = ".2f") -> str:
    if v is None:
        return "—"
    return format(v, fmt)


def _build_summary_markdown(doc: dict) -> str:
    """period_document 기본 요약 markdown 생성."""
    lines: list[str] = []
    lines.append(f"## 기간 회고 ({doc['start_date']} ~ {doc['end_date']})")
    lines.append("")
    lines.append(f"- 분면 dominant: **{doc.get('quadrant_dominant') or '—'}** "
                 f"(전환 {doc.get('quadrant_changes', 0)}회)")
    lines.append(f"- 좌표 평균: 성장 {_fmt_pm(doc.get('growth_avg'))} / "
                 f"인플레 {_fmt_pm(doc.get('inflation_avg'))}")
    if doc.get('growth_change') is not None or doc.get('inflation_change') is not None:
        lines.append(f"- 좌표 변화: 성장 {_fmt_pm(doc.get('growth_change'))} / "
                     f"인플레 {_fmt_pm(doc.get('inflation_change'))}")
    lines.append("")
    lines.append("### 거품 Layer 1")
    lines.append(f"- 평균/최대 Z: {_fmt_pm(doc.get('bubble_z_avg'), '+.3f')} / "
                 f"{_fmt_pm(doc.get('bubble_z_max'), '+.3f')}")
    lines.append(f"- Tier dominant: {doc.get('bubble_tier_dominant') or '—'} "
                 f"(QLD 상한 {(_fmt(doc.get('bubble_qld_max_end') and doc['bubble_qld_max_end']*100, '.0f') + '%') if doc.get('bubble_qld_max_end') else '—'})")
    lines.append("")
    lines.append("### 변동성/신용")
    lines.append(f"- VIX 평균/최대: {_fmt(doc.get('vix_avg'))} / {_fmt(doc.get('vix_max'))} "
                 f"({doc.get('vix_weather_dominant') or '—'})")
    lines.append(f"- MOVE 평균/최대: {_fmt(doc.get('move_avg'))} / {_fmt(doc.get('move_max'))}")
    lines.append(f"- HY 평균/최대: {_fmt(doc.get('hy_avg'))} / {_fmt(doc.get('hy_max'))} "
                 f"(신용 {doc.get('credit_state_dominant') or '—'})")
    lines.append("")
    lines.append("### 레짐")
    lines.append(f"- 라벨 전환: {doc.get('regime_changes', 0)}회")
    lines.append(f"- Phase dominant: {doc.get('phase_dominant') or '—'}")

    # (Phase 10-C) 함대 상태 섹션
    fs = doc.get("fleet_state") or {}
    if fs and fs.get("n_days"):
        lines.append("")
        lines.append("### 🛸 함대 상태")
        tv_start = fs.get("total_value_start")
        tv_end = fs.get("total_value_end")
        tv_pct = fs.get("total_value_pct")
        if tv_start is not None and tv_end is not None:
            lines.append(
                f"- 평가금액: ${tv_start:,.0f} → ${tv_end:,.0f} "
                f"({_fmt_pm(tv_pct, '+.2f')}%)"
            )
        if fs.get("fleet_mdd_min") is not None:
            lines.append(f"- 함대 평균 MDD 최저: {fs['fleet_mdd_min']:+.2f}%")
        # N2-c: complete-day 정책으로 제외된 날짜가 있으면 명시(완전 데이터 위장 방지)
        if fs.get("excluded_days"):
            _ex = fs["excluded_days"]
            lines.append(f"- ⚠️ 데이터 비유한으로 제외된 날: {len(_ex)}일 "
                         f"({_ex[0]}{'…' if len(_ex) > 1 else ''})")
        # 가장 큰 괴리 TOP 3
        drift_max = fs.get("weight_drift_max") or []
        if drift_max:
            drift_str = " / ".join(
                f"{d['ticker']}={d['drift']:+.2f}%" for d in drift_max
            )
            lines.append(f"- 비중 괴리 TOP3: {drift_str}")
        # 자산별 한 줄 (보유 비중 상위 5)
        top_assets = (fs.get("asset_summary") or [])[:5]
        if top_assets:
            lines.append("- 보유 비중 TOP5:")
            for a in top_assets:
                w = a.get("weight_end")
                tw = a.get("target_weight")
                drift = a.get("drift_end")
                pnl = a.get("pnl_pct_end")
                ret_avg = a.get("daily_ret_avg")
                mdd = a.get("mdd_min")
                sat_marker = " (위성)" if a.get("is_satellite") else ""
                # N2-c: weight_end 등이 비유한→None 강등 가능 → None-안전 포맷(크래시·위장 차단)
                line = (
                    f"  · {a['ticker']:5s}{sat_marker} "
                    f"비중 {fmt_number(w, '5.2f')}%/{fmt_number(tw, '>4.1f')}% "
                    f"(괴리 {fmt_number(drift, '+.2f')}%) "
                    f"손익 {fmt_number(pnl, '+.2f')}% 일평균 {fmt_number(ret_avg or 0, '+.2f')}%"
                )
                if mdd is not None:
                    line += f" MDD {mdd:+.2f}%"
                lines.append(line)

    se = doc.get("self_evaluation") or {}
    if se and not se.get("insufficient"):
        lines.append("")
        lines.append("### 자가 평가")
        lines.append(f"- 결정 품질: **{se.get('decision_quality')}**")
        lines.append(f"- 거품 경보: {se.get('bubble_alert')}")
        lines.append(f"- 변동성 체제: {se.get('vol_regime')}")

    # ── (Phase 9-④/⑤/⑥/⑦) 직전 동급 기간 비교 ──
    cmp = (se or {}).get("comparison") or {}
    if cmp.get("available"):
        lines.append("")
        lines.append(f"### 🔁 직전 기간 비교 ({cmp.get('prev_key')})")
        for fld, label, fmt in [
            ("growth_delta",     "성장 평균 Δ",   "+.2f"),
            ("inflation_delta",  "인플레 평균 Δ", "+.2f"),
            ("bubble_z_delta",   "거품 Z 평균 Δ", "+.3f"),
            ("vix_delta",        "VIX 평균 Δ",    "+.2f"),
            ("hy_delta",         "HY 평균 Δ",     "+.3f"),
            ("regime_changes_delta",
                                "레짐 전환 Δ",   "+.0f"),
        ]:
            v = cmp.get(fld)
            if v is not None:
                lines.append(f"- {label}: {format(v, fmt)}")
        if cmp.get("fleet_value_delta_pct") is not None:
            lines.append(
                f"- 함대 평가금액 Δ%: {cmp['fleet_value_delta_pct']:+.2f}%"
            )
        # 자동 관찰
        obs = cmp.get("observations") or []
        if obs:
            lines.append("- **자동 관찰**:")
            for o in obs[:5]:
                lines.append(f"  · {o}")
    elif cmp.get("prev_key"):
        lines.append("")
        lines.append(
            f"### 🔁 직전 기간 비교 — _{cmp.get('prev_key')} 문서 미생성_"
        )

    # ── (Phase 9-⑤) 매매 활동 (월간 이상) ──
    ta = (se or {}).get("trade_activity") or {}
    if ta.get("n_trades"):
        lines.append("")
        lines.append("### 💱 매매 활동")
        lines.append(
            f"- 매매 횟수: **{ta['n_trades']}건** "
            f"(BUY {ta.get('n_buy', 0)} / SELL {ta.get('n_sell', 0)})"
        )
        lines.append(f"- 매매 발생 거래일: {ta.get('rebalance_days', 0)}일")
        if ta.get("buy_amount_krw") or ta.get("sell_amount_krw"):
            lines.append(
                f"- BUY 합계 ₩{int(ta.get('buy_amount_krw', 0)):,} / "
                f"SELL 합계 ₩{int(ta.get('sell_amount_krw', 0)):,}"
            )
        tickers = ta.get("tickers") or []
        if tickers:
            lines.append(f"- 매매 자산: {', '.join(tickers)}")

    # ── (Phase 9-⑥) §22 백테 분면 일치율 ──
    bm = (se or {}).get("backtest_match") or {}
    if bm.get("available"):
        lines.append("")
        lines.append(
            f"### 📐 §22 백테 분면 일치율 (Match Score: **{bm['match_score']}/100**)"
        )
        ad = bm.get("actual_dist") or {}
        ed = bm.get("expected_dist") or {}
        df = bm.get("absolute_diff") or {}
        lines.append("- 실측 vs 백테 기준 (%p 차이):")
        for q in ("Q1", "Q2", "Q3", "Q4"):
            lines.append(
                f"  · {q}: {ad.get(q, 0)*100:5.1f}% (기준 {ed.get(q, 0)*100:.1f}%, "
                f"Δ {df.get(q, 0)*100:+.1f}%p)"
            )
        if bm.get("interpretation"):
            lines.append(f"- 해석: {bm['interpretation']}")

    # ── (Phase 19-⑤d) 룰 발동 통계 — 분기 룰 감사 재료 ──
    ra = (se or {}).get("rule_activation") or {}
    if ra.get("available"):
        lines.append("")
        lines.append("### 🧾 룰 발동 통계 (분기 감사 재료)")
        actives = [r for r in ra.get("rules", []) if r["active_days"] > 0]
        if actives:
            for r in sorted(actives, key=lambda x: -x["active_days"]):
                lines.append(
                    f"  · {r['rule']}: ACTIVE **{r['active_days']}일** / "
                    f"신규 전환 {r['activations']}회 (관측 {r['n_days']}일)")
        else:
            lines.append("- 기간 내 ACTIVE 룰 없음 (전부 평시)")
        p13_txt = " / ".join(f"{k} {v}일" for k, v in
                              (ra.get("phase13") or {}).items() if v)
        if p13_txt:
            lines.append(f"- Phase 13 격발: {p13_txt}")
        lines.append("- ※ 룰별 '제거 시 성과 변화'는 토글 백테 인프라 도입 후 "
                     "(Phase 19 설계 §0)")
        # Phase 20-⑤ — 분기 룰 분류 가이드 (판단은 사령관)
        lines.append("- 분류 가이드: 자주발동+유효→유지 / 자주발동+무효(휩소)→임계 수정 "
                     "/ 미발동+생존보험(§4-3·컷로스2차·SEMI)→유지 / 미발동+의미불명→제거 후보 "
                     "/ 충돌 잦음→우선순위 재정의")
        # PHASE30-T3 — 월별 발동 분포 (계절성 자기진단 — 표본 유보 라벨 강제)
        mo_rows = [m for m in ra.get("monthly", [])
                   if m["activations"] or m["active_days"] or m["phase13_days"]]
        if mo_rows:
            lines.append("")
            lines.append("#### 📅 월별 발동 분포 (PHASE30-T3 — 계절성 자기진단 재료)")
            for m in mo_rows:
                lines.append(
                    f"  · {m['month']}: 신규 전환 {m['activations']}회 / "
                    f"ACTIVE {m['active_days']}일 / Phase13 {m['phase13_days']}일")
            lines.append("- ⚠️ 계절성 판정 유보: 동월 표본 ≥3(≈3년 운영 축적) "
                         "전에는 기술 통계로만 읽을 것 — 특정 월 노출 조정 룰化 금지 "
                         "(PHASE30 설계 §T3)")

    # ── P23 — 룰 격발 P&L 귀속 (반사실 원장) ──
    rp = (se or {}).get("rule_pnl") or {}
    if rp.get("available"):
        lines.append("")
        lines.append("### ⚖️ 룰 P&L 귀속 (P23 — 분기 룰 재판 재료)")
        for r in rp.get("rules", []):
            tag = "" if r.get("sample_ok") else " ⚠️표본부족(n<5)"
            pnl = (f"30d {r['sum_pnl_30']:+.2f}%p / 90d {r['sum_pnl_90']:+.2f}%p"
                   if r.get("measured") else "측정 대기")
            lines.append(f"  · {r['label']}: 에피소드 {r['episodes']}회 — "
                         f"{pnl}{tag}")
        lines.append(f"- ※ {rp.get('caption', '')}")

    # ── Phase 20-② — 스마트 적립 관찰 통계 ──
    so = (se or {}).get("smart_split_obs") or {}
    if so.get("available"):
        lines.append("")
        lines.append(
            f"### 🧪 스마트 적립 관찰 (정보성 — 미적용) — "
            f"{so['n_days']}일 중 2위 상이 {so['differ_pct']}%"
            + (f", 평균 1위 비중 {so['avg_smart_w1']*100:.0f}%"
               if so.get("avg_smart_w1") is not None else ""))
        lines.append("- 2027-04 데이터 252일 도달 시 모드 전환 판단 재료 (Phase 16/19-④)")

    # ── (Phase 9-⑦) 8-Phase 전이 매트릭스 ──
    pt = (se or {}).get("phase_transitions") or {}
    if pt.get("n_unique_phases"):
        lines.append("")
        lines.append(
            f"### 🌀 8-Phase 전이 ({pt['transition_count']}회 / "
            f"{pt['n_unique_phases']}종 출현)"
        )
        if pt.get("avg_dwell_days"):
            lines.append(f"- 평균 체류 일수: **{pt['avg_dwell_days']:.1f}일**")
        # phase_dwell 정렬 (체류 긴 순)
        dwell = pt.get("phase_dwell") or {}
        if dwell:
            sorted_d = sorted(dwell.items(), key=lambda kv: -kv[1])
            lines.append("- Phase별 체류:")
            for p, days in sorted_d:
                lines.append(f"  · {p}: **{days}일**")
        # 최근 전이 5건
        trans = pt.get("transitions") or []
        if trans:
            lines.append(f"- 전이 내역 (최근 {min(len(trans), 5)}건):")
            for t in trans[-5:]:
                lines.append(
                    f"  · `{t['date']}` {t['from']} → {t['to']} "
                    f"(체류 {t['run_days']}일)"
                )

    ke = doc.get("key_events") or []
    if ke:
        lines.append("")
        lines.append(f"### 핵심 이벤트 ({len(ke)}건)")
        for e in ke[:10]:  # 최대 10개만 요약에 포함
            lines.append(f"- `{e['date']}` [{e['type']}] {e['event']}")
        if len(ke) > 10:
            lines.append(f"- … 외 {len(ke)-10}건")

    return "\n".join(lines)


# ──────────────────────────────────────────────────────────────────────
# 빌더 함수 — 주/월/분기/연간
# ──────────────────────────────────────────────────────────────────────

def _document_end(start: date, end: date, as_of_date: str | None) -> str:
    if as_of_date is None:
        return end.isoformat()
    from database import validate_kst_iso_date
    as_of = date.fromisoformat(validate_kst_iso_date(as_of_date, field_name="document as-of date"))
    if as_of < start:
        raise ValueError("아직 시작하지 않은 기간입니다.")
    return min(end, as_of).isoformat()


def build_weekly_document(year: int, week: int,
                            save: bool = True, *, as_of_date: str | None = None) -> dict:
    """ISO (year, week) 주간 문서 생성."""
    monday, sunday = get_week_range(year, week)
    period_key = f"{year}-W{week:02d}"
    doc = compute_period_aggregate(
        monday.isoformat(), _document_end(monday, sunday, as_of_date),
        period_type="weekly", period_key=period_key,
    )
    if save:
        save_period_document("weekly", period_key, doc)
    doc["_period_type"] = "weekly"
    doc["_period_key"] = period_key
    return doc


def build_monthly_document(year: int, month: int,
                            save: bool = True, *, as_of_date: str | None = None) -> dict:
    """월간 문서 생성."""
    first, last = get_month_range(year, month)
    period_key = f"{year}-{month:02d}"
    doc = compute_period_aggregate(
        first.isoformat(), _document_end(first, last, as_of_date),
        period_type="monthly", period_key=period_key,
    )
    if save:
        save_period_document("monthly", period_key, doc)
    doc["_period_type"] = "monthly"
    doc["_period_key"] = period_key
    return doc


def build_quarterly_document(year: int, quarter: int,
                              save: bool = True, *, as_of_date: str | None = None) -> dict:
    """분기 문서 생성."""
    first, last = get_quarter_range(year, quarter)
    period_key = f"{year}-Q{quarter}"
    doc = compute_period_aggregate(
        first.isoformat(), _document_end(first, last, as_of_date),
        period_type="quarterly", period_key=period_key,
    )
    if save:
        save_period_document("quarterly", period_key, doc)
    doc["_period_type"] = "quarterly"
    doc["_period_key"] = period_key
    return doc


def build_yearly_document(year: int, save: bool = True, *, as_of_date: str | None = None) -> dict:
    """연간 문서 생성."""
    first, last = get_year_range(year)
    period_key = f"{year}"
    doc = compute_period_aggregate(
        first.isoformat(), _document_end(first, last, as_of_date),
        period_type="yearly", period_key=period_key,
    )
    if save:
        save_period_document("yearly", period_key, doc)
    doc["_period_type"] = "yearly"
    doc["_period_key"] = period_key
    return doc


# ──────────────────────────────────────────────────────────────────────
# 일괄 재생성 (스케줄러/수동 호출용)
# ──────────────────────────────────────────────────────────────────────

def rebuild_recent(today: Optional[date] = None,
                    weeks: int = 4,
                    months: int = 3,
                    quarters: int = 1,
                    yearly: bool = True,
                    verbose: bool = True) -> dict:
    """
    오늘 기준 직전 N주/N개월/N분기/올해 문서를 모두 재생성.
    collect_all 끝단 또는 수동 트리거에서 호출.

    Returns:
        {"weekly": [keys], "monthly": [keys], "quarterly": [keys], "yearly": [keys]}
    """
    today = today or date.today()
    out = {"weekly": [], "monthly": [], "quarterly": [], "yearly": []}

    # 주간 — 직전 N주
    for i in range(weeks):
        target = today - timedelta(weeks=i)
        y, w = get_iso_week(target)
        try:
            doc = build_weekly_document(y, w)
            key = doc["_period_key"]
            out["weekly"].append(key)
            if verbose:
                print(f"  [weekly] {key} snaps={doc.get('snapshot_count')}")
        except Exception as e:
            if verbose:
                print(f"  [weekly] {y}-W{w:02d} 오류: {e}")

    # 월간 — 직전 N개월
    cur_y, cur_m = today.year, today.month
    for i in range(months):
        m = cur_m - i
        y = cur_y
        while m <= 0:
            m += 12
            y -= 1
        try:
            doc = build_monthly_document(y, m)
            key = doc["_period_key"]
            out["monthly"].append(key)
            if verbose:
                print(f"  [monthly] {key} snaps={doc.get('snapshot_count')}")
        except Exception as e:
            if verbose:
                print(f"  [monthly] {y}-{m:02d} 오류: {e}")

    # 분기 — 직전 N분기
    cur_q = (today.month - 1) // 3 + 1
    for i in range(quarters):
        q = cur_q - i
        y = today.year
        while q <= 0:
            q += 4
            y -= 1
        try:
            doc = build_quarterly_document(y, q)
            key = doc["_period_key"]
            out["quarterly"].append(key)
            if verbose:
                print(f"  [quarterly] {key} snaps={doc.get('snapshot_count')}")
        except Exception as e:
            if verbose:
                print(f"  [quarterly] {y}-Q{q} 오류: {e}")

    # 연간 — 올해
    if yearly:
        try:
            doc = build_yearly_document(today.year)
            out["yearly"].append(doc["_period_key"])
            if verbose:
                print(f"  [yearly] {today.year} snaps={doc.get('snapshot_count')}")
        except Exception as e:
            if verbose:
                print(f"  [yearly] {today.year} 오류: {e}")

    return out


# ──────────────────────────────────────────────────────────────────────
# 일괄 백필 — 운영 초기 1회 실행 / 또는 수동 전체 재생성
# ──────────────────────────────────────────────────────────────────────

def backfill_all_documents(verbose: bool = True) -> dict:
    """
    period_snapshot 의 전체 가용 기간에 대해 weekly/monthly/quarterly/yearly
    문서를 생성. 운영 초기 1회 실행 권장.

    period_snapshot 의 가장 오래된 날짜 ~ 오늘까지 순회하면서:
      - 해당 ISO 주차 / 해당 월 / 해당 분기 / 해당 연도 unique key 모음
      - 각 key 에 대해 build_*_document(save=True) 호출

    이미 존재하면 UPSERT 로 갱신 (commander_note 보존).

    Args:
        verbose : 진행 메시지 출력

    Returns:
        {"weekly":  N, "monthly":  N, "quarterly": N, "yearly": N}
    """
    snaps = load_period_snapshots()    # 전체
    if not snaps:
        return {"weekly": 0, "monthly": 0, "quarterly": 0, "yearly": 0}

    # 가용 일자 집합으로부터 unique 키 추출
    week_keys: set[tuple[int, int]] = set()
    month_keys: set[tuple[int, int]] = set()
    quarter_keys: set[tuple[int, int]] = set()
    year_keys: set[int] = set()

    for s in snaps:
        d_str = s["date"]
        try:
            d = date.fromisoformat(d_str)
        except Exception:
            continue
        iy, iw = get_iso_week(d)
        week_keys.add((iy, iw))
        month_keys.add((d.year, d.month))
        q = (d.month - 1) // 3 + 1
        quarter_keys.add((d.year, q))
        year_keys.add(d.year)

    counts = {"weekly": 0, "monthly": 0, "quarterly": 0, "yearly": 0}
    if verbose:
        print(f"[backfill_all] 총 unique 키 — weekly={len(week_keys)} / "
              f"monthly={len(month_keys)} / quarterly={len(quarter_keys)} / "
              f"yearly={len(year_keys)}")

    for y, w in sorted(week_keys):
        try:
            doc = build_weekly_document(y, w)
            counts["weekly"] += 1
            if verbose:
                print(f"  [weekly] {doc['_period_key']} snaps={doc.get('snapshot_count')}")
        except Exception as e:
            if verbose:
                print(f"  [weekly] {y}-W{w:02d} 오류: {e}")

    for y, m in sorted(month_keys):
        try:
            doc = build_monthly_document(y, m)
            counts["monthly"] += 1
            if verbose:
                print(f"  [monthly] {doc['_period_key']} snaps={doc.get('snapshot_count')}")
        except Exception as e:
            if verbose:
                print(f"  [monthly] {y}-{m:02d} 오류: {e}")

    for y, q in sorted(quarter_keys):
        try:
            doc = build_quarterly_document(y, q)
            counts["quarterly"] += 1
            if verbose:
                print(f"  [quarterly] {doc['_period_key']} snaps={doc.get('snapshot_count')}")
        except Exception as e:
            if verbose:
                print(f"  [quarterly] {y}-Q{q} 오류: {e}")

    for y in sorted(year_keys):
        try:
            doc = build_yearly_document(y)
            counts["yearly"] += 1
            if verbose:
                print(f"  [yearly] {doc['_period_key']} snaps={doc.get('snapshot_count')}")
        except Exception as e:
            if verbose:
                print(f"  [yearly] {y} 오류: {e}")

    return counts


# ──────────────────────────────────────────────────────────────────────
# 단독 실행 — 스모크 테스트
# ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("[snapshot_engine] rebuild_recent 스모크 테스트 (verbose)")
    out = rebuild_recent(weeks=2, months=2, quarters=1, yearly=True)
    print("\n[result]", out)
