# ══════════════════════════════════════════════════════════════════════
# tests/test_backfill_history.py — 다년치 백필 순수 파서 회귀
# (네트워크/DB 무관 — pytest -m "not live_api" 대상)
# ══════════════════════════════════════════════════════════════════════

import backfill_indicator_history as bf


def test_to_iso():
    assert bf.to_iso("06/16/2026") == "2026-06-16"
    assert bf.to_iso("12/01/1999") == "1999-12-01"
    assert bf.to_iso("SKEW History") is None
    assert bf.to_iso("") is None


def test_parse_cboe_skew_filters_header_and_parses():
    """CBOE CSV: 헤더/주석 제외, 날짜행만 (date, parts[1]) round 2."""
    csv = (
        "Cboe SKEW Index\n"
        "Date,SKEW\n"
        "01/03/2022,145.31\n"
        "01/04/2022,138.029\n"
        "bad line ignored\n"
        "06/16/2026,144.32\n"
    )
    rows = bf.parse_cboe_skew(csv)
    assert rows == [
        ("2022-01-03", 145.31),
        ("2022-01-04", 138.03),   # round 2
        ("2026-06-16", 144.32),
    ]


def test_parse_cboe_skew_skips_nonnumeric():
    csv = "01/03/2022,abc\n01/04/2022,140.0\n"
    assert bf.parse_cboe_skew(csv) == [("2022-01-04", 140.0)]


def test_ratio_series_common_dates_only():
    """공통일만, 구리/금 round 6, gold>0."""
    copper = {"2026-06-15": 4.5, "2026-06-16": 4.6, "2026-06-17": 4.7}
    gold   = {"2026-06-16": 3400.0, "2026-06-17": 0.0, "2026-06-18": 3500.0}
    out = bf.ratio_series(copper, gold)
    # 06-16 공통 + gold>0 만 (06-17 gold=0 제외, 06-15/06-18 비공통)
    assert out == [("2026-06-16", round(4.6 / 3400.0, 6))]


def test_ratio_series_empty_when_no_overlap():
    assert bf.ratio_series({"2026-01-01": 4.0}, {"2026-02-01": 3000.0}) == []


def test_rolling_zscore_constant_skipped():
    """std=0(상수) 구간은 z 정의 불가 → skip (라이브 if std>0 와 동일)."""
    series = [("d1", 10.0), ("d2", 10.0), ("d3", 10.0)]
    assert bf.rolling_zscore(series, 3) == []


def test_rolling_zscore_known_values():
    """window 3, sample std(ddof=1): (1,2,3)→z(3)=+1.0 / (2,3,10)→z(10)≈+1.147."""
    series = [("a", 1.0), ("b", 2.0), ("c", 3.0), ("d", 10.0)]
    out = bf.rolling_zscore(series, 3)
    assert out[0] == ("c", 1.0)
    assert abs(out[1][1] - 1.1471) < 1e-3
