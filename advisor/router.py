"""공급자 선택과 과금 fallback을 결정하는 순수 라우터."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from advisor.contracts import AuthMode, ProviderHealth, ProviderStatus


@dataclass(frozen=True)
class ProviderRoute:
    provider_id: str | None
    allowed: bool
    reason: str
    requires_paid_consent: bool = False


def route_provider(
    requested_provider: str,
    statuses: Mapping[str, ProviderStatus],
    *,
    allow_paid_api: bool = False,
) -> ProviderRoute:
    """요청한 경로만 평가한다. 다른 공급자로 자동 fallback하지 않는다."""
    status = statuses.get(requested_provider)
    if status is None:
        return ProviderRoute(None, False, "UNKNOWN_PROVIDER")
    if status.health is not ProviderHealth.READY:
        return ProviderRoute(None, False, status.health.value)
    if status.auth_mode is AuthMode.API_KEY and not allow_paid_api:
        return ProviderRoute(
            None,
            False,
            "PAID_API_CONSENT_REQUIRED",
            requires_paid_consent=True,
        )
    return ProviderRoute(requested_provider, True, "READY")
