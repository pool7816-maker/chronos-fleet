# ══════════════════════════════════════════════════════════════════════
# tests/test_bond_vol_proxy.py — M3-lite 거친 채권변동성 추정 (정보성)
#
# ^MOVE 깜깜이 시 ^TNX 실현변동성으로 평온/주의/높음 버킷. 격발 미연결.
# ══════════════════════════════════════════════════════════════════════

from analyzers import bond_vol_proxy as bvp


def _seed_tnx(temp_db, daily_changes_bp):
    """TNX 시계열 시딩 — 4.0%에서 시작, 일별 bp 변화 적용(과거→오늘 순으로 저장)."""
    from datetime import date, timedelta
    n = len(daily_changes_bp) + 1
    vals, v = [], 4.0
    vals.append(v)
    for c in daily_changes_bp:
        v += c / 100.0          # bp → %
        vals.append(round(v, 4))
    base = date.today()
    with temp_db.conn() as c:
        for i, val in enumerate(vals):
            d = (base - timedelta(days=(n - 1 - i))).isoformat()
            c.execute("INSERT OR REPLACE INTO market_indicators(date,keyword,value) "
                      "VALUES(?,?,?)", (d, "TNX", val))


def test_none_when_insufficient(temp_db):
    _seed_tnx(temp_db, [1.0] * 5)               # 너무 짧음
    assert bvp.estimate_bond_vol() is None


def test_calm_when_low_vol(temp_db):
    # 일간 변화 ~1bp 교대 → 실현변동성 낮음 → 보정 후 평온권
    _seed_tnx(temp_db, [1.0, -1.0] * 15)
    out = bvp.estimate_bond_vol()
    assert out is not None
    assert out["bucket"] == "평온"
    assert "격발 부적합" in out["label"]


def test_high_when_big_swings(temp_db):
    # 일간 변화 ~12bp 교대 → 실현변동성 큼 → 높음권
    _seed_tnx(temp_db, [12.0, -12.0] * 15)
    out = bvp.estimate_bond_vol()
    assert out is not None and out["bucket"] == "높음"


def test_proxy_move_on_move_scale(temp_db):
    # 보정값이 MOVE 척도(수십~백수십)로 나오는지
    _seed_tnx(temp_db, [5.0, -5.0] * 15)
    out = bvp.estimate_bond_vol()
    assert out is not None and 40 < out["proxy_move"] < 250
