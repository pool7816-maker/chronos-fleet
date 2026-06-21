# ══════════════════════════════════════════════════════════════════════
# tests/test_trade_panel_consistency.py — 04_trades 세금/경고 일관성 (①②) + ③b
#
# ① 04_trades 세금 패널이 대시보드와 동일한 _calc_realized_gains(새 엔진) 사용.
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
    # 세금 패널에서 _calc_realized_gains + known_gain_krw 사용(대시보드와 일치)
    assert "from analyzers.regime import _calc_realized_gains" in src
    assert 'known_gain_krw' in src and 'upper_gain_krw' in src
    assert '확실분 실현 손익' in src
    # 구 인라인 헤드라인(realized 합계) 제거 — 상세 표는 '참고'로만 유지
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


# ── ③b 히스테리시스 소액 적응 자릿수 ────────────────────────────
def test_03b_hysteresis_small_value_precision():
    src = _read("pages/01_dashboard.py")
    assert '".4f" if 0 < abs(fv) < 1 else ".2f"' in src, "소액 적응 자릿수 미적용"
