# ══════════════════════════════════════════════════════════════════════
# tests/test_value_cadence.py — v2026.06.13 값 변화 주기 점검 (순수 함수)
#
# 핵심: 모든 지표가 '오늘' 날짜로 저장돼 DB 날짜는 항상 신선 → 죽은 값
# (USSLIND/TED)을 날짜로는 못 잡는다. 값이 마지막으로 바뀐 지 며칠인지로
# 네트워크 없이 잡는다. _frozen_days 가 그 핵심 계산.
# ══════════════════════════════════════════════════════════════════════

from datetime import date, timedelta

from health_check import _frozen_days, _cadence_limit


_TODAY = date(2026, 6, 13)


def _rows(pairs):
    """[(days_ago, value)] → [(date_str, value)] 최신순."""
    return [((_TODAY - timedelta(days=d)).isoformat(), v) for d, v in pairs]


def test_frozen_recent_change():
    """3일 전 값이 바뀜 → 동결 3일."""
    rows = _rows([(0, 1.72), (1, 1.72), (2, 1.72), (3, 1.60), (4, 1.55)])
    assert _frozen_days(rows, _TODAY) == 3


def test_frozen_dead_series_all_same():
    """전부 동일값(죽은 시리즈) → 윈도우 최古 행 기준 (≥ 큰 값)."""
    rows = _rows([(i, 0.09) for i in range(0, 400, 7)])   # 4년 묵은 TED 류
    fd = _frozen_days(rows, _TODAY)
    assert fd >= 390                       # 사실상 윈도우 전체 동결


def test_frozen_normal_monthly_within_limit():
    """월간 지표: 35일 전 값 변경 → MONTHLY 한도(45) 내 → 정상."""
    rows = _rows([(d, 49.8) for d in range(0, 35)] +
                 [(35, 48.1), (66, 47.0)])
    fd = _frozen_days(rows, _TODAY)
    assert fd == 35
    assert fd <= _cadence_limit("UMCSENT")   # 45


def test_frozen_late_monthly_exceeds():
    """월간이 60일째 안 변함 → 한도(45) 초과 → 적발 대상."""
    rows = _rows([(d, 49.8) for d in range(0, 60)] + [(60, 48.0)])
    fd = _frozen_days(rows, _TODAY)
    assert fd == 60 > _cadence_limit("UMCSENT")


def test_frozen_empty():
    assert _frozen_days([], _TODAY) is None


def test_cadence_classification():
    assert _cadence_limit("MOVE") == 6        # 일간
    assert _cadence_limit("ICSA") == 12       # 주간
    assert _cadence_limit("GDP") == 135       # 분기
    assert _cadence_limit("UMCSENT") == 45    # 월간 기본
    assert _cadence_limit("ISM_MANUFACTURING") == 45   # 수동 서베이 → 월간 기본


def test_daily_indicator_short_limit():
    """일간 지표가 6일 초과 동결이면 적발 (MOVE 정체 시나리오)."""
    rows = _rows([(d, 69.45) for d in range(0, 8)] + [(8, 73.9)])
    fd = _frozen_days(rows, _TODAY)
    assert fd == 8 > _cadence_limit("MOVE")
