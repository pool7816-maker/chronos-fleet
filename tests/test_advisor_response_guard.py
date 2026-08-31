import pytest

from advisor.response_guard import finalize_provider_reply


def test_blocked_plan_never_uses_provider_reply():
    result = finalize_provider_reply(
        "QLD 10주 매수하세요.",
        {"data_quality": {"level": "blocked"}},
        {"kind": "ORDER", "state": "BLOCKED_DATA", "reason": "MOVE stale"},
        provider_called=False,
    )
    assert result.rejected is True
    assert result.provider_called is False
    assert "주문 수량을 만들지 않습니다" in result.text
    assert "10주" not in result.text


def test_policy_engine_block_never_uses_provider_reply():
    result = finalize_provider_reply(
        "adaptive로 바로 매수하세요.",
        {"data_quality": {"level": "ok"}},
        {"kind": "ORDER", "state": "BLOCKED_POLICY_ENGINE",
         "reason": "adaptive live engine locked"},
        provider_called=False,
    )
    assert result.rejected is True
    assert result.reason == "BLOCKED_POLICY_ENGINE"
    assert "바로 매수" not in result.text


@pytest.mark.parametrize(
    "state",
    [
        "BLOCKED_POLICY_ACCOUNTING",
        "BLOCKED_COMPARISON_INCONSISTENT",
        "NEEDS_AMMO_SNAPSHOT",
    ],
)
def test_all_quantity_blocking_states_reject_provider_numbers(state):
    result = finalize_provider_reply(
        "QQQM 8주를 바로 주문하세요.",
        {"data_quality": {"level": "ok"}},
        {"kind": "ORDER", "state": state, "reason": "차단 회귀"},
        provider_called=False,
    )

    assert result.rejected is True
    assert result.reason == state
    assert "8주" not in result.text


def test_top_level_policy_accounting_block_overrides_ready_plan():
    result = finalize_provider_reply(
        "QQQM 8주를 바로 주문하세요.",
        {"data_quality": {"level": "ok"}},
        {
            "kind": "ORDER",
            "state": "READY",
            "orders": [{"ticker": "QQQM", "quantity": 8}],
        },
        provider_called=False,
        execution={
            "state": "BLOCKED_POLICY_ACCOUNTING",
            "production_gate": {
                "state": "BLOCKED_POLICY_ACCOUNTING",
                "actions_usable": False,
                "reason": "정책 회계 연결 실패",
            },
        },
    )

    assert result.rejected is True
    assert result.reason == "BLOCKED_POLICY_ACCOUNTING"
    assert "8주" not in result.text
    assert "정책 회계 연결 실패" in result.text


def test_nonblocked_plan_is_prepended_and_global_guard_remains_dominant():
    plan = {
        "kind": "ORDER",
        "state": "NEEDS_FUNDING_SOURCE",
        "reason": "현금 부족",
        "orders": [],
    }
    result = finalize_provider_reply(
        "신규 매수를 고려할 수 있습니다.",
        {"data_quality": {"level": "ok"}, "cash_usd": -1.0},
        plan,
        provider_called=True,
    )
    assert result.provider_called is True
    assert result.guard_applied is True
    assert result.text.startswith("⚠️ **로컬 집행 판정")
    assert "음수 현금" in result.text


def test_nonblocked_plan_is_complete_without_provider_supplement():
    result = finalize_provider_reply(
        "",
        {"data_quality": {"level": "ok"}},
        {
            "kind": "ORDER", "state": "NEEDS_FUNDING_SOURCE",
            "reason": "현금 부족", "orders": [],
        },
        provider_called=False,
    )
    assert result.provider_called is False
    assert result.text.startswith("⚠️ **로컬 집행 판정")
    assert "\n\n---\n\n" not in result.text
