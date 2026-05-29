# ══════════════════════════════════════════════════════════════════════
# tests/test_collectors.py
#
# 수집 모듈 자동화 테스트
# 새 기능 추가 후 기존 기능이 망가지지 않았는지 자동으로 검사합니다.
#
# 실행 방법:
#   python -m pytest tests/ -v
# ══════════════════════════════════════════════════════════════════════

import pytest
from collectors.fred       import fetch_one, fetch_all as fred_fetch_all
from collectors.cboe       import fetch_put_call, fetch_skew, fetch_all as cboe_fetch_all
from collectors.fear_greed import fetch_all as fg_fetch_all
from analyzers.sma         import check_qqq_sma, check_qqq_sma60

# 이 모듈 전체는 외부 API(FRED/CBOE/Fear&Greed/Yahoo)에 의존한다.
# hermetic 실행에서 제외: `pytest -m "not live_api"`
pytestmark = pytest.mark.live_api


# ──────────────────────────────────────────────
# FRED 테스트
# ──────────────────────────────────────────────

class TestFred:

    def test_fetch_one_returns_float(self):
        """HY_SPREAD가 양수 float으로 수집되는지 확인"""
        val = fetch_one("BAMLH0A0HYM2", 1)
        assert val is not None, "HY_SPREAD 수집 실패"
        assert isinstance(val, float), f"float이 아님: {type(val)}"
        assert val > 0, f"음수 또는 0: {val}"

    def test_fetch_one_invalid_series(self):
        """존재하지 않는 시리즈는 None을 반환해야 함"""
        val = fetch_one("INVALID_SERIES_XYZ", 1)
        assert val is None, "잘못된 시리즈가 None을 반환하지 않음"

    def test_fred_fetch_all_returns_dict(self):
        """전체 수집이 딕셔너리를 반환하는지 확인"""
        data = fred_fetch_all()
        assert isinstance(data, dict), "딕셔너리가 아님"
        assert len(data) > 0, "빈 딕셔너리"

    def test_fred_required_keys_exist(self):
        """필수 지표가 모두 수집되는지 확인"""
        data = fred_fetch_all()
        required = ["HY_SPREAD", "IG_SPREAD", "SAHM_RULE", "T10YIE", "UMCSENT"]
        for key in required:
            assert key in data, f"필수 지표 누락: {key}"
            assert data[key] is not None, f"None 값: {key}"

    def test_hy_ig_spread_calculated(self):
        """HY_IG_SPREAD 파생 계산이 올바른지 확인"""
        data = fred_fetch_all()
        if "HY_SPREAD" in data and "IG_SPREAD" in data:
            expected = round(data["HY_SPREAD"] - data["IG_SPREAD"], 4)
            assert "HY_IG_SPREAD" in data, "HY_IG_SPREAD 파생 계산 누락"
            assert abs(data["HY_IG_SPREAD"] - expected) < 0.001, \
                f"HY_IG_SPREAD 계산 오류: {data['HY_IG_SPREAD']} != {expected}"


# ──────────────────────────────────────────────
# CBOE 테스트
# ──────────────────────────────────────────────

class TestCboe:

    def test_put_call_returns_dict(self):
        """풋콜 비율이 딕셔너리로 반환되는지 확인"""
        data = fetch_put_call()
        assert isinstance(data, dict), "딕셔너리가 아님"

    def test_put_call_values_in_range(self):
        """풋콜 비율이 합리적인 범위 내에 있는지 확인 (0.3 ~ 3.0)"""
        data = fetch_put_call()
        for key in ["PC_TOTAL", "PC_EQUITY", "PC_INDEX"]:
            if key in data and data[key] is not None:
                assert 0.3 <= data[key] <= 3.0, \
                    f"{key} 범위 이탈: {data[key]}"

    def test_skew_in_range(self):
        """SKEW가 합리적인 범위 내에 있는지 확인 (80 ~ 200)"""
        skew = fetch_skew()
        if skew is not None:
            assert 80 <= skew <= 200, f"SKEW 범위 이탈: {skew}"

    def test_cboe_fetch_all_has_skew(self):
        """통합 수집에 SKEW가 포함되는지 확인"""
        data = cboe_fetch_all()
        assert "SKEW" in data, "SKEW 누락"
        assert data["SKEW"] is not None, "SKEW가 None"


# ──────────────────────────────────────────────
# Fear & Greed 테스트
# ──────────────────────────────────────────────

class TestFearGreed:

    def test_returns_dict(self):
        """딕셔너리를 반환하는지 확인"""
        data = fg_fetch_all()
        assert isinstance(data, dict), "딕셔너리가 아님"

    def test_score_in_range(self):
        """점수가 0~100 범위 내에 있는지 확인"""
        data = fg_fetch_all()
        if "GRID" in data and data["GRID"] is not None:
            assert 0 <= data["GRID"] <= 100, \
                f"GRID 범위 이탈: {data['GRID']}"

    def test_grid_key_exists(self):
        """GRID 키가 존재하는지 확인"""
        data = fg_fetch_all()
        assert "GRID" in data, "GRID 키 누락"


# ──────────────────────────────────────────────
# SMA 분석기 테스트
# ──────────────────────────────────────────────

class TestSMA:

    def test_check_qqq_sma_returns_dict(self):
        """QQQ SMA 판정이 딕셔너리를 반환하는지 확인"""
        result = check_qqq_sma()
        assert result is not None, "None 반환"
        assert isinstance(result, dict), "딕셔너리가 아님"

    def test_required_keys_exist(self):
        """필수 키가 모두 존재하는지 확인"""
        result = check_qqq_sma()
        if result:
            required = ["status", "consec", "current", "sma20", "diff_pct"]
            for key in required:
                assert key in result, f"필수 키 누락: {key}"

    def test_status_is_valid_string(self):
        """판정 결과가 유효한 문자열인지 확인"""
        result = check_qqq_sma()
        if result:
            valid_prefixes = ["❌", "⏳", "🔵", "⚡"]
            assert any(result["status"].startswith(p) for p in valid_prefixes), \
                f"유효하지 않은 판정: {result['status']}"

    def test_consec_is_non_negative(self):
        """연속 안착 일수가 0 이상인지 확인"""
        result = check_qqq_sma()
        if result:
            assert result["consec"] >= 0, \
                f"음수 연속일: {result['consec']}"

    def test_qqq_sma60_returns_dict(self):
        """60일선 판정이 딕셔너리를 반환하는지 확인"""
        result = check_qqq_sma60()
        assert result is not None, "None 반환"
        assert "above_sma60" in result, "above_sma60 키 누락"
        assert isinstance(result["above_sma60"], bool), "bool이 아님"