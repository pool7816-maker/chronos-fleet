# ══════════════════════════════════════════════
# 크로노스 함대 — 운영 점검 도구 (Phase 14-③)
# ──────────────────────────────────────────────
# "지금 시스템이 정상인가?" 를 한 번에 확인한다.
# 노트북(C:\) / 데스크탑(D:\) 어디서나 실행 가능.
#
# 사용:
#   python -X utf8 health_check.py
#   → [OK]/[WARN]/[FAIL] 로 항목별 상태 출력. FAIL 있으면 종료코드 1.
# ══════════════════════════════════════════════

import os
import sys
import sqlite3
from datetime import datetime, date

# ── 상태 누적기 ───────────────────────────────────
_counts = {"OK": 0, "WARN": 0, "FAIL": 0}


def _ok(msg: str) -> None:
    _counts["OK"] += 1
    print(f"[OK]   {msg}")


def _warn(msg: str) -> None:
    _counts["WARN"] += 1
    print(f"[WARN] {msg}")


def _fail(msg: str) -> None:
    _counts["FAIL"] += 1
    print(f"[FAIL] {msg}")


def _section(title: str) -> None:
    print(f"\n── {title} " + "─" * max(0, 40 - len(title)))


# ── 점검 본체 ─────────────────────────────────────

def check_paths():
    _section("경로")
    repo = os.path.dirname(os.path.abspath(__file__))
    _ok(f"Repo path: {repo}")

    try:
        from database import DB_PATH as DB_DATABASE
    except Exception as e:  # pragma: no cover
        _fail(f"database.py import 실패: {e}")
        return None

    _ok(f"DB path (실사용): {DB_DATABASE}")

    # config.DB_PATH 와 database.DB_PATH 불일치 점검 (DB 갈림 방지)
    try:
        from config import DB_PATH as DB_CONFIG
        if os.path.normcase(os.path.abspath(DB_CONFIG)) != \
           os.path.normcase(os.path.abspath(DB_DATABASE)):
            _warn(f"config.DB_PATH 가 database.DB_PATH 와 다름 "
                  f"(config={DB_CONFIG}) — config 의 DB_PATH 직접 import 금지")
        else:
            _ok("config.DB_PATH == database.DB_PATH")
    except Exception:
        pass

    # G드라이브 사용 vs 로컬 fallback
    if "chronos-fleet-db" in DB_DATABASE:
        _ok("DB 위치: Google Drive (공용 동기화)")
    else:
        _warn(f"DB 위치: 로컬 fallback ({DB_DATABASE}) — G드라이브 미탐지. "
              f"다른 PC 와 DB 가 분리됩니다.")

    if os.path.exists(DB_DATABASE):
        size_mb = os.path.getsize(DB_DATABASE) / (1024 * 1024)
        _ok(f"DB 파일 존재 ({size_mb:.1f} MB)")
    else:
        _fail(f"DB 파일 없음: {DB_DATABASE} — init_db() 필요")

    return DB_DATABASE


def check_secrets(db_path: str | None):
    _section("secrets / API 키")
    if not db_path:
        _warn("DB 경로 미확정 — secrets 점검 생략")
        return
    secrets_path = os.path.join(os.path.dirname(db_path), "secrets.json")
    if os.path.exists(secrets_path):
        _ok(f"secrets.json 존재: {secrets_path}")
    else:
        _warn(f"secrets.json 없음: {secrets_path}")

    try:
        from database import get_fred_key, get_anthropic_key, get_gemini_key
    except Exception as e:
        _warn(f"키 getter import 실패: {e}")
        return

    if get_fred_key():
        _ok("FRED_API_KEY 존재")
    else:
        _fail("FRED_API_KEY 없음 — 매일 수집(collect_all) 불가")

    if get_anthropic_key():
        _ok("ANTHROPIC_API_KEY 존재")
    else:
        _warn("ANTHROPIC_API_KEY 없음 — Claude AI 분석 비활성")

    if get_gemini_key():
        _ok("GEMINI_API_KEY 존재")
    else:
        _warn("GEMINI_API_KEY 없음 — Gemini AI 분석 비활성")


# 시스템이 의존하는 핵심 테이블 (없으면 init 필요)
_CRITICAL_TABLES = ["regime_log", "market_indicators", "portfolio_etf"]
_CORE_TABLES = [
    "portfolio_holdings", "trades", "hysteresis_state", "action_log",
    "qqq_sma", "put_call_history", "manual_indicators",
    "period_snapshot", "period_document", "portfolio_daily_state",
    "early_warning_log", "scenario_log",
]

# Phase 12/13/14 필수 컬럼
_REQUIRED_COLUMNS = {
    "portfolio_etf": ["mdd_52w"],
    "regime_log": [
        "layer0_score", "light_4tier",                       # Phase 12
        "scenario_type", "golden_signal", "panic_release",   # Phase 13
        "skew_divergence", "vix_move_joint",
    ],
}


def check_schema(db_path: str | None):
    _section("DB 스키마")
    if not db_path or not os.path.exists(db_path):
        _warn("DB 없음 — 스키마 점검 생략")
        return
    try:
        con = sqlite3.connect(db_path)
    except Exception as e:
        _fail(f"DB 연결 실패: {e}")
        return
    try:
        rows = con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        tables = {r[0] for r in rows}

        for t in _CRITICAL_TABLES:
            if t in tables:
                _ok(f"테이블: {t}")
            else:
                _fail(f"핵심 테이블 누락: {t}")

        missing_core = [t for t in _CORE_TABLES if t not in tables]
        if missing_core:
            _warn(f"코어 테이블 누락: {', '.join(missing_core)}")
        else:
            _ok(f"코어 테이블 {len(_CORE_TABLES)}종 모두 존재")

        for tbl, cols in _REQUIRED_COLUMNS.items():
            if tbl not in tables:
                continue
            info = con.execute(f"PRAGMA table_info({tbl})").fetchall()
            have = {c[1] for c in info}
            for col in cols:
                if col in have:
                    _ok(f"{tbl}.{col}")
                else:
                    _fail(f"컬럼 누락: {tbl}.{col} — migrate 필요")
    finally:
        con.close()


def check_freshness(db_path: str | None):
    _section("수집 신선도 / 로그")
    if db_path and os.path.exists(db_path):
        try:
            con = sqlite3.connect(db_path)
            row = con.execute(
                "SELECT MAX(date) FROM market_indicators WHERE keyword='VIX'"
            ).fetchone()
            con.close()
            latest = row[0] if row else None
            if latest:
                try:
                    d = datetime.strptime(latest[:10], "%Y-%m-%d").date()
                    age = (date.today() - d).days
                except ValueError:
                    age = None
                if age is None:
                    _ok(f"최근 수집일(VIX): {latest}")
                elif age <= 3:
                    _ok(f"최근 수집일(VIX): {latest} ({age}일 전)")
                else:
                    _warn(f"최근 수집일(VIX): {latest} ({age}일 전) — 수집 지연")
            else:
                _warn("market_indicators 에 VIX 데이터 없음")
        except Exception as e:
            _warn(f"수집일 조회 실패: {e}")

        # v2026.06.13 — Yahoo 일간 지표 값 정체(flatline) 점검
        # (MOVE 사건: ^MOVE 가 yfinance 에서 갱신 안 돼 값 고정 → 날짜는
        #  신선하나 채권 발작 격발 무력화. DB 날짜로는 감지 불가)
        try:
            from config import DATA_QUALITY as _DQ
            fl_days = _DQ.get("flatline_days", 4)
            con = sqlite3.connect(db_path)
            for kw in _DQ.get("flatline_watch", []):
                vals = [r[0] for r in con.execute(
                    "SELECT value FROM market_indicators WHERE keyword=? "
                    "AND value IS NOT NULL "
                    "AND strftime('%w', date) NOT IN ('0','6') "
                    "ORDER BY date DESC LIMIT ?", (kw, fl_days)).fetchall()]
                if len(vals) >= fl_days and len(set(vals)) == 1:
                    _warn(f"{kw} 값 정체 — {fl_days}영업일 연속 {vals[0]:g} 고정 "
                          f"(데이터 소스 갱신 확인 필요 — 격발 입력 무력화 위험)")
                elif len(vals) >= fl_days:
                    _ok(f"{kw} 값 정상 변동")
            con.close()
        except Exception as e:
            _warn(f"Yahoo 정체 점검 실패: {e}")

    repo = os.path.dirname(os.path.abspath(__file__))
    logs_dir = os.path.join(repo, "logs")
    if os.path.isdir(logs_dir):
        _ok(f"logs 폴더 존재: {logs_dir}")
    else:
        _warn(f"logs 폴더 없음 (run_collect.bat 최초 실행 시 자동 생성): {logs_dir}")

    if db_path:
        backups = os.path.join(os.path.dirname(db_path), "backups")
        if os.path.isdir(backups):
            n = len([f for f in os.listdir(backups) if f.endswith(".db")])
            _ok(f"백업 폴더 존재 ({n}개): {backups}")
        else:
            _warn("백업 폴더 없음 — backup_db.py 미실행")


# ── v2026.06.13: 값 변화 주기(value-cadence) 점검 — 네트워크 무관 (DB 만) ──
# 핵심 통찰: save_indicators 가 모든 값을 '오늘' 날짜로 저장 → DB 날짜는
# 항상 신선해 죽은 값(USSLIND 6년/TED 4년)을 날짜로는 못 잡는다. '값이
# 마지막으로 바뀐 지 며칠'을 보면 FRED·Yahoo·CBOE·수동 전부 네트워크 없이
# 죽은 시리즈를 잡는다 (USSLIND/TED 를 DB 만으로 자동 적발했을 점검).
_CADENCE_DAILY, _CADENCE_WEEKLY, _CADENCE_MONTHLY, _CADENCE_QUARTER = 6, 12, 45, 135

_CAD_DAILY_KW = {
    "VIX", "VIX3M", "VXN", "MOVE", "TNX", "NDX", "INX", "RUT", "IWM", "AGG",
    "SOXX", "USD/KRW", "DXY", "GLD", "CPER", "TLT", "WTI", "HYG", "SKEW",
    "PC_EQUITY", "PC_TOTAL", "PC_INDEX", "GRID", "VIX_MA5", "HY_SPREAD",
    "IG_SPREAD", "STLFSI4", "T10Y2Y", "T10YIE", "T5YIE", "DFII10",
    "HY_IG_SPREAD", "REAL_RATE", "COPPER_GOLD_RATIO", "NDX_SPY_RATIO",
    "RSP_SPY_RATIO", "VIX_TERM_RATIO", "USDKRW_ZSCORE", "ERP",
    "SP500_EARNINGS_YIELD", "QQQ_SPY_30D_CHANGE",
}
_CAD_WEEKLY_KW = {"ICSA", "NFCI_LEVERAGE", "CONT_CLAIMS", "INDEED_POSTINGS"}
_CAD_QUARTER_KW = {"GDP", "NCBEILQ027S", "BUFFETT_INDICATOR"}
# 그 외(월간 FRED + derived + 수동 서베이)는 기본 MONTHLY


def _cadence_limit(keyword: str) -> int:
    if keyword in _CAD_DAILY_KW:
        return _CADENCE_DAILY
    if keyword in _CAD_WEEKLY_KW:
        return _CADENCE_WEEKLY
    if keyword in _CAD_QUARTER_KW:
        return _CADENCE_QUARTER
    return _CADENCE_MONTHLY


def _frozen_days(rows, today):
    """값이 마지막으로 바뀐 뒤 경과일 (rows=[(date,value)] 최신순).

    전부 동일값이면 윈도우 最古 행 기준(≥). 빈 입력은 None.
    """
    if not rows:
        return None
    latest = rows[0][1]
    for ds, v in rows:
        if v != latest:
            try:
                return (today - datetime.strptime(str(ds)[:10], "%Y-%m-%d").date()).days
            except ValueError:
                return None
    try:
        return (today - datetime.strptime(str(rows[-1][0])[:10], "%Y-%m-%d").date()).days
    except ValueError:
        return None


def check_value_cadence(db_path: str | None):
    """전 지표(market_indicators + manual_indicators)의 값 동결 점검.

    날짜는 항상 '오늘'이라 신선 → 값이 주기 이상 안 바뀌면 발표 중단/수집
    실패 의심. 네트워크 무관 (DB 만) — USSLIND/TED 류를 전 소스에서 자동 적발.
    """
    _section("값 변화 주기 (DB — 네트워크 무관)")
    if not (db_path and os.path.exists(db_path)):
        _warn("DB 경로 없음 — 값 주기 점검 생략")
        return
    today = date.today()
    try:
        con = sqlite3.connect(db_path)
        # 성장/인플레 점수 입력 키워드 (오염 시 영향 큼 — 표기용)
        try:
            from analyzers.period_analytics import INDICATOR_SCORE_RULES
            score_inputs = set(INDICATOR_SCORE_RULES.keys())
        except Exception:
            score_inputs = set()

        frozen_hits = []
        for table, key_col, val_col in (
            ("market_indicators", "keyword", "value"),
            ("manual_indicators", "keyword", "value"),
        ):
            try:
                kws = [r[0] for r in con.execute(
                    f"SELECT DISTINCT {key_col} FROM {table}").fetchall()]
            except Exception:
                continue
            for kw in kws:
                rows = con.execute(
                    f"SELECT date, {val_col} FROM {table} WHERE {key_col}=? "
                    f"AND {val_col} IS NOT NULL ORDER BY date DESC LIMIT 500",
                    (kw,)).fetchall()
                fd = _frozen_days(rows, today)
                if fd is None:
                    continue
                limit = _cadence_limit(kw)
                if fd > limit:
                    tag = " [점수입력]" if kw in score_inputs else ""
                    src = "수동" if table == "manual_indicators" else "자동"
                    frozen_hits.append((fd, kw, limit, tag, src))

        if not frozen_hits:
            _ok("전 지표 값이 주기 내 정상 변동")
        else:
            frozen_hits.sort(reverse=True)
            for fd, kw, limit, tag, src in frozen_hits:
                _warn(f"{kw}({src}){tag}: 값 {fd}일째 동결 (허용 {limit}일) — "
                      f"발표 중단/수집 실패 의심")
        con.close()
    except Exception as e:
        _warn(f"값 주기 점검 실패: {e}")


# ── Phase 18-⓪: FRED 시리즈별 관측 신선도 ────────────────────────────
# 핵심: fetch_one 은 발표 중단된 시리즈도 마지막 관측값을 계속 반환하고
# DB 에는 수집일(오늘)로 저장되므로 **DB 날짜로는 stale 감지 불가**.
# FRED 관측일(observation date) 자체를 직접 확인해야 한다.
# (series_id, 라벨, 허용 경과일 = 발표 주기 + 유예)
# Phase 20-④ (v2026.06.13): 정적 4종 → config.FRED_INDICATORS **전 시리즈**
# 자동 순회. USSLIND 형 사고(발표 중단이 수집 성공으로 위장)의 잔여 표면적 소거.
# 발표 주기별 허용 경과일 — 기본 75일(월간), 아래는 오버라이드.
_FRED_CADENCE_OVERRIDE = {
    # 주간
    "ICSA": 21, "NFCI_LEVERAGE": 21, "CONT_CLAIMS": 21,
    # 일간 (영업일 발표)
    "HY_SPREAD": 12, "IG_SPREAD": 12, "T10Y2Y": 12, "T10YIE": 12,
    "T5YIE": 12, "DFII10": 12, "STLFSI4": 12,
    # 분기 — 발표 랙(분기말+~90일) + 다음 분기 대기(~90일) 수용
    "GDP": 200, "NCBEILQ027S": 200,
    # Indeed (일간 지수, 발표 랙 큼)
    "INDEED_POSTINGS": 30,
}


def _freshness_targets() -> list[tuple[str, str, int]]:
    """(series_id, 라벨, 허용일) — FRED_INDICATORS 전체에서 생성."""
    try:
        from config import FRED_INDICATORS
    except Exception:
        return []
    return [(x["series"], x.get("label_kr", x["keyword"]),
             _FRED_CADENCE_OVERRIDE.get(x["keyword"], 75))
            for x in FRED_INDICATORS]


def check_fred_observation_freshness():
    """FRED 전 수집 시리즈의 최종 관측일 점검 (네트워크 필요).

    예: USSLIND 가 발표 중단돼도 수집은 조용히 '성공'하므로
    성장 점수(가중 0.15)가 묵은 값으로 오염된다 — 여기서만 걸린다.
    (실적: 2026-06-13 첫 실행에서 USSLIND 2020-02 중단 적발)
    """
    _section("FRED 관측 신선도 (네트워크 — 전 시리즈)")
    try:
        from collectors.fred import fetch_observations
    except Exception as e:
        _warn(f"collectors.fred import 실패 — 건너뜀: {e}")
        return
    for series_id, label, max_age in _freshness_targets():
        try:
            obs = fetch_observations(series_id, limit=1)
        except Exception as e:
            _warn(f"{label}({series_id}) 조회 실패 — 건너뜀: {e}")
            continue
        if not obs:
            _warn(f"{label}({series_id}) 관측 없음 — API 키/네트워크 확인")
            continue
        obs_date = obs[0][0][:10]
        try:
            age = (date.today() - datetime.strptime(obs_date, "%Y-%m-%d").date()).days
        except ValueError:
            _warn(f"{label}({series_id}) 관측일 파싱 실패: {obs_date}")
            continue
        if age <= max_age:
            _ok(f"{label}: 최종 관측 {obs_date} ({age}일 전)")
        else:
            _warn(f"{label}: 최종 관측 {obs_date} ({age}일 전) — "
                  f"발표 중단/지연 의심. 성장 점수 입력이면 교체 검토")


def main() -> int:
    print("═" * 50)
    print("  크로노스 함대 — 시스템 점검 (health_check)")
    print(f"  실행 시각: {datetime.now():%Y-%m-%d %H:%M:%S}")
    print("═" * 50)

    db_path = check_paths()
    check_secrets(db_path)
    check_schema(db_path)
    check_freshness(db_path)
    check_value_cadence(db_path)
    check_fred_observation_freshness()

    _section("요약")
    print(f"  OK={_counts['OK']}  WARN={_counts['WARN']}  FAIL={_counts['FAIL']}")
    if _counts["FAIL"]:
        print("  ❌ FAIL 항목이 있습니다 — 위 [FAIL] 줄을 확인하세요.")
        return 1
    if _counts["WARN"]:
        print("  ⚠️  경고가 있으나 치명적이지 않습니다.")
        return 0
    print("  ✅ 모든 항목 정상.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
