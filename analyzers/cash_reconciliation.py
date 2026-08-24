"""CASH 원장 회계와 브로커 결제가능액 증명의 분리 판정.

가격만 갱신된 권위 포트폴리오 스냅샷은 현금 잔고를 바꾸지 않는다. 따라서
포트폴리오 날짜의 기계적 동일성 대신 마지막 브로커 확인 뒤 CASH 원장 사건과
원장 잔고 일치를 본다. 단순 시간 경과는 원장 회계를 막지 않지만, 실제 주문에
결제가능 현금을 쓰려면 제한된 영업일 안의 사용자 확인이 필요하다.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Mapping

from config import CASH_RECONCILIATION_POLICY, US_MARKET_HOLIDAYS
from numeric_utils import finite_or_none


def _parse_date(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _parse_timestamp(value) -> datetime | None:
    if value in (None, ""):
        return None
    text = str(value).strip().replace("T", " ")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def business_days_between(start, end) -> int | None:
    """start 다음 날부터 end까지의 미국 영업일 수. 역방향은 ``None``."""
    d0, d1 = _parse_date(start), _parse_date(end)
    if d0 is None or d1 is None or d1 < d0:
        return None
    holidays = set(US_MARKET_HOLIDAYS)
    count = 0
    cursor = d0
    while cursor < d1:
        cursor += timedelta(days=1)
        if cursor.weekday() < 5 and cursor.isoformat() not in holidays:
            count += 1
    return count


def evaluate_cash_reconciliation(
    reconciliation: Mapping | None,
    *,
    portfolio_date: str | None,
    ledger_cash_usd,
    latest_cash_event: Mapping | None = None,
    max_age_business_days: int | None = None,
    tolerance_usd: float | None = None,
) -> dict:
    """원장 회계와 주문용 결제가능액의 준비 상태를 따로 판정한다.

    ``observed_at`` 이후 CASH 거래가 하나라도 기록되면 날짜가 같아도 무효다.
    반대로 CASH 사건이 없으면 가격 스냅샷만 새로 생겼다는 이유로 재입력을
    요구하지 않는다. 사용자 확인은 최대 5영업일까지 주문 재원 증명으로 쓰고,
    그 뒤에도 사건과 불일치가 없으면 원장 회계는 계속 유효하다.
    """
    recon = dict(reconciliation or {})
    event = dict(latest_cash_event or {})
    max_age = int(
        CASH_RECONCILIATION_POLICY["carry_forward_max_business_days"]
        if max_age_business_days is None else max_age_business_days
    )
    tolerance = float(
        CASH_RECONCILIATION_POLICY["ledger_tolerance_usd"]
        if tolerance_usd is None else tolerance_usd
    )
    audit_age = int(CASH_RECONCILIATION_POLICY["audit_reminder_business_days"])
    source = str(recon.get("confirmation_source") or "").strip().upper()
    if not source:
        source = (
            "MIGRATED_REFERENCE"
            if "migration" in str(recon.get("memo") or "").casefold()
            else "USER_CONFIRMED_LEGACY"
        )
    human_confirmed = bool(
        recon.get("human_confirmed", source.startswith("USER_CONFIRMED")))
    base = {
        "ready": False,
        "accounting_ready": False,
        "settlement_ready": False,
        "status": "MISSING",
        "label": "현금 대사 필요",
        "reason": "완전한 브로커 현금 대사 묶음이 없습니다.",
        "portfolio_date": portfolio_date,
        "reconciliation_date": recon.get("date"),
        "observed_at": recon.get("observed_at"),
        "age_business_days": None,
        "max_age_business_days": max_age,
        "audit_reminder_business_days": audit_age,
        "audit_due": False,
        "carried_forward": False,
        "confirmation_source": source,
        "human_confirmed": human_confirmed,
        "ledger_cash_usd": finite_or_none(ledger_cash_usd),
        "broker_cash_usd": finite_or_none(recon.get("cash_usd")),
        "latest_cash_event_date": event.get("date"),
        "latest_cash_event_at": event.get("created_at"),
    }
    if not recon.get("found"):
        return base
    if not recon.get("valid"):
        return {**base, "status": "INVALID", "label": "현금 값 오류",
                "reason": "브로커 현금 3개 값 중 유효하지 않은 값이 있습니다."}

    recon_date = _parse_date(recon.get("date"))
    port_date = _parse_date(portfolio_date)
    if recon_date is None or port_date is None:
        return {**base, "status": "BAD_DATE", "label": "기준일 오류",
                "reason": "현금 대사 또는 포트폴리오 기준일을 해석할 수 없습니다."}
    if recon_date > port_date:
        return {**base, "status": "FUTURE_DATE", "label": "기준일 확인 필요",
                "reason": "현금 대사 기준일이 권위 포트폴리오 기준일보다 미래입니다."}

    age = business_days_between(recon_date, port_date)
    base["age_business_days"] = age
    observed = _parse_timestamp(recon.get("observed_at"))
    event_at = _parse_timestamp(event.get("created_at"))
    event_after = bool(observed and event_at and event_at > observed)
    if not observed and event.get("date") and str(event.get("date")) > str(recon.get("date")):
        event_after = True
    if event_after:
        return {
            **base,
            "status": "CASH_EVENT_AFTER_RECONCILIATION",
            "label": "현금 변동 후 재확인 필요",
            "reason": "마지막 브로커 확인 뒤 입출금·배당·환전 또는 매매 현금 행이 기록됐습니다.",
        }

    ledger = finite_or_none(ledger_cash_usd)
    broker = finite_or_none(recon.get("cash_usd"))
    if ledger is None or broker is None or abs(float(ledger) - float(broker)) > tolerance:
        diff = None if ledger is None or broker is None else float(broker) - float(ledger)
        return {
            **base,
            "status": "LEDGER_MISMATCH",
            "label": "원장과 브로커 불일치",
            "reason": (
                "거래원장 USD와 브로커 USD가 허용 오차를 벗어났습니다."
                if diff is None else f"브로커-원장 차이 ${diff:+,.2f}를 확인해야 합니다."
            ),
        }
    if not human_confirmed:
        return {
            **base,
            "accounting_ready": True,
            "status": "MIGRATED_REFERENCE",
            "label": "원장 정상·주문 전 확인",
            "reason": "이 값은 이관 참조값이라 실제 주문의 결제가능액 증명으로 사용하지 않습니다.",
            "carried_forward": recon_date != port_date,
            "audit_due": True,
        }
    if age is None or age > max_age:
        return {
            **base,
            "accounting_ready": True,
            "status": "SETTLEMENT_CONFIRMATION_STALE",
            "label": "원장 정상·주문 전 확인",
            "reason": (
                f"원장은 일치하지만 브로커 확인 후 {age if age is not None else '?'}영업일이 지나 "
                "기존 현금을 실제 주문에 쓸 때만 다시 확인합니다."
            ),
            "carried_forward": True,
            "audit_due": age is None or age > audit_age,
        }

    exact = recon_date == port_date
    status = "EXACT" if exact else "CARRIED_FORWARD"
    label = "최신 기준일 확인" if exact else "변동 없음·안전 이월"
    reason = (
        "브로커 현금과 거래원장이 현재 포트폴리오 기준일에 일치합니다."
        if exact else
        f"마지막 확인 뒤 현금 사건이 없고 원장이 일치해 {age}영업일째 값을 이월합니다."
    )
    return {
        **base,
        "ready": True,
        "accounting_ready": True,
        "settlement_ready": True,
        "status": status,
        "label": label,
        "reason": reason,
        "carried_forward": not exact,
        "audit_due": age is not None and age > audit_age,
    }
