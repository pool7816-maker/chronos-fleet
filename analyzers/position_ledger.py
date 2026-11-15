# ══════════════════════════════════════════════════════════════════════
# analyzers/position_ledger.py — Phase B FIFO 포지션 원장 (v2026.06.17)
#
# 거래를 시간순(date ASC, id ASC)으로 처리해 티커별 보유수량·평단·실현손익을
# **FIFO**(선입선출)로 산출한다. 기존 모듈별 불일치(portfolio_state 단순평균 vs
# regime 수량가중, 전량청산 후 원가 미초기화)를 단일 진실로 통일하고, §양도차익
# 세금계산과 같은 lot 결과를 공유한다. 순수 함수 — DB/외부 API 무관(pytest 가능).
# ══════════════════════════════════════════════════════════════════════

from __future__ import annotations

import math
from dataclasses import dataclass, field

_EPS = 1e-9


def _finite_pos(x) -> bool:
    """유한 + 양수 여부(NaN/inf/≤0 차단)."""
    try:
        return math.isfinite(x) and x > 0
    except (TypeError, ValueError):
        return False


@dataclass
class Lot:
    quantity: float
    price_usd: float
    trade_date: str = ""
    trade_id: int | None = None
    price_krw: float | None = None      # F-2a: 단위당 원화 원가(KRW lot — 양도세 정합)


@dataclass
class RealizedEvent:
    """매도 1건의 실현손익(FIFO). realized_krw 는 매수·매도 양쪽 원화 정보가 있을 때만."""
    date: str
    ticker: str
    quantity: float
    realized_usd: float
    realized_krw: float | None = None


@dataclass
class Position:
    ticker: str
    quantity: float = 0.0
    remaining_cost_usd: float = 0.0     # 잔여 보유분 원가 합 (USD)
    realized_gain_usd: float = 0.0      # 누적 실현 손익 (FIFO, USD)
    realized_gain_krw: float = 0.0      # 누적 실현 손익 (FIFO, KRW) — F-2a
    lots: list = field(default_factory=list)

    @property
    def avg_cost_usd(self) -> float | None:
        """잔여 보유분 평단 (USD). 보유 0 이면 None — 전량청산 후 원가 미초기화 버그 차단."""
        return self.remaining_cost_usd / self.quantity if self.quantity > _EPS else None


@dataclass
class LedgerResult:
    positions: dict          # {ticker: Position}  (CASH 제외)
    errors: list             # [{ticker, reason, ...}] — over_sell/invalid 등
    cash_qty: float = 0.0    # CASH 순증감(현금 원장 — 별도)
    realized_events: list = field(default_factory=list)   # F-2a: 매도별 실현손익
    tax_complete: bool = True   # 모든 매도가 KRW 원가까지 추적됨(양도세 산출 가능)

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def tax_available(self) -> bool:
        """세금(양도세) 산출 가능 — 오류 없음 ∧ 모든 매도 KRW 원가 추적."""
        return self.ok and self.tax_complete

    def held(self) -> dict:
        """보유 중(수량>0) 티커만 {ticker: Position}."""
        return {tk: p for tk, p in self.positions.items() if p.quantity > _EPS}

    def realized_krw_by_year(self) -> dict:
        """연도별 실현손익(KRW) 합계 {year:int -> krw:float} — KRW 미추적 매도는 0 취급."""
        out: dict = {}
        for ev in self.realized_events:
            try:
                y = int(str(ev.date)[:4])
            except (ValueError, TypeError):
                continue
            out[y] = out.get(y, 0.0) + (ev.realized_krw or 0.0)
        return out


def _sort_key(t: dict):
    return (t.get("date") or "", t.get("id") if t.get("id") is not None else 0)


def build_positions(trades: list[dict], as_of_date: str | None = None,
                    checkpoints: dict | None = None) -> LedgerResult:
    """trades: [{date, action, ticker, quantity, price, amount_krw?, id?}] → LedgerResult.

    규칙: ① date ASC, id ASC ② BUY=lot 추가 ③ SELL=오래된 lot부터 차감(실현손익
    USD+KRW) ④ 전량 청산 시 lot·원가 완전 제거 ⑤ 재매수는 새 lot 만으로 평단
    ⑥ 보유량 초과 SELL=errors ⑦ CASH 는 현금 원장(cash_qty) 분리.
    F-2a 입력검증: BUY/SELL 만 허용, 양수 finite 수량/가격, CASH 잘못된 action 도 errors
    (무음 skip 폐기). amount_krw 가 있으면 KRW lot·RealizedEvent 까지 추적(양도세 정합).
    P2 checkpoints(보유 보정): {ticker: [{as_of_date, quantity, cost_usd, cost_krw}, ...]} —
    그 날짜에 종목 FIFO 를 **리셋**하고 (수량, cost_usd) 시작 로트 주입. 체크포인트 이전
    over_sell 은 superseded → 억제(증권사 기준 보유가 진실).
    """
    checkpoints = checkpoints or {}
    # 이벤트 스트림: 거래 + 체크포인트 리셋(같은 날 체크포인트 먼저)
    events = []
    for t in trades:
        d = t.get("date") or ""
        if as_of_date is None or d <= as_of_date:
            events.append((d, 1, (t.get("id") if t.get("id") is not None else 0), "trade", t))
    cp_dates: dict = {}
    for _tk, _cps in checkpoints.items():
        for _cp in _cps:
            d = _cp.get("as_of_date") or ""
            if as_of_date is None or d <= as_of_date:
                events.append((d, 0, 0, "checkpoint", (_tk, _cp)))
                if d > cp_dates.get(_tk, ""):
                    cp_dates[_tk] = d
    events.sort(key=lambda e: (e[0], e[1], e[2]))

    positions: dict = {}
    errors: list = []
    realized_events: list = []
    cash_qty = 0.0
    tax_complete = True

    def _err(tk, reason, t, **extra):
        errors.append({"ticker": tk, "reason": reason, "date": t.get("date"), **extra})

    for _d, _ord, _id, _kind, _payload in events:
        if _kind == "checkpoint":
            _ctk, _cp = _payload
            p = positions.setdefault(_ctk, Position(ticker=_ctk))
            p.lots = []                          # 리셋(이전 누락/over_sell 폐기)
            cq = float(_cp.get("quantity") or 0)
            _cu = _cp.get("cost_usd")
            _ck = _cp.get("cost_krw")
            cpx_usd = float(_cu) if _cu not in (None, "") else 0.0
            cpx_krw = (float(_ck) / cq) if (_ck not in (None, "") and cq > _EPS) else None
            if cq > _EPS:
                p.lots = [Lot(cq, cpx_usd, _d, None, cpx_krw)]
                p.quantity = cq
                p.remaining_cost_usd = cq * cpx_usd
            else:
                p.quantity = 0.0
                p.remaining_cost_usd = 0.0
            continue

        t = _payload
        tk = t.get("ticker")
        act = (t.get("action") or "").upper()
        amt_krw = t.get("amount_krw")
        try:
            qty = float(t.get("quantity") or 0)
            price = float(t.get("price") or 0)
        except (TypeError, ValueError):
            _err(tk, "invalid_number", t); continue

        if act not in ("BUY", "SELL"):
            _err(tk, "invalid_action", t, action=t.get("action")); continue
        if not _finite_pos(qty):
            _err(tk, "invalid_quantity", t, quantity=t.get("quantity")); continue

        if tk == "CASH":
            cash_qty += qty if act == "BUY" else -qty
            continue

        if not _finite_pos(price):
            _err(tk, "invalid_price", t, price=t.get("price")); continue

        if 'fees_usd' in t:
            from broker_native_costs import economic_price
            try:
                price = economic_price(t)
            except ValueError:
                _err(tk, "invalid_execution_cost", t); continue

        # 단위당 원화 원가(양도세) — amount_krw 가 있을 때만. 없으면 KRW 추적 불가.
        price_krw = (float(amt_krw) / qty) if (amt_krw not in (None, "") and qty > _EPS) else None

        p = positions.setdefault(tk, Position(ticker=tk))
        if act == "BUY":
            p.lots.append(Lot(qty, price, t.get("date") or "", t.get("id"), price_krw))
            p.quantity += qty
            p.remaining_cost_usd += qty * price
        else:  # SELL
            remaining = qty
            ev_usd = 0.0
            ev_krw = 0.0
            ev_krw_ok = price_krw is not None     # 매도측 원화 정보
            while remaining > _EPS and p.lots:
                lot = p.lots[0]
                take = min(remaining, lot.quantity)
                p.realized_gain_usd += take * (price - lot.price_usd)
                ev_usd += take * (price - lot.price_usd)
                if ev_krw_ok and lot.price_krw is not None:
                    g = take * (price_krw - lot.price_krw)
                    p.realized_gain_krw += g
                    ev_krw += g
                else:
                    ev_krw_ok = False             # 매수 lot 에 원화 없음 → KRW 불완전
                p.remaining_cost_usd -= take * lot.price_usd
                p.quantity -= take
                lot.quantity -= take
                remaining -= take
                if lot.quantity <= _EPS:
                    p.lots.pop(0)
            sold = qty - remaining
            if sold > _EPS:
                if not ev_krw_ok:
                    tax_complete = False          # 이 매도는 KRW 양도세 산출 불가
                realized_events.append(RealizedEvent(
                    date=t.get("date") or "", ticker=tk, quantity=round(sold, 6),
                    realized_usd=ev_usd, realized_krw=(ev_krw if ev_krw_ok else None)))
            if remaining > _EPS:
                # S3: 오프닝 SELL 의 trade_id 포함 → ledger_exception 승인 키
                _err(tk, "over_sell", t, excess_qty=round(remaining, 6),
                     trade_id=t.get("id"))

    # 전량 청산(수량≈0) 정리 — 잔여 원가/lot 0 (재매수 시 새 lot 만 반영)
    for p in positions.values():
        if p.quantity <= _EPS:
            p.quantity = 0.0
            p.remaining_cost_usd = 0.0
            p.lots = []

    # P2: 체크포인트 이전 over_sell 은 증권사 기준 보유로 superseded → 억제
    if cp_dates:
        errors = [e for e in errors
                  if not (e.get("reason") == "over_sell"
                          and cp_dates.get(e.get("ticker"))
                          and (e.get("date") or "") < cp_dates[e["ticker"]])]

    return LedgerResult(positions=positions, errors=errors, cash_qty=cash_qty,
                        realized_events=realized_events, tax_complete=tax_complete)
