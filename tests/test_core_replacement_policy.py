"""영구 코어 역할 슬롯·비히클 교체 거버넌스 회귀 계약."""

from config import ADAPTIVE_GROWTH_POLICY, CORE_REPLACEMENT_POLICY


def test_every_permanent_core_has_exactly_one_role_slot():
    slots = CORE_REPLACEMENT_POLICY["role_slots"]
    incumbents = list(slots.values())
    assert len(incumbents) == len(set(incumbents))
    assert set(incumbents) == set(ADAPTIVE_GROWTH_POLICY["permanent_core"])


def test_replacement_is_research_only_and_never_automatic():
    policy = CORE_REPLACEMENT_POLICY
    assert policy["authority"] == "RESEARCH_ONLY"
    assert policy["automatic_replacement"] is False
    migration = policy["shadow_and_migration"]
    assert migration["user_approval_required"] is True
    assert migration["combined_old_new_weight_uses_role_band"] is True


def test_candidate_evidence_is_stricter_than_short_performance_chasing():
    triggers = CORE_REPLACEMENT_POLICY["review_triggers"]
    assert triggers["role_fail_consecutive_quarters"] == 2
    assert triggers["single_period_underperformance"] is False
    gates = CORE_REPLACEMENT_POLICY["candidate_hard_gates"]
    assert gates["live_history_min_days"] >= 504
    assert gates["oos_min_days"] >= 252
    assert gates["independent_role_episodes_min"] >= 5
    assert gates["live_stress_episode_min"] >= 1
    assert gates["tax_cost_liquidity_complete"] is True


def test_score_is_secondary_to_hard_gates_and_sums_to_one_hundred():
    policy = CORE_REPLACEMENT_POLICY
    assert sum(policy["score_weights"].values()) == 100
    decision = policy["decision_thresholds"]
    assert decision["candidate_score_min"] == 80
    assert decision["score_advantage_min"] == 10
    assert decision["consecutive_quarterly_passes"] == 2


def test_shadow_and_staged_migration_are_bounded():
    migration = CORE_REPLACEMENT_POLICY["shadow_and_migration"]
    assert migration["shadow_min_observations"] >= 126
    assert migration["shadow_min_quarter_ends"] >= 2
    assert 0 < migration["max_role_fraction_per_review"] <= 0.25
    assert migration["post_migration_review_days"] >= 63
