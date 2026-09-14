"""ASK confirmation vocabulary and per-question calculator input boundary."""
from __future__ import annotations

import hashlib
import math


CONFIRMATION_KINDS = {"M1_TRANSITION", "FUNDING_SHORTFALL", "DEEP_BUY_SCENARIO"}
CALCULATOR_CHOICES = {
    "M1_TRANSITION": "전략 전환·필요 자금 (M1)",
    "DEEP_BUY_SCENARIO": "하락 시나리오 (딥바이)",
}
CASH_CHOICES = {"EXCLUDE": "사용하지 않음", "INCLUDE": "사용 가능 원장 현금 포함"}
SCENARIO_CHOICES = {"UNCONFIRMED": "미확인 · 가정하지 않음", "ASSUMED": "이번 모의계산에서만 가정"}
SCENARIO_FIELDS = {
    "scout_executed": "선발대 체결",
    "sma20_confirmed": "20일선 안착 조건 충족",
    "sma60_confirmed": "60일선 회복 조건 충족",
}


def question_hash(question: str) -> str:
    return hashlib.sha256(question.encode("utf-8")).hexdigest()


def confirmation_summary(intent: dict) -> str:
    evidence = intent.get("input_confirmation") or {}
    if not evidence:
        return ""
    parts = [f"확인한 계산 입력: 추가 자금 {evidence['amount_krw']:,}원"]
    if "cash_choice" in evidence:
        parts.append(CASH_CHOICES[evidence["cash_choice"]])
    else:
        mdd = evidence.get("qqq_mdd_pct")
        parts.append(f"QQQ 낙폭 {mdd:g}%" if mdd is not None else "현재 관측 낙폭")
        parts.extend(f"{label}: {SCENARIO_CHOICES[evidence[field]]}"
                     for field, label in SCENARIO_FIELDS.items())
    return " · ".join(parts) + " · 실제 거래·주문 승인 아님"


def confirm_calculator_inputs(intent: dict, question: str, values: dict) -> dict:
    """Only explicitly submitted structured values may enter these ASK plans."""
    if intent.get("kind") not in CONFIRMATION_KINDS:
        raise ValueError("unsupported confirmation kind")
    if values.get("question_hash") != question_hash(question):
        raise ValueError("confirmation belongs to another question")
    amount = values.get("amount_krw")
    if type(amount) is not int or amount < 0:
        raise ValueError("capital must be a non-negative integer")
    confirmed = dict(intent)
    # Do not inherit natural-language/session confirmations for a new turn.
    confirmed.update({key: False for key in SCENARIO_FIELDS})
    confirmed.update(amount_krw=amount, include_settled_cash=False)
    evidence = {"question_hash": values["question_hash"], "amount_krw": amount}
    if intent["kind"] == "DEEP_BUY_SCENARIO":
        mdd = values.get("qqq_mdd_pct")
        if mdd is not None and (type(mdd) not in (int, float)
                or not math.isfinite(mdd) or not -100 <= mdd <= 0):
            raise ValueError("scenario MDD must be between -100 and 0")
        confirmed.update(qqq_mdd_pct=mdd, available_capital_krw=amount)
        evidence["qqq_mdd_pct"] = mdd
        for field in SCENARIO_FIELDS:
            choice = values.get(field)
            if choice not in SCENARIO_CHOICES:
                raise ValueError(f"unknown scenario choice: {field}")
            confirmed[field] = choice == "ASSUMED"
            evidence[field] = choice
    else:
        choice = values.get("cash_choice")
        if choice not in CASH_CHOICES:
            raise ValueError("unknown cash choice")
        confirmed.update(include_settled_cash=choice == "INCLUDE", new_capital_krw=amount)
        evidence["cash_choice"] = choice
    confirmed["input_confirmation"] = {
        "schema_version": "chronos.ask_confirmation.v1",
        "authority": "CALCULATION_ONLY_NOT_TRADE_APPROVAL",
        **evidence,
    }
    return confirmed
