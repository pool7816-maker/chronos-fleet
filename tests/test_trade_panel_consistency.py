# ══════════════════════════════════════════════════════════════════════
# tests/test_trade_panel_consistency.py — 04_trades 세금/경고 일관성 (①②) + ③b
#
# ① 거래 화면에서 세금 자료의 로컬 엔진을 조회하며 AI 키가 필요하지 않음.
# ② 권위 포트폴리오 발행기의 over_sell 검사가 명시 승인을 존중.
# ③b 히스테리시스 소액 표시 적응 자릿수.
# (Streamlit 페이지는 import 시 UI 실행 → 소스 텍스트 스캔)
# ══════════════════════════════════════════════════════════════════════

import os

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel):
    with open(os.path.join(_ROOT, rel), encoding="utf-8") as f:
        return f.read()


# ── ① 죽은 탭 대신 활성 소비처 연결을 검사 ────────────────────
def test_04_uses_canonical_portfolio_page_without_dead_tax_tab():
    src = _read("pages/04_trades.py")
    assert 'render_page_link("pages/01_portfolio.py"' in src
    assert "is_tab5" not in src
    assert "평단으로 임시 평가" not in src
    assert "TAX_DEDUCTION" not in src
    analysis = _read("pages/07_ai_analysis.py")
    assert "render_tax_review_panel()" in src
    assert "render_tax_review(" not in analysis
    assert 'render_page_link("pages/04_trades.py"' in analysis


# ── ② over_sell 경고가 승인 존중 ────────────────────────────────
def test_authoritative_portfolio_oversell_check_respects_approval():
    src = _read("analyzers/portfolio_state.py")
    assert "get_approved_oversell_trade_ids" in src, "승인 필터 미배선"
    assert 'e.get("trade_id") not in _approved' in src
    assert 'if fatal_errors:' in src


# ── ② 05_comparison 도 over_sell 경고 승인 존중 ─────────────────
def test_05_oversell_warning_respects_approval():
    src = _read("pages/05_comparison.py")
    assert "get_approved_oversell_trade_ids" in src, "05 승인 필터 미배선"
    assert "_unresolved_os" in src and "과거 승인 over_sell" in src


def test_broker_reconciliation_is_auditable_and_twr_classified():
    trades = _read("pages/04_trades.py")
    comparison = _read("pages/05_comparison.py")
    assert '"RECONCILIATION", "RECONCILIATION_EXTERNAL"' in trades
    assert "is_linked_external_cash" in trades
    assert "is_auto_cash or is_linked_external_cash or is_reconciliation" in trades
    assert 'disabled=(not del_chk) or is_locked_cash' in trades
    assert 'RECONCILIATION_EXTERNAL' in comparison
    assert '_lt.isin(["EXTERNAL_CASH", "RECONCILIATION_EXTERNAL"])' in comparison


# ── ③b 히스테리시스 소액 적응 자릿수 ────────────────────────────
def test_03b_hysteresis_small_value_precision():
    src = _read("pages/01_dashboard.py")
    assert '".4f" if 0 < abs(fv) < 1 else ".2f"' in src, "소액 적응 자릿수 미적용"
