"""CASH 거래원장을 포트폴리오·사용 가능 현금의 단일 권위로 판정한다.

브로커 현금 묶음은 과거 확인 이력과 원장 보정 감사에만 남긴다. 현재 운용 금액은
거래·배당·입출금·대사 조정이 모두 반영된 CASH 원장이며, 같은 금액을 포트폴리오
현금과 사용 가능 USD로 함께 쓴다. 자동 주문은 계속 꺼져 있고 실제 주문에는 별도
canonical plan과 사용자 승인이 필요하다.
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
    """원장 USD를 포트폴리오 현금과 사용 가능 현금의 같은 값으로 판정한다.

    기존 브로커 묶음과의 날짜·금액 차이는 ``reference_status``로 보존하되 현재
    현금을 차단하지 않는다. 음수·비수치 원장만 fail-closed 한다.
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
    ledger = finite_or_none(ledger_cash_usd)
    broker = finite_or_none(recon.get("cash_usd"))
    base = {
        "ready": False,
        "accounting_ready": False,
        "settlement_ready": False,
        "status": "INVALID_LEDGER",
        "label": "현금 원장 오류",
        "reason": "CASH 거래원장이 비어 있거나 유효한 0 이상 금액이 아닙니다.",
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
        "ledger_cash_usd": ledger,
        "available_cash_usd": None,
        "broker_cash_usd": broker,
        "latest_cash_event_date": event.get("date"),
        "latest_cash_event_at": event.get("created_at"),
        "reference_status": "REFERENCE_MISSING",
        "reference_reason": "과거 브로커 현금 참조 묶음이 없습니다.",
        "reference_difference_usd": None,
    }
    if ledger is None or ledger < 0:
        return base

    reference_status = "REFERENCE_MISSING"
    reference_reason = "과거 브로커 현금 참조 묶음이 없습니다."
    reference_difference = None
    port_date = _parse_date(portfolio_date)
    age = None
    if recon.get("found"):
        if not recon.get("valid"):
            reference_status = "REFERENCE_INVALID"
            reference_reason = "과거 브로커 현금 참조 묶음에 유효하지 않은 값이 있습니다."
        else:
            recon_date = _parse_date(recon.get("date"))
            if recon_date is None:
                reference_status = "REFERENCE_BAD_DATE"
                reference_reason = "과거 브로커 현금 참조일을 해석할 수 없습니다."
            elif port_date is not None and recon_date > port_date:
                reference_status = "REFERENCE_FUTURE_DATE"
                reference_reason = "과거 브로커 현금 참조일이 포트폴리오 기준일보다 미래입니다."
            else:
                age = business_days_between(recon_date, port_date) if port_date else None
                observed = _parse_timestamp(recon.get("observed_at"))
                event_at = _parse_timestamp(event.get("created_at"))
                event_after = bool(observed and event_at and event_at > observed)
                if (
                    not observed
                    and event.get("date")
                    and str(event.get("date")) > str(recon.get("date"))
                ):
                    event_after = True
                if event_after:
                    reference_status = "REFERENCE_BEFORE_LEDGER_EVENT"
                    reference_reason = "과거 브로커 참조 뒤 CASH 원장 사건이 기록됐습니다."
                elif broker is None:
                    reference_status = "REFERENCE_INVALID"
                    reference_reason = "과거 브로커 USD 참조값이 유효하지 않습니다."
                else:
                    reference_difference = float(broker) - float(ledger)
                    if abs(reference_difference) > tolerance:
                        reference_status = "REFERENCE_MISMATCH"
                        reference_reason = (
                            f"과거 브로커 참조와 현재 원장 차이는 "
                            f"${reference_difference:+,.2f}입니다."
                        )
                    elif not human_confirmed:
                        reference_status = "REFERENCE_MIGRATED"
                        reference_reason = "과거 값은 사용자 확인이 아닌 이관 참조입니다."
                    elif age is not None and age > max_age:
                        reference_status = "REFERENCE_OLD"
                        reference_reason = f"과거 사용자 확인 뒤 {age}영업일이 지났습니다."
                    else:
                        reference_status = "REFERENCE_MATCHED"
                        reference_reason = "과거 사용자 확인값과 현재 원장이 일치합니다."

    return {
        **base,
        "ready": True,
        "accounting_ready": True,
        "settlement_ready": True,
        "status": "LEDGER_AUTHORITY",
        "label": "사용 가능 현금·포트폴리오 일치",
        "reason": "CASH 거래원장 USD를 실제 사용 가능 현금이자 포트폴리오 현금으로 함께 사용합니다.",
        "available_cash_usd": float(ledger),
        "age_business_days": age,
        "audit_due": (
            reference_status != "REFERENCE_MATCHED"
            or (age is not None and age > audit_age)
        ),
        "reference_status": reference_status,
        "reference_reason": reference_reason,
        "reference_difference_usd": reference_difference,
    }
