"""Current UI and AI surfaces must not silently revive obsolete strategy copies."""

from pathlib import Path

from advisor.prompt_policy import (
    BASE_ADVISOR_SYSTEM_PROMPT,
    DESTINATION_POLICY_VERSION,
    PRODUCTION_POLICY_VERSION,
)
from config import (
    ADAPTIVE_GROWTH_POLICY,
    LEGACY_STRATEGY_POLICY,
    LIVE_STRATEGY_POLICY,
)


ROOT = Path(__file__).resolve().parents[1]


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_shared_prompt_reads_policy_versions_and_enforces_packet_authority():
    assert PRODUCTION_POLICY_VERSION == LIVE_STRATEGY_POLICY["policy_version"]
    assert DESTINATION_POLICY_VERSION == ADAPTIVE_GROWTH_POLICY["policy_version"]
    assert PRODUCTION_POLICY_VERSION in BASE_ADVISOR_SYSTEM_PROMPT
    assert DESTINATION_POLICY_VERSION in BASE_ADVISOR_SYSTEM_PROMPT
    assert "DecisionPacket" in BASE_ADVISOR_SYSTEM_PROMPT
    assert "plan_id" in BASE_ADVISOR_SYSTEM_PROMPT
    assert "모델 자체 산술" in BASE_ADVISOR_SYSTEM_PROMPT
    assert "STALE_EXECUTION_INPUTS" in BASE_ADVISOR_SYSTEM_PROMPT
    assert PRODUCTION_POLICY_VERSION == "adaptive_growth_v2"
    assert LEGACY_STRATEGY_POLICY["policy_version"] == "legacy_v5"


def test_handover_matches_current_v2_source_and_completed_inputs():
    handover = _read("chronos_handover_v2026.08.02.md")
    assert ADAPTIVE_GROWTH_POLICY["source_sha256"] in handover
    assert "GDE·AVUV의 v2 코어 목표는 각각 8%" in handover
    assert ADAPTIVE_GROWTH_POLICY["permanent_core"]["GDE"]["target"] == 0.08
    assert ADAPTIVE_GROWTH_POLICY["permanent_core"]["AVUV"]["target"] == 0.08
    assert "구전략의 목표·밴드는 현재 값이 아니다" in handover
    assert "사용자 위험헌법 의미 확정·저장 완료" in handover
    assert "사용자 위험헌법 의미 확정·저장 대기" not in handover


def test_generated_thresholds_and_legacy_views_declare_their_scope():
    thresholds = _read("docs/THRESHOLDS.md")
    backtest = _read("pages/06_backtest.py")
    dashboard = _read("pages/01_dashboard.py")
    assert "**권한 범위:**" in thresholds
    assert "보관된 구전략 자산별 밴드·특수 캡" in thresholds
    assert "LEGACY_STRATEGY_POLICY['policy_version']" in backtest
    assert "보관된 구전략" in backtest
    assert "LIVE_STRATEGY_POLICY['policy_version']" in dashboard
