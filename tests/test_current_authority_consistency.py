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


def test_ai_surfaces_share_current_prompt_without_obsolete_fixed_advice():
    ask = _read("pages/09_ask.py")
    analysis = _read("pages/07_ai_analysis.py")
    review = _read("pages/08_review_journal.py")
    for source in (ask, analysis, review):
        assert "BASE_ADVISOR_SYSTEM_PROMPT" in source
    assert "SGOV 50% → QLD 권고" not in ask
    assert "포트폴리오 v5.0 목표 비중" not in analysis
    assert "AVUV↔RSP" not in analysis
    assert "§2-B Yellow 스냅샷" not in ask
    assert "Yellow 스냅샷(§2-B)" not in analysis
    assert "방법론 기준: v2026.05.22." not in review


def test_precision_analysis_uses_decision_brief_and_local_deep_buy_plan():
    analysis = _read("pages/07_ai_analysis.py")
    assert "build_live_decision_packet" in analysis
    assert "build_provider_decision_brief" in analysis
    assert "DecisionBrief — 이 블록이 실행 사실의 단일 권위" in analysis
    assert "DECISION_PACKET_BUILD_FAILED — 실행 판단 보류" in analysis
    assert "plan_deep_buy_scenario" in analysis
    assert "모델 자체 계산으로 금액·수량을 보충하지 마세요" in analysis


def test_precision_analysis_keeps_cash_only_authoritative_snapshot_context():
    analysis = _read("pages/07_ai_analysis.py")
    assert "load_authoritative_portfolio_snapshot" in analysis
    assert 'portfolio_auth.get("found")' in analysis
    assert "if fleet:" not in analysis


def test_ask_keeps_cash_only_authoritative_snapshot_context():
    ask = _read("pages/09_ask.py")
    assert "load_authoritative_portfolio_snapshot" in ask
    assert 'if not portfolio_auth.get("found")' in ask
    assert "if not fleet:" not in ask


def test_handover_matches_current_v2_source_and_completed_inputs():
    handover = _read("chronos_handover_v2026.08.02.md")
    assert ADAPTIVE_GROWTH_POLICY["source_sha256"] in handover
    assert "| GDE | 10% | 7~14% | 영구 코어 목표 8% |" in handover
    assert "| AVUV | 10% | 7~14% | 영구 코어 목표 8% |" in handover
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
