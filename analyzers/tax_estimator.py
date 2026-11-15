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
from datetime import date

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
class TaxSaleDetail:
    """매도 1건의 표시용 계산 결과.

    원화 취득원가가 없더라도 분할 보정된 USD 평단이 있으면 달러 손익은 별도로
    보여준다. 원화 손익은 결코 USD 손익이나 원가0으로 추정하지 않는다.
    """
    trade_id: int | None
    date: str
    ticker: str
    quantity: float
    status: str
    realized_krw: float | None = None
    known_gain_krw: float = 0.0
    unresolved_proceeds_krw: float = 0.0
    realized_usd: float | None = None
    reason: str | None = None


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
    sale_details: list[TaxSaleDetail] = field(default_factory=list)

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

    queues: dict = {}        # ticker -> [{qty, cost_per, cost_per_usd, quality}]
    corrupt: dict = {}       # ticker -> bool
    known_gain = 0.0
    unresolved_proceeds = 0.0
    total_proceeds_year = 0.0
    known_proceeds_year = 0.0
    year_sells = 0
    affected: set = set()
    issues: list = []
    sale_details: list[TaxSaleDetail] = []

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
                if cp.get("quantity") and float(cp["quantity"]) > 0:
                    cp_qty = float(cp["quantity"])
                    cp_cost_krw = cp.get("cost_krw")
                    queues[tk].append({
                        "qty": cp_qty,
                        "cost_per": (
                            float(cp_cost_krw) / cp_qty
                            if cp_cost_krw not in (None, "") else None
                        ),
                        "cost_per_usd": (
                            float(cp["cost_usd"])
                            if cp.get("cost_usd") not in (None, "") else None
                        ),
                        "quality": "EXACT" if cp_cost_krw not in (None, "") else "UNKNOWN",
                    })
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
            try:
                from broker_native_costs import economic_price
                cost_per_usd = economic_price(t) if t.get("price") not in (None, "") else None
            except (TypeError, ValueError):
                cost_per_usd = None
            queues.setdefault(tk, []).append(
                {"qty": qty, "cost_per": cost_per, "cost_per_usd": cost_per_usd,
                 "quality": quality})
            continue

        # ── SELL ──
        amt = t.get("amount_krw")
        proceeds = float(amt) if (amt not in (None, "") and float(amt) > 0) else None
        sell_per = (proceeds / qty) if proceeds else None
        try:
            from broker_native_costs import economic_price
            sell_per_usd = economic_price(t) if t.get("price") not in (None, "") else None
        except (TypeError, ValueError):
            sell_per_usd = None
        if ty == year:
            year_sells += 1
            total_proceeds_year += proceeds or 0.0

        if proceeds is None:                 # 매도대금 불명 → 미래 무오염
            usd_cost, usd_qty, remaining_usd = 0.0, 0.0, qty
            for lot in queues.get(tk, []):
                take = min(remaining_usd, lot['qty'])
                if lot.get('cost_per_usd') is not None:
                    usd_cost += take * float(lot['cost_per_usd']); usd_qty += take
                remaining_usd -= take
                if remaining_usd <= _EPS:
                    break
            usd_known = (not corrupt.get(tk) and sell_per_usd is not None
                         and remaining_usd <= _EPS and abs(usd_qty-qty) <= _EPS)
            _consume(tk, qty)
            if ty == year:
                affected.add(tk)
                issues.append(TaxIssue(tk, t.get("id"), t.get("date") or "",
                                       "MISSING_SELL_AMOUNT", qty, None))
                sale_details.append(TaxSaleDetail(
                    trade_id=t.get("id"), date=t.get("date") or "", ticker=tk,
                    quantity=qty, status="UNAVAILABLE", reason="MISSING_SELL_AMOUNT",
                    realized_usd=qty*sell_per_usd-usd_cost if usd_known else None,
                ))
            continue

        if corrupt.get(tk):                  # 오염 종목 → 전체 매도 불확실(carry-forward)
            over = _consume(tk, qty)
            if ty == year:
                unresolved_proceeds += proceeds
                affected.add(tk)
                issues.append(TaxIssue(tk, t.get("id"), t.get("date") or "",
                                       "UNVERIFIED_AFTER_OVERSELL", qty, proceeds))
                sale_details.append(TaxSaleDetail(
                    trade_id=t.get("id"), date=t.get("date") or "", ticker=tk,
                    quantity=qty, status="UNRESOLVED",
                    unresolved_proceeds_krw=proceeds,
                    reason="UNVERIFIED_AFTER_OVERSELL",
                ))
            if _material_oversell(over, qty, sell_per):
                corrupt[tk] = True
            continue

        # 정상 FIFO — 조각 분할
        remaining = qty
        known_cost = 0.0
        known_qty = 0.0
        unknown_qty = 0.0
        usd_cost = 0.0
        usd_known_qty = 0.0
        while remaining > _EPS and queues.get(tk):
            lot = queues[tk][0]
            take = min(remaining, lot["qty"])
            if lot["quality"] == "EXACT" and lot["cost_per"] is not None:
                known_cost += take * lot["cost_per"]
                known_qty += take
            else:
                unknown_qty += take
            if lot.get("cost_per_usd") is not None:
                usd_cost += take * float(lot["cost_per_usd"])
                usd_known_qty += take
            lot["qty"] -= take
            remaining -= take
            if lot["qty"] <= _EPS:
                queues[tk].pop(0)
        over_qty = remaining if _material_oversell(remaining, qty, sell_per) else 0.0

        known_proceeds = known_qty * sell_per
        unresolved_qty = unknown_qty + over_qty
        unresolved_p = unresolved_qty * sell_per

        if ty == year:
            sale_known_gain = known_proceeds - known_cost
            known_gain += sale_known_gain
            known_proceeds_year += known_proceeds
            reason = None
            if unresolved_qty > _EPS:
                unresolved_proceeds += unresolved_p
                affected.add(tk)
                reason = "OVER_SELL" if over_qty > _EPS else "UNKNOWN_COST_LOT"
                issues.append(TaxIssue(tk, t.get("id"), t.get("date") or "",
                                       reason, round(unresolved_qty, 6), unresolved_p))
            usd_complete = (
                sell_per_usd is not None
                and over_qty <= _EPS
                and abs(usd_known_qty - qty) <= _EPS
            )
            sale_details.append(TaxSaleDetail(
                trade_id=t.get("id"), date=t.get("date") or "", ticker=tk,
                quantity=qty,
                status="COMPLETE" if unresolved_qty <= _EPS else "KRW_COST_REQUIRED",
                realized_krw=(sale_known_gain if unresolved_qty <= _EPS else None),
                known_gain_krw=sale_known_gain,
                unresolved_proceeds_krw=unresolved_p,
                realized_usd=((qty * sell_per_usd) - usd_cost if usd_complete else None),
                reason=reason,
            ))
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
        issues=issues, sale_details=sale_details)


def load_trades_for_tax(con=None) -> list[dict]:
    """trades 전체를 세금 추정 입력 형태로 로드."""
    from database import get_connection
    own = con is None
    if own:
        con = get_connection()
    try:
        rows = con.execute(
            "SELECT rowid, date, action, ticker, quantity, price, amount_krw, "
            "       trade_group_id, leg_type FROM trades").fetchall()
        from broker_native_costs import enrich
        return enrich(con, [{"id": r[0], "date": r[1], "action": r[2], "ticker": r[3],
                             "quantity": r[4], "price": r[5], "amount_krw": r[6],
                             "trade_group_id": r[7], "leg_type": r[8]} for r in rows])
    finally:
        if own:
            con.close()


def load_tax_estimate(year: int, con=None) -> TaxEstimate:
    """거래와 기업행동 기준점을 같은 DB 시점에서 읽어 단일 추정을 만든다."""
    from database import get_connection
    from analyzers.position_checkpoint import load_checkpoints

    own = con is None
    if own:
        con = get_connection()
    try:
        trades = load_trades_for_tax(con=con)
        checkpoints = load_checkpoints(con=con)
        return build_tax_estimate(year, trades, checkpoints=checkpoints)
    finally:
        if own:
            con.close()


def preview_hypothetical_sale(
    *,
    ticker: str,
    quantity: float,
    price_usd: float,
    fx_rate: float,
    trade_date: str | None = None,
    con=None,
) -> dict:
    """현재 FIFO 원장에 가상 매도 한 건을 더해 매도별 손익·세금을 미리 본다.

    실제 체결·DB 쓰기는 전혀 하지 않는다. 원화 매도대금은 질문 시점 환율을 쓴
    조건부 추정이며 증권사 양도소득 자료가 최종 권위다.
    """
    from config import TAX_DEDUCTION, TAX_RATE
    from database import get_connection
    from analyzers.position_checkpoint import load_checkpoints

    tk = str(ticker or "").upper()
    qty = float(quantity or 0.0)
    px = float(price_usd or 0.0)
    fx = float(fx_rate or 0.0)
    as_of = str(trade_date or date.today().isoformat())[:10]
    if not tk or qty <= _EPS or px <= 0 or fx <= 0:
        return {
            "status": "UNAVAILABLE",
            "reason": "유효한 종목·수량·가격·환율 필요",
        }
    own = con is None
    if own:
        con = get_connection()
    try:
        trades = load_trades_for_tax(con=con)
        checkpoints = load_checkpoints(con=con)
    finally:
        if own:
            con.close()
    year = int(as_of[:4])
    before = build_tax_estimate(year, trades, checkpoints=checkpoints)
    synthetic_id = max(
        (int(row.get("id") or 0) for row in trades), default=0) + 1
    proceeds_krw = qty * px * fx
    hypothetical = {
        "id": synthetic_id,
        "date": as_of,
        "action": "SELL",
        "ticker": tk,
        "quantity": qty,
        "price": px,
        "amount_krw": proceeds_krw,
        "trade_group_id": "ASK_HYPOTHETICAL_NOT_SAVED",
        "leg_type": "ASSET",
    }
    after = build_tax_estimate(
        year, [*trades, hypothetical], checkpoints=checkpoints)
    sale = next(
        (item for item in after.sale_details if item.trade_id == synthetic_id), None)
    if sale is None:
        return {
            "status": "UNAVAILABLE",
            "reason": "가상 매도 FIFO 상세를 만들지 못함",
        }
    exact_annual = before.status == STATUS_COMPLETE and after.status == STATUS_COMPLETE
    incremental_tax = None
    if exact_annual:
        before_tax = max(0.0, before.known_gain_krw - float(TAX_DEDUCTION)) * float(TAX_RATE)
        after_tax = max(0.0, after.known_gain_krw - float(TAX_DEDUCTION)) * float(TAX_RATE)
        incremental_tax = after_tax - before_tax
    return {
        "status": sale.status,
        "reason": sale.reason,
        "ticker": tk,
        "quantity": round(qty, 6),
        "trade_date": as_of,
        "price_usd": round(px, 4),
        "fx_rate_assumption": round(fx, 4),
        "gross_proceeds_usd": round(qty * px, 2),
        "gross_proceeds_krw": round(proceeds_krw),
        "realized_gain_usd": (
            round(sale.realized_usd, 2) if sale.realized_usd is not None else None),
        "realized_gain_krw": (
            round(sale.realized_krw) if sale.realized_krw is not None else None),
        "known_gain_krw": round(sale.known_gain_krw),
        "unresolved_proceeds_krw": round(sale.unresolved_proceeds_krw),
        "annual_estimate_before_status": before.status,
        "annual_estimate_after_status": after.status,
        "estimated_incremental_tax_krw": (
            round(incremental_tax) if incremental_tax is not None else None),
        "tax_rate": float(TAX_RATE),
        "deduction_krw": float(TAX_DEDUCTION),
        "authority": "INTERNAL_ESTIMATE_BROKER_FINAL",
        "saved": False,
    }
