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

import json
import os
import sys
import sqlite3
from datetime import datetime, date
from pathlib import Path
from zoneinfo import ZoneInfo

# ── 상태 누적기 ───────────────────────────────────
_counts = {"OK": 0, "WARN": 0, "FAIL": 0}


def _kst_today() -> date:
    return datetime.now(ZoneInfo("Asia/Seoul")).date()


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
        from database import get_database_status
        status = get_database_status()
    except Exception as e:  # pragma: no cover
        _fail(f"database.py import 실패: {e}")
        return None

    if not status.target:
        _fail(f"DB 경로 확정 실패 [{status.error_code}]: {status.message}")
        if status.candidates:
            _warn(f"발견 후보 {len(status.candidates)}개: {status.candidates}")
        return None

    DB_DATABASE = status.target.path
    _ok(f"DB path (실사용): {DB_DATABASE}")
    _ok(f"DB 해상: mode={status.target.mode}, source={status.target.source}, "
        f"shared_candidates={len(status.candidates)}")

    if status.target.mode == "shared":
        _ok("DB 위치: Google Drive 공용 원장 (fail-closed)")
    else:
        _warn(f"DB 위치: 명시적 local-dev ({DB_DATABASE}) — 운영 수집 금지")

    if os.path.exists(DB_DATABASE):
        size_mb = os.path.getsize(DB_DATABASE) / (1024 * 1024)
        _ok(f"DB 파일 존재 ({size_mb:.1f} MB)")
    else:
        _fail(f"DB 파일 없음: {DB_DATABASE} — 자동 생성하지 않음")

    return DB_DATABASE


def _writer_stamp_verdict(stamp: dict | None, now: datetime, hostname: str,
                          grace_min: int) -> tuple[str, str]:
    """기록자 스탬프 교차 점검 (순수 함수 — P25-Q1).

    반환 (level, msg) — level ∈ {"ok", "warn"}.
    다른 호스트가 grace_min 분 이내(또는 미래 시각 = 시계 왜곡)에 기록했으면
    warn: Drive 동기화 미완 상태에서 이 PC 가 쓰면 파일 포크 위험.
    """
    if not stamp or not stamp.get("hostname"):
        return "ok", "writer 스탬프 없음 (첫 수집 전 — 다음 수집부터 기록)"
    host = stamp["hostname"]
    if host == hostname:
        return "ok", f"마지막 기록자 = 현재 PC ({host})"
    try:
        wrote = datetime.strptime(stamp.get("written_at", ""),
                                  "%Y-%m-%d %H:%M:%S")
        age_min = (now - wrote).total_seconds() / 60.0
    except (ValueError, TypeError):
        return "warn", (f"다른 PC({host}) 기록 — 시각 파싱 불가. "
                        f"Drive 동기화 완료 확인 후 작업 권장")
    if age_min < grace_min:
        return "warn", (f"다른 PC({host})가 {max(age_min, 0):.0f}분 전 기록 — "
                        f"Drive 동기화 완료 확인 후 작업 (여유 {grace_min}분)")
    return "ok", f"마지막 기록자 {host} ({age_min / 60:.1f}시간 전 — 여유 충분)"


def check_db_integrity(db_path: str | None):
    """P25-Q1: 부패(quick_check) / 멀티 PC 교차 기록 / 저널 잔존물.

    수집 경로는 백업 직후 integrity_check 가 이미 지킨다(§41 G-2a) —
    여기는 **수동 실행 PC**(작업 시작 전 노트북 등)의 사전 점검용.
    """
    _section("DB 무결성 (P25-Q1)")
    if not db_path or not os.path.exists(db_path):
        _warn("DB 파일 없음 — 무결성 점검 생략")
        return

    # ① PRAGMA quick_check — 부패 조기 적발
    try:
        con = sqlite3.connect(db_path)
        try:
            row = con.execute("PRAGMA quick_check").fetchone()
        finally:
            con.close()
        if row and row[0] == "ok":
            _ok("PRAGMA quick_check: ok")
        else:
            _fail(f"PRAGMA quick_check 실패: {row[0] if row else None} — "
                  f"backup_db 최근본 복원 검토")
    except Exception as e:
        _fail(f"quick_check 실행 불가(파일 손상 의심): {e}")

    # ② 권위·원장 테이블의 미래 기준일 — 현재 판정 오염과 입력 우회를 조기 적발.
    dated_authority = {
        "market_indicators": "date",
        "manual_indicators": "date",
        "indicator_meta": "observation_date",
        "portfolio_etf": "date",
        "portfolio_snapshot_meta": "date",
        "portfolio_daily_state": "date",
        "portfolio_holdings": "date",
        "regime_log": "date",
        "trades": "date",
        "hysteresis_state": "date",
        "action_log": "date",
        "strategy_policy_snapshot": "as_of_date",
        "position_checkpoint": "as_of_date",
    }
    future_rows = []
    try:
        con = sqlite3.connect(db_path)
        try:
            tables = {
                row[0] for row in con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")
            }
            today_iso = _kst_today().isoformat()
            for table, column in dated_authority.items():
                if table not in tables:
                    continue
                columns = {
                    row[1] for row in con.execute(f'PRAGMA table_info("{table}")')
                }
                if column not in columns:
                    continue
                row = con.execute(
                    f'SELECT MIN("{column}") FROM "{table}" WHERE "{column}">?',
                    (today_iso,),
                ).fetchone()
                if row and row[0]:
                    future_rows.append(f"{table}.{column}={row[0]}")
        finally:
            con.close()
        if future_rows:
            _fail("미래 기준일 행 감지: " + ", ".join(future_rows))
        else:
            _ok("권위·원장 테이블 미래 기준일 없음")
    except Exception as e:
        _warn(f"미래 기준일 점검 불가: {e}")

    # ③ 기록자 스탬프 — 동기화 지연 중 교차 실행 적발
    try:
        import json
        import socket
        from config import DB_SYNC_GRACE_MIN
        from database import writer_stamp_path
        spath = writer_stamp_path(db_path)
        stamp = None
        if os.path.exists(spath):
            with open(spath, encoding="utf-8") as f:
                stamp = json.load(f)
        level, msg = _writer_stamp_verdict(
            stamp, datetime.now(), socket.gethostname(), DB_SYNC_GRACE_MIN)
        (_ok if level == "ok" else _warn)(msg)
    except Exception as e:
        _warn(f"writer 스탬프 점검 불가: {e}")

    # ④ 저널 잔존물 — 쓰기 중이거나 비정상 종료 흔적
    residue = [os.path.basename(p)
               for p in (db_path + "-journal", db_path + "-wal",
                         db_path + "-shm")
               if os.path.exists(p)]
    if residue:
        _warn(f"저널 잔존물 감지: {residue} — 다른 프로세스가 쓰는 중이거나 "
              f"비정상 종료 흔적 (Streamlit/수집 프로세스 확인)")
    else:
        _ok("저널 잔존물 없음 (-journal/-wal/-shm)")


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

    # v2026.07.12: OpenAI 는 선택 키 — 없어도 WARN 아님 (ChatGPT 모델만 비표시)
    try:
        from database import get_openai_key
        if get_openai_key():
            _ok("OPENAI_API_KEY 존재 (ChatGPT Luna/Sol 활성)")
        else:
            _ok("ⓘ OPENAI_API_KEY 미설정 — 선택 (ChatGPT 모델 비표시, 기입 시 자동 활성)")
    except Exception:
        pass


# 시스템이 의존하는 핵심 테이블 (없으면 init 필요)
_CRITICAL_TABLES = ["regime_log", "market_indicators", "portfolio_etf"]
_CORE_TABLES = [
    "portfolio_holdings", "trades", "hysteresis_state", "action_log",
    "qqq_sma", "put_call_history", "manual_indicators",
    "period_snapshot", "period_document", "portfolio_daily_state",
    "early_warning_log", "scenario_log",
    "indicator_meta", "collection_run", "collection_stage",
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

        from schema_migrations import inspect_schema
        migration = inspect_schema(con)
        if migration.compatible:
            _ok(f"schema migration version "
                f"{migration.current_version}/{migration.expected_version}")
        elif migration.issues:
            _fail(f"schema migration 불일치: {migration.issues}")
        else:
            _warn(f"schema migration 필요: current={migration.current_version}, "
                  f"expected={migration.expected_version}, "
                  f"pending={migration.pending_versions}")
    finally:
        con.close()


def check_writer_lease(db_path: str | None):
    _section("지정 기록자 / 수집 lease")
    if not db_path:
        _warn("DB 경로 미확정 — writer/lease 점검 생략")
        return
    try:
        import socket
        from collect_lease import expected_writer_host, get_active_lease
        expected = expected_writer_host()
        actual = socket.gethostname()
        if actual.casefold() == expected.casefold():
            _ok(f"primary writer host 일치: {actual}")
        else:
            _warn(f"현재 PC read-only: actual={actual}, writer={expected}")

        lease = get_active_lease()
        if not lease:
            _ok("활성 수집 lease 없음")
            return
        try:
            expiry = datetime.fromisoformat(lease["expires_at"])
            now = datetime.now(expiry.tzinfo) if expiry.tzinfo else datetime.now()
            stale = expiry <= now
        except (TypeError, ValueError):
            stale = False
            _warn(f"lease 만료시각 파싱 불가: {lease.get('expires_at')}")
        verdict = _warn if stale else _ok
        verdict(
            f"{'stale' if stale else 'active'} lease: "
            f"host={lease['hostname']} pid={lease['pid']} "
            f"source={lease['source']} run_id={lease['run_id']}")
    except sqlite3.OperationalError as exc:
        _warn(f"collect_lease 미준비 — migrate_db.py --apply 필요: {exc}")
    except Exception as exc:
        _warn(f"writer/lease 점검 불가: {exc}")


def check_collection_lineage(
    db_path: str | None,
    runtime_status_path: str | Path | None = None,
):
    """Phase 32 실행 상태와 indicator lineage가 실제 DB에 남는지 점검."""
    _section("수집 실행 상태 / 데이터 lineage (Phase 32)")
    con = None
    try:
        from collect_runtime import read_runtime_status

        runtime = read_runtime_status(
            Path(runtime_status_path) if runtime_status_path else None
        ) if runtime_status_path else read_runtime_status()
        if runtime is None:
            _warn("자동 수집 런타임 원장 없음 — DB의 과거 성공만으로 정상 판정 금지")
        elif runtime.get("status") == "failed":
            _fail(
                "최근 자동 수집 런타임 failed: "
                f"{runtime.get('finished_at') or runtime.get('started_at')} · "
                f"{runtime.get('error_summary') or '원인 기록 없음'}"
            )
        elif runtime.get("status") == "running":
            _warn(f"자동 수집 실행 중: {runtime.get('started_at')}")
        elif runtime.get("status") == "ok":
            _ok(f"최근 자동 수집 런타임 ok: {runtime.get('finished_at')}")
        else:
            _fail(f"자동 수집 런타임 상태 오류: {runtime.get('status')!r}")
    except Exception as exc:
        _fail(f"자동 수집 런타임 원장 읽기 실패: {type(exc).__name__}: {exc}")
    if not db_path:
        _warn("DB 경로 미확정 — lineage 점검 생략")
        return
    try:
        con = sqlite3.connect(db_path)
        tables = {
            row[0] for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
        required = {"indicator_meta", "collection_run", "collection_stage"}
        missing_tables = sorted(required - tables)
        if missing_tables:
            _warn(f"Phase 32 테이블 없음: {', '.join(missing_tables)}")
            return
        run = con.execute(
            """
            SELECT run_id, finished_at, status, exit_code,
                   missing_keys_json, fallback_keys_json
            FROM collection_run ORDER BY finished_at DESC LIMIT 1
            """
        ).fetchone()
        if not run:
            _warn("collection_run 이력 없음 — migration 뒤 수집 1회 필요")
            return
        run_id, finished_at, status, exit_code, missing_json, fallback_json = run
        if status == "failed":
            _fail(f"최근 수집 failed: {finished_at}, exit={exit_code}, "
                  f"run={run_id[:8]}")
        elif status == "degraded":
            _warn(f"최근 수집 degraded: {finished_at}, run={run_id[:8]}")
        else:
            _ok(f"최근 수집 ok: {finished_at}, run={run_id[:8]}")

        try:
            missing_keys = json.loads(missing_json or "[]")
            fallback_keys = json.loads(fallback_json or "[]")
        except (TypeError, ValueError):
            _warn("collection_run missing/fallback JSON 파싱 실패")
            missing_keys, fallback_keys = [], []
        if missing_keys:
            _warn(f"최근 수집 누락 {len(missing_keys)}개: "
                  + ", ".join(missing_keys[:6]))
        else:
            _ok("최근 수집 missing_keys 0")
        if fallback_keys:
            _warn(f"최근 수집 fallback {len(fallback_keys)}개: "
                  + ", ".join(fallback_keys[:6]))
        else:
            _ok("최근 수집 fallback_keys 0")

        meta_count, exact_count, unknown_count = con.execute(
            """
            SELECT COUNT(*),
                   SUM(CASE WHEN observation_date IS NOT NULL THEN 1 ELSE 0 END),
                   SUM(CASE WHEN source='unknown' THEN 1 ELSE 0 END)
            FROM indicator_meta WHERE run_id=?
            """,
            (run_id,),
        ).fetchone()
        exact_count = exact_count or 0
        unknown_count = unknown_count or 0
        if not meta_count:
            _warn("최근 수집 indicator_meta 0행")
        elif unknown_count:
            _warn(f"최근 lineage {meta_count}행 중 source unknown "
                  f"{unknown_count}행")
        else:
            _ok(f"최근 lineage {meta_count}행 "
                f"(관측일 확인 {exact_count}행, source unknown 0)")

        degraded_stages = con.execute(
            """
            SELECT name, status FROM collection_stage
            WHERE run_id=? AND status!='ok' ORDER BY critical DESC, name
            """,
            (run_id,),
        ).fetchall()
        if degraded_stages:
            _warn("비정상 단계: " + ", ".join(
                f"{name}={stage_status}"
                for name, stage_status in degraded_stages[:8]))
        else:
            _ok("수집 단계 전부 ok")
    except Exception as e:
        _warn(f"수집 lineage 점검 실패: {e}")
    finally:
        if con is not None:
            con.close()


def check_freshness(db_path: str | None):
    _section("수집 신선도 / 로그")
    if db_path and os.path.exists(db_path):
        try:
            con = sqlite3.connect(db_path)
            row = con.execute(
                "SELECT MAX(date) FROM market_indicators "
                "WHERE keyword='VIX' AND date<=?",
                (_kst_today().isoformat(),),
            ).fetchone()
            con.close()
            latest = row[0] if row else None
            if latest:
                try:
                    d = datetime.strptime(latest[:10], "%Y-%m-%d").date()
                    age = (_kst_today() - d).days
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
    # PC_INDEX 제거(v2026.06.27): put_call_history 에만 있고 market_indicators 미저장 →
    #  cadence 감시 대상 아님(거짓 WARN). 트리거 입력은 PC_EQUITY 뿐.
    "PC_EQUITY", "PC_TOTAL", "GRID", "VIX_MA5", "HY_SPREAD",
    "IG_SPREAD", "STLFSI4", "T10Y2Y", "T10YIE", "T5YIE", "DFII10",
    "HY_IG_SPREAD", "REAL_RATE", "COPPER_GOLD_RATIO", "NDX_SPY_RATIO",
    "RSP_SPY_RATIO", "VIX_TERM_RATIO", "USDKRW_ZSCORE", "ERP",
    "SP500_EARNINGS_YIELD", "QQQ_SPY_30D_CHANGE",
    # v2026.06.27 L1 — 반도체 리더십(일간 Yahoo derived): 죽은 ratio 조기 적발
    "SOXX_SPY_RATIO", "SOXX_SPY_3M_CHANGE", "SOXX_SPY_6M_CHANGE",
    # PHASE30-T2 — 거래량 z + RV20 (일간 Yahoo derived, 정보성)
    "QQQ_VOL_Z", "QQQ_RV20",
}
_CAD_WEEKLY_KW = {"ICSA", "NFCI_LEVERAGE", "CONT_CLAIMS", "INDEED_POSTINGS"}
# v2026.06.27 L1 — capex(분기 FRED): 분기 내 값 동결은 정상 → 분기 cadence
_CAD_QUARTER_KW = {"GDP", "NCBEILQ027S", "BUFFETT_INDICATOR",
                   "CAPEX_INFO_EQUIP_SW", "CAPEX_INFO_EQUIP_SW_YOY",
                   "CAPEX_INFO_EQUIP_SW_QOQ_ANN"}
# 그 외(월간 FRED + derived + 수동 서베이)는 기본 MONTHLY


# 2026-07-27 정비: source-derived는 아래 skip 집합으로 FRED 원천 신선도에
# 위임한다. 이 값은 분류/단위 테스트와 방어적 fallback을 위한 동일 cadence.
_CAD_VALUE_OVERRIDE = {
    "M2_YOY": 95, "M2_6M_ANN": 95, "M2_YOY_IMPULSE_3M": 95,
    "CAPEX_INFO_EQUIP_SW_YOY": 220,
    "CAPEX_INFO_EQUIP_SW_QOQ_ANN": 220,
}


def _cadence_limit(keyword: str) -> int:
    if keyword in _CAD_VALUE_OVERRIDE:
        return _CAD_VALUE_OVERRIDE[keyword]
    if keyword in _CAD_DAILY_KW:
        return _CADENCE_DAILY
    if keyword in _CAD_WEEKLY_KW:
        return _CADENCE_WEEKLY
    if keyword in _CAD_QUARTER_KW:
        return _CADENCE_QUARTER
    return _CADENCE_MONTHLY


def _frozen_days(rows, today):
    """현재 값을 유지해 온 기간(일) — rows=[(date,value)] 최신순.

    = today − (현재 값이 처음 나타난 날). 값이 오늘 바뀌었으면 0.
    v2026.06.13 수정: 기존엔 '직전 다른 값의 날짜'를 반환해 한 주기 과대
    계상 + 수집 갭(PC_* 재개)에서 '갭 길이'를 동결로 오판. 이제 현재 값을
    유지한 *가장 오래된 연속 행*의 날짜 기준 (held-duration).
    전부 동일값이면 윈도우 最古 행. 빈 입력은 None.
    """
    if not rows:
        return None

    def _d(s):
        return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()

    latest = rows[0][1]
    held_since = rows[0][0]          # 현재 값을 유지한 가장 오래된(연속) 날짜
    try:
        for ds, v in rows:
            if v != latest:
                break               # 여기서 값이 바뀜 → held_since 직전까지가 현재 값
            held_since = ds
        return (today - _d(held_since)).days
    except ValueError:
        return None


def check_value_cadence(db_path: str | None):
    """market_indicators 값 동결 점검 (정밀화 v2026.06.13).

    스킵 (거짓양성 제거):
      ① FRED_INDICATORS 키워드 — FRED 관측 신선도(네트워크)가 권위 점검.
         (UNRATE 평탄 rate, INDPRO 발표랙 등 값-동결이 정상)
      ② 백필 derived — 관측일 backfill 행이 frozen 계산을 prior 관측으로
         왜곡 (INDPRO_YOY 등 — 매 수집 재계산되어 실제론 최신).
      ③ orphan/legacy — 현재 코드가 안 쓰는 죽은 키워드 (정리 후보로 별도 보고).
    남는 대상(일간 Yahoo/CBOE/비율 derived)만 frozen-beyond-cadence 시 WARN.
    """
    _section("값 변화 주기 (market_indicators — 네트워크 무관)")
    if not (db_path and os.path.exists(db_path)):
        _warn("DB 경로 없음 — 값 주기 점검 생략")
        return
    today = _kst_today()

    try:
        from config import FRED_INDICATORS
        _fred_kw = {x["keyword"] for x in FRED_INDICATORS}
    except Exception:
        _fred_kw = set()
    # 백필 derived (frozen 왜곡 — FRED 입력 신선하면 실제 최신)
    _backfill_derived = {"INDPRO_YOY", "RSAFS_YOY", "WAGE_YOY", "NFP_3M_CHG",
                         # Phase 21 실현 인플레 derived (관측일 backfill — frozen 왜곡)
                         "PCE_YOY", "PPIACO_YOY", "CPI_YOY", "CORE_CPI_YOY"}
    # 원천 FRED 시리즈에서 계산해 수집일 행+관측일 backfill을 함께 쓰는 파생값.
    # 값 cadence로 다시 검사하면 정상 발표 대기를 동결로 중복 경고한다.
    _source_derived = {
        "M2_YOY", "M2_6M_ANN", "M2_YOY_IMPULSE_3M",
        "CAPEX_INFO_EQUIP_SW_YOY", "CAPEX_INFO_EQUIP_SW_QOQ_ANN",
    }
    # orphan/legacy — 현재 수집/판정 미사용 (읽기 경로 검증 완료, 정리 후보)
    _orphan_legacy = {
        "ATL_WAGE", "BEI_SPREAD", "TNX_MONTHEND", "USSLIND", "TEDRATE",
        # 수동으로 이관됐으나 market_indicators 옛 복사본이 남은 것
        "ISM_MANUFACTURING", "ISM_SERVICES", "Bull-Bear Spread", "BofA_FMS_CASH",
        # 정본 = put_call_history — market_indicators 쪽은 기록자 없는 레거시
        "PC_INDEX",
    }
    skip = _fred_kw | _backfill_derived | _source_derived | _orphan_legacy

    try:
        con = sqlite3.connect(db_path)
        kws = [r[0] for r in con.execute(
            "SELECT DISTINCT keyword FROM market_indicators").fetchall()]
        frozen_hits, orphans_found = [], []
        for kw in kws:
            rows = con.execute(
                "SELECT date, value FROM market_indicators WHERE keyword=? "
                "AND value IS NOT NULL ORDER BY date DESC LIMIT 500",
                (kw,)).fetchall()
            fd = _frozen_days(rows, today)
            if fd is None:
                continue
            limit = _cadence_limit(kw)
            if kw in _orphan_legacy and fd > limit:
                orphans_found.append(kw)
                continue
            if kw in skip:
                continue
            if fd > limit:
                frozen_hits.append((fd, kw, limit))

        if not frozen_hits:
            _ok("활성 지표 값이 주기 내 정상 변동")
        else:
            for fd, kw, limit in sorted(frozen_hits, reverse=True):
                _warn(f"{kw}: 값 {fd}일째 동결 (허용 {limit}일) — "
                      f"수집 실패/소스 갱신 확인")
        if orphans_found:
            _ok(f"ⓘ 레거시/고아 키워드 {len(orphans_found)}종 (읽기 경로 미사용 — "
                f"DB 정리 후보): {', '.join(sorted(orphans_found))}")
        con.close()
    except Exception as e:
        _warn(f"값 주기 점검 실패: {e}")


# 수동 지표 발표 주기 (실제 입력일 기준 최대 허용 경과일)
_MANUAL_CADENCE = {
    "Bull-Bear Spread":  14,   # AAII 주간
    "ISM_MANUFACTURING": 45,   # 월간 (매월 1영업일)
    "ISM_SERVICES":      45,   # 월간 (매월 3영업일)
    "BofA_FMS_CASH":     45,   # 월간 서베이
}


def check_manual_freshness(db_path: str | None):
    """수동 입력 지표(manual_indicators)의 실제 입력일 신선도.

    manual_indicators 는 사용자 지정 날짜(실제 발표일) → DATE 기반 점검이
    유효 (market_indicators 와 달리 '오늘' 스탬프 아님). 사용자가 ISM/
    Bull-Bear/BofA 입력을 갱신 안 하면 regime 극단공포 판정·AI 컨텍스트가
    묵은 값 사용 → 갱신 알림.
    """
    _section("수동 입력 지표 신선도")
    if not (db_path and os.path.exists(db_path)):
        _warn("DB 경로 없음 — 수동 지표 점검 생략")
        return
    today = _kst_today()
    try:
        con = sqlite3.connect(db_path)
        for kw, max_age in _MANUAL_CADENCE.items():
            row = con.execute(
                "SELECT MAX(date) FROM manual_indicators WHERE keyword=? "
                "AND value IS NOT NULL AND date<=?",
                (kw, today.isoformat())).fetchone()
            latest = row[0] if row else None
            if not latest:
                _warn(f"{kw}: 수동 입력 없음 (manual_indicators)")
                continue
            try:
                age = (today - datetime.strptime(latest[:10], "%Y-%m-%d").date()).days
            except ValueError:
                _warn(f"{kw}: 입력일 파싱 실패 ({latest})")
                continue
            if age <= max_age:
                _ok(f"{kw}: 최근 입력 {latest} ({age}일 전)")
            else:
                _warn(f"{kw}: 최근 입력 {latest} ({age}일 전, 허용 {max_age}일) — "
                      f"갱신 필요 (regime 극단공포·AI 컨텍스트가 묵은 값 사용)")
        con.close()
    except Exception as e:
        _warn(f"수동 지표 점검 실패: {e}")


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
    "WEI": 21,                           # 주간 경제활동지수
    "GDP_NOWCAST": 120,                  # 관측일이 분기 앵커로 정체 (실측 94d 사례) → 120
    # 일간 (영업일 발표)
    "HY_SPREAD": 12, "IG_SPREAD": 12, "T10Y2Y": 12, "T10YIE": 12,
    "T5YIE": 12, "DFII10": 12, "STLFSI4": 12,
    # 분기 observation date는 분기 시작일. 다음 실제 발표일+약 1주 유예:
    # BEA GDP 계열 Q2 2026: 7/30(≈210일), Z.1 Q2: 9/10(≈252일).
    "GDP": 220, "NCBEILQ027S": 260,
    # Indeed (일간 지수, 발표 랙 큼)
    "INDEED_POSTINGS": 30,
    # v2026.06.17 Phase D: 월초 기준일 + 발표 랙 ~6주 인 느린 월간 → 95일
    # (기존 일괄 75일은 정상 발표인데도 76일 거짓 WARN. PCE/JOLTS/CFNAI/RSAFS/
    #  소비심리/M2 가 해당. 90일 ≈ 2개월치 누락은 잡고 정상 랙은 통과.)
    "PCE": 95, "JOLTS_OPENINGS": 95, "CFNAI": 95,
    "RSAFS": 95, "UMCSENT": 95, "M2SL": 95,
    # BEA GDP 표 5.3.5 계열 — GDP와 같은 발표일(2026 Q2: 7/30).
    "CAPEX_INFO_EQUIP_SW": 220, "CAPEX_INFO_EQUIP_SW_YOY": 220,
    "CAPEX_INFO_EQUIP_SW_QOQ_ANN": 220,
    # M2 derived(월간) — M2SL 과 동일 95일.
    "M2_YOY": 95, "M2_6M_ANN": 95, "M2_YOY_IMPULSE_3M": 95,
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
            age = (_kst_today() - datetime.strptime(obs_date, "%Y-%m-%d").date()).days
        except ValueError:
            _warn(f"{label}({series_id}) 관측일 파싱 실패: {obs_date}")
            continue
        if age <= max_age:
            _ok(f"{label}: 최종 관측 {obs_date} ({age}일 전)")
        else:
            _warn(f"{label}: 최종 관측 {obs_date} ({age}일 전) — "
                  f"발표 중단/지연 의심. 성장 점수 입력이면 교체 검토")


def check_threshold_drift(db_path: str | None):
    """고정 임계 표류 자동 점검 (v2026.06.16).

    BUFFER_INDICATORS 의 '고정' 임계가 최근 3년 분포와 동떨어져 '상시 경보'가
    됐는지 감지 → 사람이 대시보드 노려보다 발견할 필요 없이 시스템이 먼저 경고.

    스킵: ① adaptive=True (롤링 분위수 자가보정 — 표류 불가) ② 물리적 절대
    (analyze_thresholds._KEEP_FIXED: VIX/HY/SAHM/MOVE/STLFSI4 — 고착=실제 위기지
    보정 문제 아님). 남는 고정 지표만 고착률 ≥40% 시 WARN. 추가로 SKEW_BRAKE
    해제선 도달성(적립 축소 룰)도 점검 — 원래 해제 130 문제를 잡던 신호.
    """
    _section("고정 임계 표류 (analyze_thresholds 자동 점검)")
    if not (db_path and os.path.exists(db_path)):
        _warn("DB 경로 없음 — 임계 표류 점검 생략")
        return
    try:
        from config import BUFFER_INDICATORS, SKEW_BRAKE, SKEW_DIVERGENCE
        from analyze_thresholds import alarm_fraction, _KEEP_FIXED
    except Exception as e:
        _warn(f"임계 표류 점검 생략 (import 실패: {e})")
        return

    def _vals(keyword):
        return [r[0] for r in con.execute(
            "SELECT value FROM market_indicators "
            "WHERE keyword=? AND date >= date('now','-1095 days') "
            "  AND strftime('%w',date) NOT IN ('0','6') ORDER BY date",
            (keyword,)).fetchall() if r[0] is not None]

    con = sqlite3.connect(db_path)
    try:
        adaptive_kw = []
        for ind in BUFFER_INDICATORS:
            kw = ind["keyword"]
            if ind.get("adaptive"):
                adaptive_kw.append(kw)
                continue
            if kw in _KEEP_FIXED:
                continue
            vals = _vals(kw)
            if len(vals) < 252:
                continue   # 데이터 부족 — 판단 보류 (조용히)
            af = alarm_fraction(vals, ind["tiers"], ind["direction"])
            if af is not None and af >= 40.0:
                _warn(f"{kw} 고정 임계 3년 고착률 {af}% — 적응형/재보정 검토 "
                      f"(analyze_thresholds.py)")
            else:
                _ok(f"{kw} 고정 임계 정상 (고착률 {af}%)")

        if adaptive_kw:
            _ok(f"적응형 자가보정 {len(adaptive_kw)}종 — 표류 점검 불요 "
                f"({'/'.join(adaptive_kw)})")

        # SKEW 룰 2종 (적립 throttle) — SKEW_BRAKE 해제선 도달성 + §4-2 발동율
        sk = _vals("SKEW")
        if len(sk) >= 252:
            rel = SKEW_BRAKE["release"]
            reach = round(sum(1 for v in sk if v < rel) / len(sk) * 100, 1)
            if reach < 5.0:
                _warn(f"SKEW_BRAKE 해제선 {rel} 3년 도달 {reach}% — "
                      f"브레이크 상시 발동 우려 (재보정 검토)")
            else:
                _ok(f"SKEW_BRAKE 해제선 {rel} 도달성 {reach}% (정상)")

            # §4-2 SKEW 다이버전스 트리거 over-firing (settle 기반 — SKEW≥trigger 비율)
            trig = SKEW_DIVERGENCE["skew_trigger"]
            fire = round(sum(1 for v in sk if v >= trig) / len(sk) * 100, 1)
            if fire >= 50.0:
                _warn(f"§4-2 SKEW 트리거 {trig} 3년 발동율 {fire}% — "
                      f"상시 발동 우려 (재보정 검토)")
            else:
                _ok(f"§4-2 SKEW 트리거 {trig} 발동율 {fire}% (정상)")
    finally:
        con.close()


# ── P25-Q5: 임계표 문서 정합 — config 변경 후 재생성 잊음 적발 ──────

# ── P29-K2: 자산 상관 판정 (CORR_RULES 배선 — 결재 2026-07-09) ─────────
# 코요리 Q2 리뷰 이식: RSSB 1Y 0.957 을 수동 리뷰가 아닌 자동 판정으로 적발.
# corr_252d/63d 는 매일 수집돼 있으나(2026-04-03) 판정 미배선이던 것을 배선.
# 정보성 — 격발 미연결. '2분기 연속 caution 이상 → 축소 후보 자동 등재'.

_CORR_QE_LOOKBACK_SQL = "-10 days"   # 분기말 직전 마지막 관측 탐색 범위


def _corr_verdict(corr_1y, corr_3m, group) -> tuple[str | None, str]:
    """CORR_RULES 밴드 판정 (순수 — 05_comparison 재사용).

    반환 (level, msg): level ∈ 'ok'/'info'/'warn'/None(판정 불가).
    1Y 단독 격발 금지 원칙: warn 이라도 3M 이 정상 밴드면 '관찰 우선' 병기.
    """
    from config import CORR_RULES
    if corr_1y is None or group not in ("stacking", "alternative"):
        return (None, "")
    r = CORR_RULES[group]

    def _note_3m(normal_lo: float, normal_hi: float) -> str:
        if corr_3m is None:
            return ""
        if normal_lo <= corr_3m < normal_hi:
            return f" (단기 3M {corr_3m:+.2f} 정상 — 1Y 단독, 관찰 우선)"
        return f" (3M {corr_3m:+.2f})"

    if group == "stacking":
        lo, hi = r["normal"]
        if corr_1y >= r["danger_hi"]:
            return ("warn", f"1Y {corr_1y:+.3f} ≥ {r['danger_hi']} — 주식 동조 "
                            f"위험(축소 검토)" + _note_3m(lo, hi))
        if corr_1y >= r["caution"][0]:
            return ("info", f"1Y {corr_1y:+.3f} caution "
                            f"({r['caution'][0]}~{r['danger_hi']}) — 관찰"
                            + _note_3m(lo, hi))
        if corr_1y < r["danger_lo"]:
            return ("warn", f"1Y {corr_1y:+.3f} < {r['danger_lo']} — 스태킹 "
                            f"디커플 변질 의심" + _note_3m(lo, hi))
        return ("ok", f"1Y {corr_1y:+.3f} 정상 ({lo}~{r['caution'][0]})")
    # alternative
    if corr_1y >= r["danger_hi"]:
        return ("warn", f"1Y {corr_1y:+.3f} ≥ {r['danger_hi']} — 대체자산 "
                        f"주식화" + _note_3m(-1.0, r["normal_max"]))
    if corr_1y >= r["normal_max"]:
        return ("info", f"1Y {corr_1y:+.3f} caution "
                        f"({r['normal_max']}~{r['danger_hi']}) — 관찰")
    return ("ok", f"1Y {corr_1y:+.3f} 정상 (<{r['normal_max']})")


def _corr_caution_floor(group: str) -> float | None:
    from config import CORR_RULES
    if group == "stacking":
        return CORR_RULES["stacking"]["caution"][0]
    if group == "alternative":
        return CORR_RULES["alternative"]["normal_max"]
    return None


def _last_quarter_ends(as_of, n: int = 2) -> list[str]:
    """as_of 이전(미포함) 최근 분기말 n개 — 최신순 ISO."""
    ends = []
    for yy in (as_of.year, as_of.year - 1):
        for mm, dd in ((3, 31), (6, 30), (9, 30), (12, 31)):
            d = date(yy, mm, dd)
            if d < as_of:
                ends.append(d)
    ends.sort(reverse=True)
    return [d.isoformat() for d in ends[:n]]


def _quarter_end_corr(con, ticker: str, qe_iso: str) -> float | None:
    row = con.execute(
        "SELECT corr_252d FROM portfolio_etf WHERE ticker=? "
        "AND corr_252d IS NOT NULL AND date <= ? "
        f"AND date >= date(?, '{_CORR_QE_LOOKBACK_SQL}') "
        "ORDER BY date DESC LIMIT 1", (ticker, qe_iso, qe_iso)).fetchone()
    return float(row[0]) if row and row[0] is not None else None


def check_correlation_health(db_path: str | None):
    """SPY 롤링 상관 판정 (P29-K2).

    - equity_core(QLD/AVUV): 판정 제외 — 주식 본대는 고상관이 정상
    - regime_dependent(EDV): 수치 단독 판정 없음 — 참고 표시만
    - stacking/alternative: CORR_RULES 밴드 + 2분기말 연속 caution 이상이면
      '축소 후보 자동 등재' WARN (코요리 규약 이식)
    - 데이터 없는 자산은 침묵 (검정불가 게이트)
    """
    _section("자산 상관 판정 (P29-K2 — SPY 롤링)")
    if not (db_path and os.path.exists(db_path)):
        _warn("DB 경로 없음 — 상관 판정 생략")
        return
    from config import CORR_GROUP
    try:
        con = sqlite3.connect(db_path)
        today_iso = _kst_today().isoformat()
        qes = _last_quarter_ends(_kst_today(), 2)
        seen = 0
        for t, grp in CORR_GROUP.items():
            if grp == "equity_core":
                continue
            row = con.execute(
                "SELECT corr_252d, corr_63d FROM portfolio_etf "
                "WHERE ticker=? AND corr_252d IS NOT NULL "
                "AND date<=? AND (price_asof IS NULL OR price_asof<=?) "
                "ORDER BY date DESC LIMIT 1", (t, today_iso, today_iso)).fetchone()
            if not row:
                continue
            seen += 1
            c1y = float(row[0])
            c3m = float(row[1]) if row[1] is not None else None
            if grp == "regime_dependent":
                _ok(f"{t}: 1Y {c1y:+.3f} — 레짐 의존 (수치 단독 판정 없음, 참고)")
                continue
            level, msg = _corr_verdict(c1y, c3m, grp)
            if level == "warn":
                _warn(f"{t}: {msg}")
            elif level is not None:
                _ok(f"{t}: {msg}")
            # 2분기말 연속 caution 이상 → 축소 후보 자동 등재
            floor = _corr_caution_floor(grp)
            vals = [_quarter_end_corr(con, t, qe) for qe in qes]
            if floor is not None and None not in vals \
                    and all(v >= floor for v in vals):
                _warn(f"{t}: 분기말 1Y 상관 {vals[1]:+.3f} → {vals[0]:+.3f} — "
                      f"2분기 연속 caution 이상 → 축소 후보 자동 등재 "
                      f"(분기 리뷰 결정란 대상)")
        if not seen:
            _ok("상관 이력 축적 대기 — 데이터 쌓이면 자동 판정 활성")
        con.close()
    except Exception as e:
        _warn(f"상관 판정 실패: {e}")


def check_bond_comovement_health(db_path: str | None):
    """Phase 61 연구 오버레이의 최신 성공 표지를 확인한다."""
    _section("채권 방어 레짐 (Phase 61 — 연구 그림자)")
    if not (db_path and os.path.exists(db_path)):
        _warn("DB 경로 없음 — 채권 방어 레짐 판정 불가")
        return
    try:
        con = sqlite3.connect(db_path)
        row = con.execute(
            "SELECT date,value FROM market_indicators "
            "WHERE keyword='BOND_REGIME_DATA_READY' AND date<=? "
            "ORDER BY date DESC LIMIT 1",
            (_kst_today().isoformat(),),
        ).fetchone()
        if not row:
            _warn("채권 동행성 이력 없음 — 전체 수집 뒤 연구 판정 활성")
            return
        as_of, ready = str(row[0]), float(row[1] or 0.0)
        if ready != 1.0:
            _warn(f"{as_of} 채권 동행성 수집 실패 — 과거 성공값 재사용 금지")
            return
        values = dict(con.execute(
            "SELECT keyword,value FROM market_indicators WHERE date=? AND keyword IN "
            "('BOND_BETA_NOMINAL_90D','BOND_BETA_NOMINAL_3Y',"
            "'BOND_BETA_REAL_3Y','BOND_BETA_INFLATION_3Y')",
            (as_of,),
        ).fetchall())
        required = {
            "BOND_BETA_NOMINAL_90D", "BOND_BETA_NOMINAL_3Y",
            "BOND_BETA_REAL_3Y", "BOND_BETA_INFLATION_3Y",
        }
        missing = sorted(required - set(values))
        if missing:
            _warn(f"{as_of} ready=1이나 필수 beta 누락: {', '.join(missing)}")
            return
        _ok(
            f"{as_of} 연구 입력 정상 · 명목 β 90d "
            f"{values['BOND_BETA_NOMINAL_90D']:+.3f} / 3y "
            f"{values['BOND_BETA_NOMINAL_3Y']:+.3f}"
        )
    except Exception as e:
        _warn(f"채권 방어 레짐 점검 실패: {e}")
    finally:
        try:
            con.close()
        except UnboundLocalError:
            pass


def check_thresholds_doc(
    repo_dir: str | None = None,
    expected_markdown: str | None = None,
):
    """docs/THRESHOLDS.md 내용이 현재 생성 결과와 다르면 [WARN].

    mtime은 운영 상수·checkout만 바뀌어도 오탐을 내므로 사용하지 않는다.
    재생성 자체는 수동(python gen_threshold_table.py) — 자동 커밋 없음.
    """
    _section("임계표 문서 정합 (P25-Q5)")
    repo = repo_dir or os.path.dirname(os.path.abspath(__file__))
    cfg = os.path.join(repo, "config.py")
    doc = os.path.join(repo, "docs", "THRESHOLDS.md")
    if not os.path.exists(cfg):
        _warn("config.py 미발견 — 점검 생략")
        return
    if not os.path.exists(doc):
        _warn("docs/THRESHOLDS.md 없음 — python -X utf8 gen_threshold_table.py 로 생성")
        return
    try:
        if expected_markdown is None:
            from gen_threshold_table import build_markdown
            expected_markdown = build_markdown()
        with open(doc, encoding="utf-8") as f:
            actual = f.read()
    except Exception as exc:
        _warn(f"임계표 내용 비교 실패: {exc}")
        return
    if actual == expected_markdown:
        _ok("임계표 문서 내용 일치 (현재 config 생성 결과)")
    else:
        _warn("임계표 내용이 현재 config 생성 결과와 다름 — "
              "python -X utf8 gen_threshold_table.py 재생성 필요")


# ── 2026-07-08: FOMC 일정 소진 알림 — 연 1회 기입의 "자동 리마인더" ──

def _fomc_calendar_verdict(dates: list, today) -> tuple[str, str]:
    """(level, msg) — 순수 함수. 잔여 일정 <60일 또는 소진 시 warn."""
    from datetime import date as _d
    future = sorted(x for x in dates if x >= today.isoformat())
    if not future:
        return "warn", ("FOMC 일정 소진 — config MACRO_EVENTS_FOMC 에 다음 "
                        "일정 기입 필요 (연 1회, Fed 홈페이지 캘린더)")
    days_left = (_d.fromisoformat(max(dates)) - today).days
    if days_left < 60:
        return "warn", (f"FOMC 마지막 일정까지 {days_left}일 — 내년 일정 기입 "
                        f"시점 (config MACRO_EVENTS_FOMC)")
    return "ok", f"FOMC 일정 {len(future)}건 대기 (다음: {future[0]})"


def check_fomc_calendar():
    _section("FOMC 일정 (반자동 — 소진 시 알림)")
    try:
        from config import MACRO_EVENTS_FOMC
        level, msg = _fomc_calendar_verdict(MACRO_EVENTS_FOMC, _kst_today())
        (_ok if level == "ok" else _warn)(msg)
    except Exception as e:
        _warn(f"FOMC 일정 점검 불가: {e}")


# ── R4 (2026-07-05): 분할/병합 의심 감지 — FIFO 로트 오염 조기 경보 ──

def _split_suspect_ratio(prev: float | None, cur: float | None) -> bool:
    """하루 가격비가 분할/병합 패턴(≈1/2·1/3·1/4 또는 2·3·4배)인지 (순수).

    허용 오차 ±10% — 레버리지 ETF 도 하루 ±45% 자연 변동은 사실상 불가,
    당일 거래 없음 조건과 결합해 오탐 차단.
    """
    if not prev or not cur or prev <= 0 or cur <= 0:
        return False
    r = cur / prev
    for k in (2.0, 3.0, 4.0):
        if abs(r - 1.0 / k) <= 0.10 / k or abs(r - k) <= 0.10 * k:
            return True
    return False


def check_split_suspect(db_path: str | None, lookback_rows: int = 11):
    """최근 ~10영업일 내 분할/병합 의심 — 큰 하루 가격비 + 당일 거래 없음.

    감지만 (자동 보정 없음 — 증권사 통지가 진실). 적발 시
    position_checkpoint 보정 안내 (F-2b over_sell 원인 후보이기도 함).
    """
    _section("분할/병합 의심 (R4)")
    if not db_path or not os.path.exists(db_path):
        _warn("DB 없음 — 점검 생략")
        return
    try:
        con = sqlite3.connect(db_path)
        try:
            tickers = [r[0] for r in con.execute(
                "SELECT DISTINCT ticker FROM portfolio_etf")]
            hits = []
            for tk in tickers:
                rows = con.execute(
                    "SELECT date, price FROM portfolio_etf WHERE ticker=? "
                    "AND price IS NOT NULL ORDER BY date DESC LIMIT ?",
                    (tk, lookback_rows)).fetchall()
                for (d1, p1), (_d0, p0) in zip(rows[:-1], rows[1:]):
                    if _split_suspect_ratio(p0, p1):
                        traded = con.execute(
                            "SELECT COUNT(*) FROM trades WHERE ticker=? "
                            "AND date=?", (tk, d1)).fetchone()[0]
                        if not traded:
                            hits.append((tk, d1, p0, p1))
        finally:
            con.close()
    except Exception as e:
        _warn(f"분할 의심 점검 불가: {e}")
        return
    if hits:
        for tk, d, p0, p1 in hits:
            _warn(f"{tk} {d}: {p0:.2f}→{p1:.2f} (거래 없음) — 분할/병합 의심. "
                  f"증권사 통지 확인 후 position_checkpoint 보정 필요")
    else:
        _ok(f"최근 {lookback_rows - 1}일 분할/병합 의심 없음 ({len(tickers)}티커)")


# ── P25-Q3: 비히클(펀드) 건전성 — AUM/유동성 월 1회 (결재 2026-07-04) ──

def _vehicle_verdict(ticker: str, aum_musd: float | None,
                     vol_musd: float | None, cfg: dict,
                     fallback: str | None = None) -> tuple[str, str]:
    """AUM/거래대금 → (level, msg). 순수 함수 (P25-Q3).

    level ∈ {"ok","warn","fail"}. 조회 실패(None)는 warn — 정보성 감시라
    fail-closed 하지 않는다 (수집 차단 금지).
    """
    fb = f" → 대체: {fallback}" if fallback else ""
    if aum_musd is None:
        return "warn", f"{ticker}: AUM 확인 불가 (yfinance 조회 실패)"
    if aum_musd < cfg["aum_fail_musd"]:
        return "fail", (f"{ticker}: AUM ${aum_musd:,.0f}M < "
                        f"${cfg['aum_fail_musd']}M — 폐지 리스크 실질화{fb}. "
                        "§0는 역할 생존 계약: 실패 티커 0%·승인형 대체 허용, 자동 교체 금지")
    if aum_musd < cfg["aum_warn_musd"]:
        return "warn", (f"{ticker}: AUM ${aum_musd:,.0f}M < "
                        f"${cfg['aum_warn_musd']}M — 추이 관찰{fb}")
    if vol_musd is not None and vol_musd < cfg["volume_warn_musd"]:
        return "warn", (f"{ticker}: 20일 평균 거래대금 ${vol_musd:.2f}M/일 — "
                        f"유동성 주의{fb}")
    vol_txt = f" / 거래대금 ${vol_musd:.1f}M일" if vol_musd is not None else ""
    return "ok", f"{ticker}: AUM ${aum_musd:,.0f}M{vol_txt}"


def _fetch_vehicle_stats(ticker: str) -> dict:
    """yfinance 로 AUM(totalAssets)·20일 평균 거래대금 조회 (네트워크)."""
    aum = vol = None
    try:
        import yfinance as yf
        t = yf.Ticker(ticker)
        try:
            info = t.info or {}
            raw = info.get("totalAssets")
            if raw:
                aum = raw / 1e6
        except Exception:
            pass
        try:
            h = t.history(period="2mo")
            if h is not None and len(h) >= 5:
                vol = float((h["Close"] * h["Volume"]).tail(20).mean()) / 1e6
        except Exception:
            pass
    except Exception:
        pass
    return {"aum_musd": aum, "vol_musd": vol}


def _vehicle_cache_path(db_path: str) -> str:
    return os.path.join(os.path.dirname(db_path), "vehicle_check.json")


def check_vehicle_health(db_path: str | None, fetch=None):
    """P25-Q3: 코어 8자산 AUM/유동성 월 1회 점검 + fallback 표시.

    네트워크 조회는 월 1회만 (<db옆>/vehicle_check.json 캐시) —
    같은 달 재실행은 캐시 수치로 재판정만 (WARN/FAIL 이 달 내내 보이도록).
    """
    import json
    _section("비히클 건전성 (P25-Q3, 월 1회)")
    if not db_path:
        _warn("DB 경로 미확정 — 비히클 점검 생략")
        return
    try:
        from config import PORTFOLIO_TICKERS, VEHICLE_MONITOR
    except Exception as e:
        _warn(f"config 로드 실패: {e}")
        return
    core = [t for t in PORTFOLIO_TICKERS if t.get("weight", 0) > 0]

    cache_path = _vehicle_cache_path(db_path)
    month = datetime.now().strftime("%Y-%m")
    cached = None
    try:
        if os.path.exists(cache_path):
            with open(cache_path, encoding="utf-8") as f:
                cached = json.load(f)
    except Exception:
        cached = None

    if cached and cached.get("month") == month:
        stats = cached.get("stats", {})
        src = f"캐시({month} 조회분)"
    else:
        allow_network = os.environ.get("CHRONOS_HEALTH_ALLOW_NETWORK") == "1"
        if fetch is None and not allow_network:
            _warn(
                "이번 달 비히클 캐시 없음 — 기본 health는 외부 네트워크를 호출하지 않음. "
                "명시 갱신 시 CHRONOS_HEALTH_ALLOW_NETWORK=1로 실행")
            return
        fetch = fetch or _fetch_vehicle_stats
        stats = {t["ticker"]: fetch(t["ticker"]) for t in core}
        try:
            tmp = cache_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"month": month, "stats": stats},
                          f, ensure_ascii=False)
            os.replace(tmp, cache_path)
        except Exception as e:
            print(f"  (캐시 저장 실패 — 무시: {e})")
        src = "신규 조회"

    print(f"  기준: AUM WARN<${VEHICLE_MONITOR['aum_warn_musd']}M / "
          f"FAIL<${VEHICLE_MONITOR['aum_fail_musd']}M — {src}")
    for t in core:
        s = stats.get(t["ticker"], {})
        level, msg = _vehicle_verdict(
            t["ticker"], s.get("aum_musd"), s.get("vol_musd"),
            VEHICLE_MONITOR, t.get("fallback"))
        {"ok": _ok, "warn": _warn, "fail": _fail}[level](msg)


def check_local_script_safety():
    """ignored/untracked 사용자 파일을 건드리지 않고 위험 여부만 표시한다."""
    _section("로컬 유지보수 스크립트")
    try:
        from maintenance_guard import find_local_script_risks
        findings = find_local_script_risks()
    except Exception as exc:
        _warn(f"로컬 스크립트 점검 불가: {exc}")
        return
    if not findings:
        _ok("알려진 위험·임시 로컬 스크립트 없음")
        return
    for finding in findings:
        if finding["severity"] == "danger":
            _warn(f"즉시 실행 금지: {finding['filename']} — {finding['message']}")
        else:
            _warn(f"정리 검토: {finding['filename']} — {finding['message']}")


def check_strategy_policy_health(db_path: str | None):
    """생산/목적지 정책 권한 분리와 현재 전환 원장 최신성을 점검한다."""
    _section("전략 정책 전환")
    from config import ADAPTIVE_GROWTH_POLICY, LIVE_STRATEGY_POLICY
    from database import kst_today
    from strategy_registry import migration_phase_label
    policy_version = str(ADAPTIVE_GROWTH_POLICY["policy_version"])
    today_iso = kst_today().isoformat()
    if not db_path or not os.path.exists(db_path):
        _warn("DB 경로가 없어 전략 정책 상태를 확인하지 못했습니다")
        return
    try:
        with sqlite3.connect(db_path) as con:
            tables = {
                row[0] for row in con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")
            }
            required = {"strategy_policy_snapshot", "strategy_migration_state"}
            missing = sorted(required - tables)
            if missing:
                _warn("전략 정책 원장 없음: " + ", ".join(missing))
                return
            snap_row = con.execute("""
                SELECT as_of_date, policy_json FROM strategy_policy_snapshot
                WHERE policy_version=? AND as_of_date<=?
                ORDER BY as_of_date DESC LIMIT 1
            """, (policy_version, today_iso)).fetchone()
            future_row = con.execute("""
                SELECT MIN(as_of_date) FROM strategy_policy_snapshot
                WHERE policy_version=? AND as_of_date>?
            """, (policy_version, today_iso)).fetchone()
            state_row = con.execute("""
                SELECT phase, structure_ready_streak, structure_ready,
                       momentum_ready, execution_ready, fully_live
                FROM strategy_migration_state
                WHERE policy_version=?
            """, (policy_version,)).fetchone()
    except sqlite3.Error as exc:
        _warn(f"전략 정책 원장 조회 실패: {exc}")
        return

    if future_row and future_row[0]:
        _fail(
            f"전략 정책 원장에 미래 기준일이 있습니다: {future_row[0]} "
            f"(KST 오늘 {today_iso})")

    if not snap_row:
        _warn(f"{policy_version} 그림자 스냅샷이 아직 없습니다")
        return
    try:
        snapshot = json.loads(snap_row[1])
    except (TypeError, json.JSONDecodeError) as exc:
        _fail(f"전략 정책 JSON 손상: {exc}")
        return

    try:
        parsed_as_of = date.fromisoformat(snap_row[0])
        if str(snap_row[0]) != parsed_as_of.isoformat():
            raise ValueError("non-canonical ISO date")
        age_days = (kst_today() - parsed_as_of).days
    except (TypeError, ValueError):
        _fail(f"전략 정책 기준일 형식 오류: {snap_row[0]!r}")
        return
    phase_label = migration_phase_label(
        state_row[0] if state_row else snapshot.get("migration_phase")
    )
    if age_days > 4:
        _warn(f"{phase_label} 스냅샷 {age_days}일 지연 (기준일 {snap_row[0]})")
    else:
        _ok(f"{phase_label} 스냅샷 최신성 {age_days}일 (기준일 {snap_row[0]})")

    mode = snapshot.get("mode")
    orders_enabled = snapshot.get("orders_enabled")
    orders = snapshot.get("orders") or []
    fully_live = state_row[5] if state_row else 0
    if fully_live:
        if mode == "adaptive_live" and orders_enabled is True:
            _ok(f"{policy_version} FULLY_LIVE 권한 일치")
        else:
            _fail(
                f"FULLY_LIVE 상태/정책 권한 불일치: mode={mode}, "
                f"orders_enabled={orders_enabled}"
            )
    elif (
        mode == "adaptive_transition_live"
        and str(state_row[0] if state_row else "") == "M1_POLICY_TRANSITION_LIVE"
        and orders_enabled is False and not orders
        and LIVE_STRATEGY_POLICY["policy_version"] == policy_version
    ):
        _ok(
            f"생산 판단 {policy_version} / 승인형 전환 실운용 / 자동 주문 OFF"
        )
    elif mode == "adaptive_shadow" and orders_enabled is False and not orders:
        _warn(
            f"{policy_version} 생산 전환 미적용: 아직 그림자 모드"
        )
    else:
        _fail(
            f"전략 권한 불변식 위반: mode={mode}, "
            f"orders_enabled={orders_enabled}, orders={len(orders)}"
        )

    readiness = snapshot.get("structure_readiness") or {}
    failed = readiness.get("failed_checks") or []
    if readiness.get("ready_now"):
        _ok("STRUCTURE_READY 현재 조건 충족 (자동 승격 없음)")
    else:
        _warn("STRUCTURE_READY 미충족: " + ", ".join(failed[:8]))

    transition = snapshot.get("transition_plan") or {}
    evidence = transition.get("evidence_readiness") or {}
    if transition:
        if evidence.get("ready_for_transition_plan"):
            _ok(
                f"구조 전환 방향 입력 준비 완료 "
                f"(방향 {transition.get('action_count', 0)}건, 자동 주문 OFF)"
            )
        else:
            _warn(
                "구조 전환 방향 입력 미충족: "
                + ", ".join(transition.get("missing_inputs") or ["unknown"])
            )

    if not state_row:
        _warn(f"{policy_version} 마이그레이션 상태 행이 없습니다")
        return
    phase, streak, structure, momentum, execution, fully_live = state_row
    if str(phase).startswith("M0") and any((momentum, execution, fully_live)):
        _fail(
            "M0인데 미래 승격 플래그가 켜져 있습니다: "
            f"momentum={momentum}, execution={execution}, fully_live={fully_live}"
        )
    else:
        _ok(
            f"마이그레이션 상태 보존: phase={phase}, "
            f"month_end_streak={streak}, structure_ready={structure}"
        )


def main() -> int:
    print("═" * 50)
    print("  크로노스 함대 — 시스템 점검 (health_check)")
    print(f"  실행 시각: {datetime.now():%Y-%m-%d %H:%M:%S}")
    print("═" * 50)

    db_path = check_paths()
    check_db_integrity(db_path)
    check_secrets(db_path)
    check_schema(db_path)
    check_writer_lease(db_path)
    check_collection_lineage(db_path)
    check_freshness(db_path)
    check_value_cadence(db_path)
    check_manual_freshness(db_path)
    check_fred_observation_freshness()
    check_threshold_drift(db_path)
    check_correlation_health(db_path)
    check_bond_comovement_health(db_path)
    check_thresholds_doc()
    check_fomc_calendar()
    check_split_suspect(db_path)
    check_vehicle_health(db_path)
    check_strategy_policy_health(db_path)
    check_local_script_safety()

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
