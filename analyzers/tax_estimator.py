# ══════════════════════════════════════════════════════════════════════
# analyzers/tax_estimator.py — 세금(양도차익) 내부 추정 엔진 (T1)
#
# 목적: "올해 대략 얼마 벌었/잃었나 + 어디가 불확실한가"를 **정직하게** 보여준다.
#   · 1원 단위 정확값은 증권사 양도소득 자료(앱은 내부 추정치).
#   · over_sell/원가불명을 **로트·매도조각 단위**로 추적(종목 Boolean 영구차단 폐기).
#
# 핵심 모델:
#   - 로트별 원가 품질 cost_quality(EXACT/DERIVED/UNKNOWN).
#   - 매도 1건을 조각 분할: 확실분(known) vs 원가불명/초과매도(unresolved).
#   - over_sell(실질) 발생 종목은 이후 매도가 **불확실**(미기록 보유분 가능) →
#     basis checkpoint(T3)에서 종료. 미세 잔량은 ROUNDING_GAP 으로 무시.
#   - 결과: known_gain(확실분) / upper_gain(원가0 가정 상한형) / unresolved_proceeds /
#     coverage_ratio / status(COMPLETE/PARTIAL/UNAVAILABLE) / affected / issues.
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

from dataclasses import dataclass, field

_EPS = 1e-9

STATUS_COMPLETE = "COMPLETE_INTERNAL_ESTIMATE"
STATUS_PARTIAL = "PARTIAL_INTERNAL_ESTIMATE"
STATUS_UNAVAILABLE = "UNAVAILABLE"


@dataclass
class TaxIssue:
    ticker: str
    trade_id: int | None
    date: str
    reason: str            # OVER_SELL / UNKNOWN_COST_LOT / MISSING_SELL_AMOUNT /
                           # UNVERIFIED_AFTER_OVERSELL
    quantity: float
    proceeds_krw: float | None


@dataclass
class TaxEstimate:
    year: int
    status: str
    known_gain_krw: float = 0.0           # 확실분(EXACT 원가 매칭·비오염)
    upper_gain_krw: float = 0.0           # known + 원가0 가정 상한형(불확실 포함)
    unresolved_proceeds_krw: float = 0.0  # 원가불명 매도분의 매도대금 합
    coverage_ratio: float | None = None   # 확실 매도대금 / 전체 매도대금(연도)
    year_sell_count: int = 0
    affected_tickers: tuple = ()
    issues: list = field(default_factory=list)

    @property
    def tax_available(self) -> bool:
        return self.status == STATUS_COMPLETE


def _sort_key(t: dict):
    return (t.get("date") or "", t.get("id") if t.get("id") is not None else 0)


def _year_of(d) -> int | None:
    try:
        return int(str(d)[:4])
    except (TypeError, ValueError):
        return None


def _material_oversell(over_qty: float, sell_qty: float, sell_per: float | None) -> bool:
    """미세 잔량(소수점/반올림)은 무시, 임계 초과만 실질 초과매도."""
    from config import (TAX_OVERSELL_ABS_QTY, TAX_OVERSELL_REL_QTY, TAX_OVERSELL_KRW)
    if over_qty <= TAX_OVERSELL_ABS_QTY:
        return False
    if over_qty <= sell_qty * TAX_OVERSELL_REL_QTY:
        return False
    if sell_per is not None and over_qty * sell_per <= TAX_OVERSELL_KRW:
        return False
    return True


def _lot_cost(t: dict, group_cash_krw: dict) -> tuple[float | None, str]:
    """매수 로트의 단위당 원가(KRW)와 품질. amount_krw 없으면 연결 AUTO_CASH 에서 복원."""
    qty = float(t.get("quantity") or 0)
    amt = t.get("amount_krw")
    if amt not in (None, "") and float(amt) > 0 and qty > _EPS:
        return float(amt) / qty, "EXACT"
    gid = t.get("trade_group_id")
    if gid and group_cash_krw.get(gid) and qty > _EPS:
        return float(group_cash_krw[gid]) / qty, "DERIVED"
    return None, "UNKNOWN"


def build_tax_estimate(year: int, trades: list[dict],
                       checkpoints: dict | None = None) -> TaxEstimate:
    """trades(연도 무관 전체) → 해당 year 의 내부 추정 TaxEstimate.

    trades[i]: {id, date, action, ticker, quantity, amount_krw, trade_group_id?, leg_type?}
    checkpoints(T3, 옵션): {ticker: [{as_of_date, quantity, cost_krw|None}, ...]}
    """
    checkpoints = {k: [dict(c) for c in v] for k, v in (checkpoints or {}).items()}
    rows = sorted(list(trades), key=_sort_key)

    # AUTO_CASH 원화금액 그룹 인덱스(매수 amount_krw 복원용)
    group_cash_krw: dict = {}
    for t in rows:
        if (t.get("leg_type") == "AUTO_CASH") and t.get("trade_group_id"):
            group_cash_krw[t["trade_group_id"]] = t.get("amount_krw")

    queues: dict = {}        # ticker -> [{qty, cost_per, quality}]
    corrupt: dict = {}       # ticker -> bool
    known_gain = 0.0
    unresolved_proceeds = 0.0
    total_proceeds_year = 0.0
    known_proceeds_year = 0.0
    year_sells = 0
    affected: set = set()
    issues: list = []

    def _consume(tk, qty):
        remaining = qty
        while remaining > _EPS and queues.get(tk):
            lot = queues[tk][0]
            take = min(remaining, lot["qty"])
            lot["qty"] -= take
            remaining -= take
            if lot["qty"] <= _EPS:
                queues[tk].pop(0)
        return remaining

    def _apply_checkpoints(tk, upto_date):
        for cp in checkpoints.get(tk, []):
            if cp.get("_applied"):
                continue
            if (cp.get("as_of_date") or "") <= (upto_date or ""):
                corrupt[tk] = False
                queues[tk] = []
                if cp.get("quantity") and cp.get("cost_krw") is not None and float(cp["quantity"]) > 0:
                    queues[tk].append({
                        "qty": float(cp["quantity"]),
                        "cost_per": float(cp["cost_krw"]) / float(cp["quantity"]),
                        "quality": "EXACT"})
                cp["_applied"] = True

    for t in rows:
        tk = t.get("ticker")
        act = (t.get("action") or "").upper()
        if tk == "CASH" or act not in ("BUY", "SELL"):
            continue
        try:
            qty = float(t.get("quantity") or 0)
        except (TypeError, ValueError):
            continue
        if qty <= _EPS:
            continue

        _apply_checkpoints(tk, t.get("date"))
        ty = _year_of(t.get("date"))

        if act == "BUY":
            cost_per, quality = _lot_cost(t, group_cash_krw)
            queues.setdefault(tk, []).append(
                {"qty": qty, "cost_per": cost_per, "quality": quality})
            continue

        # ── SELL ──
        amt = t.get("amount_krw")
        proceeds = float(amt) if (amt not in (None, "") and float(amt) > 0) else None
        sell_per = (proceeds / qty) if proceeds else None
        if ty == year:
            year_sells += 1
            total_proceeds_year += proceeds or 0.0

        if proceeds is None:                 # 매도대금 불명 → 미래 무오염
            _consume(tk, qty)
            if ty == year:
                affected.add(tk)
                issues.append(TaxIssue(tk, t.get("id"), t.get("date") or "",
                                       "MISSING_SELL_AMOUNT", qty, None))
            continue

        if corrupt.get(tk):                  # 오염 종목 → 전체 매도 불확실(carry-forward)
            over = _consume(tk, qty)
            if ty == year:
                unresolved_proceeds += proceeds
                affected.add(tk)
                issues.append(TaxIssue(tk, t.get("id"), t.get("date") or "",
                                       "UNVERIFIED_AFTER_OVERSELL", qty, proceeds))
            if _material_oversell(over, qty, sell_per):
                corrupt[tk] = True
            continue

        # 정상 FIFO — 조각 분할
        remaining = qty
        known_cost = 0.0
        known_qty = 0.0
        unknown_qty = 0.0
        while remaining > _EPS and queues.get(tk):
            lot = queues[tk][0]
            take = min(remaining, lot["qty"])
            if lot["quality"] == "EXACT" and lot["cost_per"] is not None:
                known_cost += take * lot["cost_per"]
                known_qty += take
            else:
                unknown_qty += take
            lot["qty"] -= take
            remaining -= take
            if lot["qty"] <= _EPS:
                queues[tk].pop(0)
        over_qty = remaining if _material_oversell(remaining, qty, sell_per) else 0.0

        known_proceeds = known_qty * sell_per
        unresolved_qty = unknown_qty + over_qty
        unresolved_p = unresolved_qty * sell_per

        if ty == year:
            known_gain += known_proceeds - known_cost
            known_proceeds_year += known_proceeds
            if unresolved_qty > _EPS:
                unresolved_proceeds += unresolved_p
                affected.add(tk)
                reason = "OVER_SELL" if over_qty > _EPS else "UNKNOWN_COST_LOT"
                issues.append(TaxIssue(tk, t.get("id"), t.get("date") or "",
                                       reason, round(unresolved_qty, 6), unresolved_p))
        if over_qty > _EPS:
            corrupt[tk] = True

    upper_gain = known_gain + unresolved_proceeds
    coverage = (known_proceeds_year / total_proceeds_year) if total_proceeds_year > _EPS else None

    if year_sells == 0 or not affected:
        status = STATUS_COMPLETE
    elif total_proceeds_year <= _EPS:
        # 매도금액 자체를 몰라 상한형도 못 만듦 → 추정 불가
        status = STATUS_UNAVAILABLE
    else:
        status = STATUS_PARTIAL

    return TaxEstimate(
        year=year, status=status,
        known_gain_krw=known_gain, upper_gain_krw=upper_gain,
        unresolved_proceeds_krw=unresolved_proceeds, coverage_ratio=coverage,
        year_sell_count=year_sells, affected_tickers=tuple(sorted(affected)),
        issues=issues)


def load_trades_for_tax(con=None) -> list[dict]:
    """trades 전체를 세금 추정 입력 형태로 로드."""
    from database import get_connection
    own = con is None
    if own:
        con = get_connection()
    try:
        rows = con.execute(
            "SELECT rowid, date, action, ticker, quantity, amount_krw, "
            "       trade_group_id, leg_type FROM trades").fetchall()
    finally:
        if own:
            con.close()
    return [{"id": r[0], "date": r[1], "action": r[2], "ticker": r[3],
             "quantity": r[4], "amount_krw": r[5], "trade_group_id": r[6],
             "leg_type": r[7]} for r in rows]
