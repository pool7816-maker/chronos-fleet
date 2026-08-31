# ══════════════════════════════════════════════════════════════════════
# tests/test_trade_panel_consistency.py — 04_trades 세금/경고 일관성 (①②) + ③b
#
# ① 04_trades 세금 패널이 대시보드와 같은 tax_estimator 단일 엔진 사용.
# ② 현재비중 over_sell 경고가 ledger_exception 승인을 존중(승인분 억제).
# ③b 히스테리시스 소액 표시 적응 자릿수.
# (Streamlit 페이지는 import 시 UI 실행 → 소스 텍스트 스캔)
# ══════════════════════════════════════════════════════════════════════

import os

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel):
    with open(os.path.join(_ROOT, rel), encoding="utf-8") as f:
        return f.read()


# ── ① 04_trades 세금 패널 = 새 엔진(확실분/상한형) ──────────────
def test_04_tax_panel_uses_new_engine():
    src = _read("pages/04_trades.py")
    # 기준점·기업행동을 반영하는 canonical estimator를 상세와 헤드라인이 함께 사용.
    assert "from analyzers.tax_estimator import load_tax_estimate" in src
    assert '_estimate.known_gain_krw' in src and '_estimate.upper_gain_krw' in src
    assert '_estimate.sale_details' in src
    assert '확실분 실현 손익' in src
    # 구 인라인 FIFO/헤드라인(realized 합계) 제거.
    assert 'buy_queue' not in src
    assert 'st.metric("실현 손익 합계"' not in src


# ── ② over_sell 경고가 승인 존중 ────────────────────────────────
def test_04_oversell_warning_respects_approval():
    src = _read("pages/04_trades.py")
    assert "get_approved_oversell_trade_ids" in src, "승인 필터 미배선"
    # 미승인만 경고 + 승인분은 정보성 캡션
    assert "_unresolved" in src and "과거 승인 over_sell" in src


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
