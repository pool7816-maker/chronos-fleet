"""합성 자료만 사용: 상한·발췌·기본 문맥 경계 회귀."""
import pytest

from advisor.journal_excerpt import select_journal_excerpt
from analyzers.adaptive_engine import effective_bands
from analyzers.policy_adapter import effective_qld_cap
from analyzers.execution_planner import plan_deep_buy_scenario
from tests.test_execution_lineage import _context


@pytest.mark.parametrize("state", ["Green", "Amber", "Orange", "Red"])
@pytest.mark.parametrize("cap", [0, 10, 15, 24, 32])
def test_engaged_cap_never_erases_tactical_restriction(state, cap):
    bands = effective_bands(state, deep_buy_engaged=True, qld_effective_cap_pct=cap,
                            weights_pct={"WMT": 5})
    assert bands["QLD"]["hard_cap"] == pytest.approx(cap / 100)
    assert bands["QQQM"]["hard_cap"] == pytest.approx(.15)
    assert bands["QQQM"]["growth_bucket_hard_cap"] == .20


def test_engagement_replaces_state_cap_but_not_bubble_cap():
    assert effective_qld_cap("Red")["cap"] == .15
    assert effective_qld_cap("Red", deep_buy_engaged=True)["cap"] == .32
    assert effective_qld_cap("Red", deep_buy_engaged=True, bubble_cap=.24)["cap"] == .24


def _deep(**overrides):
    ctx = _context(market_state="Red", priority=1,
                   strategy_controls={"explicit_buy_tickers": ["QLD", "QQQM"]},
                   market_values={"QLD": 3300, "CTA": 5700, "QQQM": 0},
                   cash_usd=1000, deep_buy_qld_cap_pct=32)
    ctx.update(overrides)
    return ctx


def _plan(ctx, **kwargs):
    return plan_deep_buy_scenario(ctx, qqq_mdd_pct=-20, **kwargs,
        cost_overrides={"costs_configured": True, "commission_bps": 7,
                        "minimum_commission_usd": 0, "fx_spread_bps": 7.5})


def test_already_above_qld_cap_has_no_review_quantity():
    result = _plan(_deep(), scout_executed=True, sma20_confirmed=True)
    assert result["state"] == "BLOCKED_HARD_CAP"
    assert result["orders"] == [] and not result["orders_enabled"]


def test_fee_adjusted_cap_reduces_quantity():
    ctx = _deep(market_values={"QLD": 3000, "CTA": 6000, "QQQM": 0})
    result = _plan(ctx, scout_executed=True, sma20_confirmed=True)
    # 2 shares would be 3200/(10000-.14) > 32%, so only one fits.
    assert result["orders"][0]["quantity"] == 1
    assert result["cap_check"]["after_pct"]["QLD"] <= 32


def test_qqqm_limit_includes_existing_satellites():
    ctx = _deep(market_values={"QLD": 2000, "QQQM": 1800, "WMT": 200, "CTA": 5000})
    result = _plan(ctx)
    assert result["state"] == "BLOCKED_HARD_CAP" and result["orders"] == []


@pytest.mark.parametrize("total", [None, 0, float("nan")])
def test_missing_denominator_blocks_instead_of_guessing(total):
    result = _plan(_deep(total_value_usd=total))
    assert result["state"] == "BLOCKED_CAP_EVIDENCE" and not result["orders"]


def test_upper_strategy_block_still_precedes_cap_calculation():
    result = _plan(_deep(strategy_controls={"block_all_risk_buys": True}))
    assert not result["orders"] and not result["orders_enabled"]


def test_excerpt_includes_middle_topics_not_just_ends():
    raw = "# 소개\n\n" + "긴 도입부. " * 1000
    for title, value in [("레짐 판정", "현재평가"), ("전월 대비 변화", "기간변화"),
                         ("위험과 반증", "위험조건"), ("실행 조건", "행동조건"),
                         ("사령관 회고", "사용자회고")]:
        raw += f"\n\n## {title}\n\n{value}: 검증 전 자동 주문 금지.\n"
    raw += "\n\n## 방송 참조\n\nBROADCAST_EXCLUDED\n" + "방송 내용 " * 1000
    excerpt, meta = select_journal_excerpt(raw, 2000)
    for value in ("현재평가", "기간변화", "위험조건", "행동조건", "사용자회고"):
        assert value in excerpt
    assert "BROADCAST_EXCLUDED" not in excerpt and len(excerpt) <= 2000
    for span in meta["selected_spans"]:
        assert raw[span["start_character"]:span["end_character_exclusive"]] in excerpt
    assert meta["omitted_characters"] > 0
    assert meta["semantic_completeness_verified"] is False


def test_short_source_is_not_rewritten():
    assert select_journal_excerpt("짧은 실제 원문", 100)[0] == "짧은 실제 원문"


def test_mixed_monthly_document_keeps_risk_and_skips_empty_review():
    raw = "# 월간 보고서\n" + "도입 " * 1000
    raw += "\nPART 1 뉴스 10선과 시나리오\n뉴스목록\n"
    raw += "### Risk A 시나리오\n반증 조건: 금리 상승.\n"
    raw += "\nPART 2 사령관 리뷰\n사령관 직접 작성\n"
    raw += "\nPART 3 운용 철학\n교훈: 조건 확인 전 주문 금지.\n"
    excerpt, meta = select_journal_excerpt(raw, 1500)
    assert "금리 상승" in excerpt and "교훈:" in excerpt
    assert "사령관 직접 작성" not in excerpt
    assert "risk" in meta["covered_topics"]
    assert "reflection" in meta["covered_topics"]


def test_unstructured_fallback_does_not_claim_strategy_selection():
    excerpt, meta = select_journal_excerpt("가나다라 " * 1000, 1000)
    assert meta["selection_method"] == "LEADING_SECTION_FALLBACK"
    assert meta["covered_topics"] == []


def test_risk_scenario_includes_child_conditions_before_generic_risk_parity():
    raw = "# 서문\n" + "도입 " * 1000
    raw += "\n## Risk Parity Check\n위험 점검 양식\n"
    raw += "\n## 향후 Risk 시나리오\n### Risk A: Rate Shock\n"
    raw += "#### 조건\n실질금리 상승과 신용 악화\n#### 대응\n승인 전 보류\n"
    excerpt, meta = select_journal_excerpt(raw, 1400)
    assert "실질금리 상승과 신용 악화" in excerpt
    assert "위험 점검 양식" not in excerpt
    assert meta["omitted_characters"] >= 0


@pytest.mark.parametrize("cap", [0, 15, 100, 2000])
def test_excerpt_never_exceeds_budget(cap):
    excerpt, _ = select_journal_excerpt("## 위험\n\n" + "확인 전 매수 금지. " * 1000, cap)
    assert len(excerpt) <= cap
