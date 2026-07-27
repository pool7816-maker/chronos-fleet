# ══════════════════════════════════════════════════════════════════════
# tests/test_freshness_integration.py — 신선도 4층 *배선* 적대적 검증
#
# 기존 테스트는 순수 함수(_frozen_days 등)만 검증 → "수학은 맞다"만 증명.
# 이 파일은 check_* 통합 함수를 실제 temp DB 에 돌려 DB쿼리→분류→WARN 방출
# 전 경로가 작동함을 증명 (명목상 구현 방지). 죽은 데이터 주입 시 잡는지 +
# 정상 데이터 오격발 안 하는지 양방향.
# ══════════════════════════════════════════════════════════════════════

from datetime import date, timedelta

import pytest

import health_check as hc


# ── 헬퍼 ────────────────────────────────────────────────────────────────

def _reset():
    hc._counts.update(OK=0, WARN=0, FAIL=0)


def _seed_const(temp_db, keyword, value, n_bdays, table="market_indicators"):
    """keyword 를 최근 n영업일 동일값으로 시딩 (동결 시뮬레이션)."""
    d, placed = date.today(), 0
    with temp_db.conn() as c:
        while placed < n_bdays:
            if d.weekday() < 5:
                c.execute(
                    f"INSERT OR REPLACE INTO {table}(date,keyword,value) "
                    f"VALUES(?,?,?)", (d.isoformat(), keyword, value))
                placed += 1
            d -= timedelta(days=1)


def _seed_varying(temp_db, keyword, n_bdays):
    """매 영업일 다른 값 (정상 변동)."""
    d, placed = date.today(), 0
    with temp_db.conn() as c:
        while placed < n_bdays:
            if d.weekday() < 5:
                c.execute(
                    "INSERT OR REPLACE INTO market_indicators(date,keyword,value) "
                    "VALUES(?,?,?)", (d.isoformat(), keyword, 100.0 + placed * 0.3))
                placed += 1
            d -= timedelta(days=1)


# ── ③ value-cadence 배선 (죽은값 적발 + skip/orphan 분류) ───────────────

def test_value_cadence_catches_dead_nonfred(temp_db, capsys):
    """비-FRED 일간 지표(PC_EQUITY)가 70일 동결 → 실제로 WARN 방출."""
    _seed_const(temp_db, "PC_EQUITY", 0.55, 70)
    _reset()
    hc.check_value_cadence(temp_db.path)
    out = capsys.readouterr().out
    assert hc._counts["WARN"] >= 1
    assert "PC_EQUITY" in out and "동결" in out


def test_value_cadence_skips_fred_keyword(temp_db, capsys):
    """FRED 키워드(UNRATE)는 평탄해도 스킵 — FRED 신선도가 권위."""
    _seed_const(temp_db, "UNRATE", 4.3, 70)   # 실업률 평탄(정상)
    _reset()
    hc.check_value_cadence(temp_db.path)
    out = capsys.readouterr().out
    assert "UNRATE" not in out                 # 스킵되어 언급조차 없음


@pytest.mark.parametrize(
    "keyword",
    [
        "M2_YOY",
        "M2_6M_ANN",
        "M2_YOY_IMPULSE_3M",
        "CAPEX_INFO_EQUIP_SW_YOY",
        "CAPEX_INFO_EQUIP_SW_QOQ_ANN",
    ],
)
def test_value_cadence_skips_fred_source_derived(
    temp_db, capsys, keyword,
):
    """FRED 원천 파생값은 원천 관측 신선도가 권위 — 중복 동결 WARN 금지."""
    _seed_const(temp_db, keyword, 1.0, 260)
    _reset()
    hc.check_value_cadence(temp_db.path)
    lines = capsys.readouterr().out.splitlines()
    assert not any(
        keyword in line and line.lstrip().startswith("[WARN]")
        for line in lines
    )


def test_value_cadence_orphan_to_info_not_warn(temp_db, capsys):
    """orphan(USSLIND)은 동결이어도 WARN 아닌 '정리 후보' OK 라인."""
    _seed_const(temp_db, "USSLIND", 1.72, 90)
    _reset()
    hc.check_value_cadence(temp_db.path)
    lines = capsys.readouterr().out.splitlines()
    ussl = [ln for ln in lines if "USSLIND" in ln]
    assert ussl, "USSLIND 가 출력에 없음 (orphan 분류 미작동)"
    # USSLIND 를 언급한 줄은 전부 [OK] (정리 후보), [WARN] 없어야 함
    assert all(ln.lstrip().startswith("[OK]") for ln in ussl), ussl
    assert any("정리 후보" in ln for ln in ussl)
    assert not any("USSLIND" in ln and ln.lstrip().startswith("[WARN]")
                   for ln in lines)


def test_value_cadence_no_false_positive_on_varying(temp_db, capsys):
    """정상 변동 일간 지표 → WARN 0 (오격발 없음)."""
    _seed_varying(temp_db, "PC_EQUITY", 30)
    _seed_varying(temp_db, "PC_TOTAL", 30)
    _reset()
    hc.check_value_cadence(temp_db.path)
    assert hc._counts["WARN"] == 0


# ── ④ manual freshness 배선 (사용자 입력 묵음 적발) ─────────────────────

def _seed_manual(temp_db, keyword, days_ago, value=50.0):
    d = (date.today() - timedelta(days=days_ago)).isoformat()
    with temp_db.conn() as c:
        c.execute("INSERT OR REPLACE INTO manual_indicators(date,keyword,value) "
                  "VALUES(?,?,?)", (d, keyword, value))


def test_manual_freshness_catches_stale(temp_db, capsys):
    """ISM 60일 전 입력(>45) → WARN / Bull-Bear 5일 전(<14) → OK."""
    _seed_manual(temp_db, "ISM_MANUFACTURING", 60)
    _seed_manual(temp_db, "ISM_SERVICES", 5)
    _seed_manual(temp_db, "Bull-Bear Spread", 5)
    _seed_manual(temp_db, "BofA_FMS_CASH", 5)
    _reset()
    hc.check_manual_freshness(temp_db.path)
    out = capsys.readouterr().out
    assert "ISM_MANUFACTURING" in out and "갱신 필요" in out
    assert hc._counts["WARN"] >= 1
    # 신선한 것들은 OK
    assert "Bull-Bear Spread" in out


def test_manual_freshness_missing_input_warns(temp_db, capsys):
    """수동 입력 자체가 없으면 WARN (regime 극단공포 입력 부재)."""
    _reset()
    hc.check_manual_freshness(temp_db.path)
    out = capsys.readouterr().out
    assert "입력 없음" in out
    assert hc._counts["WARN"] >= 4              # 4종 전부 없음


def test_manual_freshness_all_fresh_no_warn(temp_db):
    """전부 최근 입력 → manual WARN 0."""
    for kw in ("Bull-Bear Spread", "ISM_MANUFACTURING",
               "ISM_SERVICES", "BofA_FMS_CASH"):
        _seed_manual(temp_db, kw, 3)
    _reset()
    hc.check_manual_freshness(temp_db.path)
    assert hc._counts["WARN"] == 0


# ── ① FRED 관측 신선도 — 배선(전 시리즈 커버 + 제거분 제외) ─────────────

def test_fred_freshness_targets_cover_all_active():
    """_freshness_targets 가 FRED_INDICATORS 전 시리즈 커버 + 제거된
    USSLIND/TEDRATE 는 미포함 (전 시리즈 자동 순회 배선 검증)."""
    from config import FRED_INDICATORS
    targets = {t[0] for t in hc._freshness_targets()}
    active = {x["series"] for x in FRED_INDICATORS}
    assert targets == active                    # 정확히 활성 시리즈 전체
    assert "USSLIND" not in targets
    assert "TEDRATE" not in targets
    assert len(targets) >= 25                    # 30종 규모


def test_fred_cadence_override_applied():
    """주기별 허용일 오버라이드가 실제 발표 지연을 반영."""
    tmap = {t[0]: t[2] for t in hc._freshness_targets()}
    assert tmap.get("ICSA") == 21                # 주간
    assert tmap.get("GDP") == 220                # BEA Q2 발표일까지
    assert tmap.get("NCBEILQ027S") == 260        # Z.1 Q2 9월 발표일까지
    assert tmap.get("A679RC1Q027SBEA") == 220    # BEA GDP 표와 동일
    assert tmap.get("SAHMREALTIME") == 75        # 월간 기본


# ── ② flatline (check_freshness 내) — 배선 ──────────────────────────────

def test_flatline_section_catches_frozen_move(temp_db, capsys):
    """check_freshness 의 Yahoo 정체 점검이 MOVE 4영업일 동결 적발."""
    # VIX 도 있어야 섹션이 돌아감 (최근 수집일 점검)
    _seed_varying(temp_db, "VIX", 6)
    _seed_const(temp_db, "MOVE", 69.45, 5)
    _reset()
    hc.check_freshness(temp_db.path)
    out = capsys.readouterr().out
    assert "MOVE" in out and "정체" in out


def test_flatline_no_false_positive_on_varying_move(temp_db, capsys):
    """MOVE 정상 변동 → 정체 경고 없음."""
    _seed_varying(temp_db, "VIX", 6)
    _seed_varying(temp_db, "MOVE", 6)
    _reset()
    hc.check_freshness(temp_db.path)
    out = capsys.readouterr().out
    assert "MOVE 값 정상 변동" in out
