# ══════════════════════════════════════════════════════════════════════
# tests/test_liquidity_capex_labels.py — Phase L2 정보성 라벨러
#
# 4개 상태 라벨 + 괴리 매트릭스(시장 × 실물 × 집중). 매매 미연결 — 정보성.
# ══════════════════════════════════════════════════════════════════════

from analyzers import liquidity_capex as lc


def _seed(temp_db, **kw):
    # capex YoY 는 분기 FRED — 실제 관측일(과거)로 시딩(라벨러 min_age=35 가 수집일 dup 제외).
    from datetime import date, timedelta
    capex_obs = (date.today() - timedelta(days=100)).isoformat()
    for k, v in kw.items():
        if v is None:
            continue
        if k == "CAPEX_INFO_EQUIP_SW_YOY":
            temp_db.add_indicator(k, v, capex_obs)
        else:
            temp_db.add_indicator(k, v)


# ── 유동성 모멘텀 ───────────────────────────────────────────────
def test_liquidity_accel_decel_mixed(temp_db):
    _seed(temp_db, M2_YOY_IMPULSE_3M=0.9, M2_YOY=5.6)
    assert lc.assess_liquidity_capex()["liquidity"]["label"] == "가속"
    _seed(temp_db, M2_YOY_IMPULSE_3M=-0.9)
    assert lc.assess_liquidity_capex()["liquidity"]["label"] == "감속"
    _seed(temp_db, M2_YOY_IMPULSE_3M=0.1)
    assert lc.assess_liquidity_capex()["liquidity"]["label"] == "혼조"


def test_liquidity_accumulating_when_missing(temp_db):
    assert lc.assess_liquidity_capex()["liquidity"]["label"] == "축적중"


# ── 반도체 리더십 (1층 시장) ────────────────────────────────────
def test_semi_labels(temp_db):
    _seed(temp_db, SOXX_SPY_3M_CHANGE=2.0, SOXX_SPY_6M_CHANGE=5.0)
    assert lc.assess_liquidity_capex()["semi"]["label"] == "강화"
    _seed(temp_db, SOXX_SPY_3M_CHANGE=-2.0, SOXX_SPY_6M_CHANGE=-1.0)
    assert lc.assess_liquidity_capex()["semi"]["label"] == "피로"
    _seed(temp_db, SOXX_SPY_3M_CHANGE=-2.0, SOXX_SPY_6M_CHANGE=3.0)
    assert lc.assess_liquidity_capex()["semi"]["label"] == "약화"


def test_semi_accumulating_when_no_history(temp_db):
    # 비율만 있고 변화율 None → 축적중 (DB 이력 4~7개월 필요)
    _seed(temp_db, SOXX_SPY_RATIO=0.84)
    assert lc.assess_liquidity_capex()["semi"]["label"] == "축적중"


# ── 실물 capex 확인 (2층) ───────────────────────────────────────
def test_capex_expand(temp_db):
    _seed(temp_db, CAPEX_INFO_EQUIP_SW_YOY=18.7, CAPEX_INFO_EQUIP_SW_QOQ_ANN=26.9)
    out = lc.assess_liquidity_capex()["capex"]
    assert out["label"] == "확장" and out["asof"] is not None


def test_capex_decel_when_qoq_below_yoy(temp_db):
    # 분기 가속 < 연간 → 둔화 조짐
    _seed(temp_db, CAPEX_INFO_EQUIP_SW_YOY=10.0, CAPEX_INFO_EQUIP_SW_QOQ_ANN=2.0)
    assert lc.assess_liquidity_capex()["capex"]["label"] == "둔화"


def test_capex_unavailable(temp_db):
    assert lc.assess_liquidity_capex()["capex"]["label"] == "미확인"


def test_capex_stale_observation_downgraded(temp_db):
    # P3: 관측이 >210일 오래되면 미확인 강등(발표 지연/중단)
    from datetime import date, timedelta
    old = (date.today() - timedelta(days=240)).isoformat()
    temp_db.add_indicator("CAPEX_INFO_EQUIP_SW_YOY", 18.0, old)
    out = lc.assess_liquidity_capex()["capex"]
    assert out["label"] == "미확인" and "오래됨" in out["reason"]


def test_capex_asof_excludes_collection_dup(temp_db):
    # P1a: 수집일 dup 가 있어도 asof 는 실제 FRED 관측일(분기말)을 가리켜야
    from datetime import date, timedelta
    obs = (date.today() - timedelta(days=100)).isoformat()
    temp_db.add_indicator("CAPEX_INFO_EQUIP_SW_YOY", 18.0, obs)   # 실제 관측일
    temp_db.add_indicator("CAPEX_INFO_EQUIP_SW_YOY", 18.0)        # 오늘 수집 dup
    out = lc.assess_liquidity_capex()["capex"]
    assert out["asof"] == obs                                     # 오늘 아닌 관측일
    assert out["label"] == "확장"


# ── Type 2 선행경보 (괴리 매트릭스) ─────────────────────────────
def test_type2_none_when_concentration_normal(temp_db):
    # 집중 정상(거품 낮음) → 시장이 꺾여도 경보 없음
    _seed(temp_db, BUBBLE_Z=0.10, SOXX_SPY_3M_CHANGE=-2.0, SOXX_SPY_6M_CHANGE=-1.0,
          CAPEX_INFO_EQUIP_SW_YOY=-1.0)
    assert lc.assess_liquidity_capex()["type2_lead"]["label"] == "없음"


def test_type2_watch_market_leads(temp_db):
    # 시장 약 + 집중 고점, 실물은 아직 확장 → 관찰(거짓경보 가능)
    _seed(temp_db, BUBBLE_Z=0.55, SOXX_SPY_3M_CHANGE=-2.0, SOXX_SPY_6M_CHANGE=-1.0,
          CAPEX_INFO_EQUIP_SW_YOY=18.0, CAPEX_INFO_EQUIP_SW_QOQ_ANN=20.0)
    assert lc.assess_liquidity_capex()["type2_lead"]["label"] == "관찰"


def test_type2_alert_full_combo(temp_db):
    # 시장 피로 + 실물 둔화 + 집중 고점 → 경계(확정 피로)
    _seed(temp_db, BUBBLE_Z=0.70, SOXX_SPY_3M_CHANGE=-3.0, SOXX_SPY_6M_CHANGE=-2.0,
          CAPEX_INFO_EQUIP_SW_YOY=-2.0, QQQ_SPY_30D_CHANGE=-4.0)
    out = lc.assess_liquidity_capex()["type2_lead"]
    assert out["label"] == "경계"
    assert "백테" in out["calib"]                  # 검증 맥락 캡션


def test_type2_calib_present_per_label(temp_db):
    # 없음/관찰/경계 각 라벨에 calib 키 존재(없음은 빈 문자열)
    _seed(temp_db, BUBBLE_Z=0.10)                  # 집중 정상 → 없음
    assert lc.assess_liquidity_capex()["type2_lead"]["calib"] == ""


def test_type2_watch_real_leads_market_lags(temp_db):
    # 실물 둔화 + 집중 고점, 시장은 아직 강 → 관찰(후행 신중)
    _seed(temp_db, BUBBLE_Z=0.55, SOXX_SPY_3M_CHANGE=2.0, SOXX_SPY_6M_CHANGE=3.0,
          CAPEX_INFO_EQUIP_SW_YOY=-1.0, QQQ_SPY_30D_CHANGE=1.0)
    assert lc.assess_liquidity_capex()["type2_lead"]["label"] == "관찰"
