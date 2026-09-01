"""The user-facing adaptive v2 methodology must track policy and AI context."""

import hashlib
from pathlib import Path

from config import (
    ADAPTIVE_GROWTH_POLICY,
    ADAPTIVE_RUNTIME_POLICY,
    STRATEGY_ACCEPTANCE_POLICY,
)


ROOT = Path(__file__).resolve().parents[1]
METHOD_NAME = "docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V2.md"
METHOD_PATH = ROOT / METHOD_NAME


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_methodology_file_hash_is_the_policy_source_hash():
    # Git의 Windows CRLF checkout 여부와 무관한 UTF-8/LF 정규화 해시다.
    raw = METHOD_PATH.read_text(encoding="utf-8").replace("\r\n", "\n").encode("utf-8")
    assert hashlib.sha256(raw).hexdigest().upper() == ADAPTIVE_GROWTH_POLICY[
        "source_sha256"]


def test_permanent_core_targets_and_bands_are_documented():
    method = METHOD_PATH.read_text(encoding="utf-8")
    core = ADAPTIVE_GROWTH_POLICY["permanent_core"]
    assert abs(sum(band["target"] for band in core.values()) - 0.50) < 1e-9
    for ticker, band in core.items():
        assert ticker in method
        for key in ("target", "soft_min", "soft_max", "hard_floor", "hard_cap"):
            assert f"{float(band[key]) * 100:g}" in method
    assert "CTA 미보유만으로 긴급 복원이나 신규매수를" in method
    assert "ETF 티커가 아니라 역할 슬롯" in method
    assert "후보 80점 이상" in method
    assert "126관측·2개 분기말" in method


def test_state_targets_total_fifty_and_green_29_11_10_is_explicit():
    method = METHOD_PATH.read_text(encoding="utf-8")
    for block in ADAPTIVE_GROWTH_POLICY["growth_by_state"].values():
        assert abs(sum(item["target"] for item in block.values()) - 0.50) < 1e-9
    assert "| Green | 29% | 11% | 10% | 50% |" in method
    assert "QQQM+위성" in method
    assert "별도 덧셈이 아니다" in method


def test_satellite_and_deep_buy_contracts_are_documented():
    method = METHOD_PATH.read_text(encoding="utf-8")
    satellite = ADAPTIVE_GROWTH_POLICY["satellite"]
    assert satellite["included_in_growth_bucket"] is True
    assert satellite["new_buys_by_state"]["Red"] is False
    assert "위성만의 별도 총량 상한은 없다" in method
    assert "집중그룹 4%" in method
    deep = ADAPTIVE_RUNTIME_POLICY["deep_buy"]
    assert sum((deep["scout_fraction"], deep["main1_fraction_after_sma20"],
                deep["main2_fraction_after_sma60"])) == 1.0
    assert "40·30·30" in method
    assert "Level 3 즉시 올인하지 않는다" in method
    for phrase in (
        "같은 canonical plan",
        "SUPPLEMENTAL_AMMO",
        "NEEDS_AMMO_SNAPSHOT",
        "ammo_snapshot_hash",
    ):
        assert phrase in method


def test_single_confirmation_watch_and_acceptance_gate_are_documented():
    method = METHOD_PATH.read_text(encoding="utf-8")
    assert "SINGLE_CONFIRMATION_WATCH" in method
    assert "강제 매도·매수" in method
    assert STRATEGY_ACCEPTANCE_POLICY["status"] == "UNSET"
    assert STRATEGY_ACCEPTANCE_POLICY["blocks_m1_transition"] is False
    assert STRATEGY_ACCEPTANCE_POLICY["blocks_phase"] == "FULLY_LIVE"
    assert "docs/STRATEGY_ACCEPTANCE_CRITERIA_V2.md" in method
    assert "실증 beta 추정치가 아니라" in method


def test_v1_methodology_is_explicitly_archived():
    archived = _read("docs/INVESTMENT_METHODOLOGY_ADAPTIVE_GROWTH_V1.md")
    assert "ARCHIVED_REFERENCE" in archived[:800]
    assert METHOD_NAME in archived[:800]


def test_digest_and_entry_documents_link_v2_methodology():
    digest = _read("docs/METHODOLOGY_DIGEST.md")
    assert METHOD_NAME in digest
    assert "QLD 29" in digest
    assert "QQQM+위성" in digest
    for relative in (
        "AGENTS.md", "CLAUDE.md", "README.md",
        "chronos_handover_v2026.08.02.md", "docs/TODO_NEXT.md",
    ):
        assert METHOD_NAME in _read(relative), relative


def test_methodology_is_a_standalone_strategy_tactics_and_validation_contract():
    method = METHOD_PATH.read_text(encoding="utf-8")
    required = (
        "## 0. 한 장 운용 요약",
        "### 8.1 Green·Amber·Orange·Red 판정",
        "### 8.2 경제 4분면의 입력과 계산",
        "### 11.1 등록된 17개 전술과 실제 효과",
        "### 14.2 과최적화·모델 위험",
        "## 17. 상황별 행동 플레이북",
        "## 18. 운영 주기와 체크리스트",
        "## 19. 알려진 한계와 미결 연구",
        "## 21. 전체 방법론 검증 질문",
        "## 22. 구현·문서 정합 감사 기준",
    )
    for heading in required:
        assert heading in method
    assert "이 파일 하나로" in method
    assert "구전략 숫자가 남아 있다" in method
    assert "이 숫자는 v2 주문 목표가 아니다" in method
    assert "자동 주문 OFF" in method
    assert "### 2.3 현재 정책 포트폴리오 투영" in method
    assert "존재하지 않는 목표 0%" in method
    assert "VIX≤25" in method
    assert "유효한 0 이상 원장이 사용 가능" in method
