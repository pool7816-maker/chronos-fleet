from advisor.contracts import AuthMode, ProviderHealth, ProviderStatus
from advisor.router import route_provider


def test_router_never_silently_falls_back_from_subscription():
    statuses = {
        "codex_subscription": ProviderStatus(
            "codex_subscription",
            ProviderHealth.LOGIN_REQUIRED,
            AuthMode.SUBSCRIPTION_NATIVE,
            "월정액 사용",
        ),
        "openai_api": ProviderStatus(
            "openai_api",
            ProviderHealth.READY,
            AuthMode.API_KEY,
            "API 과금",
        ),
    }
    route = route_provider("codex_subscription", statuses, allow_paid_api=True)
    assert route.allowed is False
    assert route.provider_id is None
    assert route.reason == "LOGIN_REQUIRED"


def test_api_requires_explicit_paid_consent():
    statuses = {
        "openai_api": ProviderStatus(
            "openai_api",
            ProviderHealth.READY,
            AuthMode.API_KEY,
            "API 과금",
        )
    }
    blocked = route_provider("openai_api", statuses)
    assert blocked.allowed is False
    assert blocked.requires_paid_consent is True
    assert blocked.reason == "PAID_API_CONSENT_REQUIRED"
    assert route_provider(
        "openai_api", statuses, allow_paid_api=True).provider_id == "openai_api"
