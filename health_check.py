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


def main() -> int:
    print("═" * 50)
    print("  크로노스 함대 — 시스템 점검 (health_check)")
    print(f"  실행 시각: {datetime.now():%Y-%m-%d %H:%M:%S}")
    print("═" * 50)

    db_path = check_paths()
    check_secrets(db_path)
    check_schema(db_path)
    check_freshness(db_path)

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
