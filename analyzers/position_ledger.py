# ══════════════════════════════════════════════════════════════════════
# analyzers/position_ledger.py — Phase B FIFO 포지션 원장 (v2026.06.17)
#
# 거래를 시간순(date ASC, id ASC)으로 처리해 티커별 보유수량·평단·실현손익을
# **FIFO**(선입선출)로 산출한다. 기존 모듈별 불일치(portfolio_state 단순평균 vs
# regime 수량가중, 전량청산 후 원가 미초기화)를 단일 진실로 통일하고, §양도차익
# 세금계산과 같은 lot 결과를 공유한다. 순수 함수 — DB/외부 API 무관(pytest 가능).
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

from dataclasses import dataclass, field

_EPS = 1e-9


@dataclass
class Lot:
    quantity: float
    price_usd: float
    trade_date: str = ""
    trade_id: int | None = None


@dataclass
class Position:
    ticker: str
    quantity: float = 0.0
    remaining_cost_usd: float = 0.0     # 잔여 보유분 원가 합 (USD)
    realized_gain_usd: float = 0.0      # 누적 실현 손익 (FIFO, USD)
    lots: list = field(default_factory=list)

    @property
    def avg_cost_usd(self) -> float | None:
        """잔여 보유분 평단 (USD). 보유 0 이면 None — 전량청산 후 원가 미초기화 버그 차단."""
        return self.remaining_cost_usd / self.quantity if self.quantity > _EPS else None


@dataclass
class LedgerResult:
    positions: dict          # {ticker: Position}  (CASH 제외)
    errors: list             # [{ticker, reason, ...}] — over_sell 등
    cash_qty: float = 0.0    # CASH 순증감(현금 원장 — 별도)

    @property
    def ok(self) -> bool:
        return not self.errors

    def held(self) -> dict:
        """보유 중(수량>0) 티커만 {ticker: Position}."""
        return {tk: p for tk, p in self.positions.items() if p.quantity > _EPS}


def _sort_key(t: dict):
    return (t.get("date") or "", t.get("id") if t.get("id") is not None else 0)


def build_positions(trades: list[dict], as_of_date: str | None = None) -> LedgerResult:
    """trades: [{date, action, ticker, quantity, price, id?}] → LedgerResult.

    규칙: ① date ASC, id ASC ② BUY=lot 추가 ③ SELL=오래된 lot부터 차감(실현손익)
    ④ 전량 청산 시 lot·원가 완전 제거 ⑤ 재매수는 새 lot 만으로 평단 ⑥ 보유량 초과
    SELL=errors 기록(보유분까지만 차감, 음수 방지) ⑦ CASH 는 현금 원장(cash_qty)으로 분리.
    """
    rows = sorted(
        [t for t in trades
         if as_of_date is None or (t.get("date") or "") <= as_of_date],
        key=_sort_key,
    )
    positions: dict = {}
    errors: list = []
    cash_qty = 0.0

    for t in rows:
        tk = t.get("ticker")
        act = (t.get("action") or "").upper()
        qty = float(t.get("quantity") or 0)
        price = float(t.get("price") or 0)
        if qty <= 0:
            continue
        if tk == "CASH":
            cash_qty += qty if act == "BUY" else -qty
            continue

        p = positions.setdefault(tk, Position(ticker=tk))
        if act == "BUY":
            p.lots.append(Lot(qty, price, t.get("date") or "", t.get("id")))
            p.quantity += qty
            p.remaining_cost_usd += qty * price
        elif act == "SELL":
            remaining = qty
            while remaining > _EPS and p.lots:
                lot = p.lots[0]
                take = min(remaining, lot.quantity)
                p.realized_gain_usd += take * (price - lot.price_usd)
                p.remaining_cost_usd -= take * lot.price_usd
                p.quantity -= take
                lot.quantity -= take
                remaining -= take
                if lot.quantity <= _EPS:
                    p.lots.pop(0)
            if remaining > _EPS:
                errors.append({"ticker": tk, "reason": "over_sell",
                               "excess_qty": round(remaining, 6),
                               "date": t.get("date")})

    # 전량 청산(수량≈0) 정리 — 잔여 원가/lot 0 (재매수 시 새 lot 만 반영)
    for p in positions.values():
        if p.quantity <= _EPS:
            p.quantity = 0.0
            p.remaining_cost_usd = 0.0
            p.lots = []

    return LedgerResult(positions=positions, errors=errors, cash_qty=cash_qty)
