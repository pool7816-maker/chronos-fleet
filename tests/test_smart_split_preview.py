# ══════════════════════════════════════════════════════════════════════
# tests/test_smart_split_preview.py — Phase 19-④ 스마트 적립 미리보기
# temp_db 시딩 (외부 API 무관). 현행 70/30 룰 무변경(골든 동치) 포함.
# ══════════════════════════════════════════════════════════════════════

from datetime import date, timedelta

from analyzers import regime


def _bdays(n: int) -> list[str]:
    """오늘로 끝나는 영업일 n개 (오름차순)."""
    out, d = [], date.today()
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return list(reversed(out))


def _seed_prices(temp_db, ticker, prices, ret_1m=None):
    """영업일 가격 시계열 시딩. 마지막 행에 ret_1m 부착."""
    days = _bdays(len(prices))
    with temp_db.conn() as c:
        for i, (d, p) in enumerate(zip(days, prices)):
            r1m = ret_1m if (i == len(prices) - 1) else None
            c.execute(
                "INSERT OR REPLACE INTO portfolio_etf(date,ticker,price,ret_1m) "
                "VALUES(?,?,?,?)", (d, ticker, p, r1m))


def _make_series(n, vol_step, start=100.0, drift=0.001):
    """진동 시계열 — vol_step 이 클수록 변동성 큼."""
    out, p, sign = [], start, 1
    for _ in range(n):
        p = p * (1 + drift + sign * vol_step)
        out.append(round(p, 4))
        sign = -sign
    return out


def _seed_three_assets(temp_db, n=70):
    """QLD(고변동·모멘텀 1위) / RSSB(QLD와 corr≈1) / EDV(저변동·저상관)."""
    qld = _make_series(n, vol_step=0.020)
    rssb = [round(p * 0.3, 4) for p in qld]            # 완전 동행 (corr 1)
    edv = _make_series(n, vol_step=0.004)
    # EDV 를 QLD 와 역위상으로 (상관 음수)
    edv = []
    p, sign = 100.0, -1
    for _ in range(n):
        p = p * (1 + 0.001 + sign * 0.004)
        edv.append(round(p, 4))
        sign = -sign
    _seed_prices(temp_db, "QLD", qld, ret_1m=5.0)
    _seed_prices(temp_db, "RSSB", rssb, ret_1m=3.0)
    _seed_prices(temp_db, "EDV", edv, ret_1m=2.0)


def test_preview_corr_penalty_changes_rank2(temp_db):
    """현행 2위=RSSB(수익률), 미리보기 2위=EDV(corr 페널티)."""
    _seed_three_assets(temp_db)
    base = regime._compute_accumulation_split(holdings={})
    assert base["rank2"]["ticker"] == "RSSB"           # 골든 동치 — 현행 무변경
    out = regime._compute_smart_split_preview(holdings={})
    assert out["available"] is True, out
    assert out["rank1"]["ticker"] == "QLD"
    # RSSB adjusted = 3.0 − 3.0×1.0 = 0 < EDV adjusted ≈ 2.0 (corr≈±0)
    assert out["rank2"]["ticker"] == "EDV", out
    assert out["differs_from_current"] is True


def test_preview_vol_inverse_weighting(temp_db):
    """고변동 QLD 1위 비중 < 50% (저변동 EDV 가 역가중으로 더 큼)."""
    _seed_three_assets(temp_db)
    out = regime._compute_smart_split_preview(holdings={})
    assert out["rank1"]["pct"] < 0.5, out
    assert abs(out["rank1"]["pct"] + out["rank2"]["pct"] - 1.0) < 1e-6


def test_preview_insufficient_history(temp_db):
    """가격 이력 20일뿐 → 미리보기 미표시 (현행 split 은 정상)."""
    _seed_prices(temp_db, "QLD", _make_series(20, 0.02), ret_1m=5.0)
    _seed_prices(temp_db, "RSSB", _make_series(20, 0.01), ret_1m=3.0)
    base = regime._compute_accumulation_split(holdings={})
    assert base["available"] is True
    out = regime._compute_smart_split_preview(holdings={})
    assert out["available"] is False
    assert "부족" in out["reason"]


def test_preview_unavailable_when_no_candidates(temp_db):
    out = regime._compute_smart_split_preview(holdings={})
    assert out["available"] is False
