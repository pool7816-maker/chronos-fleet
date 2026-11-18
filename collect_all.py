# ══════════════════════════════════════════════════════════════════════
# collect_all.py
#
# 크로노스 함대 — 전체 데이터 수집 통합 실행 파일
#
# 기존 collect_indicators.py를 대체합니다.
# 각 collector 모듈을 순서대로 실행하고 DB에 저장합니다.
#
# 사용법:
#   python collect_all.py          # 전체 수집 + DB 저장
#   python collect_all.py --dry    # DB 저장 없이 수집만 (테스트용)
# ══════════════════════════════════════════════════════════════════════

import sys
import os
import json
import pytz
import socket
import uuid
import argparse
from dataclasses import dataclass, field, asdict
from datetime import datetime

from collectors.fred        import fetch_all_with_meta as fred_fetch_all
from collectors.yahoo       import fetch_market, fetch_portfolio
from collectors.cboe        import fetch_all as cboe_fetch_all
from collectors.fear_greed  import fetch_all as fg_fetch_all
from database import (
    save_indicators,
    save_portfolio,
    save_put_call,
    save_qqq_sma,
    save_market_indicator_rows,
    record_collection_run,
    get_connection,
    get_active_tickers,
    database_directory,
    require_database_path,
    require_database_target,
)
from collect_lease import (
    CollectionAlreadyRunning,
    LeaseOwnershipError,
    VALID_SOURCES,
    WriterHostMismatch,
    collection_lease,
)
from schema_migrations import SchemaVersionError, require_schema_compatible
from analyzers.sma          import check_qqq_sma
from config                 import TIMEZONE


# ──────────────────────────────────────────────
# N4: 수집 치명 실패 — collect_all 내부에서 sys.exit/SystemExit 대신 이 예외를
# 던진다(프로세스 종료 금지 → Streamlit 보호). CLI __main__ 이 exit code 로 변환.
# ──────────────────────────────────────────────
class CollectionFatalError(Exception):
    """수집을 더 진행할 수 없는 치명 상태(백업/무결성/프레임 밖 예외)."""


@dataclass(frozen=True)
class CollectRunIdentity:
    run_id: str
    source: str
    hostname: str
    pid: int
    db_path: str
    lease_status: str


# ──────────────────────────────────────────────
# G: 수집 파이프라인 단계 결과 (명시적 성공/실패 — 거짓 성공 종료 차단)
# ──────────────────────────────────────────────
@dataclass
class StageResult:
    name: str
    status: str            # ok | degraded | failed
    critical: bool
    rows_written: int = 0
    error: str | None = None


@dataclass
class CollectResult:
    stages: list = field(default_factory=list)
    missing_keys: set[str] = field(default_factory=set)
    fallback_keys: set[str] = field(default_factory=set)
    source_asof: dict[str, str] = field(default_factory=dict)

    def record(
        self,
        name: str,
        status: str,
        critical: bool,
        rows_written: int = 0,
        error: str | None = None,
    ) -> "StageResult":
        if status not in {"ok", "degraded", "failed"}:
            raise ValueError(f"invalid stage status: {status}")
        sr = StageResult(name, status, critical, int(rows_written or 0), error)
        self.stages.append(sr)
        return sr

    def run(self, name: str, critical: bool, fn) -> "StageResult":
        """단계 실행 → StageResult 기록. 예외는 failed 로 잡되 파이프라인은 계속
        (critical 실패는 ok=False 로 최종 exit code 에 반영)."""
        try:
            rows = fn()
            sr = StageResult(name, "ok", critical, int(rows or 0))
        except Exception as e:
            sr = StageResult(name, "failed", critical, 0, str(e))
            print(f"❌ [{name}] 실패: {e}")
        self.stages.append(sr)
        return sr

    def skip(self, name: str, critical: bool, reason: str) -> "StageResult":
        # Phase 32 상태 정본은 3단계뿐이다. critical dependency skip은 실패,
        # optional skip은 degraded로 기록해 "실행 안 됨"을 성공으로 위장하지 않는다.
        sr = StageResult(
            name, "failed" if critical else "degraded", critical, 0, reason)
        self.stages.append(sr)
        print(f"⏭️  [{name}] skip — {reason}")
        return sr

    def assess_fetch(
        self,
        name: str,
        expected: set[str],
        available: set[str],
        *,
        critical: bool,
    ) -> "StageResult":
        """부분 수집을 ok로 위장하지 않고 missing_keys와 단계 상태를 함께 기록."""
        missing = sorted(expected - available)
        self.missing_keys.update(f"{name}:{key}" for key in missing)
        if not available:
            status = "failed"
        elif missing:
            status = "degraded"
        else:
            status = "ok"
        error = f"missing={','.join(missing)}" if missing else None
        return self.record(
            name, status, critical, rows_written=len(available), error=error)

    @property
    def status(self) -> str:
        if any(s.critical and s.status == "failed" for s in self.stages):
            return "failed"
        if any(s.status in {"degraded", "failed"} for s in self.stages):
            return "degraded"
        return "ok"

    @property
    def ok(self) -> bool:
        """critical 단계 실패만 exit code 1. degraded는 정직하게 기록하되 계속."""
        return self.status != "failed"


def _resolve_portfolio_collection_scope(
    portfolio_config: list[dict],
    active_tickers: list[str],
) -> tuple[list[str], list[str]]:
    """코어 분석 수집 범위와 전체 추적 범위를 분리한다.

    collectors.yahoo.fetch_portfolio()는 PORTFOLIO_TICKERS 항목만 순회한다.
    거래에서 발견한 위성은 뒤의 portfolio_snapshot이 별도로 수집하므로 코어
    fetch 단계의 expected에 넣으면 정상 위성을 거짓 누락으로 기록하게 된다.
    """
    core_tickers = list(dict.fromkeys(
        item["ticker"] for item in portfolio_config if item.get("ticker")))
    tracked_tickers = sorted(set(core_tickers).union(active_tickers))
    return core_tickers, tracked_tickers


def _collect_bond_comovement_metrics() -> dict:
    """Phase 61 공식 재현식 입력을 별도 수집한다.

    이 선택 단계가 실패해도 기존 수집은 계속되지만 호출자는 반드시 ready=0을
    저장해 과거 성공값이 현재값처럼 보이지 않게 한다.
    """
    from analyzers.bond_stock_comovement import (
        compute_bond_comovement_metrics,
        observations_to_series,
    )
    from collectors.fred import fetch_observations
    from collectors.yahoo import fetch_history
    from config import BOND_COMOVEMENT_POLICY

    policy = BOND_COMOVEMENT_POLICY
    stock = fetch_history(
        str(policy["stock_ticker"]), period=str(policy["history_period"]))
    if stock is None or stock.empty:
        raise RuntimeError("SPY 가격 이력 수집 실패")
    histories = {}
    for field, series_id in policy["fred_series"].items():
        observations = fetch_observations(
            str(series_id), limit=int(policy["history_limit"]))
        if not observations:
            raise RuntimeError(f"FRED {series_id} 이력 수집 실패")
        histories[field] = observations_to_series(observations, field)
    metrics = compute_bond_comovement_metrics(
        stock,
        histories["nominal_yield"],
        histories["real_yield"],
        histories["inflation_expectation"],
    )
    # TLT는 동행성 회귀 입력이 아니라 듀레이션 가격 손상 교차확인이다. 보조값
    # 수집 실패만으로 핵심 beta를 폐기하지 않는다.
    tlt = fetch_history("TLT", period="35d")
    if tlt is not None and len(tlt) >= 22:
        metrics["tlt_1m_pct"] = round(
            (float(tlt.iloc[-1]) / float(tlt.iloc[-22]) - 1.0) * 100.0, 4)
    return metrics


def _collection_now():
    """Future run evidence uses an explicit configured timezone; no legacy rewrite."""
    return datetime.now(pytz.timezone(TIMEZONE))


def _write_run_log(today: str, result: "CollectResult",
                   started_at: str | None = None,
                   identity: CollectRunIdentity | None = None,
                   exit_code: int | None = None,
                   persist_db: bool = False) -> None:
    """단계별 결과를 JSON에 남기고, 정상 DB 실행은 collection_run에도 기록.

    v2026.06.27: 최상위 관측성 — started_at/finished_at/duration_sec/exit_code 추가
    (장기 운영에서 '언제 끝났고 얼마나 걸렸나' 추적).
    Phase 32: DB 원장 추가. JSON은 DB 장애 시에도 남는 비상 경로로 유지."""
    now = _collection_now()
    finished_at = now.isoformat(timespec="seconds")
    dur = None
    if started_at:
        try:
            start = datetime.fromisoformat(started_at)
            if start.tzinfo is None:
                raise ValueError("legacy run timezone unknown")
            dur = round((now - start).total_seconds(), 1)
        except (ValueError, TypeError):
            dur = None
    resolved_exit = exit_code if exit_code is not None else (
        0 if result.ok else 1)
    payload = {
        "date": today,
        "ok": result.ok,
        "status": result.status,
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_sec": dur,
        "exit_code": resolved_exit,
        "missing_keys": sorted(result.missing_keys),
        "fallback_keys": sorted(result.fallback_keys),
        "source_asof": dict(sorted(result.source_asof.items())),
        "stages": [asdict(s) for s in result.stages],
    }
    if identity:
        payload.update(asdict(identity))
    try:
        log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "logs", "collect_runs")
        os.makedirs(log_dir, exist_ok=True)
        ts = now.strftime("%Y%m%d_%H%M%S_%f")
        suffix = f"_{identity.run_id[:8]}" if identity else ""
        with open(os.path.join(log_dir, f"{ts}{suffix}.json"),
                  "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"  [collect_run 로그 기록 실패] {e}")
    if persist_db and identity:
        try:
            critical_errors = [
                f"{stage.name}: {stage.error}"
                for stage in result.stages
                if stage.critical and stage.status == "failed"
            ]
            record_collection_run(
                {
                    "run_id": identity.run_id,
                    "materialization_date": today,
                    "source": identity.source,
                    "hostname": identity.hostname,
                    "pid": identity.pid,
                    "db_path": identity.db_path,
                    "lease_status": identity.lease_status,
                    "started_at": started_at or finished_at,
                    "finished_at": finished_at,
                    "status": result.status,
                    "exit_code": resolved_exit,
                    "missing_keys": result.missing_keys,
                    "fallback_keys": result.fallback_keys,
                    "source_asof": result.source_asof,
                    "error": "; ".join(critical_errors) or None,
                },
                [asdict(stage) for stage in result.stages],
            )
        except Exception as e:
            print(f"  [collection_run DB 기록 실패] {e}")


def _backup_db(today: str) -> None:
    """수집 **첫 쓰기 전** 안전 백업(G-2a).

    - `backup_db.backup_db()` (sqlite backup API) 로 통일 — 실행 중 쓰기에도 일관된
      스냅샷. `backups/` 단일 경로(기존 `shutil.copy2` → `backup/` 폐기).
    - 백업 직후 **PRAGMA integrity_check** — 손상 DB 위에 새 데이터를 쌓지 않는다.

    실패 분기:
      · 백업 폴더 '쓰기' 실패 → config.BACKUP_FAILURE_ABORT 에 따라 중단/계속.
      · DB 읽기/integrity_check 실패 → **항상 즉시 중단**(SystemExit).
    """
    from backup_db import backup_db as _backup_api

    # 1) sqlite backup API (backups/ 통일, 기본 KEEP_ALL/자동 삭제 없음)
    try:
        dest = _backup_api()
        if dest:
            print(f"  [백업] {dest} (sqlite backup API)")
    except Exception as e:
        print(f"  [백업 실패] 폴더 쓰기 실패: {e}")
        try:
            from config import BACKUP_FAILURE_ABORT
        except Exception:
            BACKUP_FAILURE_ABORT = False
        if BACKUP_FAILURE_ABORT:
            print("  [백업] BACKUP_FAILURE_ABORT=True → 수집 중단")
            raise CollectionFatalError("백업 폴더 쓰기 실패 (BACKUP_FAILURE_ABORT)")
        print("  [백업] BACKUP_FAILURE_ABORT=False → 백업 없이 계속")

    # 2) 무결성 점검 — 손상 DB 위 수집 금지(즉시 중단)
    try:
        con = get_connection()
        try:
            row = con.execute("PRAGMA integrity_check").fetchone()
        finally:
            con.close()
    except Exception as e:
        print(f"  [백업 중단] DB 읽기 실패 — 수집 중단: {e}")
        raise CollectionFatalError(f"DB 읽기 실패: {e}")
    if not row or str(row[0]).lower() != "ok":
        print(f"  [백업 중단] integrity_check 실패({row[0] if row else None}) — 수집 중단")
        raise CollectionFatalError(f"integrity_check 실패: {row[0] if row else None}")


def _export_csv(today: str) -> int:
    """
    market_indicators / regime_log / trades 3개 테이블을 구글 드라이브 export/ 폴더에 CSV로 저장합니다.
    """
    import pandas as pd
    export_dir = os.path.join(database_directory(), "export")
    os.makedirs(export_dir, exist_ok=True)

    # Phase 11: trade_journal 테이블 제거 — CSV export 도 제외
    tables = [
        ("market_indicators", f"market_indicators_{today}.csv"),
        ("regime_log",        f"regime_log_{today}.csv"),
        ("trades",            f"trades_{today}.csv"),
    ]
    con = None
    try:
        con = get_connection()
        exported = 0
        for table, filename in tables:
            df = pd.read_sql_query(f"SELECT * FROM {table}", con)
            df.to_csv(os.path.join(export_dir, filename), index=False, encoding="utf-8-sig")
            print(f"  [CSV 내보내기] {filename} ({len(df)}행)")
            exported += 1
        return exported
    except Exception as e:
        print(f"  [CSV 내보내기 실패] {e}")
        raise
    finally:
        if con is not None:
            con.close()


def _detect_missing_business_days(max_lookback: int = 14, *, reference=None) -> list[str]:
    """
    최근 366일의 실제 빈 거래일을 오래된 순으로 최대 max_lookback개 선택한다.
    오늘 최신 행이 추가돼도 남은 과거 구멍을 다음 수집에서 다시 찾는다.
    VIX 날짜 행의 수치 존재를 점검하며 전체 지표·당시 계좌 상태 복원을 인증하지 않는다.
    """
    from database import get_connection as _gc
    from collection_gap_plan import missing_sessions

    con = _gc()
    try:
        row=con.execute("SELECT MIN(date) FROM market_indicators WHERE keyword='VIX' AND value IS NOT NULL").fetchone()
        existing=[r[0] for r in con.execute("SELECT date FROM market_indicators WHERE keyword='VIX' AND value IS NOT NULL")]
    finally:
        con.close()

    return missing_sessions(existing,row[0] if row else None,
        reference=reference or datetime.now(pytz.timezone(TIMEZONE)),limit=max_lookback)


def _backfill_yahoo_for_dates(missing_dates: list[str]) -> dict:
    """
    (v2026.05.01 Phase 9-③) Yahoo 시계열 회고 fetch.

    가장 오래된 빈 날짜까지 포함하는 기간의 종가를 받아
    missing_dates 에 해당하는 날짜의 가격만 추출.

    Args:
        missing_dates : ['YYYY-MM-DD', ...]

    Returns:
        {date_str: {keyword: price, ...}, ...}
        예: {'2026-05-05': {'VIX': 17.2, 'MOVE': 73.5, 'TNX': 4.32, ...}}
    """
    from collectors.yahoo import fetch_history as _yahoo_history
    from config import MARKET_TICKERS

    if not missing_dates:
        return {}

    from collection_gap_plan import history_request
    from database import kst_today
    _,period=history_request(missing_dates,today=kst_today())

    yahoo_by_date: dict = {}     # {date: {kw: price}}
    print(f"  [Yahoo 회고] {len(MARKET_TICKERS)}종 시장 지표 시계열 로드 중...")
    for item in MARKET_TICKERS:
        kw, ticker = item["keyword"], item["ticker"]
        series = _yahoo_history(ticker, period=period)
        if series is None or series.empty:
            continue
        # 인덱스 정규화 (date 만)
        for ts, val in series.items():
            d_str = ts.strftime("%Y-%m-%d")
            if d_str in missing_dates and val is not None:
                yahoo_by_date.setdefault(d_str, {})[kw] = round(float(val), 4)
    return yahoo_by_date


def _backfill_missing_days(
    missing_dates: list[str],
    *,
    run_id: str | None = None,
    retrieved_at: str | None = None,
) -> int:
    """
    누락 영업일에 FRED + Yahoo 시계열 회고 fetch + 저장.
    이후 period_snapshot 도 재생성.
    PC 켜질 때 자동 호출.

    (v2026.05.01 Phase 9-③) Yahoo + period_snapshot 회고 포함.

    Returns:
        성공 백필 일수
    """
    if not missing_dates:
        return 0

    from collectors.fred import fetch_history as _fred_history
    from config import FRED_INDICATORS, MARKET_TICKERS
    from database import save_indicators as _save

    print(f"\n[자동 회고 백필] 누락 영업일 {len(missing_dates)}일 감지: "
          f"{missing_dates[0]} ~ {missing_dates[-1]}")

    # ── ① FRED 시계열 회고 ──
    from collection_gap_plan import history_request
    from database import kst_today
    days,_=history_request(missing_dates,today=kst_today())
    fred_by_date: dict = {}      # {date: {kw: val}}
    fred_series = {
        item["keyword"]: item["series"] for item in FRED_INDICATORS}
    for item in FRED_INDICATORS:
        kw, sid = item["keyword"], item["series"]
        history = _fred_history(sid, days=days)
        for d, v in history.items():
            if d in missing_dates:
                fred_by_date.setdefault(d, {})[kw] = v

    # ── ② Yahoo 시계열 회고 (Phase 9-③ 신규) ──
    yahoo_by_date = _backfill_yahoo_for_dates(missing_dates)
    yahoo_series = {
        item["keyword"]: item["ticker"] for item in MARKET_TICKERS}

    # ── ③ 일별 통합 저장 (FRED + Yahoo 합산) ──
    # save_indicators(date, fred_data, yahoo_data, fg_data)
    # yahoo_data 형태: {keyword: {"price": value}} 또는 {keyword: value}
    saved = 0
    errors = []
    con=get_connection()
    try:
        existing={(d,k) for d,k in con.execute('SELECT date,keyword FROM market_indicators WHERE date BETWEEN ? AND ? AND value IS NOT NULL',
            (min(missing_dates),max(missing_dates)))}
    finally:con.close()
    for d in missing_dates:
        fred_d = {k:v for k,v in fred_by_date.get(d, {}).items() if (d,k) not in existing}
        yh_d_raw = {k:v for k,v in yahoo_by_date.get(d, {}).items() if (d,k) not in existing}
        yh_d = {kw: {"price": v, "daily": None} for kw, v in yh_d_raw.items()}
        if not fred_d and not yh_d:
            continue
        try:
            lineage = {
                keyword: {
                    "source": "fred",
                    "source_series": fred_series.get(keyword),
                    "observation_date": d,
                    "fetch_status": "ok",
                }
                for keyword in fred_d
            }
            lineage.update({
                keyword: {
                    "source": "yahoo",
                    "source_series": yahoo_series.get(keyword),
                    "observation_date": d,
                    "fetch_status": "ok",
                }
                for keyword in yh_d
            })
            _save(
                d,
                fred_d,
                yh_d,
                {},
                lineage=lineage if run_id else None,
                run_id=run_id,
                retrieved_at=retrieved_at,
            )
            saved += 1
        except Exception as e:
            print(f"  ❌ {d} 저장 실패: {e}")
            errors.append(f"{d}: {e}")

    print(f"  ✅ 시장 지표 백필: {saved}/{len(missing_dates)}일 "
          f"(FRED {len(fred_by_date)}일 / Yahoo {len(yahoo_by_date)}일)")

    # ── ④ period_snapshot 회고 재생성 (Phase 9-③) ──
    if saved > 0:
        try:
            from analyzers.period_analytics import backfill_period_snapshots
            res = backfill_period_snapshots(
                start_date=missing_dates[0],
                end_date=missing_dates[-1],
                verbose=False,
            )
            print(f"  ✅ period_snapshot 회고: filled={res['filled']} "
                  f"skipped={res['skipped']} errors={res['errors']}")
        except Exception as _e:
            print(f"  ⚠️ period_snapshot 회고 실패: {_e}")
            errors.append(f"period_snapshot: {_e}")

    print(f"  ℹ️ portfolio_etf/regime_log 회고는 미지원 (오늘 시점만 갱신)")
    con=get_connection()
    try:
        covered={r[0] for r in con.execute("SELECT date FROM market_indicators WHERE keyword='VIX' AND value IS NOT NULL AND date BETWEEN ? AND ?",
            (min(missing_dates),max(missing_dates)))}
    finally:con.close()
    pending=[d for d in missing_dates if d not in covered]
    if pending:errors.append('원천 VIX 미확인 날짜: '+','.join(pending))
    if errors:
        raise RuntimeError(
            f"backfill partial failure(saved={saved}): " + "; ".join(errors))
    return saved


def _monthly_change_pct(con, keyword: str, current_val: float, months: int,
                        _today=None) -> float | None:
    """현재값 대비 `months`개월 전 '그 달 마지막값' 변화율(%). 월-앵커.

    현재 월 값을 append 하다 중복돼 윈도우가 한 칸 짧아지던 off-by-one 차단.
    Python 월 산술(SQLite '-N months' 의 월말 오버플로 회피). _today 는 테스트 주입용.
    """
    from datetime import date as _date
    t = _today or _date.today()
    mo = t.month - months
    y = t.year
    while mo <= 0:
        mo += 12
        y -= 1
    ym = f"{y:04d}-{mo:02d}"
    try:
        row = con.execute(
            "SELECT value FROM market_indicators WHERE keyword=? AND value IS NOT NULL "
            "AND strftime('%Y-%m', date)=? ORDER BY date DESC LIMIT 1",
            (keyword, ym)).fetchone()
    except Exception:
        return None
    if not row or not row[0] or row[0] <= 0 or current_val <= 0:
        return None
    return round((current_val / row[0] - 1) * 100, 2)


def _valid_observation_date(value, materialization_date: str) -> str | None:
    from datetime import date
    try:
        parsed = date.fromisoformat(value)
        return value if parsed.isoformat() == value and value <= materialization_date else None
    except (TypeError, ValueError):
        return None


def _monthly_change_observation(con, keyword: str, current_value: float,
                                current_meta: dict, months: int, today: str) -> dict | None:
    """Exact calendar-month anchor and the actual two inputs, without DB writes.

    Unlike appending a value-only history, a repeated collection in the current
    month cannot move the anchor forward or collapse equal-valued months.
    """
    from datetime import date
    from numeric_utils import finite_or_none
    current_value = finite_or_none(current_value)
    if current_value is None or current_value <= 0 or months < 1:
        return None
    day = date.fromisoformat(today)
    year, month_zero = divmod(day.year * 12 + day.month - 1 - months, 12)
    anchor = f"{year:04d}-{month_zero + 1:02d}"
    row = con.execute("""
        SELECT m.date,m.value,i.source,i.observation_date,i.fetch_status,
               i.run_id,i.retrieved_at,i.inputs_json
        FROM market_indicators m LEFT JOIN indicator_meta i USING(date,keyword)
        WHERE m.keyword=? AND substr(m.date,1,7)=? AND m.value IS NOT NULL
        ORDER BY m.date DESC LIMIT 1
    """, (keyword, anchor)).fetchone()
    base = finite_or_none(row[1]) if row else None
    if base is None or base <= 0:
        return None
    current_date = _valid_observation_date(current_meta.get("observation_date"), today)
    base_date = _valid_observation_date(row[3], row[0])
    verified = (current_date is not None and base_date is not None
                and base_date <= current_date
                and current_meta.get("fetch_status") == "ok" and row[4] == "ok"
                and bool(current_meta.get("run_id") and current_meta.get("retrieved_at"))
                and bool(row[2] and row[2] != "unknown" and row[5] and row[6]))
    return {"price": round((current_value / base - 1) * 100, 2), "daily": None,
        "_lineage": {
            "source": "derived", "source_series": keyword,
            "observation_date": current_date if current_date and base_date else None,
            "fetch_status": "ok" if verified else "degraded",
            "derivation_version": f"{keyword.lower()}_{months}m_calendar_anchor_v2",
            "inputs_json": {"anchor_month": anchor, "months": months,
                "current": {"materialization_date": today, "value": current_value,
                            **current_meta},
                "base": dict(zip(("materialization_date", "value", "source",
                    "observation_date", "fetch_status", "run_id", "retrieved_at",
                    "upstream_inputs_json"), row))},
        }}


def _build_indicator_lineage(
    today: str,
    fred_meta: dict,
    yahoo_data: dict,
    portfolio_data: dict,
    fg_data: dict,
    saved_keywords: set[str],
) -> dict:
    """오늘 materialization 행의 source/관측일/파생 입력을 정직하게 구성한다."""
    lineage = {key: dict(value) for key, value in fred_meta.items()}

    for keyword, value in yahoo_data.items():
        if isinstance(value, dict) and isinstance(value.get("_lineage"), dict):
            lineage[keyword] = dict(value["_lineage"])

    # portfolio 가격에서 계산한 시장 비율의 입력 관측일.
    for ticker, value in portfolio_data.items():
        if (not isinstance(value, dict) or value.get("price") is None
                or "price_asof" not in value):
            # portfolio_data also contains computed ratios, not raw ticker prices.
            # Do not register those as Yahoo observations and shadow derivation below.
            continue
        lineage.setdefault(ticker, {
            "source": "yahoo",
            "source_series": ticker,
            "observation_date": value.get("price_asof"),
            "fetch_status": "ok" if _valid_observation_date(value.get("price_asof"), today) else "degraded",
        })

    if fg_data.get("GRID") is not None:
        lineage["GRID"] = {
            "source": "fear_greed",
            "source_series": "cnn_fear_greed",
            "observation_date": today,
            "fetch_status": "ok",
        }
    if "SP500_EARNINGS_YIELD" in saved_keywords:
        # The collector binds the current value and chart date from one response.
        # Legacy scalar-only responses remain degraded; never manufacture today's date.
        lineage.setdefault("SP500_EARNINGS_YIELD", {
            "source": "multpl",
            "source_series": "sp-500-earnings-yield",
            "observation_date": None,
            "fetch_status": "degraded",
        })

    derived_inputs = {
        "REAL_RATE": ("real_rate_v1", ["TNX", "T10YIE"]),
        "ERP": ("erp_v1", ["SP500_EARNINGS_YIELD", "TNX"]),
        "BUFFETT_INDICATOR": (
            "buffett_indicator_v1", ["NCBEILQ027S", "GDP"]),
        "NDX_SPY_RATIO": ("ndx_spy_ratio_v1", ["NDX", "SPY"]),
        "RSP_SPY_RATIO": ("rsp_spy_ratio_v1", ["RSP", "SPY"]),
        "RSP_SPY_3M_CHANGE": (
            "rsp_spy_3m_change_v1", ["RSP_SPY_RATIO"]),
        "SOXX_SPY_RATIO": ("soxx_spy_ratio_v1", ["SOXX", "SPY"]),
        "SOXX_SPY_3M_CHANGE": (
            "soxx_spy_3m_change_v1", ["SOXX_SPY_RATIO"]),
        "SOXX_SPY_6M_CHANGE": (
            "soxx_spy_6m_change_v1", ["SOXX_SPY_RATIO"]),
        "QQQ_SPY_30D_CHANGE": (
            "qqq_spy_30d_change_v1", ["QQQ", "SPY"]),
        "VIX_TERM_RATIO": ("vix_term_ratio_v1", ["VIX3M", "VIX"]),
        "NET_LIQUIDITY": (
            "net_liquidity_v1", ["FED_WALCL", "FED_TGA", "FED_RRP"]),
        "INDPRO_YOY": ("fred_yoy_v1", ["INDPRO"]),
        "RSAFS_YOY": ("fred_yoy_v1", ["RSAFS"]),
        "WAGE_YOY": ("fred_yoy_v1", ["AVG_HOURLY_EARN"]),
        "NFP_3M_CHG": ("fred_delta_3m_v1", ["NONFARM_PAYROLL"]),
        "PCE_YOY": ("fred_yoy_v1", ["PCE"]),
        "PPIACO_YOY": ("fred_yoy_v1", ["PPIACO"]),
        "CPI_YOY": ("fred_yoy_v1", ["CPI_HEADLINE"]),
        "CORE_CPI_YOY": ("fred_yoy_v1", ["CPI_CORE"]),
        "M2_YOY": ("fred_yoy_v1", ["M2SL"]),
        "M2_6M_ANN": ("fred_6m_annualized_v1", ["M2SL"]),
        "M2_YOY_IMPULSE_3M": (
            "fred_yoy_impulse_3m_v1", ["M2SL"]),
        "CAPEX_INFO_EQUIP_SW_YOY": (
            "fred_yoy_quarterly_v1", ["CAPEX_INFO_EQUIP_SW"]),
        "CAPEX_INFO_EQUIP_SW_QOQ_ANN": (
            "fred_qoq_annualized_v1", ["CAPEX_INFO_EQUIP_SW"]),
        "COPPER_GOLD_3M_CHG": (
            "copper_gold_3m_change_v1", ["COPPER_GOLD_RATIO"]),
        "QQQ_MDD_3Y": ("qqq_mdd_3y_v1", ["QQQ"]),
        "QQQ_VOL_Z": ("qqq_volume_robust_z_v1", ["QQQ"]),
        "QQQ_RV20": ("qqq_realized_vol_20d_v1", ["QQQ"]),
    }
    for keyword, (version, inputs) in derived_inputs.items():
        if keyword not in saved_keywords or keyword in lineage:
            continue
        dates = [_valid_observation_date(
            lineage.get(source, {}).get("observation_date"), today) for source in inputs]
        input_degraded = any(
            lineage.get(source, {}).get("fetch_status") != "ok"
            for source in inputs
        )
        lineage[keyword] = {
            "source": "derived",
            "source_series": "+".join(inputs),
            "observation_date": min(dates) if dates and all(dates) else None,
            "fetch_status": (
                "degraded" if input_degraded or not dates or not all(dates) else "ok"),
            "derivation_version": version,
            "inputs_json": inputs,
        }

    # 저장됐지만 아직 출처 레지스트리에 없는 값은 오늘 날짜로 꾸미지 않는다.
    for keyword in saved_keywords:
        lineage.setdefault(keyword, {
            "source": "unknown",
            "source_series": None,
            "observation_date": None,
            "fetch_status": "degraded",
        })
    return lineage


def _execute_collect(
    save_to_db: bool,
    today: str,
    started_at: str,
    identity: CollectRunIdentity,
) -> dict:
    _cr = CollectResult()
    try:
        return _collect_all_body(save_to_db, today, _cr, identity)
    except CollectionFatalError as e:
        if not any(s.status == "failed" and s.critical for s in _cr.stages):
            _cr.stages.append(StageResult("fatal", "failed", True, 0, str(e)))
        raise
    except Exception as e:
        _cr.stages.append(StageResult("fatal", "failed", True, 0, repr(e)))
        print(f"❌ 수집 치명 실패(프레임 밖 예외): {e}")
        raise CollectionFatalError(str(e)) from e
    finally:
        if save_to_db:
            _write_run_log(
                today, _cr, started_at=started_at, identity=identity,
                persist_db=True)
            from database import record_writer_stamp
            record_writer_stamp()


from write_authority import service_writer


@service_writer("COLLECTOR")
def collect_all(
    save_to_db: bool = True,
    *,
    source: str | None = None,
    shadow: bool = False,
) -> dict:
    """전체 지표 수집·저장 (CLI/Streamlit 공용 진입점).

    N4: 제어흐름 분리 — 본문(_collect_all_body)의 예외는 CollectionFatalError 로
    승격하고 run log 는 **항상** 남긴다. collect_all 은 **프로세스를 종료하지 않는다**
    (sys.exit/SystemExit 금지 → Streamlit 보호). CLI 는 __main__ 에서 collect_ok/
    예외를 exit code 로 변환한다.

    Args:
        save_to_db : False이면 수집만 하고 저장하지 않음 (테스트용)
        source     : scheduler/dashboard_manual/cli_manual/test
        shadow     : explicit opt-in; isolated completion hook, default off
    Returns:
        수집된 전체 데이터 딕셔너리(collect_ok 포함)
    """
    try:
        require_schema_compatible()
    except SchemaVersionError as exc:
        raise CollectionFatalError(str(exc)) from exc

    kst   = pytz.timezone(TIMEZONE)
    today = datetime.now(kst).strftime("%Y-%m-%d")
    started = _collection_now().isoformat(timespec="seconds")
    target = require_database_target(write=save_to_db)
    source = source or ("test" if target.mode == "local_dev" else "cli_manual")
    if source not in VALID_SOURCES:
        raise CollectionFatalError(f"invalid collection source: {source}")
    run_id = uuid.uuid4().hex
    base_identity = {
        "run_id": run_id,
        "source": source,
        "hostname": socket.gethostname(),
        "pid": os.getpid(),
        "db_path": require_database_path(write=save_to_db),
    }

    if not save_to_db:
        identity = CollectRunIdentity(**base_identity, lease_status="not_required")
        return _execute_collect(False, today, started, identity)

    try:
        with collection_lease(source=source, run_id=run_id) as token:
            identity = CollectRunIdentity(
                **base_identity, lease_status=token.acquisition)
            result = _execute_collect(True, today, started, identity)
            if shadow:
                try:
                    from annex_shadow_runtime import after_collect
                    result["annex_shadow"] = after_collect(token)
                except Exception as exc:
                    result["annex_shadow"] = {"status": "DEFERRED", "writes": False,
                        "reason": str(exc), "production_connected": False, "execution_authority": False}
            return result
    except CollectionAlreadyRunning as exc:
        rejected = CollectResult([
            StageResult("lease", "failed", True, 0, str(exc))])
        identity = CollectRunIdentity(
            **base_identity, lease_status="rejected")
        _write_run_log(
            today, rejected, started_at=started, identity=identity, exit_code=3)
        raise
    except WriterHostMismatch as exc:
        rejected = CollectResult([
            StageResult("writer_host", "failed", True, 0, str(exc))])
        identity = CollectRunIdentity(
            **base_identity, lease_status="writer_rejected")
        _write_run_log(
            today, rejected, started_at=started, identity=identity, exit_code=1)
        raise CollectionFatalError(str(exc)) from exc
    except CollectionFatalError:
        raise
    except LeaseOwnershipError as exc:
        failed = CollectResult([
            StageResult("lease", "failed", True, 0, str(exc))])
        identity = CollectRunIdentity(
            **base_identity, lease_status="ownership_lost")
        _write_run_log(
            today, failed, started_at=started, identity=identity, exit_code=1)
        raise CollectionFatalError(str(exc)) from exc
    except Exception as exc:
        failed = CollectResult([
            StageResult("lease", "failed", True, 0, repr(exc))])
        identity = CollectRunIdentity(
            **base_identity, lease_status="lease_error")
        _write_run_log(
            today, failed, started_at=started, identity=identity, exit_code=1)
        raise CollectionFatalError(f"수집 lease 실패: {exc}") from exc


def _collect_all_body(
    save_to_db: bool,
    today: str,
    _cr: "CollectResult",
    identity: CollectRunIdentity,
) -> dict:
    """collect_all 본문 — today/_cr 는 래퍼가 주입(항상 run log 보장)."""
    kst = pytz.timezone(TIMEZONE)
    _retrieved_at = datetime.now(kst).isoformat(timespec="seconds")

    # ── 0-A. (v2026.05.01) PC 비가동 갭 자동 백필 ──
    if save_to_db:
        # Phase 32 감사: backfill도 DB write다. 기존에는 백필이 섹션 7 백업보다
        # 먼저 실행될 수 있어 "첫 쓰기 전 백업" 계약을 우회했다.
        _backup_db(today)
        try:
            missing = _detect_missing_business_days()
            if missing:
                _backfilled = _backfill_missing_days(
                    missing,
                    run_id=identity.run_id,
                    retrieved_at=_retrieved_at,
                )
            else:
                _backfilled = 0
            _cr.record(
                "backfill", "ok", critical=False,
                rows_written=_backfilled,
            )
        except Exception as _gap_e:
            print(f"  [auto-backfill] 예외: {_gap_e}")
            _cr.record(
                "backfill", "degraded", critical=False, error=str(_gap_e))

    # ── 0. 수집 대상 티커 동적 결정 ──────────────────────────────
    from config import FRED_INDICATORS, MARKET_TICKERS, PORTFOLIO_TICKERS
    base_tickers, target_tickers = _resolve_portfolio_collection_scope(
        PORTFOLIO_TICKERS,
        get_active_tickers(),
    )
    print(f"📡 수집 대상: {len(target_tickers)}종 ({', '.join(sorted(target_tickers))})")

    print(f"{'═'*60}")
    print(f"크로노스 함대 — 전체 지표 수집")
    print(f"실행 시각: {datetime.now(kst).strftime('%Y-%m-%d %H:%M KST')}")
    print(f"{'═'*60}")

    # ── 1. FRED 지표 수집 ────────────────────────
    fred_data, fred_meta = fred_fetch_all()
    _fred_expected = {item["keyword"] for item in FRED_INDICATORS}
    _fred_available = {
        key for key in _fred_expected if fred_data.get(key) is not None}
    _cr.assess_fetch(
        "fetch_fred", _fred_expected, _fred_available, critical=True)

    # ── 2. Yahoo 시장 지표 수집 ──────────────────
    yahoo_data = fetch_market()
    _yahoo_expected = {item["keyword"] for item in MARKET_TICKERS}
    _yahoo_available = {
        key for key in _yahoo_expected
        if isinstance(yahoo_data.get(key), dict)
        and yahoo_data[key].get("price") is not None
    }
    _cr.assess_fetch(
        "fetch_yahoo_market", _yahoo_expected, _yahoo_available, critical=True)

    # REAL_RATE = TNX - T10YIE (실질금리)
    # TNX는 Yahoo에서, T10YIE는 FRED에서 수집
    tnx    = yahoo_data.get("TNX", {}).get("price")
    t10yie = fred_data.get("T10YIE")
    if tnx and t10yie:
        real_rate = round(tnx - t10yie, 4)
        yahoo_data["REAL_RATE"] = {"price": real_rate, "daily": None}
        print(f"\n  실질금리 (REAL_RATE): {real_rate}")

    # ── 3. 포트폴리오 ETF 분석 ───────────────────
    # 이 collector는 config 코어만 분석한다. 거래에서 발견한 위성 가격은
    # portfolio_snapshot 단계가 담당하므로 여기 expected 범위에 섞지 않는다.
    portfolio_data = fetch_portfolio(tickers=base_tickers)
    _portfolio_expected = set(base_tickers)
    _portfolio_available = {
        key for key in _portfolio_expected
        if isinstance(portfolio_data.get(key), dict)
        and portfolio_data[key].get("price") is not None
    }
    _cr.assess_fetch(
        "fetch_portfolio", _portfolio_expected, _portfolio_available,
        critical=True)

    # ── 4. CBOE 풋콜·SKEW 수집 ───────────────────
    cboe_data = cboe_fetch_all()
    _cboe_expected = {"SKEW", "PC_EQUITY"}
    _cboe_available = {
        key for key in _cboe_expected if cboe_data.get(key) is not None}
    _cr.assess_fetch(
        "fetch_cboe", _cboe_expected, _cboe_available, critical=False)

    # ── 5. Fear & Greed 수집 ─────────────────────
    fg_data = fg_fetch_all()
    _cr.assess_fetch(
        "fetch_fear_greed", {"GRID"},
        {"GRID"} if fg_data.get("GRID") is not None else set(),
        critical=False,
    )

    # ── 5-B. (v2026.05.01 옵션 C) multpl S&P 500 Earnings Yield 크롤링 ──
    try:
        from collectors.multpl import fetch_all as multpl_fetch_all
        multpl_data = multpl_fetch_all()
        ey = multpl_data.get("SP500_EARNINGS_YIELD")
        _cr.assess_fetch("fetch_multpl", {"SP500_EARNINGS_YIELD"},
                         {"SP500_EARNINGS_YIELD"} if ey is not None else set(), critical=False)
        if ey is not None:
            yahoo_data["SP500_EARNINGS_YIELD"] = {"price": ey, "daily": None,
                "_lineage": (multpl_data.get("_lineage") or {}).get("SP500_EARNINGS_YIELD")}
            # ERP = Earnings Yield(%) - TNX(%)
            if tnx is not None:
                erp = round(ey - tnx, 4)
                yahoo_data["ERP"] = {"price": erp, "daily": None}
                print(f"  ERP (= EY {ey}% - TNX {tnx}%): {erp}%")
    except Exception as _e:
        print(f"  [multpl] 수집 중 예외: {_e}")
        _cr.record("fetch_multpl", "degraded", critical=False, error="earnings yield fetch failed")

    # ── 5-C. (v2026.05.01 옵션 C) Buffett Indicator + 시장 비율 derived ──
    # Buffett Indicator = NCBEILQ027S(million $) / 1000 / GDP(billion $) * 100 (%)
    nfc_eq = fred_data.get("NCBEILQ027S")
    gdp    = fred_data.get("GDP")
    if nfc_eq and gdp:
        buffett = round(nfc_eq / 1000 / gdp * 100, 2)
        fred_data["BUFFETT_INDICATOR"] = buffett
        print(f"  Buffett Indicator ({nfc_eq:,.0f}M / {gdp:,.0f}B × 100): {buffett}%")

    # NDX/SPY 비율 (시장 집중도) — Yahoo NDX/SPY 가격에서 derived
    ndx_p = yahoo_data.get("NDX", {}).get("price")
    spy_p = portfolio_data.get("SPY", {}).get("price") if isinstance(portfolio_data.get("SPY"), dict) else None
    if ndx_p and spy_p:
        ndx_spy = round(ndx_p / spy_p, 4)
        yahoo_data["NDX_SPY_RATIO"] = {"price": ndx_spy, "daily": None}

    # RSP/SPY 비율 (Small/Large 회전) — portfolio_etf RSP/SPY 가격에서 derived
    rsp_p = portfolio_data.get("RSP", {}).get("price") if isinstance(portfolio_data.get("RSP"), dict) else None
    if rsp_p and spy_p:
        rsp_spy = round(rsp_p / spy_p, 4)
        yahoo_data["RSP_SPY_RATIO"] = {"price": rsp_spy, "daily": None}

        # RSP_SPY_3M_CHANGE — calendar month anchor, including both inputs' provenance.
        try:
            current_meta = _build_indicator_lineage(today, {}, yahoo_data, portfolio_data,
                {}, {"RSP_SPY_RATIO"})["RSP_SPY_RATIO"]
            current_meta.update(run_id=identity.run_id, retrieved_at=_retrieved_at)
            _con = get_connection()
            try:
                change = _monthly_change_observation(
                    _con, "RSP_SPY_RATIO", rsp_spy, current_meta, 3, today)
            finally:
                _con.close()
            if change is not None:
                yahoo_data["RSP_SPY_3M_CHANGE"] = change
                print(f"  RSP/SPY 3M 변화율 (월-앵커): {change['price']:+.2f}%")
            else:
                print("  RSP/SPY 3M 변화율: 3개월 전 기준 월 자료 없음")
        except Exception as _e3m:
            print(f"  [RSP_SPY_3M_CHANGE] 계산 실패: {_e3m}")

    # ── SOXX/SPY 비율 (반도체 리더십 — Type 2 선행 모니터 1층: 시장 nowcast) ──
    # v2026.06.25 정보성 — 시장이 '기대'하는 AI capex. 격발 미연결.
    soxx_p = yahoo_data.get("SOXX", {}).get("price") if isinstance(yahoo_data.get("SOXX"), dict) else None
    if soxx_p and spy_p:
        soxx_spy = round(soxx_p / spy_p, 4)
        yahoo_data["SOXX_SPY_RATIO"] = {"price": soxx_spy, "daily": None}
        try:
            # v2026.06.26: 월-앵커 변화율(현재 월 중복 append 로 윈도우가 한 칸 짧아지던
            #  off-by-one 차단 — SOXX 처럼 빠른 비율에서 노출됨). 현재값=live soxx_spy.
            _con = get_connection()
            try:
                for _lbl, _m in (("SOXX_SPY_3M_CHANGE", 3), ("SOXX_SPY_6M_CHANGE", 6)):
                    _chg = _monthly_change_pct(_con, "SOXX_SPY_RATIO", soxx_spy, _m)
                    if _chg is not None:
                        yahoo_data[_lbl] = {"price": _chg, "daily": None}
            finally:
                _con.close()
            print(f"  SOXX/SPY 비율 {soxx_spy} "
                  f"(3M {yahoo_data.get('SOXX_SPY_3M_CHANGE', {}).get('price')} / "
                  f"6M {yahoo_data.get('SOXX_SPY_6M_CHANGE', {}).get('price')})")
        except Exception as _esx:
            print(f"  [SOXX_SPY change] 계산 실패: {_esx}")

    # ── 5-E. (v2026.05.27 Phase 13-①) QQQ/SPY 30거래일 비율 변화율 ──
    # Crisis Type Classifier — Type 2 TechSolo 판별 (QQQ/SPY 30d < -3%)
    try:
        from analyzers.bubble_zscore import _get_monthly_history
        # portfolio_etf 시계열 — 30거래일 전 vs 현재 QQQ/SPY 비율 변화율
        from database import get_connection as _gc
        _con = _gc()
        rows = _con.execute("""
            SELECT date, ticker, price FROM portfolio_etf
            WHERE ticker IN ('QQQ', 'SPY')
            AND date >= date('now', '-60 days')
            ORDER BY date ASC
        """).fetchall()
        _con.close()
        # 날짜별 dict 빌드
        ratios = {}
        by_date = {}
        for d, t, p in rows:
            by_date.setdefault(d, {})[t] = p
        for d, p in by_date.items():
            q, s = p.get("QQQ"), p.get("SPY")
            # v2026.06.16: None/nan 가드 — 과거 nan 가격 행이 'None > 0' 크래시
            # (Crisis Type 2 입력 QQQ_SPY_30D 가 매번 계산 실패하던 원인)
            if (q is not None and s is not None
                    and q == q and s == s and s > 0):
                ratios[d] = q / s
        if len(ratios) >= 30:
            dates_sorted = sorted(ratios.keys())
            cur_v = ratios[dates_sorted[-1]]
            ago_v = ratios[dates_sorted[-30]]
            if ago_v > 0:
                qqq_spy_30d = round((cur_v - ago_v) / ago_v * 100, 2)
                yahoo_data["QQQ_SPY_30D_CHANGE"] = {
                    "price": qqq_spy_30d,
                    "daily": None,
                    "_lineage": {
                        "source": "derived",
                        "source_series": "portfolio_etf:QQQ/SPY",
                        # 계산은 오늘 fetch가 아니라 아직 저장 전인 DB 최신행까지 사용.
                        "observation_date": dates_sorted[-1],
                        "fetch_status": "ok",
                        "derivation_version": "qqq_spy_30d_change_v1",
                        "inputs_json": json.dumps(
                            ["portfolio_etf:QQQ", "portfolio_etf:SPY"],
                            ensure_ascii=False,
                        ),
                    },
                }
                print(f"  QQQ/SPY 30d 비율 변화율: {qqq_spy_30d:+.2f}%")
    except Exception as _e_qs:
        print(f"  [QQQ_SPY_30D_CHANGE] 계산 실패: {_e_qs}")

    # ── 5-D. (v2026.05.22 Phase 12) VIX 텀스트럭처 (VIX3M / VIX) ──
    # Annex D Layer 0 ③ — < 1.00 (5거래일 연속 역전) 시 격발
    try:
        vix_now  = yahoo_data.get("VIX",   {}).get("price")
        vix3m    = yahoo_data.get("VIX3M", {}).get("price")
        if vix_now and vix3m:
            vix_term_ratio = round(vix3m / vix_now, 4)
            yahoo_data["VIX_TERM_RATIO"] = {"price": vix_term_ratio, "daily": None}
            inv_flag = "🔴 역전" if vix_term_ratio < 1.0 else "🟢 정상"
            print(f"  VIX 텀스트럭처 (VIX3M/VIX): {vix_term_ratio} {inv_flag}")
    except Exception as _e_vt:
        print(f"  [VIX_TERM_RATIO] 계산 실패: {_e_vt}")

    # ── P28-M4: Fed 순유동성 (WALCL/1000 − TGA − RRP, 십억$ — 정보성) ──
    try:
        _walcl = (fred_data.get("FED_WALCL") or {}).get("value") \
            if isinstance(fred_data.get("FED_WALCL"), dict) else fred_data.get("FED_WALCL")
        _tga = (fred_data.get("FED_TGA") or {}).get("value") \
            if isinstance(fred_data.get("FED_TGA"), dict) else fred_data.get("FED_TGA")
        _rrp = (fred_data.get("FED_RRP") or {}).get("value") \
            if isinstance(fred_data.get("FED_RRP"), dict) else fred_data.get("FED_RRP")
        if all(v is not None for v in (_walcl, _tga, _rrp)):
            # 단위 정합 (2026-07-08 실측 정정): WALCL·TGA 는 백만$ → /1000,
            # RRP(RRPONTSYD)만 십억$. 첫 실행이 -873,517 오류값 적발 → 수정.
            _net_liq = round(float(_walcl) / 1000.0 - float(_tga) / 1000.0
                             - float(_rrp), 1)
            fred_data["NET_LIQUIDITY"] = _net_liq
            print(f"  Fed 순유동성 (십억$)        (NET_LIQUIDITY): {_net_liq:,.0f}")
    except Exception as _e_nl:
        print(f"  [NET_LIQUIDITY] 계산 실패: {_e_nl}")

    # ── 5-F. (Phase 18-②) 동행·노동 방향성 derived + 관측 이력 backfill ──
    # 레벨로는 판정 불가한 지표(Phase 17 회색 카드)를 YoY/3M 증분으로 변환.
    # FRED 관측일 기준 이력도 backfill → cycle_phase(18-③) 월간 추세 즉시 가용
    # (DB 축적 대기 불필요). 멱등 UPSERT — 섹션 7에서 저장.
    cycle_history_rows = []   # [(obs_date, keyword, value)]
    _cycle_history_missing: set[str] = set()
    _cycle_history_error: str | None = None
    _series_of = {}
    try:
        from collectors.fred import (
            fetch_observations, yoy_series,
            monthly_delta_series, rolling_mean_series,
        )
        from config import FRED_INDICATORS as _FI
        _series_of = {x["keyword"]: x["series"] for x in _FI}

        # 시리즈당 1회 fetch (limit 26 ≈ 월간 2년 → YoY 백필 14점)
        _BF_KEYWORDS = ["INDPRO", "RSAFS", "TCU", "CFNAI", "NY_FED_EMPIRE",
                        "PHILLY_FED_MFG", "UNRATE",
                        "AVG_HOURLY_EARN", "NONFARM_PAYROLL",
                        # Phase 21 실현 인플레 (지수 → YoY 파생)
                        "PCE", "PPIACO", "CPI_HEADLINE", "CPI_CORE"]
        _obs_map = {kw: fetch_observations(_series_of[kw], limit=26)
                    for kw in _BF_KEYWORDS if kw in _series_of}
        _cycle_history_missing.update(
            kw for kw in _BF_KEYWORDS
            if kw in _series_of and not _obs_map.get(kw))

        # 레벨 이력 backfill (관측일 기준 — 월간 추세 계산용 최근 14개월)
        for kw in ["INDPRO", "RSAFS", "TCU", "CFNAI", "NY_FED_EMPIRE",
                   "PHILLY_FED_MFG", "UNRATE"]:
            cycle_history_rows += [(d, kw, v)
                                   for d, v in _obs_map.get(kw, [])[:14]]

        # (Phase 18-④ 선행 ①) 주간 시리즈 관측 이력 backfill —
        # Layer 0 의 '4주 MA / 52주 최저 / 52주 YoY' 가 _get_weekly_history
        # 로 진짜 주 단위 윈도우를 갖도록 1년+ 이력 확보.
        # ICSA/NFCI 주간 60점, Indeed 는 일간 시리즈라 400점(≈13개월).
        for kw, lim in [("ICSA", 60), ("NFCI_LEVERAGE", 60),
                        ("INDEED_POSTINGS", 400)]:
            if kw in _series_of:
                _w_obs = fetch_observations(_series_of[kw], limit=lim)
                cycle_history_rows += [(d, kw, v) for d, v in _w_obs]
                if not _w_obs:
                    _cycle_history_missing.add(kw)

        # 방향성 derived — 현재값은 fred_data(오늘 행), 이력은 backfill
        _DERIVED = [
            ("INDPRO_YOY", "INDPRO",          "yoy"),
            ("RSAFS_YOY",  "RSAFS",           "yoy"),
            ("WAGE_YOY",   "AVG_HOURLY_EARN", "yoy"),
            ("NFP_3M_CHG", "NONFARM_PAYROLL", "delta3m"),
            # Phase 21 실현 인플레 YoY (PPIACO 레벨 고착 대체 + CPI/PCE 공백)
            ("PCE_YOY",      "PCE",          "yoy"),
            ("PPIACO_YOY",   "PPIACO",       "yoy"),
            ("CPI_YOY",      "CPI_HEADLINE", "yoy"),
            ("CORE_CPI_YOY", "CPI_CORE",     "yoy"),
        ]
        for kw_d, src, mode in _DERIVED:
            obs = _obs_map.get(src, [])
            if mode == "yoy":
                ser = yoy_series(obs)
            else:   # delta3m: 월증분 → 3개월 이동평균 (천명)
                ser = rolling_mean_series(monthly_delta_series(obs), window=3)
            if not ser:
                print(f"  [{kw_d}] 관측 부족 — 건너뜀")
                _cycle_history_missing.add(kw_d)
                continue
            fred_data[kw_d] = ser[0][1]
            cycle_history_rows += [(d, kw_d, v) for d, v in ser]
            print(f"  {kw_d}: {ser[0][1]:+.2f} (이력 {len(ser)}점)")

        # ── 유동성 모멘텀 (M2 임펄스) — Phase L1 정보성 (격발 미연결) ──
        # M2_YOY + M2_6M_ANN(6개월 연율) + M2_YOY_IMPULSE_3M(= 현 YoY − 3개월 전 YoY,
        # 즉 '3개월 변화'. 가속/감속 부호. 평활 아님 — 단순 3개월 차).
        try:
            from collectors.fred import annualized_change
            _m2 = fetch_observations(_series_of.get("M2SL", "M2SL"), limit=26)
            if not _m2:
                _cycle_history_missing.add("M2SL")
            _m2_yoy = yoy_series(_m2)                          # months=12 (월간)
            if _m2_yoy:
                fred_data["M2_YOY"] = _m2_yoy[0][1]
                cycle_history_rows += [(d, "M2_YOY", v) for d, v in _m2_yoy]
                if len(_m2_yoy) >= 4:                          # 임펄스 = 현 YoY − 3M 전 YoY
                    fred_data["M2_YOY_IMPULSE_3M"] = round(_m2_yoy[0][1] - _m2_yoy[3][1], 2)
            _ann6 = annualized_change(_m2, periods=6, gap_range=(150, 210), ppy=2)
            if _ann6 is not None:
                fred_data["M2_6M_ANN"] = _ann6
            print(f"  M2 모멘텀: YoY {fred_data.get('M2_YOY')} / "
                  f"6M연율 {fred_data.get('M2_6M_ANN')} / 임펄스3M {fred_data.get('M2_YOY_IMPULSE_3M')}")
        except Exception as _em2:
            _cycle_history_missing.add("M2SL")
            print(f"  [M2 모멘텀] 계산 실패: {_em2}")

        # ── 실물 capex 확인 (분기 — Type 2 선행 모니터 2층) 정보성 ──
        # A679RC1Q027SBEA 정보처리 장비+SW(명목). YoY=4분기 lag(gap 330~400일), QoQ 연율.
        try:
            from collectors.fred import annualized_change
            _cx = fetch_observations(_series_of.get("CAPEX_INFO_EQUIP_SW", "A679RC1Q027SBEA"), limit=10)
            if not _cx:
                _cycle_history_missing.add("CAPEX_INFO_EQUIP_SW")
            _cx_yoy = yoy_series(_cx, months=4)                # 분기 4칸 = 1년
            if _cx_yoy:
                fred_data["CAPEX_INFO_EQUIP_SW_YOY"] = _cx_yoy[0][1]
                cycle_history_rows += [(d, "CAPEX_INFO_EQUIP_SW_YOY", v) for d, v in _cx_yoy]
            _cx_qoq = annualized_change(_cx, periods=1, gap_range=(80, 100), ppy=4)
            if _cx_qoq is not None:
                fred_data["CAPEX_INFO_EQUIP_SW_QOQ_ANN"] = _cx_qoq
            print(f"  실물 capex(정보처리 장비+SW): YoY {fred_data.get('CAPEX_INFO_EQUIP_SW_YOY')} / "
                  f"QoQ연율 {fred_data.get('CAPEX_INFO_EQUIP_SW_QOQ_ANN')}")
        except Exception as _ecx:
            _cycle_history_missing.add("CAPEX_INFO_EQUIP_SW")
            print(f"  [실물 capex] 계산 실패: {_ecx}")
    except Exception as _e_cd:
        _cycle_history_error = str(_e_cd)
        print(f"  [Phase18-② derived] 계산 실패: {_e_cd}")

    # 개별 fetch_observations는 실패 시 빈 리스트를 반환하므로 예외만 잡으면 부분
    # 실패가 정상으로 위장된다. 저장 가능한 행은 보존하되 실행 원장에는 degraded와
    # 정확한 누락 키를 남긴다.
    _cr.missing_keys.update(
        f"fetch_cycle_history:{key}" for key in _cycle_history_missing)
    _cycle_error_parts = []
    if _cycle_history_missing:
        _cycle_error_parts.append(
            "missing=" + ",".join(sorted(_cycle_history_missing)))
    if _cycle_history_error:
        _cycle_error_parts.append("error=" + _cycle_history_error)
    _cr.record(
        "fetch_cycle_history",
        "degraded" if _cycle_error_parts else "ok",
        critical=False,
        rows_written=len(cycle_history_rows),
        error="; ".join(_cycle_error_parts) or None,
    )

    # 구리/금 3M 변화율 — RSP_SPY_3M_CHANGE 와 동일 패턴 (월간 시계열)
    try:
        cg_now = yahoo_data.get("COPPER_GOLD_RATIO", {}).get("price")
        if cg_now:
            from analyzers.bubble_zscore import _get_monthly_history
            cg_hist = _get_monthly_history("COPPER_GOLD_RATIO", max_months=6)
            extended = list(cg_hist)
            if not extended or extended[-1] != cg_now:
                extended.append(cg_now)
            if len(extended) >= 4 and extended[-4] > 0:
                cg_3m = round((extended[-1] / extended[-4] - 1) * 100, 2)
                yahoo_data["COPPER_GOLD_3M_CHG"] = {"price": cg_3m, "daily": None}
                print(f"  구리/금 3M 변화율: {cg_3m:+.2f}%")
            else:
                print(f"  구리/금 3M 변화율: 월간 시계열 부족 ({len(extended)}/4)")
    except Exception as _e_cg:
        print(f"  [COPPER_GOLD_3M_CHG] 계산 실패: {_e_cg}")

    # ── 6. QQQ SMA 판정 ──────────────────────────
    from analyzers.sma import check_qqq_sma
    sma_data = check_qqq_sma()

    # ── 6-B. (Phase 19-⑤a) QQQ 3년 고점 MDD — 52주 기준점 착시 보조 ──
    # 장기 약세장에서 52주 고점이 같이 내려와 MDD 가 덜 심해 보이는 착시
    # (2000~02형) 감지용. 정보성 — 격발 기준은 52주 유지 (변경은 백테 후).
    try:
        from collectors.yahoo import fetch_history as _fh
        _qqq3y = _fh("QQQ", period="3y")
        if _qqq3y is not None and len(_qqq3y) > 0:
            _mdd3y = round((float(_qqq3y.iloc[-1]) / float(_qqq3y.max()) - 1) * 100, 2)
            yahoo_data["QQQ_MDD_3Y"] = {"price": _mdd3y, "daily": None}
            print(f"  QQQ 3년 고점 MDD: {_mdd3y:+.2f}% (정보성)")
    except Exception as _e3y:
        print(f"  [QQQ_MDD_3Y] 계산 실패: {_e3y}")

    # ── 6-C. (PHASE30-T2) QQQ 거래량 robust z + RV20 — 정보성, 격발 무연결 ──
    # 20일선 안착의 거래량 동반 여부 보조(V축 신설). RV20 은 VRP 보류분의
    # 준비물(기록만 — VXN−RV20 스프레드는 DB 사후 계산). non-critical.
    try:
        from collectors.yahoo import fetch_ohlcv
        from analyzers.volume_confirm import (
            log_volume_robust_z, realized_vol_20d_pct, volume_z_verdict)
        _qdf = fetch_ohlcv("QQQ", period="6mo")
        if _qdf is not None:
            _vz = log_volume_robust_z(list(_qdf["Volume"]))
            _rv = realized_vol_20d_pct(list(_qdf["Close"]))
            if _vz is not None:
                yahoo_data["QQQ_VOL_Z"] = {"price": _vz, "daily": None}
                _icon, _lab = volume_z_verdict(_vz)
                print(f"  QQQ 거래량 z (robust): {_vz:+.2f} {_icon} {_lab} (정보성)")
            if _rv is not None:
                yahoo_data["QQQ_RV20"] = {"price": _rv, "daily": None}
                print(f"  QQQ 20일 실현변동성: {_rv:.2f}% (연율 — VRP 보류분 기록)")
    except Exception as _e_vc:
        print(f"  [QQQ_VOL_Z/RV20] 계산 실패: {_e_vc}")

    # ── 6-D. Phase 61 채권-주식 동행성 연구 오버레이 ──────────────
    # 기존 핵심 수집과 분리된 non-critical 연구 단계다. 실패 시 과거 beta를
    # 재사용하지 않도록 오늘 날짜의 ready=0을 반드시 저장한다.
    try:
        bond_comovement_metrics = _collect_bond_comovement_metrics()
        _cr.record(
            "bond_comovement_fetch", "ok", critical=False,
            rows_written=int(bond_comovement_metrics.get("common_observations") or 0),
        )
        print(
            "  채권-주식 beta: "
            f"90d {bond_comovement_metrics['nominal_now']:+.3f} / "
            f"완료분기 3y {bond_comovement_metrics['nominal_structural']:+.3f} "
            "(연구 그림자)"
        )
    except Exception as _bond_exc:
        bond_comovement_metrics = {"ready": 0.0, "error": str(_bond_exc)}
        _cr.record(
            "bond_comovement_fetch", "degraded", critical=False,
            error=str(_bond_exc),
        )
        print(f"  [채권-주식 동행성] 판정 보류: {_bond_exc}")

    # ── 7. DB 저장 ────────────────────────────────
    collect_ok = True
    if save_to_db:
        print(f"\n{'─'*40}")
        print("[DB 저장 시작]")
        # 백업은 backfill 포함 첫 쓰기보다 앞선 섹션 0-A에서 이미 완료.
        # _cr 은 래퍼(collect_all)가 주입 — 항상 run log 보장(N4)
        # S1: critical 저장이 0행이면 실패(거짓 성공 차단)
        _saved_keywords = {
            key for key, value in fred_data.items() if value is not None}
        _saved_keywords.update(
            key for key, value in yahoo_data.items()
            if (
                isinstance(value, dict) and value.get("price") is not None
            ) or (
                not isinstance(value, dict) and value is not None
            )
        )
        if fg_data.get("GRID") is not None:
            _saved_keywords.add("GRID")
        _lineage = _build_indicator_lineage(
            today,
            fred_meta,
            yahoo_data,
            portfolio_data,
            fg_data,
            _saved_keywords,
        )
        _unknown_lineage = sorted(
            key for key in _saved_keywords
            if _lineage.get(key, {}).get("source") == "unknown")
        _cr.record(
            "indicator_lineage",
            "degraded" if _unknown_lineage else "ok",
            critical=False,
            rows_written=len(_lineage),
            error=(
                "source_unknown=" + ",".join(_unknown_lineage)
                if _unknown_lineage else None),
        )
        _cr.source_asof.update({
            key: str(meta["observation_date"])[:10]
            for key, meta in _lineage.items()
            if key in _saved_keywords and meta.get("observation_date")
        })

        def _save_ind():
            n = save_indicators(
                today,
                fred_data,
                yahoo_data,
                fg_data,
                lineage=_lineage,
                run_id=identity.run_id,
                retrieved_at=_retrieved_at,
            )
            if not n:
                raise RuntimeError("indicators 0행 저장 — 수집 실패")
            return n
        _ind = _cr.run("indicators", critical=True, fn=_save_ind)
        _ind_ok = (_ind.status == "ok")

        def _save_bond_comovement():
            from analyzers.bond_stock_comovement import metrics_to_indicator_rows
            from config import BOND_COMOVEMENT_POLICY

            _rows = metrics_to_indicator_rows(today, bond_comovement_metrics)
            if not _rows:
                # 정상/실패 어느 경우에도 ready 행은 존재해야 한다.
                _rows = [(today, "BOND_REGIME_DATA_READY", 0.0)]
            _observation_date = bond_comovement_metrics.get("as_of") or today
            _status = "ok" if bond_comovement_metrics.get("ready") == 1.0 else "failed"
            _lineage = {
                (today, keyword): {
                    "source": "derived",
                    "source_series": "FRED:DGS10+DFII10+T10YIE;Yahoo:SPY",
                    "observation_date": _observation_date,
                    "fetch_status": _status,
                    "derivation_version": BOND_COMOVEMENT_POLICY["policy_version"],
                    "inputs_json": ["SPY", "DGS10", "DFII10", "T10YIE"],
                }
                for _date, keyword, _value in _rows
            }
            return save_market_indicator_rows(
                _rows,
                lineage=_lineage,
                run_id=identity.run_id,
                retrieved_at=_retrieved_at,
            )

        _cr.run(
            "bond_comovement_store", critical=False,
            fn=_save_bond_comovement,
        )

        # Phase 18-② — FRED 관측일 기준 이력 UPSERT (cycle_phase 월간 추세용)
        # N4: 맨손 executemany → noncritical 단계로 격리(실패해도 파이프라인 계속).
        def _save_cycle_history():
            if not cycle_history_rows:
                return 0
            _derived_sources = {
                "INDPRO_YOY": "INDPRO",
                "RSAFS_YOY": "RSAFS",
                "WAGE_YOY": "AVG_HOURLY_EARN",
                "NFP_3M_CHG": "NONFARM_PAYROLL",
                "PCE_YOY": "PCE",
                "PPIACO_YOY": "PPIACO",
                "CPI_YOY": "CPI_HEADLINE",
                "CORE_CPI_YOY": "CPI_CORE",
                "M2_YOY": "M2SL",
                "CAPEX_INFO_EQUIP_SW_YOY": "CAPEX_INFO_EQUIP_SW",
            }
            _history_lineage = {}
            for _date, _keyword, _value in cycle_history_rows:
                _source_keyword = _derived_sources.get(_keyword, _keyword)
                _history_lineage[(_date, _keyword)] = {
                    "source": (
                        "derived" if _keyword in _derived_sources else "fred"),
                    "source_series": _series_of.get(_source_keyword),
                    "observation_date": _date,
                    "fetch_status": "ok",
                    "derivation_version": (
                        "fred_observation_history_v1"
                        if _keyword in _derived_sources else None),
                    "inputs_json": (
                        [_source_keyword]
                        if _keyword in _derived_sources else None),
                }
            save_market_indicator_rows(
                cycle_history_rows,
                lineage=_history_lineage,
                run_id=identity.run_id,
                retrieved_at=_retrieved_at,
            )
            print(f"✅ Phase18 관측 이력 backfill: {len(cycle_history_rows)}행")
            return len(cycle_history_rows)
        _cr.run("cycle_history", critical=False, fn=_save_cycle_history)

        # SKEW + 풋콜을 market_indicators에도 저장
        # (SKEW: 히스테리시스 판정용 / PC_EQUITY: 역VIX·극단공포 판정 입력 —
        #  v2026.06.12 수정: put_call_history 에만 저장되고 market_indicators 가
        #  끊겨 regime 의 _get("PC_EQUITY")가 47일 stale 이던 버그.
        #  Phase 19-① 신뢰도 게이트가 적발)
        # N4-c: SKEW/PC_EQUITY 는 히스테리시스·매매 판정 입력 → noncritical 이되
        #  regime 의존성으로 연결(저장 실패 시 stale 값 위 regime 저장 차단).
        def _save_mi_aux():
            _mi_rows = []
            if cboe_data.get("SKEW"):
                _mi_rows.append((today, "SKEW", cboe_data["SKEW"]))
            for _pck in ("PC_EQUITY", "PC_TOTAL"):
                if cboe_data.get(_pck) is not None:
                    _mi_rows.append((today, _pck, cboe_data[_pck]))
            if not _mi_rows:
                return 0
            _aux_lineage = {
                (today, keyword): {
                    "source": "cboe",
                    "source_series": keyword,
                    "observation_date": today,
                    "fetch_status": "ok",
                }
                for _date, keyword, _value in _mi_rows
            }
            save_market_indicator_rows(
                _mi_rows,
                lineage=_aux_lineage,
                run_id=identity.run_id,
                retrieved_at=_retrieved_at,
            )
            return len(_mi_rows)
        _aux = _cr.run("market_indicators_aux", critical=False, fn=_save_mi_aux)
        _aux_ok = (_aux.status == "ok")

        def _save_etf():
            n = save_portfolio(today, portfolio_data)
            if not n:
                raise RuntimeError("portfolio_etf 0행 저장 — 수집 실패")
            return n
        _etf = _cr.run("portfolio_etf", critical=True, fn=_save_etf)
        _cr.run(
            "put_call_history", critical=False,
            fn=lambda: save_put_call(today, cboe_data),
        )
        _cr.run("qqq_sma", critical=False,
                fn=lambda: save_qqq_sma(today, sma_data))
        _etf_ok = (_etf.status == "ok")
        print("[DB 저장 완료]" if _cr.ok else "[DB 저장 일부 실패]")

        # ── v4.8 Phase 8-⑥ 4분면 좌표 일별 스냅샷 자동 저장 ──
        def _do_period_snapshot():
            from analyzers.period_analytics import (
                generate_daily_snapshot, ensure_first_of_month_snapshot,
            )
            result = generate_daily_snapshot(today, verbose=True, run_id=identity.run_id)
            if not result.get("saved"):
                raise RuntimeError("period_snapshot 저장 실패 또는 좌표 데이터 부족")
            if result.get("bubble_lineage_status") != "ok":
                _cr.record("bubble_lineage", "degraded", critical=False,
                           error="거품 지표 원천 증거 일부 미확인: " +
                           ", ".join(result.get("bubble_lineage_issues") or []))
            # (v2026.05.01) 매월 1일 누락 보강 — PC 1일 비가동 시 회고 생성
            ensure_first_of_month_snapshot(verbose=True)
            return 1
        _cr.run(
            "period_snapshot", critical=False, fn=_do_period_snapshot)

        # ── v2026.05.01 Phase 10-B 함대 상태 자동 스냅샷 ──
        # trades 역산 + portfolio_etf 가격 → portfolio_daily_state 일별 INSERT
        # G: ETF 저장 실패 시 가격 없이 스냅샷하면 stale/오류 → dependency_failed skip.
        # S1: status 계약 — complete(빈 포트 포함)만 성공. partial/failed/CAS거부 → critical 실패.
        def _do_snapshot():
            from analyzers.portfolio_state import auto_snapshot_portfolio_state
            res = auto_snapshot_portfolio_state(today, verbose=True)
            _st = res.get("status")
            if _st != "complete":
                raise RuntimeError(f"snapshot status={_st} (비정상 — 발행 보류/거부)")
            return res.get("saved", 0)
        # S1 의존 체인: indicators ∧ ETF 성공해야 snapshot 실행
        if _ind_ok and _etf_ok:
            _snap = _cr.run("portfolio_snapshot", critical=True, fn=_do_snapshot)
            _snap_ok = (_snap.status == "ok")
        else:
            _cr.skip("portfolio_snapshot", critical=True,
                     reason="dependency_failed: indicators/portfolio_etf")
            _snap_ok = False

        # ── v2026.06.13 레짐 권위 저장 (스케줄러가 영속 — UI 비의존) ──
        # 기존엔 대시보드 run_regime(save=True) 가 매 rerun 마다 regime_log/
        # hysteresis/scenario_log 를 써서 (a) G드라이브 SQLite lock 위험
        # (b) 대시보드 안 연 날 regime_log 결손(gear_state 사이클 이력 갭).
        # 이제 스케줄러(09/15시)가 권위 저장 → 대시보드는 evaluate_regime(읽기).
        # market_indicators/portfolio_etf/holdings 가 위에서 모두 저장된 뒤 실행.
        # G: ETF 실패 시 regime 도 stale 가격 위 판정 → dependency_failed skip.
        _regime_result_holder = {}

        def _do_regime():
            from analyzers.regime import run_regime as _run_regime
            print(f"\n[레짐 판정 저장]")
            _rg = _run_regime(save=True)
            _regime_result_holder.update(_rg)
            if _rg.get("save_ok"):
                print(f"  ✅ regime_log 저장 — {_rg.get('label', '?')} "
                      f"(priority {_rg.get('priority')})")
                return 1
            # save_ok=False → critical 실패로 전파(예외)해 exit code 반영
            raise RuntimeError("regime_log 저장 실패 — DB 락/오류 ([regime] 로그 확인)")
        # S1 의존 체인: indicators ∧ ETF ∧ complete snapshot 성공해야 regime 실행
        # (지표/스냅샷 실패 후 stale 위 regime_log 저장 차단)
        # N4-c: + market_indicators_aux(SKEW/PC_EQUITY) — 보조 저장 실패 시 stale
        #  값 위 regime 저장 차단(snapshot 은 aux 비의존이라 계속 진행됨).
        if _ind_ok and _etf_ok and _snap_ok and _aux_ok:
            _regime_stage = _cr.run("regime", critical=True, fn=_do_regime)
        else:
            _cr.skip("regime", critical=True,
                     reason="dependency_failed: indicators/portfolio_etf/snapshot/aux")
            _regime_stage = None

        # ── Phase 57 adaptive_growth_v2 M0 그림자 정책 ────────────
        # 기존 레짐 저장이 성공한 경우에만 독립 policy adapter 결과를 기록한다.
        # 이 단계는 관찰용이며 실제 주문/현재 PORTFOLIO_TICKERS를 변경하지 않는다.
        def _do_strategy_policy_snapshot():
            from analyzers.cash_accounting import build_cash_accounting_for_market_values
            from analyzers.policy_adapter import (
                build_shadow_policy_snapshot, legacy_qld_caps,
                market_state_from_regime,
            )
            from database import (
                load_authoritative_portfolio_snapshot,
                db_session,
                persist_strategy_shadow,
                satellite_theme_map,
            )

            auth = load_authoritative_portfolio_snapshot()
            rows = auth.get("daily_rows") or []
            market_values = {
                str(row.get("ticker")): row.get("market_value_usd")
                for row in rows if row.get("ticker")
            }
            cash_view = build_cash_accounting_for_market_values(
                market_values, portfolio_date=auth.get("date"))
            cash_status = cash_view["status"]
            cash_reconciled = bool(cash_status.get("accounting_ready"))
            cash_equiv = cash_view["cash_equiv"]
            accounting = cash_view["accounting"]
            settled_cash = cash_equiv.get("settled_cash_available_usd")
            total = accounting.get("total_value_usd")
            cash_equiv_weight = (
                cash_equiv["cash_equiv_value_usd"] / total * 100.0
                if cash_equiv.get("valid") and total and total > 0 else 0.0
            )
            rg = _regime_result_holder
            market_state = market_state_from_regime(rg)
            snapshot = build_shadow_policy_snapshot(
                as_of_date=today,
                market_state=market_state,
                weights_pct=accounting.get("weights_pct") or {},
                cash_equiv_weight_pct=cash_equiv_weight,
                data_quality_level=(rg.get("data_quality") or {}).get("level"),
                holdings_reconciled=bool(
                    auth.get("found") and not auth.get("dirty")
                    and auth.get("integrity_ok")
                ),
                cash_reconciled=cash_reconciled,
                settlement_reconciled=bool(
                    cash_status.get("settlement_ready")
                    and cash_equiv.get("settlement_status") == "VERIFIED"
                ),
                qld_caps=legacy_qld_caps(
                    rg, accounting.get("weights_pct") or {}),
                adaptive_cutloss=rg.get("adaptive_cutloss"),
                accounting_valid=bool(
                    accounting.get("valid") and cash_equiv.get("valid")),
                total_value_usd=accounting.get("total_value_usd"),
                market_values_usd=market_values,
                settled_cash_available_usd=settled_cash,
                cash_equiv_details=cash_equiv,
                cash_reconciliation_status=cash_status,
                satellite_theme_by_ticker=satellite_theme_map(),
            )
            snapshot["portfolio_accounting"].update({
                "portfolio_asof": auth.get("date"),
                "portfolio_revision": auth.get("source_revision"),
            })
            snapshot["portfolio_authority"] = {
                "found": bool(auth.get("found")),
                "dirty": bool(auth.get("dirty")),
                "integrity_ok": bool(auth.get("integrity_ok")),
                "date": auth.get("date"),
                "source_revision": auth.get("source_revision"),
            }
            # 일별 가격·손익 원장은 그대로 두되 정책 목표·괴리와 비중 분모는 같은
            # adaptive 정책 스냅샷(현금 포함)으로 다시 투영한다. legacy_v5 목표가
            # AI·보조 화면에 재유입되는 것을 차단한다.
            from analyzers.cash_accounting import _validate_policy_projection_authority
            from analyzers.portfolio_policy_view import apply_policy_fields_to_daily_state
            with db_session(write=True) as con:
                projection = _validate_policy_projection_authority(
                    con, snapshot, today)
                if projection.get("status") == "OK":
                    projection = apply_policy_fields_to_daily_state(
                        snapshot, target_date=today, con=con)
                if projection.get("status") != "OK":
                    raise RuntimeError(
                        "portfolio policy projection failed: "
                        f"{projection.get('status')}")
                persist_strategy_shadow(snapshot, con=con)
            return 1

        if _regime_stage is not None and _regime_stage.status == "ok":
            _cr.run(
                "strategy_policy_shadow", critical=False,
                fn=_do_strategy_policy_snapshot,
            )
        else:
            _cr.skip(
                "strategy_policy_shadow", critical=False,
                reason="dependency_failed: regime",
            )

        # ── P23: 반사실 그림자 원장 (관찰 전용 — non-critical, 수집 비차단) ──
        # 스냅샷 가격 재사용이라 snapshot 성공에 의존. 발행 차단(N2 계약)은
        # 로그만 — 다음 수집이 자기 치유 (누적 조정 현금흐름 미러).
        def _do_shadow():
            from analyzers.shadow_portfolio import step_shadow, mature_attributions
            print(f"\n[P23 그림자 원장]")
            res = step_shadow(today, verbose=True)
            mature_attributions(today, verbose=True)
            if res.get("blocked"):
                print(f"  ⚠️ 발행 차단: {res['blocked']}")
            return res.get("published", 0)
        if _ind_ok and _etf_ok and _snap_ok:
            _cr.run("shadow_ledger", critical=False, fn=_do_shadow)
        else:
            _cr.skip("shadow_ledger", critical=False,
                     reason="dependency_failed: indicators/portfolio_etf/snapshot")

        # ── P29-K1: 집행 원장 (정보성 — non-critical, 수집 비차단) ──
        # rule_attribution BUY/SELL 에피소드 ↔ trades 대조 (executed 배선).
        # regime 저장(에피소드 갱신) 이후 실행 — 당일 지시까지 대조 대상.
        def _do_execution_ledger():
            from analyzers.execution_ledger import run_execution_ledger
            print(f"\n[P29 집행 원장]")
            res = run_execution_ledger(today, verbose=True)
            return res.get("matched", 0)
        _cr.run("execution_ledger", critical=False, fn=_do_execution_ledger)

        # ── P28-M1: 텔레그램 판정 전환 푸시 (전환 시에만 — non-critical) ──
        def _do_notify():
            from notify import notify_regime_transitions
            return 1 if notify_regime_transitions().get("sent") else 0
        _cr.run("notify_transition", critical=False, fn=_do_notify)

        # ── v2026.05.01 Phase 9-③ 누적 문서 자동 재생성 ──
        # period_document(주/월/분기/연간) 자동 갱신
        def _do_period_documents():
            from analyzers.snapshot_engine import rebuild_recent
            print(f"\n[Phase 9-③ 누적 문서 재생성]")
            out = rebuild_recent(weeks=2, months=2, quarters=1, yearly=True,
                                  verbose=True)
            total = sum(len(v) for v in out.values())
            print(f"  ✅ 누적 문서 재생성 완료: 총 {total}건 "
                  f"(W{len(out['weekly'])}/M{len(out['monthly'])}"
                  f"/Q{len(out['quarterly'])}/Y{len(out['yearly'])})")
            return total
        _cr.run(
            "period_documents", critical=False, fn=_do_period_documents)

        # G: 최종 성공/실패 판정(critical failed → 비정상).
        # N4: run log 는 래퍼(collect_all)의 finally 가 항상 기록(여기선 생략).
        collect_ok = _cr.ok
        if not collect_ok:
            _bad = [f"{s.name}({s.status})" for s in _cr.stages
                    if s.critical and s.status == "failed"]
            print(f"\n⚠️ critical 단계 실패/skip: {_bad}")
    else:
        print("\n[--dry 모드: DB 저장 생략]")

    # ── 8. (백업은 7번 첫 쓰기 전으로 이동 — G-2a) ──

    # ── 9. CSV 자동 내보내기 ──────────────────────
    if save_to_db:
        _cr.run("csv_export", critical=False, fn=lambda: _export_csv(today))

    print(f"\n{'═'*60}")
    if not collect_ok:
        _finish_label = "수집 완료 — ⚠️ critical 단계 실패(비정상 종료)"
    elif _cr.status == "degraded":
        _finish_label = "수집 완료 — ⚠️ 일부 소스/선택 단계 degraded"
    else:
        _finish_label = "수집 완료"
    print(_finish_label)
    print(f"{'═'*60}")

    # 전체 수집 결과를 하나로 합쳐서 반환
    return {
        "date":       today,
        "fred":       fred_data,
        "yahoo":      yahoo_data,
        "portfolio":  portfolio_data,
        "cboe":       cboe_data,
        "fg":         fg_data,
        "sma":        sma_data,
        "collect_ok": collect_ok,        # G: critical 성공 여부(exit code 근거)
        "collect_status": _cr.status,    # Phase 32: ok/degraded/failed
    }


# ── 메인 실행 ────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Chronos 전체 데이터 수집")
    parser.add_argument("--dry", action="store_true", help="DB 저장 생략")
    parser.add_argument(
        "--source", choices=sorted(VALID_SOURCES), default="cli_manual")
    args = parser.parse_args()
    dry_run = args.dry
    # N4: 치명 예외는 CLI 경계에서만 exit code 로 변환(collect_all 은 종료 안 함).
    try:
        _res = collect_all(save_to_db=not dry_run, source=args.source)
    except CollectionAlreadyRunning as _running:
        print(f"⏭️ 수집 중복 실행 거부: {_running}", file=sys.stderr)
        sys.exit(3)
    except CollectionFatalError as _fe:
        print(f"❌ 수집 치명 실패 — 종료: {_fe}", file=sys.stderr)
        _res = {"collect_ok": False}
    # G: critical 단계 실패 시 비정상 종료 → run_collect.bat 가 exit code 보존 →
    #    작업 스케줄러가 '실패'로 기록(거짓 성공 차단).
    sys.exit(0 if _res.get("collect_ok", True) else 1)
