"""명시적 원장 변경 뒤 포트폴리오·정책 파생값을 네트워크 없이 동기화한다.

거래와 대사 저장은 권위 원장이고, 포트폴리오·전환안은 파생 스냅샷이다.
파생 갱신이 실패해도 원 거래를 되돌리지 않지만, 성공으로 위장하지 않고
``partial``을 반환해 화면·ASK가 보류 사유를 표시하게 한다.
"""

from __future__ import annotations

from typing import Mapping

from analyzers.cash_accounting import refresh_latest_strategy_portfolio_policy
from analyzers.portfolio_state import refresh_portfolio_after_ledger_change
from database import save_available_cash_balance


def synchronize_policy_dependents() -> dict:
    """포트폴리오를 바꾸지 않는 정책 입력 변경 후 전환안만 갱신한다."""
    try:
        policy = refresh_latest_strategy_portfolio_policy()
    except Exception as exc:
        policy = {
            "updated": False,
            "reason": "POLICY_REFRESH_FAILED",
            "error": str(exc),
        }
    return {
        "status": "complete" if policy.get("updated") else "partial",
        "policy": policy,
        "reason": (
            "POLICY_REFRESHED"
            if policy.get("updated")
            else str(policy.get("reason") or "POLICY_REFRESH_INCOMPLETE")
        ),
    }


def synchronize_portfolio_dependents(
    changed_date: str | None,
    *,
    executed_prices: Mapping[str, tuple[float, str | None]] | None = None,
    portfolio_already_current: bool = False,
    portfolio_source: str | None = None,
) -> dict:
    """원장 변경 후 권위 보유와 최신 정책 스냅샷을 순서대로 맞춘다."""
    if portfolio_already_current:
        portfolio = {
            "status": "complete",
            "source": portfolio_source or "atomic_mutation_refresh",
            "network_used": False,
        }
    else:
        try:
            portfolio = refresh_portfolio_after_ledger_change(
                changed_date,
                executed_prices=executed_prices,
            )
        except Exception as exc:
            portfolio = {
                "status": "failed",
                "error": str(exc),
                "network_used": False,
            }

    if portfolio.get("status") != "complete":
        return {
            "status": "partial",
            "portfolio": portfolio,
            "policy": {"updated": False, "reason": "PORTFOLIO_REFRESH_INCOMPLETE"},
            "reason": "PORTFOLIO_REFRESH_INCOMPLETE",
        }

    policy_sync = synchronize_policy_dependents()
    policy = policy_sync["policy"]
    if policy_sync["status"] != "complete":
        return {
            "status": "partial",
            "portfolio": portfolio,
            "policy": policy,
            "reason": policy_sync["reason"],
        }
    return {
        "status": "complete",
        "portfolio": portfolio,
        "policy": policy,
        "reason": "PORTFOLIO_AND_POLICY_REFRESHED",
    }


def save_available_cash_balance_and_sync(
    *,
    available_cash_usd: float,
    adjustment_type: str = "RECONCILIATION",
    memo: str = "사용 가능 현금 직접 확인",
) -> dict:
    """사용 가능 현금을 저장하고 같은 저장일의 파생값을 즉시 갱신한다.

    CASH 원장은 원본 권위이므로 파생 갱신 실패 때 되돌리지 않는다. 대신 저장
    성공과 파생 ``partial``을 한 결과로 반환해 UI가 미보고 부분 성공을 만들지
    않게 한다.
    """
    save_result = save_available_cash_balance(
        available_cash_usd=available_cash_usd,
        adjustment_type=adjustment_type,
        memo=memo,
    )
    if not save_result.get("saved"):
        raise RuntimeError("available cash save did not confirm commit")

    as_of_date = str(save_result.get("as_of_date") or "").strip() or None
    if as_of_date is None:
        sync_result = {
            "status": "partial",
            "portfolio": {"status": "unknown", "network_used": False},
            "policy": {
                "updated": False,
                "reason": "DEPENDENT_SYNC_BLOCKED_MISSING_AS_OF_DATE",
            },
            "reason": "DEPENDENT_SYNC_BLOCKED_MISSING_AS_OF_DATE",
        }
    else:
        try:
            sync_result = synchronize_portfolio_dependents(
                as_of_date,
                portfolio_already_current=bool(
                    save_result.get("portfolio_reweighted")),
                portfolio_source=str(
                    save_result.get("portfolio_refresh_reason")
                    or "available_cash_balance"),
            )
        except Exception as exc:
            sync_result = {
                "status": "partial",
                "portfolio": {"status": "unknown", "network_used": False},
                "policy": {"updated": False, "reason": "DEPENDENT_SYNC_EXCEPTION"},
                "reason": "DEPENDENT_SYNC_EXCEPTION",
                "error": str(exc),
            }

    status = "complete" if sync_result.get("status") == "complete" else "partial"
    return {
        "status": status,
        "saved": True,
        "as_of_date": as_of_date,
        "save_result": save_result,
        "sync_result": sync_result,
        "reason": str(
            sync_result.get("reason")
            or ("PORTFOLIO_AND_POLICY_REFRESHED" if status == "complete"
                else "DEPENDENT_SYNC_INCOMPLETE")
        ),
    }
