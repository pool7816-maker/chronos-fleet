# ══════════════════════════════════════════════════════════════════════
# tests/test_trade_fx_wiring.py — T4 거래일 기준 환율 기본값 배선
#
# Streamlit 폼은 import 시 UI 실행되므로 소스 텍스트 스캔(test_phase21_wiring 패턴).
# 날짜를 폼 밖으로 빼 거래일 변경 시 환율 기본값이 그날 USD/KRW 로 자동 갱신되는지.
# ══════════════════════════════════════════════════════════════════════

import os

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel):
    with open(os.path.join(_ROOT, rel), encoding="utf-8") as f:
        return f.read()


def test_fx_for_date_helper_present():
    src = _read("pages/04_trades.py")
    assert "def _fx_for_date(d)" in src, "_fx_for_date 헬퍼 누락"
    # 거래일 이하 USD/KRW 조회(backdated)
    assert "keyword='USD/KRW' AND date<=?" in src, "거래일 기준 환율 조회 미배선"


def test_dates_pulled_out_of_forms():
    src = _read("pages/04_trades.py")
    # 매매일/현금/위성 날짜가 각 폼 '앞'에 있어야 변경 시 환율 갱신(rerun)
    assert src.index('key="trade_date_main"') < src.index('st.form("form_trade")')
    assert src.index('key="cash_date"') < src.index('st.form("form_cash")')
    assert src.index('key="sat_date"') < src.index('st.form("form_satellite")')


def test_fx_defaults_use_trade_date():
    src = _read("pages/04_trades.py")
    # 환율 기본값이 거래일 기준값(_fx_main/_fx_cash/_fx_sat) + 날짜 keyed 위젯
    assert "value=_fx_main" in src and "f\"fx_main_{trade_date.isoformat()}\"" in src
    assert "value=_fx_cash" in src and "f\"cash_fx_{cash_date.isoformat()}\"" in src
    assert "value=_fx_sat" in src and "f\"sat_fx_{sat_date.isoformat()}\"" in src
