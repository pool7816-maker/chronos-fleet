# ══════════════════════════════════════════════
# 크로노스 함대 — SQLite 데이터베이스 v2
# ══════════════════════════════════════════════

import json
import sqlite3
import os
import math
import uuid
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal, Sequence
import pytz
from numeric_utils import finite_or_none  # N1: 중립 leaf — finite 경계 헬퍼

DB_CANDIDATES = (
    r"G:\내 드라이브\chronos-fleet-db\chronos.db",
    r"G:\My Drive\chronos-fleet-db\chronos.db",
    r"H:\내 드라이브\chronos-fleet-db\chronos.db",
    r"H:\My Drive\chronos-fleet-db\chronos.db",
    r"I:\내 드라이브\chronos-fleet-db\chronos.db",
    r"I:\My Drive\chronos-fleet-db\chronos.db",
)
_LOCAL_DB_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "data", "chronos.db")


class DatabaseResolutionError(RuntimeError):
    """운영 DB 대상을 안전하게 하나로 확정하지 못한 경우."""


class DatabaseUnavailable(DatabaseResolutionError):
    """사용 가능한 공용 DB가 없고 local-dev도 명시되지 않은 경우."""


class AmbiguousDatabasePath(DatabaseResolutionError):
    """공용 DB 후보가 둘 이상 보여 임의 선택이 위험한 경우."""

    def __init__(self, candidates: Sequence[str]):
        self.candidates = tuple(candidates)
        super().__init__(
            "공용 DB 후보가 둘 이상입니다. CHRONOS_DB_PATH로 하나를 명시하세요: "
            + ", ".join(self.candidates)
        )


@dataclass(frozen=True)
class DatabaseTarget:
    path: str
    mode: Literal["shared", "local_dev"]
    source: Literal["env", "drive_scan", "local_opt_in", "compat_override", "installed"]


@dataclass(frozen=True)
class DatabaseStatus:
    target: DatabaseTarget | None
    candidates: tuple[str, ...]
    error_code: Literal["unavailable", "ambiguous", "invalid_explicit"] | None
    message: str


def _env_truthy(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _normal_path(path: str | os.PathLike[str]) -> str:
    return os.path.abspath(os.path.expandvars(os.path.expanduser(os.fspath(path))))


def _is_shared_path(path: str) -> bool:
    parts = [part.casefold() for part in os.path.normpath(path).split(os.sep)]
    return "chronos-fleet-db" in parts


def _reject_retired(path):
    # Marker existence is sufficient: malformed markers also fail closed.
    # Never redirect a stale client automatically to a new operating target.
    if os.path.lexists(path + ".retired.json"):
        raise DatabaseUnavailable("Retired operating DB; reconnect with the reviewed installation settings")


def _existing_unique_candidates(candidate_paths: Sequence[str]) -> tuple[str, ...]:
    found: dict[str, str] = {}
    for raw in candidate_paths:
        path = _normal_path(raw)
        if os.path.isfile(path):
            found.setdefault(os.path.normcase(path), path)
    return tuple(found.values())


def resolve_database_target(
    explicit_path: str | None = None,
    allow_local: bool | None = None,
    candidate_paths: Sequence[str] | None = None,
) -> DatabaseTarget:
    """쓰기 가능한 단일 DB 대상을 결정한다. 파일 생성이나 연결은 하지 않는다."""
    allow_local = _env_truthy("CHRONOS_ALLOW_LOCAL_DB") \
        if allow_local is None else allow_local
    from host_config import configured, load, HostConfigurationError
    settings = load()
    env_path = settings["db_path"] if settings else configured("db_path", "CHRONOS_DB_PATH")
    if explicit_path and settings and os.path.normcase(_normal_path(explicit_path)) != os.path.normcase(_normal_path(env_path)):
        raise HostConfigurationError("Explicit DB conflicts with installed DB")
    selected = explicit_path or env_path

    if selected:
        path = _normal_path(selected)
        _reject_retired(path)
        if settings and settings["schema_version"] >= 2:
            # 'shared' remains the compatibility name for the managed operating
            # target. Its authority no longer depends on a Drive/folder name.
            mode = "shared" if settings["database_role"] == "PRODUCTION" else "local_dev"
            if mode == "local_dev" and not allow_local:
                raise DatabaseUnavailable("Development DB requires CHRONOS_ALLOW_LOCAL_DB=1")
            if not os.path.isfile(path):
                raise DatabaseUnavailable(f"Configured DB file is missing; no fallback/creation: {path}")
            return DatabaseTarget(path, mode, "installed")
        if _is_shared_path(path):
            if not os.path.isfile(path):
                raise DatabaseUnavailable(f"명시한 공용 DB 파일이 없습니다: {path}")
            return DatabaseTarget(path, "shared", "env")
        if not allow_local:
            raise DatabaseUnavailable(
                "로컬 DB는 CHRONOS_ALLOW_LOCAL_DB=1을 명시한 경우에만 허용됩니다: "
                f"{path}"
            )
        if os.path.isfile(path):
            return DatabaseTarget(path, "local_dev", "env")
        raise DatabaseUnavailable(f"명시한 local-dev DB 파일이 없습니다: {path}")

    scan_paths = DB_CANDIDATES if candidate_paths is None else candidate_paths
    candidates = _existing_unique_candidates(scan_paths)
    for path in candidates:
        _reject_retired(path)
    if len(candidates) == 1:
        return DatabaseTarget(candidates[0], "shared", "drive_scan")
    if len(candidates) > 1:
        raise AmbiguousDatabasePath(candidates)
    if allow_local:
        local_path = _normal_path(_LOCAL_DB_PATH)
        if os.path.isfile(local_path):
            return DatabaseTarget(local_path, "local_dev", "local_opt_in")
        raise DatabaseUnavailable(
            "CHRONOS_ALLOW_LOCAL_DB=1이지만 local-dev DB 파일이 없습니다: "
            f"{local_path}"
        )
    raise DatabaseUnavailable(
        "공용 chronos.db를 찾지 못했습니다. Google Drive를 연결하거나 "
        "CHRONOS_DB_PATH를 명시하세요. 로컬 자동 폴백은 차단되었습니다."
    )


def get_database_status(
    explicit_path: str | None = None,
    allow_local: bool | None = None,
    candidate_paths: Sequence[str] | None = None,
) -> DatabaseStatus:
    """DB 연결/생성 없이 현재 경로 해상 상태를 진단한다."""
    scan_paths = DB_CANDIDATES if candidate_paths is None else candidate_paths
    candidates = _existing_unique_candidates(scan_paths)
    try:
        target = resolve_database_target(
            explicit_path=explicit_path,
            allow_local=allow_local,
            candidate_paths=candidate_paths,
        )
        return DatabaseStatus(target, candidates, None, "ok")
    except AmbiguousDatabasePath as exc:
        return DatabaseStatus(None, exc.candidates, "ambiguous", str(exc))
    except DatabaseUnavailable as exc:
        code = "invalid_explicit" if (explicit_path or
                                      os.environ.get("CHRONOS_DB_PATH")) else "unavailable"
        return DatabaseStatus(None, candidates, code, str(exc))


def _find_db_path() -> str | None:
    """구 API 호환: 공용/명시 DB만 반환하며 로컬 자동 폴백은 하지 않는다."""
    status = get_database_status()
    return status.target.path if status.target else None


# 기존 테스트 monkeypatch 호환용 deprecated alias.
# 운영 코드는 require_database_path()/get_connection()만 사용한다.
DB_PATH: str | None = _find_db_path()
KST = pytz.timezone("Asia/Seoul")


def kst_today():
    """Return the authoritative calendar day for user-entered events."""
    return datetime.now(KST).date()


def validate_kst_iso_date(value, *, field_name: str = "date") -> str:
    """Normalize a strict ISO date and reject dates after KST today.

    User-authored ledger and evidence dates are authoritative inputs. Keeping
    their validation in the backend prevents a future row from bypassing a UI
    ``max_value`` through CSV import, a stale browser tab, or a direct caller.
    """
    raw = str(value or "").strip()
    try:
        parsed = datetime.strptime(raw, "%Y-%m-%d").date()
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be YYYY-MM-DD") from exc
    if raw != parsed.isoformat():
        raise ValueError(f"{field_name} must be YYYY-MM-DD")
    if parsed > kst_today():
        raise ValueError(f"{field_name} cannot be in the future (KST)")
    return parsed.isoformat()


def require_database_target(*, write: bool = False) -> DatabaseTarget:
    """현재 DB 대상을 검증한다. write 인자는 31-B writer 정책 확장 지점이다."""
    del write  # Phase 31-B에서 지정 writer 검증에 사용
    from host_config import load
    if load():
        # Installed paths are rechecked, never bypassed by the legacy import-time alias.
        return resolve_database_target()
    if DB_PATH is None:
        return resolve_database_target()

    path = _normal_path(DB_PATH)
    _reject_retired(path)
    if _is_shared_path(path):
        if not os.path.isfile(path):
            raise DatabaseUnavailable(
                f"공용 DB 파일이 사라졌습니다. 새 DB를 만들지 않고 중단합니다: {path}")
        return DatabaseTarget(path, "shared", "compat_override")

    if not _env_truthy("CHRONOS_ALLOW_LOCAL_DB"):
        raise DatabaseUnavailable(
            "로컬 DB 사용이 차단되었습니다. 테스트/local-dev에서만 "
            "CHRONOS_ALLOW_LOCAL_DB=1을 명시하세요: "
            f"{path}"
        )
    if not os.path.isfile(path):
        raise DatabaseUnavailable(f"local-dev DB 파일이 없습니다: {path}")
    return DatabaseTarget(path, "local_dev", "compat_override")


def require_database_path(*, write: bool = False) -> str:
    return require_database_target(write=write).path


def database_directory() -> str:
    return os.path.dirname(require_database_path())


def get_connection():
    from decision_snapshot import active_connection
    borrowed = active_connection()
    if borrowed is not None:
        return borrowed
    # v2026.05.30 Phase 14-⑦: G드라이브 단일 DB 동시접근 대비
    #   timeout/busy_timeout 으로 'database is locked' 완화.
    #   (동일 PC 내 수집+대시보드 동시 접근용. 교차 PC 동기화 충돌은
    #    backup_db.py 로 별도 방어 — WAL 은 G드라이브 위험으로 보류.)
    target = require_database_target()
    from host_config import load
    settings = load()
    if settings and os.path.normcase(_normal_path(settings["db_path"])) != os.path.normcase(target.path):
        raise DatabaseUnavailable("DB configuration changed during connection; retry resolution")
    readonly = _env_truthy("CHRONOS_FORCE_READ_ONLY")
    from write_authority import permitted
    readonly = readonly or not permitted()
    if target.mode == "shared" or settings is not None:
        from collect_lease import is_primary_writer
        readonly = readonly or not is_primary_writer()
    # Existing-file URI modes close the deletion race between resolution and
    # connect. Read-only consumers cannot turn query_only off to gain writes.
    uri = Path(target.path).resolve().as_uri() + ("?mode=ro" if readonly else "?mode=rw")
    con = sqlite3.connect(uri, uri=True, timeout=30)
    con.execute("PRAGMA busy_timeout=30000")
    # Phase 31-F: designated writer 정책을 수집 진입점뿐 아니라 모든 공용 DB
    # 연결에 강제한다. secondary PC의 명시적 UI 입력이나 누락된 유틸 쓰기도
    # SQLite가 거부하며, local-dev 격리 DB는 테스트/개발을 위해 쓰기를 허용한다.
    if readonly:
        con.execute("PRAGMA query_only=ON")
    return con


@contextmanager
def db_session(write: bool = False):
    """get_connection 기반 트랜잭션 컨텍스트 (busy_timeout 30s 적용 — Phase A).

    write=True 면 BEGIN IMMEDIATE 로 즉시 쓰기락 확보(busy_timeout 동안 대기) →
    정상 종료 시 commit, 예외 시 rollback. **예외는 삼키지 않고 전파**하여
    호출자(collect_all 등)가 저장 성공 여부를 정확히 판단하게 한다.
    """
    con = get_connection()
    try:
        if write:
            con.execute("BEGIN IMMEDIATE")
        yield con
        if write:
            con.commit()
    except Exception:
        if write:
            try:
                con.rollback()
            except Exception:
                pass
        raise
    finally:
        con.close()


def init_db():
    """빈 DB bootstrap 전용. 앱/수집 런타임에서는 호출하지 않는다."""
    conn = get_connection()
    c = conn.cursor()

    # 시장 지표 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS market_indicators (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            date       TEXT NOT NULL,
            keyword    TEXT NOT NULL,
            value      REAL,
            created_at TEXT DEFAULT (datetime('now')),
            UNIQUE(date, keyword)
        )
    """)

    # QQQ SMA 판정 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS qqq_sma (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            date        TEXT NOT NULL UNIQUE,
            current     REAL,
            sma20       REAL,
            diff_pct    REAL,
            consec_days INTEGER,
            status      TEXT,
            created_at  TEXT DEFAULT (datetime('now'))
        )
    """)

    # 포트폴리오 ETF 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS portfolio_etf (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            date        TEXT NOT NULL,
            ticker      TEXT NOT NULL,
            price       REAL,
            ret_1m      REAL,
            ret_3m      REAL,
            ret_6m      REAL,
            sma20       REAL,
            sma20_st    TEXT,
            sma60       REAL,
            sma60_st    TEXT,
            sma120      REAL,
            sma120_st   TEXT,
            sma200      REAL,
            sma200_st   TEXT,
            corr_21d    REAL,
            corr_63d    REAL,
            corr_252d   REAL,
            mdd_52w     REAL,
            created_at  TEXT DEFAULT (datetime('now')),
            UNIQUE(date, ticker)
        )
    """)

    # 풋콜 히스토리 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS put_call_history (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            date       TEXT NOT NULL UNIQUE,
            pc_total   REAL,
            pc_equity  REAL,
            pc_index   REAL,
            skew       REAL,
            created_at TEXT DEFAULT (datetime('now'))
        )
    """)

    # 매매 기록 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS trades (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            date       TEXT NOT NULL,
            ticker     TEXT NOT NULL,
            action     TEXT NOT NULL,
            quantity   REAL,
            price      REAL,
            amount_krw REAL,
            memo       TEXT,
            created_at TEXT DEFAULT (datetime('now'))
        )
    """)

    # 수동 입력 지표 테이블
    c.execute("""
        CREATE TABLE IF NOT EXISTS manual_indicators (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            date       TEXT NOT NULL,
            keyword    TEXT NOT NULL,
            value      REAL,
            memo       TEXT,
            created_at TEXT DEFAULT (datetime('now')),
            UNIQUE(date, keyword)
        )
    """)

    conn.commit()
    conn.close()
    print("✅ DB bootstrap 완료")
    init_new_tables()


def _json_text(value) -> str | None:
    if value is None or isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _insert_market_indicator_rows(
    conn: sqlite3.Connection,
    rows: list[tuple[str, str, float]],
    *,
    lineage: dict | None = None,
    run_id: str | None = None,
    retrieved_at: str | None = None,
) -> None:
    conn.executemany(
        "INSERT OR REPLACE INTO market_indicators (date, keyword, value) "
        "VALUES (?, ?, ?)",
        rows,
    )
    if not lineage or not run_id:
        return
    retrieved_at = retrieved_at or datetime.now().astimezone().isoformat(
        timespec="seconds")
    meta_rows = []
    for date_str, keyword, _value in rows:
        meta = (
            lineage.get((date_str, keyword))
            or lineage.get(keyword)
            or {}
        )
        status = meta.get("fetch_status", "degraded")
        if status not in {"ok", "degraded", "failed"}:
            status = "degraded"
        observation_date = meta.get("observation_date")
        if observation_date is not None:
            observation_date = validate_kst_iso_date(
                observation_date, field_name="indicator observation date")
            if observation_date > date_str:
                raise ValueError(
                    "indicator observation date cannot be after materialization date")
        meta_rows.append((
            date_str,
            keyword,
            str(meta.get("source") or "unknown"),
            meta.get("source_series"),
            observation_date,
            retrieved_at,
            run_id,
            status,
            meta.get("derivation_version"),
            _json_text(meta.get("inputs_json")),
        ))
    conn.executemany(
        """
        INSERT INTO indicator_meta(
            date, keyword, source, source_series, observation_date,
            retrieved_at, run_id, fetch_status, derivation_version, inputs_json
        ) VALUES (?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(date, keyword) DO UPDATE SET
            source=excluded.source,
            source_series=excluded.source_series,
            observation_date=excluded.observation_date,
            retrieved_at=excluded.retrieved_at,
            run_id=excluded.run_id,
            fetch_status=excluded.fetch_status,
            derivation_version=excluded.derivation_version,
            inputs_json=excluded.inputs_json
        """,
        meta_rows,
    )


def save_market_indicator_rows(
    rows: list[tuple[str, str, float]],
    *,
    lineage: dict | None = None,
    run_id: str | None = None,
    retrieved_at: str | None = None,
) -> int:
    """market_indicators와 additive lineage를 한 transaction으로 UPSERT한다."""
    if not rows:
        return 0
    normalized_rows = [
        (validate_kst_iso_date(row[0], field_name="indicator date"), row[1], row[2])
        for row in rows
    ]
    conn = get_connection()
    try:
        _insert_market_indicator_rows(
            conn,
            normalized_rows,
            lineage=lineage,
            run_id=run_id,
            retrieved_at=retrieved_at,
        )
        conn.commit()
        return len(normalized_rows)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def save_indicators(
    date_str,
    fred_data,
    yahoo_data,
    fg_data,
    *,
    lineage: dict | None = None,
    run_id: str | None = None,
    retrieved_at: str | None = None,
):
    # (v4.7 Phase3③) 트랜잭션 보호 — try/commit/except/rollback/finally close
    date_str = validate_kst_iso_date(date_str, field_name="indicator date")
    conn = get_connection()
    try:
        c = conn.cursor()
        rows = []

        # FRED
        for keyword, value in fred_data.items():
            if value is not None:
                rows.append((date_str, keyword, value))

        # Yahoo 시장 지표
        for keyword, val in yahoo_data.items():
            if isinstance(val, dict):
                if val.get("price") is not None:
                    rows.append((date_str, keyword, val["price"]))
            elif val is not None:
                rows.append((date_str, keyword, val))

        # Fear & Greed
        if fg_data.get("GRID") is not None:
            rows.append((date_str, "GRID", fg_data["GRID"]))

        _insert_market_indicator_rows(
            conn,
            rows,
            lineage=lineage,
            run_id=run_id,
            retrieved_at=retrieved_at,
        )

        conn.commit()
        print(f"✅ 시장 지표 저장: {date_str} ({len(rows)}개)")
        return len(rows)                 # G: 저장 행수 반환(파이프라인 결과)
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        print(f"❌ 시장 지표 저장 실패: {e}")
        raise                            # G: 예외 전파(삼키지 않음 — critical 실패 감지)
    finally:
        conn.close()


def record_collection_run(run: dict, stages: list[dict]) -> None:
    """수집 실행·단계 원장을 한 transaction으로 기록한다.

    JSON 파일은 DB 장애 시 비상 관측 경로로 계속 유지하고, 이 원장은 정상 DB에서
    질의·health 점검 가능한 권위 실행 이력이다.
    """
    status = run.get("status")
    if status not in {"ok", "degraded", "failed"}:
        raise ValueError(f"invalid collection run status: {status}")
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO collection_run(
                run_id, materialization_date, source, hostname, pid, db_path,
                lease_status, started_at, finished_at, status, exit_code,
                missing_keys_json, fallback_keys_json, source_asof_json, error
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(run_id) DO UPDATE SET
                finished_at=excluded.finished_at,
                status=excluded.status,
                exit_code=excluded.exit_code,
                missing_keys_json=excluded.missing_keys_json,
                fallback_keys_json=excluded.fallback_keys_json,
                source_asof_json=excluded.source_asof_json,
                error=excluded.error
            """,
            (
                run["run_id"],
                run["materialization_date"],
                run["source"],
                run["hostname"],
                int(run["pid"]),
                run["db_path"],
                run["lease_status"],
                run["started_at"],
                run["finished_at"],
                status,
                int(run["exit_code"]),
                json.dumps(
                    sorted(set(run.get("missing_keys", []))),
                    ensure_ascii=False,
                ),
                json.dumps(
                    sorted(set(run.get("fallback_keys", []))),
                    ensure_ascii=False,
                ),
                json.dumps(
                    run.get("source_asof", {}),
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                run.get("error"),
            ),
        )
        conn.execute(
            "DELETE FROM collection_stage WHERE run_id=?",
            (run["run_id"],),
        )
        normalized = []
        for stage in stages:
            stage_status = stage.get("status")
            if stage_status not in {"ok", "degraded", "failed"}:
                raise ValueError(
                    f"invalid collection stage status: {stage_status}")
            normalized.append((
                run["run_id"],
                stage["name"],
                stage_status,
                int(bool(stage.get("critical"))),
                int(stage.get("rows_written") or 0),
                stage.get("error"),
            ))
        conn.executemany(
            """
            INSERT INTO collection_stage(
                run_id, name, status, critical, rows_written, error
            ) VALUES (?,?,?,?,?,?)
            """,
            normalized,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def save_portfolio(date_str, portfolio_data):
    # (v4.7 Phase3③) 트랜잭션 보호 — 일부 ticker 삽입 실패 시 전체 롤백
    date_str = validate_kst_iso_date(date_str, field_name="portfolio ETF date")
    conn = get_connection()
    try:
        c = conn.cursor()

        for ticker, d in portfolio_data.items():
            if not d:
                continue
            price_asof = d.get("price_asof")
            if price_asof is not None:
                price_asof = validate_kst_iso_date(
                    price_asof, field_name=f"{ticker} price_asof")
                if price_asof > date_str:
                    raise ValueError(
                        f"{ticker} price_asof cannot be after portfolio ETF date")
            c.execute("""
                INSERT OR REPLACE INTO portfolio_etf
                    (date, ticker, price, ret_1m, ret_3m, ret_6m,
                     sma20, sma20_st, sma60, sma60_st,
                     sma120, sma120_st, sma200, sma200_st,
                     corr_21d, corr_63d, corr_252d, mdd_52w, price_asof)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                date_str, ticker,
                d.get("price"),
                d.get("ret_1M"), d.get("ret_3M"), d.get("ret_6M"),
                d.get("sma20"),  d.get("sma20_status"),
                d.get("sma60"),  d.get("sma60_status"),
                d.get("sma120"), d.get("sma120_status"),
                d.get("sma200"), d.get("sma200_status"),
                d.get("corr_21d"), d.get("corr_63d"), d.get("corr_252d"),
                d.get("mdd_52w"), price_asof,   # E-2: 실제 종가일
            ))

        conn.commit()
        print(f"✅ 포트폴리오 저장: {date_str} ({len(portfolio_data)}개)")
        return len(portfolio_data)       # G: 저장 행수 반환
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        print(f"❌ 포트폴리오 저장 실패: {e}")
        raise                            # G: 예외 전파(ETF 저장 실패 → 의존 단계 skip)
    finally:
        conn.close()


def save_put_call(date_str, pc_data):
    if not pc_data:
        return 0
    # (v4.7 Phase3③) 트랜잭션 보호
    conn = get_connection()
    try:
        conn.execute("""
            INSERT OR REPLACE INTO put_call_history
                (date, pc_total, pc_equity, pc_index, skew)
            VALUES (?, ?, ?, ?, ?)
        """, (
            date_str,
            pc_data.get("PC_TOTAL"),
            pc_data.get("PC_EQUITY"),
            pc_data.get("PC_INDEX"),
            pc_data.get("SKEW"),
        ))
        conn.commit()
        print(f"✅ 풋콜 저장: {date_str}")
        return 1
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        print(f"❌ 풋콜 저장 실패: {e}")
        raise
    finally:
        conn.close()


def save_qqq_sma(date_str, sma_data):
    if not sma_data:
        return
    # (v4.7 Phase3③) 트랜잭션 보호
    conn = get_connection()
    try:
        conn.execute("""
            INSERT OR REPLACE INTO qqq_sma
                (date, current, sma20, diff_pct, consec_days, status)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            date_str,
            sma_data.get("current"),
            sma_data.get("sma20"),
            sma_data.get("diff_pct"),
            sma_data.get("consec"),
            sma_data.get("status"),
        ))
        conn.commit()
        print(f"✅ QQQ SMA 저장: {date_str}")
        return 1                          # G: 저장 행수 반환
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        print(f"❌ QQQ SMA 저장 실패: {e}")
        raise                             # G: 예외 전파
    finally:
        conn.close()


def save_manual_in_transaction(con, date_str, keyword, value, memo=""):
    """Join the caller's transaction without committing or creating schema."""
    if not con.in_transaction:
        raise ValueError("owning transaction required")
    date_str = validate_kst_iso_date(date_str, field_name="manual indicator date")
    con.execute("""
        INSERT INTO manual_indicators(date, keyword, value, memo) VALUES (?, ?, ?, ?)
        ON CONFLICT(date, keyword) DO UPDATE SET value=excluded.value, memo=excluded.memo,
            created_at=datetime('now')
    """, (date_str, keyword, value, memo))


def save_manual(date_str, keyword, value, memo="") -> bool:
    """수동 입력 지표 저장 (Bull-Bear, ISM, FMS)"""
    try:
        date_str = validate_kst_iso_date(date_str, field_name="manual indicator date")
    except ValueError as exc:
        print(f"[database] 수동 입력 저장 거부: {exc}")
        return False
    # (v4.7 Phase3③) 트랜잭션 보호
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        save_manual_in_transaction(conn, date_str, keyword, value, memo)
        conn.commit()
        print(f"✅ 수동 입력 저장: {keyword} = {value} ({date_str})")
        return True
    except Exception as e:
        try: conn.rollback()
        except Exception: pass
        print(f"❌ 수동 입력 저장 실패: {e}")
        return False
    finally:
        conn.close()


_STRATEGY_CASH_KEYS = (
    "BROKER_CASH_USD",
    "BROKER_CASH_KRW",
    "BROKER_SETTLED_CASH_USD",
)
_STRATEGY_CASH_CONFIRMATION_KEY = "BROKER_CASH_CONFIRMATION_SOURCE"
_STRATEGY_CASH_CONFIRMATION_CODES = {
    "MIGRATED_REFERENCE": 0.0,
    "USER_CONFIRMED": 1.0,
}

_USER_CONSTRAINT_KEYS = {
    "USER_COSTS_CONFIGURED": ("execution_costs", "costs_configured"),
    "USER_COMMISSION_BPS": ("execution_costs", "commission_bps"),
    "USER_MINIMUM_COMMISSION_USD": (
        "execution_costs", "minimum_commission_usd"),
    "USER_FX_SPREAD_BPS": ("execution_costs", "fx_spread_bps"),
    "USER_MAX_EQUITY_BETA": ("risk_policy", "max_equity_beta"),
    "USER_MAX_GROSS_EXPOSURE": ("risk_policy", "max_gross_exposure"),
    "USER_MAX_PORTFOLIO_MDD_PCT": (
        "risk_policy", "max_portfolio_mdd_pct"),
    "USER_MAX_NASDAQ_EQUIVALENT_PCT": (
        "risk_policy", "max_nasdaq_equivalent_pct"),
    "USER_MIN_KRW_EMERGENCY_MONTHS": (
        "risk_policy", "min_krw_emergency_months"),
    "USER_ANNUAL_NET_CONTRIBUTION_KRW": (
        "risk_policy", "annual_net_contribution_krw"),
    "USER_ANNUAL_WITHDRAWAL_KRW": (
        "risk_policy", "annual_withdrawal_krw"),
}

_USER_CONSTRAINT_MODE_KEYS = {
    "USER_MODE_MAX_EQUITY_BETA": "max_equity_beta",
    "USER_MODE_MAX_GROSS_EXPOSURE": "max_gross_exposure",
    "USER_MODE_MAX_PORTFOLIO_MDD": "max_portfolio_mdd_pct",
    "USER_MODE_MAX_NASDAQ_EQUIVALENT": "max_nasdaq_equivalent_pct",
    "USER_MODE_EMERGENCY_FUND": "min_krw_emergency_months",
    "USER_MODE_ANNUAL_CONTRIBUTION": "annual_net_contribution_krw",
    "USER_MODE_ANNUAL_WITHDRAWAL": "annual_withdrawal_krw",
}

_USER_CONSTRAINT_MODE_CODES = {
    "UNSET": 0.0,
    "FIXED_LIMIT": 1.0,
    "OBSERVATION_ONLY": 2.0,
    "TACTICAL_LADDER": 3.0,
    "INTERNAL_ACCOUNT": 4.0,
    "EXTERNAL_RESERVE": 5.0,
    "FIXED_PLAN": 6.0,
    "FLEXIBLE": 7.0,
    "NONE_PLANNED": 8.0,
}
_USER_CONSTRAINT_CODE_MODES = {
    value: key for key, value in _USER_CONSTRAINT_MODE_CODES.items()
}


def save_user_investment_constraints_in_transaction(
    con,
    as_of_date: str,
    *,
    execution_costs: dict,
    risk_policy: dict,
    risk_modes: dict | None = None,
    memo: str = "",
) -> dict:
    """주문 비용과 사용자 위험헌법을 한 날짜의 원자적 묶음으로 저장한다."""
    from analyzers.user_constraints import normalize_user_constraints
    if not con.in_transaction:
        raise ValueError("owning transaction required")

    as_of_date = validate_kst_iso_date(
        as_of_date, field_name="user constraints date")
    bundle = normalize_user_constraints({
        "found": True,
        "as_of_date": str(as_of_date),
        "execution_costs": execution_costs,
        "risk_policy": risk_policy,
        "risk_modes": risk_modes or {},
        "memo": memo,
    })
    rows = []
    for keyword, (section, field) in _USER_CONSTRAINT_KEYS.items():
        value = bundle[section].get(field)
        if field == "costs_configured":
            value = 1.0 if value else 0.0
        rows.append((str(as_of_date), keyword, value, str(memo or "")))
    for keyword, field in _USER_CONSTRAINT_MODE_KEYS.items():
        mode = str((bundle.get("risk_modes") or {}).get(field) or "UNSET")
        rows.append((
            str(as_of_date), keyword,
            _USER_CONSTRAINT_MODE_CODES[mode], str(memo or ""),
        ))
    con.executemany("""
        INSERT INTO manual_indicators(date, keyword, value, memo)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(date, keyword) DO UPDATE SET
            value=excluded.value, memo=excluded.memo,
            created_at=datetime('now')
    """, rows)
    return {
        **bundle,
        "saved": True,
        "row_count": len(rows),
    }


def save_user_investment_constraints(as_of_date, *, execution_costs, risk_policy, risk_modes=None, memo=""):
    """Legacy explicit save shares the transaction-joining adapter."""
    with db_session(write=True) as con:
        return save_user_investment_constraints_in_transaction(
            con, as_of_date, execution_costs=execution_costs, risk_policy=risk_policy,
            risk_modes=risk_modes, memo=memo)


def load_latest_user_investment_constraints(connection=None, *, as_of_date=None) -> dict:
    """비용·위험헌법 전 필드가 함께 저장된 최신 묶음을 읽는다."""
    from contextlib import nullcontext
    cutoff = validate_kst_iso_date(as_of_date, field_name="constraints query date") if as_of_date is not None else kst_today().isoformat()
    keywords = tuple(_USER_CONSTRAINT_KEYS)
    all_keywords = keywords + tuple(_USER_CONSTRAINT_MODE_KEYS)
    placeholders = ",".join("?" for _ in keywords)
    with (nullcontext(connection) if connection is not None else db_session(write=False)) as con:
        row = con.execute(f"""
            SELECT date
            FROM manual_indicators
            WHERE keyword IN ({placeholders}) AND date <= ?
            GROUP BY date
            HAVING COUNT(DISTINCT keyword)=?
            ORDER BY date DESC, MAX(created_at) DESC LIMIT 1
        """, (*keywords, cutoff, len(keywords))).fetchone()
        if not row:
            return {"found": False, "as_of_date": None}
        as_of_date = str(row[0])
        all_placeholders = ",".join("?" for _ in all_keywords)
        detail = con.execute(f"""
            SELECT keyword, value, memo, created_at
            FROM manual_indicators
            WHERE date=? AND keyword IN ({all_placeholders})
        """, (as_of_date, *all_keywords)).fetchall()
    values = {str(item[0]): item[1] for item in detail}
    result = {
        "found": True,
        "as_of_date": as_of_date,
        "execution_costs": {},
        "risk_policy": {"observation_only": True},
        "risk_modes": {},
        "memo": next((str(item[2]) for item in detail if item[2]), ""),
        "updated_at": max((item[3] for item in detail if item[3]), default=None),
    }
    for keyword, (section, field) in _USER_CONSTRAINT_KEYS.items():
        value = values.get(keyword)
        if field == "costs_configured":
            value = bool(value)
        result[section][field] = value
    for keyword, field in _USER_CONSTRAINT_MODE_KEYS.items():
        raw_code = values.get(keyword)
        if raw_code is not None:
            result["risk_modes"][field] = _USER_CONSTRAINT_CODE_MODES.get(
                float(raw_code), "UNSET")
    return result


def save_strategy_cash_reconciliation(
    as_of_date: str,
    *,
    cash_usd: float,
    cash_krw: float,
    settled_cash_available_usd: float,
    memo: str = "",
    adjustment_type: str = "RECONCILIATION",
    confirmation_source: str | None = None,
) -> dict:
    """레거시 3필드 현금 참조와 USD CASH 원장을 한 번에 원자 저장한다.

    일부 값만 저장되면 전략 분모와 주문 가능액이 서로 다른 시점을 가리키므로,
    일반 ``save_manual`` 세 번 호출 대신 하나의 트랜잭션으로 묶는다. 브로커 USD와
    거래원장 차이는 ``RECONCILIATION`` 또는 ``RECONCILIATION_EXTERNAL`` leg로
    기록한다. Phase 80 이후 현재 금액 권위는 조정 뒤 CASH 원장이며, 후자만 외부
    입출금 성과 현금흐름으로 분류한다. 새 UI는 ``save_available_cash_balance``로
    USD 한 값을 두 USD 호환 필드에 동일하게 전달한다.

    현금 외 보유수량·가격은 바뀌지 않으므로 같은 날짜의 complete 스냅샷이 깨끗하면
    원본 CASH·수동 묶음 커밋 뒤 별도 트랜잭션에서 기존 시장가로 비중만 다시 계산하고
    revision을 전진시킨다. 재가중 실패는 원본 현금을 되돌리지 않고 결과에 구조화한다.
    """
    with db_session(write=True) as con:
        result, revision_before, revision_after = save_strategy_cash_reconciliation_in_transaction(
            con, as_of_date, cash_usd=cash_usd, cash_krw=cash_krw,
            settled_cash_available_usd=settled_cash_available_usd, memo=memo,
            adjustment_type=adjustment_type, confirmation_source=confirmation_source)
    committed_cash_usd = result["ledger_after_usd"]

    try:
        with db_session(write=True) as con:
            reweight = _reweight_latest_snapshot_for_cash(
                con,
                as_of_date=str(as_of_date),
                cash_usd=committed_cash_usd,
                cash_krw=float(cash_krw),
                revision_before=revision_before,
                expected_revision_after=revision_after,
            )
    except Exception as exc:
        try:
            mark_portfolio_snapshot_dirty()
        except Exception:
            pass
        result["portfolio_reweighted"] = False
        result["portfolio_refresh_reason"] = "CASH_DENOMINATOR_REWEIGHT_FAILED"
        result["portfolio_refresh_error"] = str(exc)
    else:
        result["portfolio_reweighted"] = bool(reweight["updated"])
        result["portfolio_refresh_reason"] = reweight["reason"]
    return result


def save_strategy_cash_reconciliation_in_transaction(
    con, as_of_date: str,
    *,
    cash_usd: float,
    cash_krw: float,
    settled_cash_available_usd: float,
    memo: str = "",
    adjustment_type: str = "RECONCILIATION",
    confirmation_source: str | None = None,
) -> tuple[dict, int, int]:
    """Same ledger arithmetic; trusted caller owns the write transaction."""
    if not con.in_transaction:
        raise RuntimeError("cash reconciliation requires an owning transaction")
    from config import CASH_RECONCILIATION_POLICY

    as_of_date = validate_kst_iso_date(
        as_of_date, field_name="cash reconciliation date")
    values = {
        "BROKER_CASH_USD": finite_or_none(cash_usd),
        "BROKER_CASH_KRW": finite_or_none(cash_krw),
        "BROKER_SETTLED_CASH_USD": finite_or_none(settled_cash_available_usd),
    }
    invalid = [key for key, value in values.items() if value is None or value < 0]
    if invalid:
        raise ValueError(
            "broker cash values must be finite and non-negative: "
            + ", ".join(invalid)
        )
    if (values["BROKER_SETTLED_CASH_USD"]
            > values["BROKER_CASH_USD"] + 0.01):
        raise ValueError("settled cash cannot exceed broker USD cash")
    adjustment_type = str(adjustment_type or "").upper()
    if adjustment_type not in {"RECONCILIATION", "RECONCILIATION_EXTERNAL"}:
        raise ValueError("invalid cash reconciliation adjustment type")
    # 과거 이관 호출은 source 인자가 없고 migration 메모만 남겼다. UI는 명시적으로
    # USER_CONFIRMED를 넘기므로, 사용자가 오래된 메모를 남겨도 실제 확인을 보존한다.
    if confirmation_source is None:
        confirmation_source = (
            "MIGRATED_REFERENCE"
            if "migration" in str(memo or "").casefold()
            else "USER_CONFIRMED"
        )
    confirmation_source = str(confirmation_source).strip().upper()
    if confirmation_source not in _STRATEGY_CASH_CONFIRMATION_CODES:
        raise ValueError("invalid cash reconciliation confirmation source")

    result = {
        "saved": False,
        "as_of_date": str(as_of_date),
        "ledger_before_usd": None,
        "ledger_after_usd": None,
        "ledger_adjustment_usd": 0.0,
        "adjustment_trade_id": None,
        "portfolio_reweighted": False,
        "portfolio_refresh_reason": None,
        "portfolio_refresh_error": None,
    }
    latest_date_row = con.execute("""
        SELECT MAX(date) FROM manual_indicators
        WHERE keyword IN (?, ?, ?) AND date <= ?
    """, (*_STRATEGY_CASH_KEYS, kst_today().isoformat())).fetchone()
    latest_date = str(latest_date_row[0]) if latest_date_row and latest_date_row[0] else None
    if latest_date and str(as_of_date) < latest_date:
        raise ValueError(
            f"cash reconciliation date cannot precede latest bundle: {latest_date}")
    balance_row = con.execute("""
        SELECT SUM(CASE WHEN action='BUY' THEN quantity ELSE -quantity END)
        FROM trades WHERE ticker='CASH' AND date <= ?
    """, (as_of_date,)).fetchone()
    ledger_before = float((balance_row or [0.0])[0] or 0.0)
    revision_before = get_trade_revision(con)
    result["ledger_before_usd"] = ledger_before

    delta = round(float(values["BROKER_CASH_USD"]) - ledger_before, 8)
    epsilon = float(CASH_RECONCILIATION_POLICY["ledger_adjustment_epsilon_usd"])
    committed_cash_usd = ledger_before
    if abs(delta) >= epsilon:
        action = "BUY" if delta > 0 else "SELL"
        group_id = uuid.uuid4().hex
        direction = "+" if delta > 0 else "-"
        prefix = (
            "[잔고대사-외부입출금]"
            if adjustment_type == "RECONCILIATION_EXTERNAL" else "[잔고대사]"
        )
        note = (
            f"{prefix} 브로커 USD ${ledger_before:,.2f} → "
            f"${float(values['BROKER_CASH_USD']):,.2f} "
            f"({direction}${abs(delta):,.2f})"
        )
        if memo:
            note += f" | {str(memo).strip()}"
        cur = con.execute("""
            INSERT INTO trades
                (date,ticker,action,quantity,price,amount_krw,memo,
                 trade_group_id,leg_type)
            VALUES (?, 'CASH', ?, ?, 1.0, NULL, ?, ?, ?)
        """, (
            str(as_of_date), action, abs(delta), note, group_id,
            adjustment_type,
        ))
        result["ledger_adjustment_usd"] = delta
        result["adjustment_trade_id"] = int(cur.lastrowid)
        committed_cash_usd = round(ledger_before + delta, 8)

    con.executemany("""
        INSERT INTO manual_indicators(date, keyword, value, memo)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(date, keyword) DO UPDATE SET
            value=excluded.value, memo=excluded.memo,
            created_at=datetime('now')
    """, [
        (str(as_of_date), key, float(values[key]), str(memo or ""))
        for key in _STRATEGY_CASH_KEYS
    ])
    con.execute("""
        INSERT INTO manual_indicators(date, keyword, value, memo)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(date, keyword) DO UPDATE SET
            value=excluded.value, memo=excluded.memo,
            created_at=datetime('now')
    """, (
        str(as_of_date), _STRATEGY_CASH_CONFIRMATION_KEY,
        _STRATEGY_CASH_CONFIRMATION_CODES[confirmation_source],
        str(memo or ""),
    ))

    result["ledger_after_usd"] = committed_cash_usd
    result["saved"] = True
    revision_after = get_trade_revision(con)

    return result, revision_before, revision_after


def _reweight_latest_snapshot_for_cash(
    con,
    *,
    as_of_date: str,
    cash_usd: float,
    cash_krw: float,
    revision_before: int,
    expected_revision_after: int,
) -> dict:
    """네트워크 없이 같은 날짜 complete 보유 비중의 현금 분모만 다시 계산한다."""
    meta = con.execute("""
        SELECT date, dirty_since, source_revision
        FROM portfolio_snapshot_meta
        WHERE published_at IS NOT NULL AND date = ?
        LIMIT 1
    """, (str(as_of_date),)).fetchone()
    if not meta:
        mark_portfolio_snapshot_dirty(con=con)
        return {"updated": False, "reason": "NO_SAME_DAY_PUBLISHED_SNAPSHOT"}
    snapshot_date, dirty_since, source_revision = meta
    if dirty_since is not None:
        return {"updated": False, "reason": "SNAPSHOT_ALREADY_DIRTY"}
    if source_revision is None:
        mark_portfolio_snapshot_dirty(con=con)
        return {"updated": False, "reason": "SNAPSHOT_REVISION_UNVERIFIED"}
    current_revision = get_trade_revision(con)
    if int(source_revision) == int(current_revision):
        return {"updated": True, "reason": "PORTFOLIO_ALREADY_CURRENT"}
    if int(current_revision) != int(expected_revision_after):
        mark_portfolio_snapshot_dirty(con=con)
        return {"updated": False, "reason": "TRADE_REVISION_CHANGED"}
    if int(source_revision) != int(revision_before):
        mark_portfolio_snapshot_dirty(con=con)
        return {"updated": False, "reason": "SNAPSHOT_REVISION_ALREADY_STALE"}

    rows = con.execute("""
        SELECT ticker, market_value_usd
        FROM portfolio_daily_state WHERE date=?
    """, (snapshot_date,)).fetchall()
    holding_rows = con.execute(
        "SELECT ticker FROM portfolio_holdings WHERE date=?",
        (snapshot_date,),
    ).fetchall()
    daily_tickers = [str(row[0]) for row in rows if row[0]]
    holding_tickers = [str(row[0]) for row in holding_rows if row[0]]
    if (
        len(daily_tickers) != len(rows)
        or len(holding_tickers) != len(holding_rows)
        or len(set(daily_tickers)) != len(daily_tickers)
        or len(set(holding_tickers)) != len(holding_tickers)
        or set(daily_tickers) != set(holding_tickers)
    ):
        raise ValueError(
            "portfolio snapshot daily/holdings ticker rowset mismatch")
    market_values = {}
    for ticker, value in rows:
        parsed = finite_or_none(value)
        if not ticker or parsed is None or parsed < 0:
            mark_portfolio_snapshot_dirty(con=con)
            return {"updated": False, "reason": "INVALID_MARKET_VALUE"}
        market_values[str(ticker)] = float(parsed)

    krw_in_usd = 0.0
    if cash_krw > 0:
        fx_row = con.execute("""
            SELECT value FROM market_indicators
            WHERE keyword='USD/KRW' AND value IS NOT NULL AND date<=?
            ORDER BY date DESC LIMIT 1
        """, (snapshot_date,)).fetchone()
        fx = finite_or_none(fx_row[0]) if fx_row else None
        if fx is None or fx <= 0:
            mark_portfolio_snapshot_dirty(con=con)
            return {"updated": False, "reason": "MISSING_OR_INVALID_FX"}
        krw_in_usd = float(cash_krw) / float(fx)

    total = sum(market_values.values()) + float(cash_usd) + krw_in_usd
    if total <= 0:
        mark_portfolio_snapshot_dirty(con=con)
        return {"updated": False, "reason": "NON_POSITIVE_TOTAL"}

    for ticker, value in market_values.items():
        weight = value / total * 100.0
        daily_update = con.execute(
            "UPDATE portfolio_daily_state SET weight_pct=? WHERE date=? AND ticker=?",
            (weight, snapshot_date, ticker),
        )
        if daily_update.rowcount != 1:
            raise RuntimeError(
                "portfolio daily_state cash reweight did not update exactly one row")
        holding_update = con.execute(
            "UPDATE portfolio_holdings SET weight_pct=? WHERE date=? AND ticker=?",
            (weight, snapshot_date, ticker),
        )
        if holding_update.rowcount != 1:
            raise RuntimeError(
                "portfolio holdings cash reweight did not update exactly one row")
    con.execute(
        "UPDATE portfolio_snapshot_meta SET source_revision=? WHERE date=?",
        (current_revision, snapshot_date),
    )
    return {"updated": True, "reason": "CASH_DENOMINATOR_REWEIGHTED"}


def load_latest_strategy_cash_reconciliation(*, connection=None) -> dict:
    """세 값이 모두 존재하는 가장 최근 과거 현금 참조 묶음을 읽는다."""
    placeholders = ",".join("?" for _ in _STRATEGY_CASH_KEYS)
    from contextlib import nullcontext
    with (nullcontext(connection) if connection is not None else db_session(write=False)) as con:
        row = con.execute(f"""
            SELECT date
            FROM manual_indicators
            WHERE keyword IN ({placeholders}) AND value IS NOT NULL AND date <= ?
            GROUP BY date
            HAVING COUNT(DISTINCT keyword)=?
            ORDER BY date DESC LIMIT 1
        """, (
            *_STRATEGY_CASH_KEYS,
            kst_today().isoformat(),
            len(_STRATEGY_CASH_KEYS),
        )).fetchone()
        if not row:
            return {"found": False, "date": None}
        date_str = row[0]
        detail_rows = con.execute(f"""
            SELECT keyword, value, memo, created_at FROM manual_indicators
            WHERE date=? AND keyword IN ({placeholders})
        """, (date_str, *_STRATEGY_CASH_KEYS)).fetchall()
        values = {item[0]: item[1] for item in detail_rows}
        observed_at = max((item[3] for item in detail_rows if item[3]), default=None)
        memo = next((item[2] for item in detail_rows if item[2]), "")
        source_row = con.execute("""
            SELECT value FROM manual_indicators
            WHERE date=? AND keyword=? LIMIT 1
        """, (date_str, _STRATEGY_CASH_CONFIRMATION_KEY)).fetchone()
    parsed = {key: finite_or_none(values.get(key)) for key in _STRATEGY_CASH_KEYS}
    valid = all(value is not None and value >= 0 for value in parsed.values())
    source_code = finite_or_none(source_row[0]) if source_row else None
    if source_code == _STRATEGY_CASH_CONFIRMATION_CODES["USER_CONFIRMED"]:
        confirmation_source = "USER_CONFIRMED"
    elif source_code == _STRATEGY_CASH_CONFIRMATION_CODES["MIGRATED_REFERENCE"]:
        confirmation_source = "MIGRATED_REFERENCE"
    elif "migration" in str(memo or "").casefold():
        confirmation_source = "MIGRATED_REFERENCE"
    else:
        # 출처 필드 도입 전 사용자가 화면에서 저장한 기존 묶음은 호환 유지.
        confirmation_source = "USER_CONFIRMED_LEGACY"
    return {
        "found": True,
        "date": date_str,
        "cash_usd": parsed["BROKER_CASH_USD"],
        "cash_krw": parsed["BROKER_CASH_KRW"],
        "settled_cash_available_usd": parsed["BROKER_SETTLED_CASH_USD"],
        "observed_at": observed_at,
        "memo": memo,
        "valid": valid,
        "confirmation_source": confirmation_source,
        "human_confirmed": confirmation_source.startswith("USER_CONFIRMED"),
    }


def save_available_cash_balance(
    *,
    available_cash_usd: float,
    adjustment_type: str = "RECONCILIATION",
    memo: str = "사용 가능 현금 직접 확인",
) -> dict:
    """한 USD 금액을 CASH 원장·포트폴리오·사용 가능 현금에 함께 저장한다.

    기존 3필드 묶음은 스키마 호환과 감사 이력을 위해 유지한다. 활성 입력은 오늘의
    USD 한 값만 받아 두 USD 호환 필드에 똑같이 기록하고 KRW 참조는 0으로 고정한다.
    날짜를 받지 않으므로 과거 날짜에 현재 잔액 delta를 삽입해 이후 사건을 중복
    가산하는 경로가 없다.
    """
    as_of_date = kst_today().isoformat()
    return save_strategy_cash_reconciliation(
        as_of_date,
        cash_usd=available_cash_usd,
        cash_krw=0.0,
        settled_cash_available_usd=available_cash_usd,
        memo=memo,
        adjustment_type=adjustment_type,
        confirmation_source="USER_CONFIRMED",
    )


def load_cash_ledger_evidence(*, connection=None) -> dict:
    """CASH 거래원장 잔고와 마지막 현금 영향 행을 읽는다."""
    from contextlib import nullcontext
    with (nullcontext(connection) if connection is not None else db_session(write=False)) as con:
        balance_row = con.execute("""
            SELECT SUM(CASE WHEN action='BUY' THEN quantity ELSE -quantity END)
            FROM trades WHERE ticker='CASH' AND date <= ?
        """, (kst_today().isoformat(),)).fetchone()
        last = con.execute("""
            SELECT rowid, date, action, quantity, amount_krw, memo, created_at,
                   trade_group_id, leg_type
            FROM trades WHERE ticker='CASH'
              AND date <= ?
              AND COALESCE(leg_type, '') NOT IN
                  ('RECONCILIATION', 'RECONCILIATION_EXTERNAL')
            ORDER BY created_at DESC, rowid DESC LIMIT 1
        """, (kst_today().isoformat(),)).fetchone()
        adjustment = con.execute("""
            SELECT rowid, date, action, quantity, amount_krw, memo, created_at,
                   trade_group_id, leg_type
            FROM trades WHERE ticker='CASH'
              AND date <= ?
              AND leg_type IN ('RECONCILIATION', 'RECONCILIATION_EXTERNAL')
            ORDER BY created_at DESC, rowid DESC LIMIT 1
        """, (kst_today().isoformat(),)).fetchone()
    event = None
    if last:
        keys = ("id", "date", "action", "quantity", "amount_krw", "memo",
                "created_at", "trade_group_id", "leg_type")
        event = dict(zip(keys, last))
    latest_adjustment = None
    if adjustment:
        keys = ("id", "date", "action", "quantity", "amount_krw", "memo",
                "created_at", "trade_group_id", "leg_type")
        latest_adjustment = dict(zip(keys, adjustment))
    return {
        "ledger_cash_usd": float((balance_row or [0.0])[0] or 0.0),
        "latest_cash_event": event,
        "latest_reconciliation_adjustment": latest_adjustment,
    }


def load_latest(table="market_indicators"):
    conn = get_connection()
    c = conn.cursor()
    if table == "market_indicators":
        c.execute("""
            SELECT keyword, value, date FROM market_indicators
            WHERE date = (SELECT MAX(date) FROM market_indicators WHERE date<=?)
            ORDER BY keyword
        """, (kst_today().isoformat(),))
    rows = c.fetchall()
    conn.close()
    return rows


def load_history(keyword, days=30):
    conn = get_connection()
    c = conn.cursor()
    c.execute("""
        SELECT date, value FROM market_indicators
        WHERE keyword = ? AND date<=?
        ORDER BY date DESC LIMIT ?
    """, (keyword, kst_today().isoformat(), days))
    rows = c.fetchall()
    conn.close()
    return rows


# ══════════════════════════════════════════════════════════════════════
# 신규 테이블 4개 초기화 및 저장 함수 (Step 4)
# ══════════════════════════════════════════════════════════════════════

def init_new_tables():
    """빈 DB bootstrap 전용.

    regime_log, portfolio_holdings, action_log, hysteresis_state
    테이블을 생성한다. 이미 존재하면 무시.
    """
    con = get_connection()
    con.executescript("""
        CREATE TABLE IF NOT EXISTS regime_log (
            date               TEXT UNIQUE,
            priority           INTEGER,
            label              TEXT,
            active_rule        TEXT,
            qqq_mdd            REAL,
            vix                REAL,
            vix_ma5            REAL,
            move               REAL,
            hy_spread          REAL,
            ig_spread          REAL,
            sahm               REAL,
            real_rate          REAL,
            t10y2y             REAL,
            tnx                REAL,
            skew               REAL,
            pc_equity          REAL,
            fear_greed         REAL,
            usdkrw_zscore      REAL,
            qqq_sma20_status   TEXT,
            qqq_sma60_status   TEXT,
            macro_light        TEXT,
            action_items       TEXT,
            created_at         TEXT DEFAULT (datetime('now','localtime'))
        );

        CREATE TABLE IF NOT EXISTS portfolio_holdings (
            date        TEXT,
            ticker      TEXT,
            weight_pct  REAL,
            amount_krw  REAL,
            memo        TEXT,
            UNIQUE(date, ticker)
        );

        -- (v4.7 Phase3④) action_log 스키마 가드
        -- 기존에는 런타임 보장이 없어 fresh 설치 시 save_action_log 가 실패할 수 있었음
        CREATE TABLE IF NOT EXISTS action_log (
            date             TEXT,
            suggested_action TEXT,
            executed         INTEGER DEFAULT 0,
            reason           TEXT,
            memo             TEXT
        );

        CREATE TABLE IF NOT EXISTS hysteresis_state (
            date         TEXT,
            indicator    TEXT,
            state        TEXT,
            triggered_at TEXT,
            UNIQUE(date, indicator)
        );

        -- Phase 11: broadcast_log + prediction_verdict 제거
        --   → 방송 아카이브 미사용 (사용자 의도)
        --   → 예측 검증은 period_document.self_evaluation 에 통합

        CREATE TABLE IF NOT EXISTS ammo_snapshot (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            light          TEXT NOT NULL,
            triggered_date TEXT NOT NULL,
            released_date  TEXT,
            snap_krw       REAL,
            memo           TEXT,
            created_at     TEXT DEFAULT (datetime('now','localtime')),
            updated_at     TEXT DEFAULT (datetime('now','localtime'))
        );

        CREATE TABLE IF NOT EXISTS factor_position (
            date        TEXT PRIMARY KEY,
            position    TEXT NOT NULL,
            switched_at TEXT,
            reason      TEXT,
            created_at  TEXT DEFAULT (datetime('now','localtime'))
        );

        CREATE TABLE IF NOT EXISTS external_intelligence (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            date             TEXT NOT NULL,
            source           TEXT,
            report_type      TEXT,
            raw_text         TEXT,
            claude_summary   TEXT,
            conflict_flag    INTEGER DEFAULT 0,
            conflict_reason  TEXT,
            regime_snapshot  TEXT,
            created_at       TEXT DEFAULT (datetime('now','localtime'))
        );

        -- Phase 11: review_settlement 제거
        --   → period_document.commander_note + AI 통합 회고로 대체

        -- v2026.05.27 Phase 13-② Crisis Type Classifier 시나리오 이력
        CREATE TABLE IF NOT EXISTS scenario_log (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            date            TEXT NOT NULL,
            scenario_type   TEXT NOT NULL CHECK(scenario_type IN ('Type1_Systemic','Type2_TechSolo','Type3_Mixed')),
            qqq_mdd         REAL,
            spy_mdd         REAL,
            iwm_mdd         REAL,
            qqq_spy_30d     REAL,
            trigger_event   TEXT,        -- 'initial' / 're-eval_30d' / 'mdd_step_up'
            prev_type       TEXT,        -- 이전 시나리오 (전환 시)
            created_at      TEXT DEFAULT (datetime('now','localtime'))
        );

        -- Phase 20-② (v2026.06.13) 스마트 적립 관찰 로그 — 현행 70/30 vs
        -- 미리보기(변동성 역가중+상관 페널티) 일별 괴리 기록.
        -- 2027-04 모드 전환 판단의 실운영 증거 축적 (룰 미연결).
        CREATE TABLE IF NOT EXISTS smart_split_log (
            date         TEXT UNIQUE,
            base_rank1   TEXT,
            base_rank2   TEXT,
            smart_rank1  TEXT,
            smart_w1     REAL,
            smart_rank2  TEXT,
            smart_w2     REAL,
            corr_r1_r2   REAL,
            differs      INTEGER,
            note         TEXT
        );

        -- v2026.05.22 Phase 12-① Annex D Layer 0 조기경보 일별 기록
        CREATE TABLE IF NOT EXISTS early_warning_log (
            date              TEXT PRIMARY KEY,
            -- Layer 0 ① ICSA (주간 실업수당 청구)
            icsa_4w_ma        REAL,          -- 4주 이동평균
            icsa_52w_low      REAL,          -- 52주 최저값
            icsa_pct_above    REAL,          -- 52주 최저 대비 +%
            icsa_triggered    INTEGER,       -- 0=비격발 / 1=격발
            -- Layer 0 ② NFCI Leverage
            nfci_leverage     REAL,          -- 현재 값
            nfci_weeks_above  INTEGER,       -- > 0.0 연속 주수
            nfci_triggered    INTEGER,
            -- Layer 0 ③ VIX 텀스트럭처
            vix3m             REAL,
            vix               REAL,
            vix_term_ratio    REAL,          -- VIX3M / VIX
            vix_term_days_inv INTEGER,       -- < 1.00 연속 일수
            vix_term_triggered INTEGER,
            -- Layer 0 ④ Indeed Job Postings
            indeed_index      REAL,
            indeed_yoy_pct    REAL,          -- 전년 동기 대비 %
            indeed_triggered  INTEGER,
            -- 종합
            layer0_score      INTEGER,       -- 0~4 (격발 지표 개수)
            layer0_active     INTEGER,       -- 0=Green / 1=Amber 이상 (2개 이상 격발)
            created_at        TEXT DEFAULT (datetime('now','localtime'))
        );

        CREATE TABLE IF NOT EXISTS portfolio_daily_state (
            -- v2026.05.01 Phase 10-B 일별 함대 상태 자동 스냅샷
            -- 거래 없는 날도 매일 8자산 자동 INSERT (collect_all 09:00 KST)
            -- trades 역산 + portfolio_etf 가격 + config 목표 비중 합산
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            date              TEXT NOT NULL,
            ticker            TEXT NOT NULL,
            shares            REAL,                  -- 보유수량 (trades BUY-SELL 누적)
            avg_cost_usd      REAL,                  -- 평단가 USD (BUY 평균, REPLACE 이력 시 부정확)
            current_price     REAL,                  -- 종가 USD (portfolio_etf 또는 yfinance)
            market_value_usd  REAL,                  -- 평가금액 USD (shares * current_price)
            weight_pct        REAL,                  -- 현재 비중 % (시장가 기준)
            target_weight_pct REAL,                  -- 목표 비중 % (config PORTFOLIO_TICKERS.weight)
            drift_pct         REAL,                  -- weight - target (괴리율)
            pnl_pct           REAL,                  -- (price - avg_cost) / avg_cost * 100
            pnl_usd           REAL,                  -- shares * (price - avg_cost)
            daily_ret_pct     REAL,                  -- 가격 일변화율 (전일 대비)
            peak_price_252d   REAL,                  -- 252일 고점가
            mdd_from_peak     REAL,                  -- (price - peak) / peak * 100
            is_satellite      INTEGER DEFAULT 0,     -- 0=포트폴리오 / 1=위성
            source            TEXT DEFAULT 'auto',   -- 'auto' / 'manual'
            created_at        TEXT DEFAULT (datetime('now','localtime')),
            UNIQUE(date, ticker)
        );

        CREATE TABLE IF NOT EXISTS period_document (
            -- v2026.05.01 Phase 9-① 계층적 누적 문서
            -- period_snapshot(일별 원천) → period_document(주/월/분기/연간 누적 회고)
            id                   INTEGER PRIMARY KEY AUTOINCREMENT,
            period_type          TEXT NOT NULL CHECK(period_type IN ('daily','weekly','monthly','quarterly','yearly')),
            period_key           TEXT NOT NULL,    -- 'YYYY-MM-DD' / 'YYYY-Wnn' / 'YYYY-MM' / 'YYYY-Qn' / 'YYYY'
            start_date           TEXT NOT NULL,
            end_date             TEXT NOT NULL,

            -- 4분면 좌표 집계
            quadrant_dominant    TEXT,             -- 기간 중 최다 분면
            quadrant_distribution TEXT,            -- JSON: {"Q1": 12, "Q2": 3, ...}
            growth_avg           REAL,
            growth_start         REAL,             -- 기간 시작일 좌표
            growth_end           REAL,             -- 기간 끝일 좌표
            growth_change        REAL,             -- end - start
            inflation_avg        REAL,
            inflation_start      REAL,
            inflation_end        REAL,
            inflation_change     REAL,
            quadrant_changes     INTEGER,          -- 분면 전환 횟수

            -- 거품 (Layer 1)
            bubble_z_avg         REAL,
            bubble_z_max         REAL,
            bubble_z_end         REAL,
            bubble_tier_dominant TEXT,             -- 정상/주의/위험/거품정점
            bubble_qld_max_end   REAL,             -- 기간 끝 QLD 상한 (의사결정용)

            -- 변동성/신용
            vix_avg              REAL,
            vix_max              REAL,
            move_avg             REAL,
            move_max             REAL,
            hy_avg               REAL,
            hy_max               REAL,
            credit_state_dominant TEXT,            -- green/yellow/yellow_deep/red
            vix_weather_dominant TEXT,             -- cruise/caution/danger/storm/counterattack

            -- 레짐
            regime_changes       INTEGER,          -- regime_log 기준 레짐 라벨 전환 횟수
            phase_dominant       TEXT,             -- 기간 중 최다 8-Phase

            -- 자가 평가/메모
            self_evaluation      TEXT,             -- JSON: {accuracy, decision_quality, key_patterns}
            key_events           TEXT,             -- JSON: [{date, event, impact}]
            fleet_state          TEXT,             -- JSON: 함대 상태 집계 (Phase 10-C)
            summary              TEXT,             -- 자동 생성 요약 (markdown)
            commander_note       TEXT,             -- 사용자 수동 메모

            -- 메타
            snapshot_count       INTEGER,           -- 집계된 일별 스냅샷 수
            generated_at         TEXT,              -- 자동 생성 일시
            created_at           TEXT DEFAULT (datetime('now','localtime')),
            updated_at           TEXT DEFAULT (datetime('now','localtime')),
            UNIQUE(period_type, period_key)
        );

        CREATE TABLE IF NOT EXISTS period_snapshot (
            -- v4.8 Phase 8-⑥ 4분면 좌표 일별 누적 스냅샷
            -- Phase 8-⑧ 12주 궤적 시각화 데이터 원천
            -- v2026.05.01 옵션 D bubble_z 캐시 컬럼 추가
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            date            TEXT NOT NULL UNIQUE,
            quadrant        TEXT,        -- Q1/Q2/Q3/Q4
            growth_score    REAL,        -- -3.0 ~ +3.0
            inflation_score REAL,        -- -3.0 ~ +3.0
            vix_weather     TEXT,        -- cruise/caution/danger/storm/counterattack
            vol_strength    REAL,        -- 변동성 강도 (점 크기)
            credit_state    TEXT,        -- green/yellow/yellow_deep/red (Annex D)
            phase_primary   TEXT,        -- 8-Phase 1차 추정
            vix             REAL,
            move            REAL,
            hy              REAL,
            indicators_used TEXT,        -- JSON: {"growth": [{kw, value, score, weight}], "inflation": [...]}
            n_growth        INTEGER,
            n_inflation     INTEGER,
            -- v2026.05.01 옵션 D 거품 Composite Z-score 일별 캐시
            bubble_z        REAL,        -- 단계 B 결과 (4지표 가중 합산)
            bubble_tier     TEXT,        -- 정상/주의/위험/거품정점
            bubble_qld_max  REAL,        -- 거품 단계별 QLD 상한 (decimal)
            created_at      TEXT DEFAULT (datetime('now','localtime'))
        );
    """)
    con.commit()
    con.close()
    # 기존 테이블에 신규 컬럼 추가 (마이그레이션)
    migrate_period_snapshot_bubble()
    migrate_regime_log()
    migrate_period_document_fleet_state()
    # Phase 11: deprecated 테이블 일괄 DROP (실제 운영 1회 후 사실상 no-op)
    migrate_drop_deprecated_tables()
    # v2026.05.22 Phase 12: regime_log 에 Annex D 4단계 신호등 + Layer 점수 컬럼 추가
    migrate_regime_log_annex_d_4tier()
    # v2026.05.30 Phase 14-①: portfolio_etf.mdd_52w 마이그 (새 DB/구버전 DB 모두 안전)
    migrate_portfolio_etf()
    # v2026.05.30 Phase 14-⑦: 조회 인덱스 (조회 성능 + lock 시간 단축)
    migrate_indexes()
    # v2026.06.17 Phase A: 포트폴리오 권위 스냅샷 발행 메타 (partial 미손상)
    migrate_portfolio_snapshot_meta()
    # v2026.06.20 E-2: 가격 신선도(price_asof) + 거래 revision CAS
    migrate_price_asof()
    migrate_trades_revision()
    # v2026.06.20 F: 거래·현금 그룹화 (trade_group_id / leg_type)
    migrate_trades_grouping()
    # v2026.06.21 S3: 승인형 over_sell 예외 테이블
    migrate_ledger_exception()
    # v2026.06.21 T3: 보유 기준점(증권사 보정) — 세금 추정 오염 종료/시작 로트
    migrate_position_checkpoint()
    # v2026.07.04 P23: 반사실 그림자 원장 3종 (관찰 전용)
    migrate_shadow_ledger()


# ──────────────────────────────────────────────
# v2026.05.22 Phase 12 — regime_log Annex D 4단계 신호등 마이그레이션
# ──────────────────────────────────────────────

def migrate_regime_log_annex_d_4tier():
    """regime_log Phase 12 + Phase 13 컬럼 추가."""
    con = get_connection()
    try:
        cols = [
            # Phase 12
            ("layer0_score",      "INTEGER"),
            ("layer1_score",      "INTEGER"),
            ("light_4tier",       "TEXT"),
            ("amber_first_seen",  "TEXT"),
            ("cutloss_mode",      "TEXT"),
            # Phase 13 (v2026.05.27)
            ("scenario_type",     "TEXT"),   # Type1_Systemic / Type2_TechSolo / Type3_Mixed
            ("panic_release",     "INTEGER"),  # 0/1 (격발 여부)
            ("golden_signal",     "INTEGER"),  # 0/1
            ("skew_divergence",   "INTEGER"),  # 0/1 (§4-2)
            ("vix_move_joint",    "INTEGER"),  # 0/1 (§4-3)
        ]
        for col, typ in cols:
            try:
                con.execute(f"ALTER TABLE regime_log ADD COLUMN {col} {typ}")
                print(f"  컬럼 추가: regime_log.{col}")
            except Exception:
                pass
        con.commit()
    finally:
        con.close()


# ──────────────────────────────────────────────
# v2026.05.01 Phase 11 — deprecated 테이블 일괄 DROP
# ──────────────────────────────────────────────

def migrate_drop_deprecated_tables():
    """
    투자일지/방송아카이브/리뷰결산 → pages/08_review_journal.py 로 이전.
    DB 안의 다음 테이블은 더 이상 사용 안 함:
      - trade_journal (G드라이브 시장 분석 폴더로 대체)
      - broadcast_log (사용자 의도: 방송 아카이브 미사용)
      - review_settlement (period_document.commander_note 로 대체)
      - prediction_verdict (broadcast_log 종속 미사용)

    DROP IF EXISTS — 이미 없으면 무시.
    """
    deprecated = [
        "trade_journal",
        "broadcast_log",
        "review_settlement",
        "prediction_verdict",
    ]
    con = get_connection()
    try:
        for tbl in deprecated:
            try:
                con.execute(f"DROP TABLE IF EXISTS {tbl}")
            except Exception as e:
                print(f"[Phase11] {tbl} DROP 오류: {e}")
        con.commit()
    finally:
        con.close()


# ──────────────────────────────────────────────
# v2026.05.01 Phase 10-C — period_document.fleet_state 마이그레이션
# ──────────────────────────────────────────────

def migrate_period_document_fleet_state():
    """기존 period_document 테이블에 fleet_state 컬럼 추가."""
    con = get_connection()
    try:
        try:
            con.execute("ALTER TABLE period_document ADD COLUMN fleet_state TEXT")
            con.commit()
            print("  컬럼 추가: period_document.fleet_state")
        except Exception:
            pass
    finally:
        con.close()


def save_hysteresis(date_str: str, hysteresis: dict, *, con=None) -> bool:
    """
    히스테리시스 판정 결과를 hysteresis_state 테이블에 저장.

    Args:
        date_str   : 날짜 문자열 (YYYY-MM-DD)
        hysteresis : {"VIX": "ACTIVE", "MOVE": "INACTIVE", ...}
    """
    # 외부 연결을 받으면 regime_log와 같은 transaction에 합류한다.
    date_str = validate_kst_iso_date(date_str, field_name="hysteresis date")
    session = nullcontext(con) if con is not None else db_session(write=True)
    with session as active_con:
        for indicator, state in hysteresis.items():
            # ACTIVE로 새로 전환된 경우 triggered_at 기록
            cur = active_con.execute(
                "SELECT state FROM hysteresis_state "
                "WHERE indicator=? AND date<=? ORDER BY date DESC LIMIT 1",
                (indicator, date_str),
            )
            prev = cur.fetchone()
            triggered_at = None
            if state == "ACTIVE" and (prev is None or prev[0] != "ACTIVE"):
                triggered_at = date_str

            active_con.execute("""
                INSERT INTO hysteresis_state (date, indicator, state, triggered_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(date, indicator) DO UPDATE SET
                    state=excluded.state,
                    triggered_at=COALESCE(excluded.triggered_at, hysteresis_state.triggered_at)
            """, (date_str, indicator, state, triggered_at))
    return True


def save_action_log_in_transaction(con, date_str, suggested_action, executed=0, reason="", memo="", *, record_source="LEGACY_EXECUTION"):
    """사용자 이행 기록. 주문/브로커 체결 증거가 아니며 owning transaction에만 합류한다."""
    if not con.in_transaction:
        raise ValueError("owning transaction required")
    day = validate_kst_iso_date(date_str, field_name="action log date")
    if type(executed) not in (bool, int) or executed not in (0, 1):
        raise ValueError("실행 여부를 선택하세요.")
    if record_source not in {"LEGACY_EXECUTION", "USER_NOTE"}:
        raise ValueError("실행 메모 출처를 확인하세요.")
    for name, value in (("행동 원문", suggested_action), ("사유", reason), ("메모", memo)):
        if not isinstance(value, str) or len(value) > 16000 or (name == "행동 원문" and not value.strip()):
            raise ValueError("행동 원문·사유·메모를 확인하세요.")
    from record_taxonomy import USER_ACTION_NOTE_PREFIX
    stored_reason = (USER_ACTION_NOTE_PREFIX if record_source == "USER_NOTE" else "") + reason.strip()
    cur = con.execute("INSERT INTO action_log(date,suggested_action,executed,reason,memo) VALUES(?,?,?,?,?)",
                      (day, suggested_action.strip(), int(executed), stored_reason, memo.strip()))
    return {"rowid": cur.lastrowid, "date": day, "suggested_action": suggested_action.strip(),
            "executed": bool(executed), "reason": reason.strip(), "memo": memo.strip(),
            "record_source": record_source, "execution_authority": False, "broker_fill_verified": False}


def save_action_log(date_str: str, suggested_action: str,
                    executed: int = 0, reason: str = "", memo: str = "") -> bool:
    """기존 호출의 bool 반환 계약을 유지하는 사용자 실행 메모."""
    try:
        date_str = validate_kst_iso_date(date_str, field_name="action log date")
        with db_session(write=True) as con:
            save_action_log_in_transaction(con, date_str, suggested_action, executed, reason, memo)
        return True
    except Exception as e:
        print(f"[database] action_log 저장 실패: {e}")
        return False


def save_external_intelligence_in_transaction(
    con, date_str, source, report_type, raw_text, summary, conflict_flag, regime_snapshot,
):
    """Join the caller's transaction; never commit, collect, infer or call AI."""
    from external_intelligence import MAX_REPORT_CHARS, MAX_CONTEXT_CHARS
    raw_text, summary = str(raw_text or ""), str(summary or "")
    source, report_type = str(source or ""), str(report_type or "")
    regime_snapshot = str(regime_snapshot or "")
    if (not raw_text.strip() or len(raw_text) > MAX_REPORT_CHARS or
            len(summary) > MAX_REPORT_CHARS or len(regime_snapshot) > MAX_CONTEXT_CHARS or
            len(source) > 200 or len(report_type) > 80):
        raise ValueError("외부 자료의 원문과 보관 한도를 확인하세요.")
    date_str = validate_kst_iso_date(date_str, field_name="external intelligence date")
    cursor = con.execute(
        "INSERT INTO external_intelligence "
        "(date,source,report_type,raw_text,claude_summary,conflict_flag,regime_snapshot) VALUES(?,?,?,?,?,?,?)",
        (date_str, source, report_type, raw_text, summary, 1 if conflict_flag else 0, regime_snapshot))
    return cursor.lastrowid


def save_external_intelligence(
    date_str: str,
    source: str,
    report_type: str,
    raw_text: str,
    summary: str,
    conflict_flag: int,
    regime_snapshot: str,
) -> bool:
    """외부 리포트 대조 결과를 하나의 트랜잭션으로 보관한다.

    UI가 성공을 추측하지 않도록 commit 여부를 bool로 반환한다.
    """
    try:
        with db_session(write=True) as con:
            save_external_intelligence_in_transaction(con, date_str, source, report_type, raw_text,
                                                     summary, conflict_flag, regime_snapshot)
        return True
    except Exception as exc:
        print(f"[database] 외부 지성 아카이브 저장 실패: {exc}")
        return False


def save_portfolio_holdings(date_str: str, holdings: list) -> None:
    """
    현재 보유 비중을 portfolio_holdings 테이블에 저장.

    Args:
        date_str : 날짜 문자열
        holdings : [{"ticker": "QLD", "weight_pct": 20.0, "amount_krw": 0, "memo": ""}, ...]
    """
    # (v4.7 Phase3③) 트랜잭션 보호 — 다중 holdings 삽입 중 실패 시 전체 롤백
    con = get_connection()
    try:
        for h in holdings:
            con.execute("""
                INSERT INTO portfolio_holdings (date, ticker, weight_pct, amount_krw, memo)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(date, ticker) DO UPDATE SET
                    weight_pct=excluded.weight_pct,
                    amount_krw=excluded.amount_krw,
                    memo=excluded.memo
            """, (date_str, h["ticker"], h["weight_pct"],
                  h.get("amount_krw", 0), h.get("memo", "")))
        con.commit()
    except Exception as e:
        try: con.rollback()
        except Exception: pass
        print(f"[database] portfolio_holdings 저장 실패: {e}")
    finally:
        con.close()
    

def get_active_ammo_snapshot() -> dict | None:
    """
    ARCHIVED_REFERENCE인 구 Yellow ammo_snapshot을 역사 replay용으로 반환.
    adaptive_growth_v2 수량·상태·주문 권한으로 사용하지 않는다.
    여러 개 있을 경우 가장 최근(id DESC) 1개.
    """
    try:
        con = get_connection()
        cur = con.execute("""
            SELECT id, light, triggered_date, released_date,
                   snap_krw, memo, created_at, updated_at
            FROM ammo_snapshot
            WHERE released_date IS NULL
            ORDER BY id DESC LIMIT 1
        """)
        row = cur.fetchone()
        con.close()
        if row:
            return {
                "id":             row[0],
                "light":          row[1],
                "triggered_date": row[2],
                "released_date":  row[3],
                "snap_krw":       row[4],
                "memo":           row[5] or "",
                "created_at":     row[6],
                "updated_at":     row[7],
            }
    except Exception as e:
        print(f"[database] ammo_snapshot 조회 실패: {e}")
    return None


def save_ammo_snapshot(light: str, triggered_date: str, memo: str = "") -> int | None:
    """
    ARCHIVED_REFERENCE인 구 Yellow ammo_snapshot 저장 (활성 스냅샷 없을 때만).
    신규 v2 딥바이는 save_deep_buy_ammo_cycle을 사용한다.
    이미 활성 스냅샷이 있으면 None 반환.

    Returns:
        새 row id 또는 None
    """
    active = get_active_ammo_snapshot()
    if active:
        return None
    # (v4.7 Phase3③) 트랜잭션 보호 — rollback/finally close 추가
    con = get_connection()
    try:
        cur = con.execute("""
            INSERT INTO ammo_snapshot (light, triggered_date, memo)
            VALUES (?, ?, ?)
        """, (light, triggered_date, memo))
        new_id = cur.lastrowid
        con.commit()
        return new_id
    except Exception as e:
        try: con.rollback()
        except Exception: pass
        print(f"[database] ammo_snapshot 저장 실패: {e}")
        return None
    finally:
        con.close()


def release_ammo_snapshot(released_date: str, reason: str = "") -> bool:
    """
    현재 활성 스냅샷을 해제 (released_date 기록).
    활성 스냅샷 없으면 False.
    """
    active = get_active_ammo_snapshot()
    if not active:
        return False
    # (v4.7 Phase3③) 트랜잭션 보호 — rollback/finally close 추가
    con = get_connection()
    try:
        new_memo = (active["memo"] or "") + f" | [해제] {reason}" if reason else active["memo"]
        con.execute("""
            UPDATE ammo_snapshot
            SET released_date = ?, memo = ?, updated_at = datetime('now','localtime')
            WHERE id = ?
        """, (released_date, new_memo, active["id"]))
        con.commit()
        return True
    except Exception as e:
        try: con.rollback()
        except Exception: pass
        print(f"[database] ammo_snapshot 해제 실패: {e}")
        return False
    finally:
        con.close()


def update_ammo_snapshot_krw(snapshot_id: int, snap_krw: float) -> bool:
    """사용자 수동 입력 — 초기 실탄 총액(KRW) 갱신."""
    # (v4.7 Phase3③) 트랜잭션 보호 — rollback/finally close 추가
    con = get_connection()
    try:
        con.execute("""
            UPDATE ammo_snapshot
            SET snap_krw = ?, updated_at = datetime('now','localtime')
            WHERE id = ?
        """, (snap_krw, snapshot_id))
        con.commit()
        return True
    except Exception as e:
        try: con.rollback()
        except Exception: pass
        print(f"[database] ammo_snapshot KRW 갱신 실패: {e}")
        return False
    finally:
        con.close()


def load_active_deep_buy_ammo_cycle(con=None) -> dict | None:
    """현재 adaptive v2 딥바이 고정 탄약 사이클을 읽는다."""
    own = con is None
    if own:
        con = get_connection()
    try:
        row = con.execute("""
            SELECT cycle_id, policy_version, status, as_of_date,
                   portfolio_revision, cash_reconciliation_date,
                   cash_equiv_usd, defensive_sale_net_usd, initial_ammo_usd,
                   source_plan_id, source_plan_hash, snapshot_hash,
                   evidence_json, approved_at, closed_at, close_reason
            FROM deep_buy_ammo_cycle
            WHERE status='ACTIVE'
            ORDER BY approved_at DESC LIMIT 1
        """).fetchone()
        if not row:
            return None
        events = con.execute("""
            SELECT event_id, event_type, amount_usd, tranche, source_plan_id,
                   source_plan_hash, evidence_json, memo, approved_at
            FROM deep_buy_ammo_event
            WHERE cycle_id=? ORDER BY approved_at, event_id
        """, (row[0],)).fetchall()
        event_rows = []
        for event in events:
            try:
                event_evidence = json.loads(event[6] or "{}")
            except (TypeError, json.JSONDecodeError):
                event_evidence = {}
            event_rows.append({
                "event_id": event[0], "event_type": event[1],
                "amount_usd": float(event[2]), "tranche": event[3],
                "source_plan_id": event[4], "source_plan_hash": event[5],
                "evidence": event_evidence, "memo": event[7] or "",
                "approved_at": event[8],
            })
        try:
            evidence = json.loads(row[12] or "{}")
        except (TypeError, json.JSONDecodeError):
            evidence = {}
        supplemental = sum(
            event["amount_usd"] for event in event_rows
            if event["event_type"] == "SUPPLEMENTAL_AMMO"
        )
        return {
            "schema_version": "deep_buy_ammo_snapshot.v1",
            "cycle_id": row[0], "policy_version": row[1], "status": row[2],
            "as_of_date": row[3], "portfolio_revision": row[4],
            "cash_reconciliation_date": row[5],
            "cash_equiv_usd": float(row[6]),
            "defensive_sale_net_usd": float(row[7]),
            "initial_ammo_usd": float(row[8]),
            "settled_cash_added_separately": False,
            "source_plan_id": row[9], "source_plan_hash": row[10],
            "snapshot_hash": row[11], "evidence": evidence,
            "approved_at": row[13], "closed_at": row[14],
            "close_reason": row[15],
            "tranche_fractions": {"SCOUT": 0.4, "MAIN1": 0.3, "MAIN2": 0.3},
            "supplemental_ammo_usd": round(supplemental, 2),
            "events": event_rows,
        }
    except sqlite3.OperationalError:
        return None
    finally:
        if own:
            con.close()


def save_deep_buy_ammo_cycle(con, snapshot: dict) -> dict:
    """명시적 사용자 승인으로 만든 v2 탄약 스냅샷을 원자 저장한다."""
    from analyzers.deep_buy_ammo import verify_ammo_snapshot

    verification = verify_ammo_snapshot(snapshot)
    if not verification["valid"]:
        raise ValueError(
            "유효하지 않은 딥바이 탄약 스냅샷: "
            + ",".join(verification["reasons"])
        )
    if con.execute(
        "SELECT 1 FROM deep_buy_ammo_cycle WHERE status='ACTIVE' LIMIT 1"
    ).fetchone():
        raise ValueError("이미 활성 딥바이 탄약 사이클이 있습니다.")
    con.execute("""
        INSERT INTO deep_buy_ammo_cycle(
            cycle_id, policy_version, status, as_of_date, portfolio_revision,
            cash_reconciliation_date, cash_equiv_usd, defensive_sale_net_usd,
            initial_ammo_usd, source_plan_id, source_plan_hash, snapshot_hash,
            evidence_json, approved_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (
        snapshot["cycle_id"], snapshot["policy_version"], "ACTIVE",
        snapshot["as_of_date"], snapshot.get("portfolio_revision"),
        snapshot.get("cash_reconciliation_date"), snapshot["cash_equiv_usd"],
        snapshot["defensive_sale_net_usd"], snapshot["initial_ammo_usd"],
        snapshot.get("source_plan_id"), snapshot.get("source_plan_hash"),
        snapshot["snapshot_hash"],
        json.dumps(snapshot.get("evidence") or {}, ensure_ascii=False, sort_keys=True),
        snapshot["approved_at"],
    ))
    return dict(snapshot)


def add_deep_buy_ammo_event(
    con,
    *,
    cycle_id: str,
    event_type: str,
    amount_usd: float,
    tranche: str | None = None,
    source_plan_id: str | None = None,
    source_plan_hash: str | None = None,
    evidence: dict | None = None,
    memo: str | None = None,
) -> dict:
    """보충 탄약 또는 체결된 tranche를 초기 분모와 분리해 기록한다."""
    kind = str(event_type or "").upper()
    if kind not in {"SUPPLEMENTAL_AMMO", "TRANCHE_RECORDED"}:
        raise ValueError("지원하지 않는 딥바이 탄약 이벤트입니다.")
    amount = finite_or_none(amount_usd)
    if amount is None or amount < 0:
        raise ValueError("amount_usd must be a non-negative finite number")
    plan_id = str(source_plan_id or "").strip() or None
    plan_hash = str(source_plan_hash or "").strip() or None
    if bool(plan_id) != bool(plan_hash):
        raise ValueError("source_plan_id와 source_plan_hash는 함께 입력해야 합니다.")
    if not con.execute(
        "SELECT 1 FROM deep_buy_ammo_cycle WHERE cycle_id=? AND status='ACTIVE'",
        (cycle_id,),
    ).fetchone():
        raise ValueError("활성 딥바이 탄약 사이클을 찾을 수 없습니다.")
    event_id = f"ammoevt_{uuid.uuid4().hex[:20]}"
    approved_at = _now_kst()
    con.execute("""
        INSERT INTO deep_buy_ammo_event(
            event_id, cycle_id, event_type, amount_usd, tranche,
            source_plan_id, source_plan_hash, evidence_json, memo, approved_at)
        VALUES(?,?,?,?,?,?,?,?,?,?)
    """, (
        event_id, cycle_id, kind, float(amount),
        str(tranche or "").upper() or None, plan_id, plan_hash,
        json.dumps(evidence or {}, ensure_ascii=False, sort_keys=True),
        str(memo or "").strip() or None, approved_at,
    ))
    return {
        "event_id": event_id, "cycle_id": cycle_id, "event_type": kind,
        "amount_usd": round(float(amount), 2), "tranche": tranche,
        "source_plan_id": plan_id, "source_plan_hash": plan_hash,
        "approved_at": approved_at,
    }


def close_deep_buy_ammo_cycle(
    con, *, cycle_id: str, reason: str, closed_at: str | None = None,
) -> bool:
    """활성 사이클을 완료·취소하되 역사 기록은 보존한다."""
    code = str(reason or "").strip().upper()
    from record_taxonomy import AMMO_CLOSE_REASONS
    if code not in AMMO_CLOSE_REASONS:
        raise ValueError("지원하지 않는 딥바이 사이클 종료 사유입니다.")
    cur = con.execute("""
        UPDATE deep_buy_ammo_cycle
        SET status='CLOSED', closed_at=?, close_reason=?
        WHERE cycle_id=? AND status='ACTIVE'
    """, (closed_at or _now_kst(), code, cycle_id))
    return cur.rowcount == 1


def get_current_factor_position() -> dict:
    """
    factor_position 테이블에서 현재 포지션(AVUV/QUAL)과 최근 스위칭 일자를 반환.
    레코드가 없으면 기본값(AVUV, switched_at=None).
    """
    try:
        con = get_connection()
        cur = con.execute(
            "SELECT position, switched_at, reason, date FROM factor_position "
            "WHERE date<=? ORDER BY date DESC LIMIT 1",
            (kst_today().isoformat(),),
        )
        row = cur.fetchone()
        con.close()
        if row:
            return {
                "position":    row[0],
                "switched_at": row[1],
                "reason":      row[2] or "",
                "last_judged": row[3],
            }
    except Exception as e:
        print(f"[database] factor_position 조회 실패: {e}")
    return {"position": "AVUV", "switched_at": None, "reason": "", "last_judged": None}


def save_factor_position(date_str: str, position: str,
                         switched_at: str | None, reason: str = "") -> None:
    """
    팩터 순환 포지션 판정 결과를 factor_position 테이블에 저장(UPSERT).

    Args:
        date_str    : 판정 일자 (YYYY-MM-DD)
        position    : 'AVUV' or 'QUAL'
        switched_at : 최근 스위칭 일자 (유지일 경우 기존값 유지)
        reason      : 판정 사유
    """
    # (v4.7 Phase3③) 트랜잭션 보호 — rollback/finally close 추가
    con = get_connection()
    try:
        con.execute("""
            INSERT INTO factor_position (date, position, switched_at, reason)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(date) DO UPDATE SET
                position    = excluded.position,
                switched_at = COALESCE(excluded.switched_at, factor_position.switched_at),
                reason      = excluded.reason
        """, (date_str, position, switched_at, reason))
        con.commit()
    except Exception as e:
        try: con.rollback()
        except Exception: pass
        print(f"[database] factor_position 저장 실패: {e}")
    finally:
        con.close()


# ──────────────────────────────────────────────
# v2026.05.01 옵션 D — period_snapshot 마이그레이션 (bubble_z 컬럼)
# ──────────────────────────────────────────────

def migrate_period_snapshot_bubble():
    """
    기존 period_snapshot 테이블에 bubble_z / bubble_tier / bubble_qld_max 컬럼 추가.
    이미 존재하면 무시.
    """
    con = get_connection()
    try:
        for col, sql in [
            ("bubble_z",       "ALTER TABLE period_snapshot ADD COLUMN bubble_z REAL"),
            ("bubble_tier",    "ALTER TABLE period_snapshot ADD COLUMN bubble_tier TEXT"),
            ("bubble_qld_max", "ALTER TABLE period_snapshot ADD COLUMN bubble_qld_max REAL"),
        ]:
            try:
                con.execute(sql)
                print(f"  컬럼 추가: period_snapshot.{col}")
            except Exception:
                pass
        con.commit()
    finally:
        con.close()


# ──────────────────────────────────────────────
# v4.8 Phase 8-⑥ — period_snapshot CRUD
# ──────────────────────────────────────────────

def save_period_snapshot(date_str: str, snap: dict) -> bool:
    """
    4분면 좌표 일별 스냅샷을 period_snapshot 테이블에 저장 (UPSERT).

    Args:
        date_str : 스냅샷 날짜 (YYYY-MM-DD)
        snap     : get_quadrant_snapshot() 반환 dict 또는 동등 구조
                   {growth, inflation, quadrant, vix_weather, vol_strength,
                    credit_state, vix, move, hy, phase_primary,
                    components_growth, components_inflation, n_growth, n_inflation}

    Returns:
        True / False (실패)
    """
    import json as _json
    # N2-a: 발행측 차단 — 좌표 핵심(growth/inflation)이 비유한이면 저장 보류(기존 정상 행 보존).
    # 부수 지표는 비유한 시 NULL 강등(행 자체는 살리되 오염값만 제거 — 자기증식 근원 차단).
    growth = finite_or_none(snap.get("growth"))
    inflation = finite_or_none(snap.get("inflation"))
    if growth is None or inflation is None:
        # 좌표 미산출/비유한 → 저장 보류
        return False

    indicators_used = {
        "growth":    snap.get("components_growth", []),
        "inflation": snap.get("components_inflation", []),
    }

    # v2026.05.01: 거품 Layer 1 결과 추출 (snap에 bubble_layer1 키가 있으면)
    bub = snap.get("bubble_layer1") or {}
    bubble_z       = finite_or_none(bub.get("composite")) if isinstance(bub, dict) else None
    bubble_tier    = bub.get("tier")                      if isinstance(bub, dict) else None
    bubble_qld_max = finite_or_none(bub.get("qld_max"))   if isinstance(bub, dict) else None

    con = get_connection()
    try:
        con.execute("""
            INSERT INTO period_snapshot
              (date, quadrant, growth_score, inflation_score,
               vix_weather, vol_strength, credit_state, phase_primary,
               vix, move, hy, indicators_used, n_growth, n_inflation,
               bubble_z, bubble_tier, bubble_qld_max)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(date) DO UPDATE SET
              quadrant        = excluded.quadrant,
              growth_score    = excluded.growth_score,
              inflation_score = excluded.inflation_score,
              vix_weather     = excluded.vix_weather,
              vol_strength    = excluded.vol_strength,
              credit_state    = excluded.credit_state,
              phase_primary   = excluded.phase_primary,
              vix             = excluded.vix,
              move            = excluded.move,
              hy              = excluded.hy,
              indicators_used = excluded.indicators_used,
              n_growth        = excluded.n_growth,
              n_inflation     = excluded.n_inflation,
              bubble_z        = excluded.bubble_z,
              bubble_tier     = excluded.bubble_tier,
              bubble_qld_max  = excluded.bubble_qld_max
        """, (
            date_str,
            snap.get("quadrant"),
            growth, inflation,
            snap.get("vix_weather"),
            snap.get("vol_strength"),
            snap.get("credit_state"),
            snap.get("phase_primary"),
            finite_or_none(snap.get("vix")),
            finite_or_none(snap.get("move")),
            finite_or_none(snap.get("hy")),
            _json.dumps(indicators_used, ensure_ascii=False),
            snap.get("n_growth"),
            snap.get("n_inflation"),
            bubble_z, bubble_tier, bubble_qld_max,
        ))
        con.commit()
        return True
    except Exception as e:
        try: con.rollback()
        except Exception: pass
        print(f"[database] period_snapshot 저장 실패: {e}")
        return False
    finally:
        con.close()


def load_period_snapshots(start_date: str | None = None,
                           end_date: str | None = None,
                           limit: int | None = None) -> list[dict]:
    """
    period_snapshot 시계열 조회 (v2026.05.01 bubble_z 포함).
    """
    import json as _json
    SQL_SELECT = """
        SELECT date, quadrant, growth_score, inflation_score,
               vix_weather, vol_strength, credit_state, phase_primary,
               vix, move, hy, indicators_used, n_growth, n_inflation,
               bubble_z, bubble_tier, bubble_qld_max
        FROM period_snapshot
    """
    con = get_connection()
    try:
        if start_date and end_date:
            rows = con.execute(
                SQL_SELECT + " WHERE date >= ? AND date <= ? ORDER BY date ASC",
                (start_date, end_date),
            ).fetchall()
        elif limit:
            rows = con.execute(
                SQL_SELECT + " ORDER BY date DESC LIMIT ?",
                (limit,),
            ).fetchall()
            rows = list(reversed(rows))
        else:
            rows = con.execute(SQL_SELECT + " ORDER BY date ASC").fetchall()

        out = []
        for r in rows:
            try:
                ind = _json.loads(r[11]) if r[11] else {}
            except Exception:
                ind = {}
            out.append({
                "date":            r[0],
                "quadrant":        r[1],
                "growth_score":    r[2],
                "inflation_score": r[3],
                "vix_weather":     r[4],
                "vol_strength":    r[5],
                "credit_state":    r[6],
                "phase_primary":   r[7],
                "vix":             r[8],
                "move":            r[9],
                "hy":              r[10],
                "indicators":      ind,
                "n_growth":        r[12],
                "n_inflation":     r[13],
                "bubble_z":        r[14],
                "bubble_tier":     r[15],
                "bubble_qld_max":  r[16],
            })
        return out
    except Exception as e:
        print(f"[database] period_snapshot 조회 실패: {e}")
        return []
    finally:
        con.close()


def get_monthly_bubble_z(months_back: int = 12) -> list[dict]:
    """매월 1일에 가까운 (정식) bubble_z 시계열 반환.
    각 월의 첫 행(=가장 이른 날짜) 기준으로 정식 시점 정의."""
    con = get_connection()
    try:
        rows = con.execute("""
            SELECT date, bubble_z, bubble_tier, bubble_qld_max
            FROM period_snapshot
            WHERE bubble_z IS NOT NULL
            ORDER BY date ASC
        """).fetchall()
    except Exception:
        rows = []
    finally:
        con.close()

    monthly = {}
    for d, bz, bt, bq in rows:
        ym = d[:7]
        # 매월 첫 행만 — "정식 갱신 시점"
        if ym not in monthly:
            monthly[ym] = {"date": d, "bubble_z": bz, "tier": bt, "qld_max": bq}
    sorted_keys = sorted(monthly.keys())
    if len(sorted_keys) > months_back:
        sorted_keys = sorted_keys[-months_back:]
    return [{"month": k, **monthly[k]} for k in sorted_keys]


def get_latest_period_snapshot() -> dict | None:
    """가장 최근 1건"""
    rows = load_period_snapshots(limit=1)
    return rows[0] if rows else None


def get_period_snapshot_at(date_str: str) -> dict | None:
    """
    Phase 8-⑦ 회고 모드 — 특정 날짜의 4분면 스냅샷 조회.

    Args:
        date_str : 'YYYY-MM-DD'

    Returns:
        load_period_snapshots와 동일 dict 또는 None (해당 날짜 없음)
    """
    rows = load_period_snapshots(start_date=date_str, end_date=date_str)
    return rows[0] if rows else None


def load_regime_at(date_str: str) -> dict | None:
    """
    Phase 8-⑦ 회고 모드 — 특정 날짜의 regime_log 결과 dict 형태로 복원.

    실시간 run_regime() 호출과 동등한 dict 구조를 반환하여
    "그날 시스템이 어떤 판정을 했는가"를 회고적으로 조회.

    Args:
        date_str : 'YYYY-MM-DD'

    Returns:
        {date, priority, label, active_rule, qqq_mdd, vix, vix_weather,
         move, hy_spread, sahm, action_items, gear_state, ...} 또는 None
    """
    import json as _json
    con = get_connection()
    try:
        row = con.execute("""
            SELECT date, priority, label, active_rule,
                   qqq_mdd, vix, vix_ma5, vix_weather,
                   move, hy_spread, ig_spread, sahm, real_rate,
                   t10y2y, tnx, skew, pc_equity,
                   fear_greed, usdkrw_zscore,
                   qqq_sma20_status, qqq_sma60_status,
                   macro_light, gear_state, action_items
            FROM regime_log
            WHERE date=? LIMIT 1
        """, (date_str,)).fetchone()
        con.close()
    except Exception as e:
        print(f"[database] load_regime_at 오류: {e}")
        try: con.close()
        except Exception: pass
        return None

    if not row:
        return None

    try:
        ai = _json.loads(row[23]) if row[23] else []
    except Exception:
        ai = []

    return {
        "date":             row[0],
        "priority":         row[1],
        "label":            row[2],
        "active_rule":      row[3],
        "qqq_mdd":          row[4],
        "vix":              row[5],
        "vix_ma5":          row[6],
        "vix_weather":      row[7],
        "move":             row[8],
        "hy_spread":        row[9],
        "ig_spread":        row[10],
        "sahm":             row[11],
        "real_rate":        row[12],
        "t10y2y":           row[13],
        "tnx":              row[14],
        "skew":             row[15],
        "pc_equity":        row[16],
        "fear_greed":       row[17],
        "usdkrw_zscore":    row[18],
        "qqq_sma20_status": row[19],
        "qqq_sma60_status": row[20],
        "macro_light":      row[21],
        "gear_state":       row[22],
        "action_items":     ai,
        "_replay":          True,    # 회고 모드 표식
    }


def list_regime_dates(start_date: str | None = None,
                       end_date: str | None = None) -> list[str]:
    """regime_log에 저장된 날짜 리스트 (회고 datepicker 옵션 채움용)"""
    con = get_connection()
    try:
        if start_date and end_date:
            rows = con.execute(
                "SELECT date FROM regime_log WHERE date >= ? AND date <= ? "
                "ORDER BY date DESC",
                (start_date, end_date),
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT date FROM regime_log ORDER BY date DESC"
            ).fetchall()
        return [r[0] for r in rows]
    except Exception:
        return []
    finally:
        con.close()


def migrate_portfolio_etf():
    """
    portfolio_etf 테이블에 mdd_52w 컬럼을 추가한다.
    이미 존재하면 무시.
    """
    con = get_connection()
    try:
        con.execute("ALTER TABLE portfolio_etf ADD COLUMN mdd_52w REAL")
        print("  컬럼 추가: mdd_52w REAL")
    except Exception:
        pass
    con.commit()
    con.close()


def migrate_indexes():
    """
    v2026.05.30 Phase 14-⑦ — 조회 인덱스 생성 (멱등, IF NOT EXISTS).
    자주 쓰는 (keyword,date)/(ticker,date)/(date) 조회를 빠르게 해
    G드라이브 DB 의 lock 점유 시간을 줄인다.
    """
    con = get_connection()
    try:
        con.executescript("""
            CREATE INDEX IF NOT EXISTS idx_market_indicators_keyword_date
                ON market_indicators(keyword, date);
            CREATE INDEX IF NOT EXISTS idx_portfolio_etf_ticker_date
                ON portfolio_etf(ticker, date);
            CREATE INDEX IF NOT EXISTS idx_regime_log_date
                ON regime_log(date);
        """)
        con.commit()
    except Exception as e:
        print(f"[database] migrate_indexes 실패: {e}")
    finally:
        con.close()

def get_anthropic_key() -> str | None:
    """secrets.json에서 Anthropic API 키를 읽어 반환."""
    try:
        secrets_path = os.path.join(database_directory(), "secrets.json")
        if os.path.exists(secrets_path):
            import json
            with open(secrets_path, encoding="utf-8") as f:
                s = json.load(f)
            return s.get("ANTHROPIC_API_KEY") or None
    except Exception:
        return None 

def get_gemini_key() -> str | None:
    """secrets.json에서 Gemini API 키를 읽어 반환."""
    try:
        secrets_path = os.path.join(database_directory(), "secrets.json")
        if os.path.exists(secrets_path):
            import json
            with open(secrets_path, encoding="utf-8") as f:
                s = json.load(f)
            return s.get("GEMINI_API_KEY") or None
    except Exception:
        return None


def get_openai_key() -> str | None:
    """secrets.json에서 OpenAI API 키를 읽어 반환 (v2026.07.12 — ChatGPT)."""
    try:
        secrets_path = os.path.join(database_directory(), "secrets.json")
        if os.path.exists(secrets_path):
            import json
            with open(secrets_path, encoding="utf-8") as f:
                s = json.load(f)
            return s.get("OPENAI_API_KEY") or None
    except Exception:
        return None


def get_fred_key() -> str | None:
    """secrets.json에서 FRED API 키를 읽어 반환."""
    try:
        secrets_path = os.path.join(database_directory(), "secrets.json")
        if os.path.exists(secrets_path):
            import json
            with open(secrets_path, encoding="utf-8") as f:
                s = json.load(f)
            return s.get("FRED_API_KEY") or None
    except Exception:
        return None


def migrate_regime_log():
    """regime_log에 v4.0 신규 컬럼 추가"""
    con = get_connection()
    for col in ["gear_state TEXT", "vix_weather TEXT"]:
        try:
            con.execute(f"ALTER TABLE regime_log ADD COLUMN {col}")
        except Exception:
            pass
    con.commit()
    con.close()  

def get_active_tickers() -> list:
    """trades 기반으로 현재 순보유량 > 0인 티커 반환 (CASH 제외)."""
    try:
        con = get_connection()
        cur = con.execute("""
            SELECT ticker FROM trades
            WHERE ticker != 'CASH' AND date <= ?
            GROUP BY ticker
            HAVING SUM(CASE WHEN action='BUY' THEN quantity ELSE -quantity END) > 0.0001
        """, (kst_today().isoformat(),))
        tickers = [row[0] for row in cur.fetchall()]
        con.close()
        return tickers
    except Exception as e:
        print(f"❌ 보유 종목 조회 실패: {e}")
        return []    
    
def delete_trade(row_id: int) -> bool:
    """매매 기록 삭제 (rowid 기반) + 연쇄 삭제.

    S4: db_session(write=True) — 예외 시 자동 rollback/close. 없는 row → False.
    F: trade_group_id 있으면 **그룹 전체** 원자 삭제. 레거시(group 없음)는 유일한 짝
    자동현금만 삭제하고, **후보가 여러 개면 모호 → 자동현금 삭제 금지**(임의 추정 금지).
    """
    try:
        with db_session(write=True) as con:
            row = con.execute(
                "SELECT date, ticker, amount_krw, trade_group_id, leg_type "
                "FROM trades WHERE rowid = ?",
                (row_id,)).fetchone()
            if not row:
                return False                       # 없는 row
            target_date, target_ticker, target_amount, group_id, leg_type = row
            if leg_type in {"RECONCILIATION", "RECONCILIATION_EXTERNAL"}:
                print("[database] 잔고대사 조정행 직접 삭제 거부 — 새 브로커 대사로 정정")
                return False

            if group_id:
                if leg_type == "EXTERNAL_CASH":
                    linked_asset = con.execute(
                        "SELECT 1 FROM trades "
                        "WHERE trade_group_id=? AND leg_type='ASSET' LIMIT 1",
                        (group_id,),
                    ).fetchone()
                    if linked_asset:
                        print(
                            "[database] 연결 외부입금 leg 직접 삭제 거부 — "
                            "짝 ASSET 거래에서 그룹 전체를 정정하세요")
                        return False
                con.execute("DELETE FROM trades WHERE trade_group_id = ?", (group_id,))
            else:
                if target_ticker != 'CASH':
                    cands = con.execute("""
                        SELECT rowid FROM trades
                        WHERE date = ? AND amount_krw = ? AND ticker = 'CASH'
                          AND memo LIKE '%[자동현금동기화]%'
                    """, (target_date, target_amount)).fetchall()
                    if len(cands) == 1:
                        con.execute("DELETE FROM trades WHERE rowid = ?", (cands[0][0],))
                    elif len(cands) > 1:
                        print(f"[database] 레거시 현금 후보 {len(cands)}건 모호 — "
                              f"자동현금 미삭제(자산만 삭제, 현금은 수동 정리)")
                con.execute("DELETE FROM trades WHERE rowid = ?", (row_id,))

            mark_portfolio_snapshot_dirty(con=con)   # 같은 트랜잭션(롤백 동반)
        return True
    except Exception as e:
        print(f"[database] 매매 기록 삭제 실패: {e}")
        return False


def update_trade(row_id: int, date_str: str, action: str, ticker: str,
                 quantity: float, price: float, amount_krw: float, memo: str) -> bool:
    """매매 기록 수정 (메모 포함).

    S4: db_session(write=True) — 예외 시 자동 rollback/close. 없는 row → False.
    입력 검증(action·수량·가격·금액) 통과 후에만 변경. 그룹 ASSET은 정확히 한
    AUTO_CASH와 선택적인 한 EXTERNAL_CASH가 있어야 하며, 세 leg를 한 transaction에서
    함께 갱신한다. 모호한 그룹은 일부만 수정하지 않고 거부한다.
    """
    action = (action or "").upper()
    ticker_key = str(ticker or "").strip().upper()
    if action not in ("BUY", "SELL"):
        print(f"[database] update_trade 거부 — 잘못된 action: {action}")
        return False
    if not ticker_key:
        print("[database] update_trade 거부 — 빈 ticker")
        return False
    try:
        date_str = validate_kst_iso_date(date_str, field_name="trade date")
    except ValueError as exc:
        print(f"[database] update_trade 거부 — {exc}")
        return False
    try:
        q = float(quantity); p = float(price); a = float(amount_krw)
    except (TypeError, ValueError):
        print("[database] update_trade 거부 — 숫자 변환 실패")
        return False
    if not (math.isfinite(q) and q > 0) or not (math.isfinite(p) and p > 0) \
            or not (math.isfinite(a) and a >= 0):
        print(f"[database] update_trade 거부 — 비정상 수치(q={q},p={p},a={a})")
        return False
    try:
        with db_session(write=True) as con:
            row = con.execute(
                "SELECT trade_group_id, leg_type, action, quantity, price, ticker "
                "FROM trades WHERE rowid = ?",
                (row_id,)).fetchone()
            if not row:
                return False                       # 없는 row
            group_id, leg_type, old_action, old_quantity, old_price, old_ticker = row
            if leg_type in {"RECONCILIATION", "RECONCILIATION_EXTERNAL"}:
                print("[database] 잔고대사 조정행 직접 수정 거부 — 새 브로커 대사로 정정")
                return False
            old_ticker_key = str(old_ticker or "").strip().upper()
            if leg_type in {"AUTO_CASH", "EXTERNAL_CASH"} or (
                old_ticker_key == "CASH" and leg_type != "ASSET"
            ):
                if ticker_key != "CASH" or not math.isclose(
                    p, 1.0, rel_tol=0.0, abs_tol=1e-12
                ):
                    print(
                        "[database] 현금 거래 수정 거부 — ticker=CASH, price=1.0 필요")
                    return False
            if leg_type == "DIVIDEND" and action != "BUY":
                print("[database] 배당 현금 leg는 BUY로만 수정할 수 있습니다")
                return False

            group_rows = []
            if group_id:
                group_rows = con.execute(
                    "SELECT rowid, leg_type, action, ticker, quantity, price, amount_krw "
                    "FROM trades WHERE trade_group_id=? ORDER BY rowid",
                    (group_id,),
                ).fetchall()
                if leg_type not in {
                    "ASSET", "AUTO_CASH", "EXTERNAL_CASH",
                    "RECONCILIATION", "RECONCILIATION_EXTERNAL",
                }:
                    print(
                        "[database] 거래 그룹 leg_type 누락·비표준 — "
                        "부분 수정 방지를 위해 거부")
                    return False
                if leg_type in {"AUTO_CASH", "EXTERNAL_CASH"}:
                    linked_assets = [r for r in group_rows if r[1] == "ASSET"]
                    if linked_assets or len(group_rows) != 1:
                        print(
                            "[database] 연결 현금 leg 직접 수정 거부 — "
                            "짝 ASSET 거래를 수정하세요")
                        return False

            auto_cash_row = None
            external_cash_row = None
            if group_id and leg_type == "ASSET":
                assets = [r for r in group_rows if r[1] == "ASSET"]
                auto_cash = [r for r in group_rows if r[1] == "AUTO_CASH"]
                external_cash = [r for r in group_rows if r[1] == "EXTERNAL_CASH"]
                if (
                    len(assets) != 1
                    or int(assets[0][0]) != int(row_id)
                    or len(auto_cash) != 1
                    or len(external_cash) > 1
                    or len(group_rows) != 2 + len(external_cash)
                ):
                    print(
                        "[database] 거래 그룹 cardinality 불일치 — "
                        "ASSET/AUTO_CASH/EXTERNAL_CASH 원자 수정 거부")
                    return False
                auto_cash_row = auto_cash[0]
                external_cash_row = external_cash[0] if external_cash else None
                expected_old_cash_action = (
                    "SELL" if str(old_action).upper() == "BUY" else "BUY")
                if (
                    str(auto_cash_row[3] or "").upper() != "CASH"
                    or str(auto_cash_row[2] or "").upper() != expected_old_cash_action
                    or finite_or_none(auto_cash_row[4]) is None
                    or float(auto_cash_row[4]) <= 0
                    or not math.isclose(
                        float(auto_cash_row[5] or 0.0),
                        1.0, rel_tol=0.0, abs_tol=1e-12)
                ):
                    print("[database] AUTO_CASH 경제 방향 불일치 — 거래 수정 거부")
                    return False
                if external_cash_row:
                    auto_qty = finite_or_none(auto_cash_row[4])
                    ext_qty = finite_or_none(external_cash_row[4])
                    if (
                        str(old_action).upper() != "BUY"
                        or str(external_cash_row[2] or "").upper() != "BUY"
                        or str(external_cash_row[3] or "").upper() != "CASH"
                        or not math.isclose(
                            float(external_cash_row[5] or 0.0),
                            1.0, rel_tol=0.0, abs_tol=1e-12)
                        or auto_qty is None
                        or ext_qty is None
                        or not math.isclose(
                            auto_qty, ext_qty, rel_tol=0.0, abs_tol=1e-8)
                    ):
                        print("[database] 신규입금 3-leg 경제 불일치 — 거래 수정 거부")
                        return False
                    if action != "BUY":
                        print(
                            "[database] 신규입금 3-leg의 BUY→SELL 수정 거부 — "
                            "입금 사실을 보존한 채 기존 그룹을 삭제·재생성하세요")
                        return False

            if (
                leg_type == "ASSET"
                or (leg_type is None and str(old_ticker or "").upper() != "CASH")
            ) and ticker_key == "CASH":
                print("[database] ASSET 거래를 CASH 티커로 수정할 수 없습니다")
                return False

            con.execute("""
                UPDATE trades
                SET date=?, action=?, ticker=?, quantity=?, price=?, amount_krw=?, memo=?
                WHERE rowid = ?
            """, (date_str, action, ticker_key, q, p, a, memo, row_id))

            # ASSET + AUTO_CASH [+ EXTERNAL_CASH]를 같은 경제 사건으로 갱신한다.
            if auto_cash_row is not None:
                old_gross = float(old_quantity or 0.0) * float(old_price or 0.0)
                old_cash_quantity = float(auto_cash_row[4] or 0.0)
                implied_fee = max(
                    0.0,
                    old_cash_quantity - old_gross
                    if str(old_action).upper() == "BUY"
                    else old_gross - old_cash_quantity,
                )
                gross = q * p
                cash_action = "SELL" if action == "BUY" else "BUY"
                cash_quantity = (
                    gross + implied_fee if action == "BUY"
                    else max(0.0, gross - implied_fee)
                )
                if cash_quantity <= 0:
                    # ASSET UPDATE가 이미 실행된 뒤이므로 정상 return하면
                    # db_session이 부분 변경을 commit한다. 예외로 transaction 전체를
                    # rollback해 ASSET/AUTO_CASH 경제 사건의 원자성을 보존한다.
                    raise ValueError(
                        "거래 수정 거부 — 수수료 차감 후 현금 leg가 양수가 아님")
                old_cash_amount = finite_or_none(auto_cash_row[6])
                implied_fx = (
                    float(old_cash_amount) / old_cash_quantity
                    if old_cash_amount is not None and old_cash_quantity > 0 else None
                )
                cash_amount_krw = (
                    cash_quantity * implied_fx if implied_fx is not None else a
                )
                con.execute("""
                    UPDATE trades SET date=?, action=?, quantity=?, amount_krw=?
                    WHERE rowid=?
                """, (
                    date_str, cash_action, cash_quantity, cash_amount_krw,
                    int(auto_cash_row[0]),
                ))
                if external_cash_row is not None:
                    con.execute("""
                        UPDATE trades
                        SET date=?, action='BUY', ticker='CASH', quantity=?, price=1.0,
                            amount_krw=?, memo=?
                        WHERE rowid=?
                    """, (
                        date_str, cash_quantity, cash_amount_krw,
                        f"[현금]입금 | 신규투자 자동생성 ({ticker_key} {q:g}주)",
                        int(external_cash_row[0]),
                    ))

            mark_portfolio_snapshot_dirty(con=con)
        return True
    except Exception as e:
        print(f"[database] 매매 기록 수정 실패: {e}")
        return False

# (v4.7 Phase3②) 중복 import (sqlite3) 및 자기 모듈 self-import 제거.


# ──────────────────────────────────────────────
# v2026.05.01 Phase 10-B — portfolio_daily_state CRUD
# ──────────────────────────────────────────────

_DAILY_STATE_INSERT = """
    INSERT INTO portfolio_daily_state (
        date, ticker, shares, avg_cost_usd, current_price,
        market_value_usd, weight_pct, target_weight_pct, drift_pct,
        pnl_pct, pnl_usd, daily_ret_pct, peak_price_252d, mdd_from_peak,
        is_satellite, source
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(date, ticker) DO UPDATE SET
        shares=excluded.shares, avg_cost_usd=excluded.avg_cost_usd,
        current_price=excluded.current_price, market_value_usd=excluded.market_value_usd,
        weight_pct=excluded.weight_pct, target_weight_pct=excluded.target_weight_pct,
        drift_pct=excluded.drift_pct, pnl_pct=excluded.pnl_pct, pnl_usd=excluded.pnl_usd,
        daily_ret_pct=excluded.daily_ret_pct, peak_price_252d=excluded.peak_price_252d,
        mdd_from_peak=excluded.mdd_from_peak, is_satellite=excluded.is_satellite,
        source=excluded.source
"""


def _daily_state_params(date_str: str, r: dict) -> tuple:
    return (date_str, r["ticker"], r.get("shares"), r.get("avg_cost_usd"),
            r.get("current_price"), r.get("market_value_usd"),
            r.get("weight_pct"), r.get("target_weight_pct"), r.get("drift_pct"),
            r.get("pnl_pct"), r.get("pnl_usd"), r.get("daily_ret_pct"),
            r.get("peak_price_252d"), r.get("mdd_from_peak"),
            r.get("is_satellite", 0), r.get("source", "auto"))


def save_portfolio_daily_state(date_str: str, rows: list[dict]) -> int:
    """portfolio_daily_state 일괄 UPSERT (레거시 — 스케줄러는 publish_portfolio_snapshot 사용)."""
    if not rows:
        return 0
    con = get_connection()
    try:
        for r in rows:
            con.execute(_DAILY_STATE_INSERT, _daily_state_params(date_str, r))
        con.commit()
        return len(rows)
    except Exception as e:
        try: con.rollback()
        except Exception: pass
        print(f"[database] portfolio_daily_state 저장 실패: {e}")
        return 0
    finally:
        con.close()


# ══════════════════════════════════════════════════════════════════
# Phase A — 포트폴리오 권위 스냅샷 발행 모델 (v2026.06.17)
#   "계산 성공 ≠ 권위 발행 성공." complete 만 기존 데이터를 덮고, partial/failed 는
#   시도만 기록 → 09시 정상 데이터가 15시 부분실패로 훼손되지 않는다.
# ══════════════════════════════════════════════════════════════════

def migrate_portfolio_snapshot_meta():
    """portfolio_snapshot_meta 테이블 생성 (멱등 — init_db 에서 호출)."""
    con = get_connection()
    try:
        con.execute("""
            CREATE TABLE IF NOT EXISTS portfolio_snapshot_meta (
                date                TEXT PRIMARY KEY,
                status              TEXT NOT NULL,          -- complete/partial/failed
                published_at        TEXT,                   -- 마지막 complete 발행 시각
                published_row_count INTEGER NOT NULL DEFAULT 0,
                last_attempt_at     TEXT NOT NULL,
                missing_tickers     TEXT NOT NULL DEFAULT '[]',
                error               TEXT,
                dirty_since         TEXT,                   -- 발행 후 거래 변경 시각
                source              TEXT NOT NULL DEFAULT 'collect_all'
            )
        """)
        con.commit()
    finally:
        con.close()


# ──────────────────────────────────────────────
# E-2 마이그레이션 — price_asof + trades revision (CAS)
# (광범위 except:pass 금지 — 컬럼/트리거 존재 확인 후 추가, 적용 후 검증)
# ──────────────────────────────────────────────

def _has_column(con, table: str, col: str) -> bool:
    return any(r[1] == col for r in con.execute(f"PRAGMA table_info({table})").fetchall())


def _has_trigger(con, name: str) -> bool:
    return con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='trigger' AND name=?", (name,)
    ).fetchone() is not None


def migrate_price_asof():
    """portfolio_etf.price_asof (실제 마지막 유효 종가일) + snapshot_meta 에
    price_asof / source_revision 컬럼 추가. 구행은 NULL 유지(검증 미완료 — 위장 금지)."""
    con = get_connection()
    try:
        if not _has_column(con, "portfolio_etf", "price_asof"):
            con.execute("ALTER TABLE portfolio_etf ADD COLUMN price_asof TEXT")
            print("  컬럼 추가: portfolio_etf.price_asof TEXT")
        if not _has_column(con, "portfolio_snapshot_meta", "price_asof"):
            con.execute("ALTER TABLE portfolio_snapshot_meta ADD COLUMN price_asof TEXT")
            print("  컬럼 추가: portfolio_snapshot_meta.price_asof TEXT")
        if not _has_column(con, "portfolio_snapshot_meta", "source_revision"):
            con.execute("ALTER TABLE portfolio_snapshot_meta ADD COLUMN source_revision INTEGER")
            print("  컬럼 추가: portfolio_snapshot_meta.source_revision INTEGER")
        con.commit()
        # 적용 검증
        assert _has_column(con, "portfolio_etf", "price_asof")
        assert _has_column(con, "portfolio_snapshot_meta", "price_asof")
        assert _has_column(con, "portfolio_snapshot_meta", "source_revision")
    finally:
        con.close()


def migrate_trades_revision():
    """trades 변경(INSERT/UPDATE/DELETE)마다 증가하는 단일행 revision + 트리거.
    앱 밖 SQL 변경도 즉시 포착(권위 dirty 의 진실). 멀티 PC 는 운영정책(단일 writer)."""
    con = get_connection()
    try:
        con.execute("""
            CREATE TABLE IF NOT EXISTS trades_revision (
                id  INTEGER PRIMARY KEY CHECK (id = 1),
                rev INTEGER NOT NULL DEFAULT 0
            )
        """)
        con.execute("INSERT OR IGNORE INTO trades_revision(id, rev) VALUES (1, 0)")
        for op in ("INSERT", "UPDATE", "DELETE"):
            name = f"trades_rev_{op.lower()}"
            if not _has_trigger(con, name):
                con.execute(f"""
                    CREATE TRIGGER {name} AFTER {op} ON trades
                    BEGIN
                        UPDATE trades_revision SET rev = rev + 1 WHERE id = 1;
                    END
                """)
                print(f"  트리거 추가: {name}")
        con.commit()
        # 적용 검증
        assert con.execute("SELECT rev FROM trades_revision WHERE id=1").fetchone() is not None
        for op in ("insert", "update", "delete"):
            assert _has_trigger(con, f"trades_rev_{op}"), f"트리거 누락: trades_rev_{op}"
    finally:
        con.close()


def migrate_trades_grouping():
    """F: trades 에 trade_group_id / leg_type 추가. 한 매매(주식+자동현금)를 한 그룹으로
    원자 생성·수정·삭제. 구행은 NULL(레거시) — 하위호환 폴백 유지."""
    con = get_connection()
    try:
        if not _has_column(con, "trades", "trade_group_id"):
            con.execute("ALTER TABLE trades ADD COLUMN trade_group_id TEXT")
            print("  컬럼 추가: trades.trade_group_id TEXT")
        if not _has_column(con, "trades", "leg_type"):
            # ASSET / AUTO_CASH / EXTERNAL_CASH
            con.execute("ALTER TABLE trades ADD COLUMN leg_type TEXT")
            print("  컬럼 추가: trades.leg_type TEXT")
        con.commit()
        assert _has_column(con, "trades", "trade_group_id")
        assert _has_column(con, "trades", "leg_type")
    finally:
        con.close()


def migrate_ledger_exception():
    """S3: 승인형 over_sell 예외 테이블. 과거 보정 orphan SELL 을 명시 승인하면
    보유 스냅샷에서 비치명 처리, 미승인/신규 over_sell 은 partial 차단."""
    con = get_connection()
    try:
        con.execute("""
            CREATE TABLE IF NOT EXISTS ledger_exception (
                trade_id    INTEGER NOT NULL,
                reason      TEXT NOT NULL,
                approved_at TEXT,
                note        TEXT,
                PRIMARY KEY (trade_id, reason)
            )
        """)
        con.commit()
        assert _has_column(con, "ledger_exception", "trade_id")
    finally:
        con.close()


def migrate_position_checkpoint():
    """T3: 보유 기준점(증권사 보정). zero(qty=0) → over_sell 오염 종료,
    opening(qty>0, cost_krw) → 시작 로트 주입(누락 매수 복원 효과)."""
    con = get_connection()
    try:
        con.execute("""
            CREATE TABLE IF NOT EXISTS position_checkpoint (
                ticker      TEXT NOT NULL,
                as_of_date  TEXT NOT NULL,
                quantity    REAL NOT NULL,
                cost_krw    REAL,
                source      TEXT,
                note        TEXT,
                created_at  TEXT DEFAULT (datetime('now')),
                PRIMARY KEY (ticker, as_of_date)
            )
        """)
        # P2: 보유(USD 평단) 교정도 함께 — build_positions 시작 로트 원가
        if not _has_column(con, "position_checkpoint", "cost_usd"):
            con.execute("ALTER TABLE position_checkpoint ADD COLUMN cost_usd REAL")
            print("  컬럼 추가: position_checkpoint.cost_usd REAL")
        con.commit()
        assert _has_column(con, "position_checkpoint", "ticker")
        assert _has_column(con, "position_checkpoint", "cost_usd")
    finally:
        con.close()


def get_approved_oversell_trade_ids(con=None) -> set:
    """승인된 over_sell 거래 id 집합. ledger_exception(reason='over_sell')."""
    own = con is None
    if own:
        con = get_connection()
    try:
        return {r[0] for r in con.execute(
            "SELECT trade_id FROM ledger_exception WHERE reason='over_sell'").fetchall()}
    except Exception:
        return set()
    finally:
        if own:
            con.close()


def approve_ledger_exception(trade_id: int, reason: str, note: str = "") -> bool:
    """예외 1건 승인 기록(멱등). approve_oversell.py 가 사용."""
    try:
        with db_session(write=True) as con:
            con.execute(
                "INSERT OR IGNORE INTO ledger_exception(trade_id,reason,approved_at,note) "
                "VALUES(?,?,?,?)", (trade_id, reason, _now_kst(), note))
        return True
    except Exception as e:
        print(f"[database] approve_ledger_exception 실패: {e}")
        return False


def validated_trade_legs(legs):
    """Validate a complete economic event without writing or allocating IDs."""
    if not legs:
        raise ValueError("trade group must contain at least one leg")
    allowed = {
        "ASSET", "AUTO_CASH", "EXTERNAL_CASH",
        "RECONCILIATION", "RECONCILIATION_EXTERNAL",
    }
    normalized: list[dict] = []
    for leg in legs:
        lg = dict(leg)
        lg["date"] = validate_kst_iso_date(
            lg.get("date"), field_name="trade date")
        lg["leg_type"] = str(lg.get("leg_type") or "").strip().upper()
        lg["action"] = str(lg.get("action") or "").strip().upper()
        lg["ticker"] = str(lg.get("ticker") or "").strip().upper()
        if lg["leg_type"] not in allowed:
            raise ValueError(f"unsupported trade leg type: {lg['leg_type']}")
        if lg["action"] not in {"BUY", "SELL"}:
            raise ValueError(f"unsupported trade action: {lg['action']}")
        if not lg["ticker"]:
            raise ValueError("trade ticker must not be empty")
        quantity = finite_or_none(lg.get("quantity"))
        price = finite_or_none(lg.get("price"))
        if quantity is None or quantity <= 0:
            raise ValueError("trade quantity must be finite and positive")
        if price is None or price <= 0:
            raise ValueError("trade price must be finite and positive")
        amount_raw = lg.get("amount_krw")
        amount_krw = (
            None if amount_raw is None else finite_or_none(amount_raw)
        )
        if amount_raw is not None and (amount_krw is None or amount_krw < 0):
            raise ValueError(
                "trade amount_krw must be finite and non-negative")
        lg["quantity"] = float(quantity)
        lg["price"] = float(price)
        lg["amount_krw"] = (
            None if amount_krw is None else float(amount_krw)
        )
        if lg["leg_type"] != "ASSET" and (
            lg["ticker"] != "CASH"
            or not math.isclose(
                lg["price"], 1.0, rel_tol=0.0, abs_tol=1e-12)
        ):
            raise ValueError(
                "cash event leg requires ticker=CASH and price=1.0")
        normalized.append(lg)

    if len({lg["date"] for lg in normalized}) != 1:
        raise ValueError("all trade group legs must share one date")
    by_type = {
        kind: [lg for lg in normalized if lg["leg_type"] == kind]
        for kind in allowed
    }
    if by_type["ASSET"]:
        ext_count = len(by_type["EXTERNAL_CASH"])
        if (
            len(by_type["ASSET"]) != 1
            or len(by_type["AUTO_CASH"]) != 1
            or ext_count > 1
            or len(normalized) != 2 + ext_count
        ):
            raise ValueError(
                "asset trade group requires exactly one ASSET, one AUTO_CASH, "
                "and at most one EXTERNAL_CASH leg")
        asset = by_type["ASSET"][0]
        auto_cash = by_type["AUTO_CASH"][0]
        expected_cash_action = "SELL" if asset["action"] == "BUY" else "BUY"
        if str(asset.get("ticker") or "").upper() == "CASH":
            raise ValueError("ASSET leg cannot use CASH ticker")
        if (str(auto_cash.get("ticker") or "").upper() != "CASH"
                or auto_cash["action"] != expected_cash_action):
            raise ValueError("AUTO_CASH leg does not offset the ASSET leg")
        if ext_count:
            external = by_type["EXTERNAL_CASH"][0]
            if asset["action"] != "BUY":
                raise ValueError("EXTERNAL_CASH can fund only an ASSET BUY")
            if (str(external.get("ticker") or "").upper() != "CASH"
                    or external["action"] != "BUY"):
                raise ValueError("new-deposit EXTERNAL_CASH must be a CASH BUY")
            auto_qty = finite_or_none(auto_cash.get("quantity"))
            ext_qty = finite_or_none(external.get("quantity"))
            if (auto_qty is None or ext_qty is None
                    or not math.isclose(auto_qty, ext_qty, rel_tol=0.0, abs_tol=1e-8)):
                raise ValueError(
                    "new-deposit EXTERNAL_CASH must equal the AUTO_CASH funding leg")
    elif len(normalized) != 1 or normalized[0]["leg_type"] not in {
        "EXTERNAL_CASH", "RECONCILIATION", "RECONCILIATION_EXTERNAL",
    }:
        raise ValueError("standalone trade group must contain one cash event leg")

    return normalized


def create_trade_group(con, legs: list[dict]) -> str:
    """한 매매를 구성하는 leg 들(자산 + 자동현금 [+ 신규입금])을 **같은 group_id** 로
    원자 저장. 3-leg(자산+자동현금+외부입금)도 지원. **commit 안 함**(호출부가
    mark_portfolio_snapshot_dirty + commit). 반환: group_id.

    legs[i]: {date, ticker, action, quantity, price, amount_krw, memo, leg_type}
             leg_type ∈ {ASSET, AUTO_CASH, EXTERNAL_CASH, RECONCILIATION,
                         RECONCILIATION_EXTERNAL}.
    """
    normalized = validated_trade_legs(legs)
    group_id = uuid.uuid4().hex
    for lg in normalized:
        con.execute(
            "INSERT INTO trades (date, ticker, action, quantity, price, amount_krw, "
            "memo, trade_group_id, leg_type) VALUES (?,?,?,?,?,?,?,?,?)",
            (lg["date"], lg["ticker"], lg["action"], lg.get("quantity"),
             lg.get("price"), lg.get("amount_krw"), lg.get("memo", ""),
             group_id, lg.get("leg_type")))
    return group_id


def reconcile_cash_ledger_balance(
    as_of_date: str,
    *,
    target_cash_usd: float,
    fx_rate: float,
    memo: str = "",
) -> dict:
    """CASH 원장을 목표 잔고에 원자적으로 맞추는 감사 조정.

    쓰기 잠금을 얻은 뒤 현재 잔고를 다시 읽고 차액을 계산한다. 화면 캐시나 다른
    탭이 먼저 읽은 잔고를 기준으로 델타를 만들지 않으므로 동시 입력에도 목표값을
    초과·미달시키지 않는다. 실제 외부 입출금은 이 함수가 아니라 EXTERNAL_CASH로
    별도 기록해야 한다.
    """
    from config import CASH_RECONCILIATION_POLICY

    as_of_date = validate_kst_iso_date(
        as_of_date, field_name="cash ledger reconciliation date")
    target = finite_or_none(target_cash_usd)
    fx = finite_or_none(fx_rate)
    if target is None:
        raise ValueError("target_cash_usd must be finite")
    if fx is None or fx <= 0:
        raise ValueError("fx_rate must be finite and positive")
    epsilon = float(CASH_RECONCILIATION_POLICY[
        "ledger_adjustment_epsilon_usd"])
    result = {
        "saved": False,
        "changed": False,
        "ledger_before_usd": None,
        "ledger_after_usd": None,
        "ledger_adjustment_usd": 0.0,
        "trade_group_id": None,
    }
    with db_session(write=True) as con:
        balance_row = con.execute(
            "SELECT SUM(CASE WHEN action='BUY' THEN quantity ELSE -quantity END) "
            "FROM trades WHERE ticker='CASH' AND date<=?",
            (as_of_date,),
        ).fetchone()
        ledger_before = float((balance_row or [0.0])[0] or 0.0)
        delta = round(float(target) - ledger_before, 8)
        result["ledger_before_usd"] = ledger_before
        result["ledger_after_usd"] = ledger_before
        if abs(delta) >= epsilon:
            action = "BUY" if delta > 0 else "SELL"
            note = (
                f"[잔고대사] 화면 현금 원장 조정 | "
                f"잔고 ${ledger_before:,.2f} → ${float(target):,.2f}"
            )
            if memo:
                note += f" | {str(memo).strip()}"
            group_id = create_trade_group(con, [{
                "date": as_of_date,
                "ticker": "CASH",
                "action": action,
                "quantity": abs(delta),
                "price": 1.0,
                "amount_krw": abs(delta) * float(fx),
                "memo": note,
                "leg_type": "RECONCILIATION",
            }])
            mark_portfolio_snapshot_dirty(con=con)
            result.update({
                "changed": True,
                "ledger_after_usd": float(target),
                "ledger_adjustment_usd": delta,
                "trade_group_id": group_id,
            })
        result["saved"] = True
    return result


def load_satellite_asset_metadata(con=None) -> list[dict]:
    """위성 분류 정본을 읽는다. 앱 로드에서 DDL이나 자동 보정은 하지 않는다."""
    from satellite_taxonomy import is_concentration_group_evidence

    own = con is None
    if own:
        con = get_connection()
    try:
        rows = con.execute("""
            SELECT ticker, concentration_group, risk_exposure_tags_json,
                   external_evaluation_ref, external_evaluation_asof,
                   classification_status, created_at, updated_at
            FROM satellite_asset_metadata
            ORDER BY ticker
        """).fetchall()
        result = []
        for row in rows:
            try:
                tags = json.loads(row[2] or "[]")
            except (TypeError, json.JSONDecodeError):
                tags = []
            stored_status = row[5] or "UNCLASSIFIED"
            effective_status = (
                "UNCLASSIFIED"
                if stored_status == "CONFIRMED"
                and not is_concentration_group_evidence(row[1])
                else stored_status
            )
            result.append({
                "ticker": str(row[0]).upper(),
                "concentration_group": row[1] or "",
                "risk_exposure_tags": tags if isinstance(tags, list) else [],
                "external_evaluation_ref": row[3],
                "external_evaluation_asof": row[4],
                "classification_status": effective_status,
                "stored_classification_status": stored_status,
                "created_at": row[6],
                "updated_at": row[7],
            })
        return result
    except sqlite3.OperationalError:
        return []
    finally:
        if own:
            con.close()


def satellite_theme_map(con=None) -> dict[str, str]:
    """4% 집중한도 계산에 사용할 확인 완료 주 집중그룹만 반환한다."""
    from satellite_taxonomy import canonical_group_code

    return {
        row["ticker"]: canonical_group_code(row["concentration_group"])
        for row in load_satellite_asset_metadata(con=con)
        if row["classification_status"] == "CONFIRMED"
        and str(row["concentration_group"]).strip()
    }


def upsert_satellite_asset_metadata(
    con,
    *,
    ticker: str,
    concentration_group: str,
    risk_exposure_tags: list[str] | tuple[str, ...] | None = None,
    external_evaluation_ref: str | None = None,
    external_evaluation_asof: str | None = None,
    classification_status: str | None = None,
    change_note: str | None = None,
) -> dict:
    """위성 분류를 같은 거래 트랜잭션에서 저장하고 변경 이력을 남긴다.

    commit은 호출부가 담당한다. 실제 체결 기록은 분류 미완료여도 저장할 수 있어야
    하므로 빈 집중그룹과 재검토 임시값은 ``UNCLASSIFIED``로 명시한다.
    """
    from satellite_taxonomy import (
        canonical_group_code,
        canonical_risk_tags,
        is_concentration_group_evidence,
    )

    ticker_key = str(ticker or "").strip().upper()
    if not ticker_key or ticker_key in {"CASH", "CASH_EQUIV"}:
        raise ValueError("유효한 위성 티커가 필요합니다.")
    group = canonical_group_code(concentration_group)
    group_is_evidence = is_concentration_group_evidence(group)
    status = str(classification_status or (
        "CONFIRMED" if group_is_evidence else "UNCLASSIFIED")).upper()
    from record_taxonomy import SATELLITE_STATUSES
    if status not in SATELLITE_STATUSES:
        raise ValueError("지원하지 않는 위성 분류 상태입니다.")
    if status == "CONFIRMED" and not group_is_evidence:
        raise ValueError("확인 완료 위성에는 실제 주 집중그룹이 필요합니다.")
    tags = canonical_risk_tags(risk_exposure_tags)
    external_asof = str(external_evaluation_asof or "").strip() or None
    if external_asof:
        try:
            parsed_external_asof = datetime.strptime(
                external_asof, "%Y-%m-%d").date()
        except ValueError:
            parsed_external_asof = None
        if (
            parsed_external_asof is not None
            and external_asof == parsed_external_asof.isoformat()
        ):
            external_asof = validate_kst_iso_date(
                external_asof, field_name="external evaluation date")
        else:
            existing = con.execute(
                "SELECT external_evaluation_asof "
                "FROM satellite_asset_metadata WHERE ticker=?",
                (ticker_key,),
            ).fetchone()
            if not existing or existing[0] != external_asof:
                raise ValueError(
                    "비표준 외부 평가 기준일은 기존 DB 값을 그대로 "
                    "보존할 때만 허용됩니다.")
    tags_json = json.dumps(tags, ensure_ascii=False)
    now = _now_kst()
    con.execute("""
        INSERT INTO satellite_asset_metadata(
            ticker, concentration_group, risk_exposure_tags_json,
            external_evaluation_ref, external_evaluation_asof,
            classification_status, created_at, updated_at)
        VALUES(?,?,?,?,?,?,?,?)
        ON CONFLICT(ticker) DO UPDATE SET
            concentration_group=excluded.concentration_group,
            risk_exposure_tags_json=excluded.risk_exposure_tags_json,
            external_evaluation_ref=excluded.external_evaluation_ref,
            external_evaluation_asof=excluded.external_evaluation_asof,
            classification_status=excluded.classification_status,
            updated_at=excluded.updated_at
    """, (
        ticker_key, group, tags_json,
        str(external_evaluation_ref or "").strip() or None,
        external_asof,
        status, now, now,
    ))
    con.execute("""
        INSERT INTO satellite_asset_metadata_history(
            ticker, concentration_group, risk_exposure_tags_json,
            external_evaluation_ref, external_evaluation_asof,
            classification_status, changed_at, change_note)
        VALUES(?,?,?,?,?,?,?,?)
    """, (
        ticker_key, group, tags_json,
        str(external_evaluation_ref or "").strip() or None,
        external_asof,
        status, now, str(change_note or "").strip() or None,
    ))
    return {
        "ticker": ticker_key,
        "concentration_group": group,
        "risk_exposure_tags": tags,
        "external_evaluation_ref": str(external_evaluation_ref or "").strip() or None,
        "external_evaluation_asof": external_asof,
        "classification_status": status,
        "updated_at": now,
    }


def get_trade_revision(con=None) -> int:
    """현재 trades revision (없으면 0). con 전달 시 그 연결로 조회(트랜잭션 내)."""
    own = con is None
    if own:
        con = get_connection()
    try:
        row = con.execute("SELECT rev FROM trades_revision WHERE id=1").fetchone()
        return int(row[0]) if row and row[0] is not None else 0
    except Exception:
        return 0
    finally:
        if own:
            con.close()


def _now_kst() -> str:
    return datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S")


def _finite(v) -> bool:
    """N1: 중립 헬퍼 위임(numeric_utils.is_finite)."""
    return finite_or_none(v) is not None


def validate_snapshot_rows(daily_rows: list, holding_rows: list) -> tuple[bool, str | None]:
    """S2 공용 행 정합 검증 (발행 전 + 조회 integrity 동일 규칙 — 드리프트 방지).

    규칙: ① 빈 포트는 양쪽 0행만 ② 빈/중복 ticker 금지 ③ daily·holdings 집합 정확 일치
    ④ 행수 일치 ⑤ daily 가격·수량·비중 유한 ⑥ 보유가 > 0.
    Returns (ok, reason).
    """
    d_tk = [r.get("ticker") for r in daily_rows]
    h_tk = [r.get("ticker") for r in holding_rows]
    if not daily_rows and not holding_rows:
        return True, None
    if not daily_rows or not holding_rows:
        return False, "한쪽만 비어있음(빈 포트는 양쪽 0행만 허용)"
    if any(not t for t in d_tk) or any(not t for t in h_tk):
        return False, "빈 ticker 존재"
    if len(set(d_tk)) != len(d_tk) or len(set(h_tk)) != len(h_tk):
        return False, "중복 ticker"
    if set(d_tk) != set(h_tk):
        return False, f"daily·holdings 집합 불일치 ({set(d_tk) ^ set(h_tk)})"
    if len(daily_rows) != len(holding_rows):
        return False, "행수 불일치"
    for r in daily_rows:
        cp = r.get("current_price")
        if not _finite(cp) or float(cp) <= 0:
            return False, f"{r.get('ticker')} 가격 비정상({cp})"
        for f in ("shares", "weight_pct"):
            v = r.get(f)
            if v is not None and not _finite(v):
                return False, f"{r.get('ticker')} {f} 비유한"
    for r in holding_rows:
        v = r.get("weight_pct")
        if v is not None and not _finite(v):
            return False, f"{r.get('ticker')} weight 비유한"
    return True, None


class _RevisionChanged(Exception):
    """E-2: 스냅샷 계산 도중 trades revision 이 바뀜 → 발행 거부(롤백)."""


def publish_portfolio_snapshot(date_str: str, daily_rows: list[dict],
                                holding_rows: list[dict],
                                source: str = "collect_all",
                                source_revision: int | None = None,
                                price_asof: str | None = None,
                                expected_revision: int | None = None) -> dict:
    """complete 스냅샷 **원자 발행** — 한 트랜잭션에서 해당 날짜 행 DELETE → INSERT →
    meta complete. 빈 포트폴리오(rows=[])도 정상 complete(row_count=0, 날짜 공백).
    partial/failed 은 record_snapshot_attempt 로 — 기존 행 미손상.

    E-2: `expected_revision` 전달 시 발행 트랜잭션 안에서 현재 trades revision 과
    비교(CAS) — 계산 도중 거래가 바뀌었으면 **발행 거부**(stale 스냅샷이 dirty 를
    해제하는 것 차단). meta 에 source_revision/price_asof 기록.
    ⚠️ revision 불일치 partial 기록은 **발행 트랜잭션 종료 후** 새 연결로 —
       BEGIN IMMEDIATE 자기 데드락(busy_timeout) 회피.
    """
    try:
        date_str = validate_kst_iso_date(
            date_str, field_name="portfolio snapshot date")
        if price_asof is not None:
            price_asof = validate_kst_iso_date(
                price_asof, field_name="portfolio snapshot price_asof")
            if price_asof > date_str:
                raise ValueError(
                    "portfolio snapshot price_asof cannot be after snapshot date")
    except ValueError as exc:
        return {
            "status": "failed", "date": str(date_str), "row_count": 0,
            "error": str(exc),
        }
    now = _now_kst()
    # S2: 발행 전 행 정합 검증 — 불량 complete 는 쓰지 않고 기존 complete 보존(failed 기록).
    _ok, _reason = validate_snapshot_rows(daily_rows, holding_rows)
    if not _ok:
        print(f"[database] 발행 거부 — 행 정합 실패: {_reason}")
        record_snapshot_attempt(date_str, "failed",
                                error=f"validate_snapshot_rows: {_reason}", source=source)
        return {"status": "failed", "date": date_str, "row_count": 0, "error": _reason}
    try:
        with db_session(write=True) as con:
            if expected_revision is not None:
                row = con.execute("SELECT rev FROM trades_revision WHERE id=1").fetchone()
                rev_now = int(row[0]) if row and row[0] is not None else 0
                if rev_now != expected_revision:
                    raise _RevisionChanged()
            con.execute("DELETE FROM portfolio_daily_state WHERE date=?", (date_str,))
            con.execute("DELETE FROM portfolio_holdings WHERE date=?", (date_str,))
            for r in daily_rows:
                con.execute(_DAILY_STATE_INSERT, _daily_state_params(date_str, r))
            for h in holding_rows:
                con.execute(
                    "INSERT INTO portfolio_holdings(date,ticker,weight_pct,amount_krw,memo) "
                    "VALUES(?,?,?,?,?)",
                    (date_str, h["ticker"], h.get("weight_pct"),
                     h.get("amount_krw", 0), h.get("memo", "")))
            con.execute("""
                INSERT INTO portfolio_snapshot_meta
                    (date,status,published_at,published_row_count,last_attempt_at,
                     missing_tickers,error,dirty_since,source,source_revision,price_asof)
                VALUES (?, 'complete', ?, ?, ?, '[]', NULL, NULL, ?, ?, ?)
                ON CONFLICT(date) DO UPDATE SET
                    status='complete', published_at=excluded.published_at,
                    published_row_count=excluded.published_row_count,
                    last_attempt_at=excluded.last_attempt_at,
                    missing_tickers='[]', error=NULL, dirty_since=NULL,
                    source=excluded.source, source_revision=excluded.source_revision,
                    price_asof=excluded.price_asof
            """, (date_str, now, len(daily_rows), now, source, source_revision, price_asof))
        return {"status": "complete", "date": date_str, "row_count": len(daily_rows)}
    except _RevisionChanged:
        # 트랜잭션 종료(롤백) 후 별도 연결로 기록 — 자기 데드락 회피
        record_snapshot_attempt(date_str, "partial",
                                error="trade_revision_changed", source=source)
        print(f"[database] 발행 거부 — 계산 중 trades revision 변경({date_str})")
        return {"status": "trade_revision_changed", "date": date_str, "row_count": 0}
    except Exception as e:
        print(f"[database] publish_portfolio_snapshot 실패: {e}")
        record_snapshot_attempt(date_str, "failed", error=str(e), source=source)
        return {"status": "failed", "date": date_str, "error": str(e)}


def record_snapshot_attempt(date_str: str, status: str,
                             missing_tickers: list | None = None,
                             error: str | None = None,
                             source: str = "collect_all") -> bool:
    """partial/failed 시도 기록 — **기존 스냅샷 행·published_at 은 보존**하고 meta 만 갱신."""
    import json as _json
    try:
        date_str = validate_kst_iso_date(
            date_str, field_name="portfolio snapshot attempt date")
    except ValueError as exc:
        print(f"[database] 스냅샷 시도 기록 거부: {exc}")
        return False
    now = _now_kst()
    mt = _json.dumps(missing_tickers or [], ensure_ascii=False)
    try:
        with db_session(write=True) as con:
            con.execute("""
                INSERT INTO portfolio_snapshot_meta
                    (date,status,last_attempt_at,missing_tickers,error,source)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(date) DO UPDATE SET
                    status=excluded.status, last_attempt_at=excluded.last_attempt_at,
                    missing_tickers=excluded.missing_tickers, error=excluded.error,
                    source=excluded.source
            """, (date_str, status, now, mt, error, source))
        return True
    except Exception as e:
        print(f"[database] record_snapshot_attempt 실패: {e}")
        return False


def load_authoritative_portfolio_snapshot(*, connection=None) -> dict:
    """가장 최근 **complete 발행** 스냅샷(holdings + daily_rows + 상태) 반환.

    Phase E: 단일 권위 조회 API. **발행(published)과 최신 시도(latest_attempt)를 분리** —
    D 일 complete 후 D+1 일 partial 실패도 화면에 노출. 목표 비중 위장 금지(없으면
    found=False + 빈 holdings). price_asof 는 E-2(meta 컬럼) 후 채움 — 현재 None.

    Returns dict: found / date / status / dirty / row_count / holdings / daily_rows /
        source_revision / price_asof / integrity_ok / published_status /
        latest_attempt_status
    """
    con = connection if connection is not None else get_connection()
    try:
        # 발행: published_at IS NOT NULL = complete 발행 이력 (last attempt 가 partial
        # 이어도 직전 complete 데이터는 보존 — published_at 로 판별).
        pub = con.execute(
            "SELECT date, published_at, dirty_since, published_row_count, status, "
            "       source_revision, price_asof "
            "FROM portfolio_snapshot_meta "
            "WHERE published_at IS NOT NULL AND date <= ? "
            "ORDER BY date DESC LIMIT 1",
            (kst_today().isoformat(),),
        ).fetchone()
        # 최신 시도(발행 여부 무관) — D+1 partial 노출용.
        att = con.execute(
            "SELECT status FROM portfolio_snapshot_meta "
            "WHERE last_attempt_at IS NOT NULL AND date <= ? "
            "ORDER BY last_attempt_at DESC, date DESC LIMIT 1",
            (kst_today().isoformat(),),
        ).fetchone()
        latest_attempt_status = att[0] if att else None

        if not pub:
            return {"found": False, "date": None, "status": None, "dirty": False,
                    "row_count": 0, "holdings": {}, "daily_rows": [],
                    "source_revision": None, "price_asof": None,
                    "integrity_ok": True,
                    "published_status": None,
                    "latest_attempt_status": latest_attempt_status}

        date_str, pub_at, dirty_since, pub_rowcount, pub_status, src_rev, price_asof = pub
        holdings = {r[0]: r[1] for r in con.execute(
            "SELECT ticker, weight_pct FROM portfolio_holdings WHERE date=?",
            (date_str,)).fetchall() if r[1] is not None and r[1] == r[1]}
        daily_rows = [dict(zip(_PDS_COLS, r)) for r in con.execute(
            f"SELECT {','.join(_PDS_COLS)} FROM portfolio_daily_state WHERE date=? "
            "ORDER BY weight_pct DESC", (date_str,)).fetchall()]
        # 행 정합: 발행측과 동일한 validate_snapshot_rows + 메타 행수 일치(S2 엄격).
        _hold_rows = [{"ticker": t, "weight_pct": w} for t, w in holdings.items()]
        _ig_ok, _ = validate_snapshot_rows(daily_rows, _hold_rows)
        integrity_ok = _ig_ok and ((pub_rowcount or 0) == len(daily_rows))
        # dirty 의 진실(E-2): dirty_since 또는 revision 불일치(앱 밖 SQL 변경 즉시 포착).
        # src_rev NULL(E-2 이전 발행)이면 revision 비교 생략(dirty_since 만).
        cur_rev = get_trade_revision(con)
        dirty = (dirty_since is not None) or (
            src_rev is not None and src_rev != cur_rev)
        return {"found": True, "date": date_str, "status": "complete",
                "dirty": dirty, "published_at": pub_at,
                "row_count": len(daily_rows), "holdings": holdings,
                "daily_rows": daily_rows, "source_revision": src_rev,
                "price_asof": price_asof,
                "integrity_ok": integrity_ok,
                "published_status": pub_status,
                "latest_attempt_status": latest_attempt_status}
    finally:
        if connection is None:
            con.close()


def mark_portfolio_snapshot_dirty(changed_at: str | None = None, con=None) -> None:
    """거래 변경 시 최신 complete 스냅샷을 dirty 마킹 (재수집 전까지 비중/적립 지시 보류).

    con 제공 시 그 **트랜잭션에 합류**(commit/close 안 함) — 거래 INSERT/DELETE 가
    롤백되면 dirty 도 함께 롤백되어 원자성 보장. 미제공 시 독립 실행.
    """
    now = changed_at or _now_kst()
    _sql = ("UPDATE portfolio_snapshot_meta SET dirty_since=? "
            "WHERE date=(SELECT MAX(date) FROM portfolio_snapshot_meta "
            "            WHERE published_at IS NOT NULL AND date <= ?) "
            "AND dirty_since IS NULL")
    params = (now, kst_today().isoformat())
    if con is not None:
        con.execute(_sql, params)
        return
    c = get_connection()
    try:
        c.execute(_sql, params)
        c.commit()
    finally:
        c.close()


def save_trade(con, date_str: str, ticker: str, action: str, quantity: float,
               price: float, amount_krw: float, memo: str,
               group_id: str | None = None, leg_type: str | None = None) -> None:
    """trades 단일 INSERT (전달된 con 트랜잭션 — **commit 안 함**). 페이지의 복합
    거래(주식 본거래 + [자동현금동기화] 등)를 한 트랜잭션으로 묶고 호출부가
    mark_portfolio_snapshot_dirty(con=con) 까지 원자 처리하게 한다.
    F: group_id/leg_type 선택 — 보통 create_trade_group 경유(직접 호출은 단일 leg).
    """
    date_str = validate_kst_iso_date(date_str, field_name="trade date")
    con.execute(
        "INSERT INTO trades (date, ticker, action, quantity, price, amount_krw, memo, "
        "trade_group_id, leg_type) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (date_str, ticker, action, quantity, price, amount_krw, memo,
         group_id, leg_type))


_PDS_COLS = [
    "date", "ticker", "shares", "avg_cost_usd", "current_price",
    "market_value_usd", "weight_pct", "target_weight_pct", "drift_pct",
    "pnl_pct", "pnl_usd", "daily_ret_pct", "peak_price_252d", "mdd_from_peak",
    "is_satellite", "source", "created_at",
]


def load_portfolio_daily_state(start_date: str | None = None,
                                 end_date: str | None = None,
                                 ticker: str | None = None) -> list[dict]:
    """portfolio_daily_state 시계열 조회 (날짜 오름차순)."""
    con = get_connection()
    try:
        cols = ",".join(_PDS_COLS)
        sql = f"SELECT {cols} FROM portfolio_daily_state"
        conds, params = [], []
        if start_date:
            conds.append("date >= ?"); params.append(start_date)
        if end_date:
            conds.append("date <= ?"); params.append(end_date)
        if ticker:
            conds.append("ticker = ?"); params.append(ticker)
        if conds:
            sql += " WHERE " + " AND ".join(conds)
        sql += " ORDER BY date ASC, ticker ASC"
        rows = con.execute(sql, params).fetchall()
        return [dict(zip(_PDS_COLS, r)) for r in rows]
    except Exception as e:
        print(f"[database] portfolio_daily_state 조회 실패: {e}")
        return []
    finally:
        con.close()


def get_latest_portfolio_state(date_str: str | None = None) -> list[dict]:
    """특정 날짜(없으면 최신) portfolio_daily_state 한 날짜 분 모든 ticker."""
    con = get_connection()
    try:
        cols = ",".join(_PDS_COLS)
        if date_str:
            target_d = date_str
        else:
            # Phase E 불변식2: 데이터 테이블 MAX(date) 금지 → 권위 메타 날짜.
            # (전량 매도 시 빈 권위날짜의 0행을 반환해 과거 보유 부활 차단)
            auth = load_authoritative_portfolio_snapshot()
            target_d = auth["date"] if auth.get("found") else None
        if not target_d:
            return []
        rows = con.execute(
            f"SELECT {cols} FROM portfolio_daily_state WHERE date = ? "
            "ORDER BY weight_pct DESC",
            (target_d,),
        ).fetchall()
        return [dict(zip(_PDS_COLS, r)) for r in rows]
    except Exception as e:
        print(f"[database] get_latest_portfolio_state 실패: {e}")
        return []
    finally:
        con.close()


# ──────────────────────────────────────────────
# v2026.05.27 Phase 13-② — scenario_log CRUD
# ──────────────────────────────────────────────

def save_scenario_log(date_str: str, scenario_type: str,
                       qqq_mdd: float | None, spy_mdd: float | None,
                       iwm_mdd: float | None, qqq_spy_30d: float | None,
                       trigger_event: str = "initial",
                       prev_type: str | None = None) -> bool:
    """scenario_log 삽입 (시나리오 신규 진입 또는 전환 시)."""
    con = get_connection()
    try:
        con.execute("""
            INSERT INTO scenario_log
              (date, scenario_type, qqq_mdd, spy_mdd, iwm_mdd, qqq_spy_30d,
               trigger_event, prev_type)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (date_str, scenario_type, qqq_mdd, spy_mdd, iwm_mdd,
              qqq_spy_30d, trigger_event, prev_type))
        con.commit()
        return True
    except Exception as e:
        try: con.rollback()
        except Exception: pass
        print(f"[database] scenario_log 저장 실패: {e}")
        return False
    finally:
        con.close()


def get_latest_scenario() -> dict | None:
    """가장 최근 scenario_log 1건."""
    con = get_connection()
    try:
        row = con.execute("""
            SELECT date, scenario_type, qqq_mdd, spy_mdd, iwm_mdd,
                   qqq_spy_30d, trigger_event, prev_type
            FROM scenario_log ORDER BY id DESC LIMIT 1
        """).fetchone()
        if not row:
            return None
        return {
            "date": row[0], "scenario_type": row[1],
            "qqq_mdd": row[2], "spy_mdd": row[3], "iwm_mdd": row[4],
            "qqq_spy_30d": row[5], "trigger_event": row[6],
            "prev_type": row[7],
        }
    finally:
        con.close()


# ──────────────────────────────────────────────
# Phase 20-② — smart_split_log (관찰 로그)
# ──────────────────────────────────────────────

def save_smart_split_log(date_str: str, base: dict, preview: dict) -> None:
    """현행 70/30 vs 스마트 미리보기 일별 괴리 UPSERT (정보성 기록)."""
    if not (base.get("available") and preview.get("available")):
        return
    con = get_connection()
    try:
        con.execute("""
            INSERT INTO smart_split_log
                (date, base_rank1, base_rank2,
                 smart_rank1, smart_w1, smart_rank2, smart_w2,
                 corr_r1_r2, differs, note)
            VALUES (?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(date) DO UPDATE SET
                base_rank1=excluded.base_rank1, base_rank2=excluded.base_rank2,
                smart_rank1=excluded.smart_rank1, smart_w1=excluded.smart_w1,
                smart_rank2=excluded.smart_rank2, smart_w2=excluded.smart_w2,
                corr_r1_r2=excluded.corr_r1_r2, differs=excluded.differs,
                note=excluded.note
        """, (
            date_str,
            (base.get("rank1") or {}).get("ticker"),
            (base.get("rank2") or {}).get("ticker"),
            (preview.get("rank1") or {}).get("ticker"),
            (preview.get("rank1") or {}).get("pct"),
            (preview.get("rank2") or {}).get("ticker"),
            (preview.get("rank2") or {}).get("pct"),
            (preview.get("rank2") or {}).get("corr_with_rank1"),
            1 if preview.get("differs_from_current") else 0,
            preview.get("note"),
        ))
        con.commit()
    except Exception as e:
        print(f"[database] smart_split_log 저장 실패: {e}")
    finally:
        con.close()


# ──────────────────────────────────────────────
# Phase 57 — adaptive_growth_v2 그림자 정책 원장
# ──────────────────────────────────────────────

def persist_strategy_shadow(snapshot: dict, *, con=None) -> bool:
    """정책 스냅샷과 마이그레이션 운영 증거를 한 트랜잭션으로 기록한다.

    이 함수는 단계 승격이나 주문을 수행하지 않는다. 이미 별도 승인으로 설정된
    단계·연속월·승격 플래그도 일일 M0 스냅샷이 되돌리지 않는다.
    """
    as_of_date = validate_kst_iso_date(
        snapshot.get("as_of_date"), field_name="strategy policy as_of_date")
    readiness = snapshot.get("structure_readiness") or {}
    now = _now_kst()
    readiness_json = json.dumps(readiness, ensure_ascii=False, sort_keys=True)
    session = nullcontext(con) if con is not None else db_session(write=True)
    with session as active_con:
        existing = active_con.execute(
            "SELECT phase, evidence_json FROM strategy_migration_state WHERE policy_version=?",
            (snapshot["policy_version"],),
        ).fetchone()
        effective_phase = existing[0] if existing else snapshot["migration_phase"]
        try:
            existing_evidence = json.loads(existing[1]) if existing and existing[1] else {}
        except (TypeError, json.JSONDecodeError):
            existing_evidence = {}
        # Phase 38의 evidence_json은 readiness 객체 자체였다. Phase 40부터는
        # 운영 진단과 승격 증거를 분리하며, 과거 failed_checks/ready_now를
        # 최상위에 남겨 최신 진단과 모순되게 보이지 않도록 정규화한다.
        promotion_evidence = existing_evidence.get("promotion_evidence")
        if not isinstance(promotion_evidence, dict):
            reserved = {"operational_readiness", "transition_plan"}
            legacy_readiness_keys = set(readiness) | {
                "automatic_phase_advance", "cash_equiv_weight_pct", "checks",
                "failed_checks", "market_state", "qld_effective_hard_cap_pct",
                "qqqm_transition_floor_pct", "ready_now", "satellite_weight_pct",
            }
            promotion_evidence = {
                key: value for key, value in existing_evidence.items()
                if key not in reserved and key not in legacy_readiness_keys
            }
        state_evidence = {
            "promotion_evidence": promotion_evidence,
            "operational_readiness": readiness,
            "transition_plan": snapshot.get("transition_plan") or {},
        }
        evidence_json = json.dumps(
            state_evidence, ensure_ascii=False, sort_keys=True)
        stored_snapshot = dict(snapshot)
        stored_snapshot["as_of_date"] = as_of_date
        stored_snapshot["migration_phase"] = effective_phase
        policy_json = json.dumps(
            stored_snapshot, ensure_ascii=False, sort_keys=True)
        active_con.execute("""
            INSERT INTO strategy_policy_snapshot
                (as_of_date, policy_version, live_policy_version, mode,
                 migration_phase, market_state, data_quality_level,
                 source_sha256, policy_json, readiness_json, created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(as_of_date, policy_version) DO UPDATE SET
                live_policy_version=excluded.live_policy_version,
                mode=excluded.mode,
                migration_phase=excluded.migration_phase,
                market_state=excluded.market_state,
                data_quality_level=excluded.data_quality_level,
                source_sha256=excluded.source_sha256,
                policy_json=excluded.policy_json,
                readiness_json=excluded.readiness_json,
                created_at=excluded.created_at
        """, (
            as_of_date, snapshot["policy_version"],
            snapshot["live_policy_version"], snapshot["mode"],
            effective_phase, snapshot["market_state"],
            snapshot.get("data_quality_level", "unknown"),
            snapshot["source_sha256"], policy_json, readiness_json, now,
        ))
        active_con.execute("""
            INSERT INTO strategy_migration_state
                (policy_version, phase, structure_ready_streak, structure_ready,
                 momentum_ready, execution_ready, fully_live, evidence_json,
                 updated_at)
            VALUES (?, ?, 0, ?, 0, 0, 0, ?, ?)
            ON CONFLICT(policy_version) DO UPDATE SET
                structure_ready=CASE
                    WHEN strategy_migration_state.phase LIKE 'M0%'
                      OR strategy_migration_state.phase='M1_POLICY_TRANSITION_LIVE'
                    THEN excluded.structure_ready
                    ELSE strategy_migration_state.structure_ready
                END,
                evidence_json=excluded.evidence_json,
                updated_at=excluded.updated_at
        """, (
            snapshot["policy_version"], effective_phase,
            1 if readiness.get("ready_now") else 0, evidence_json, now,
        ))
    return True


def activate_adaptive_production_transition(
    *,
    approved_by: str = "COMMANDER",
) -> dict:
    """adaptive 정책을 생산 판단 권위로 전환하되 자동 주문은 잠근다.

    호출자는 :func:`maintenance_guard.prepare_maintenance_apply`로 지정 기록자·schema·
    백업을 먼저 확인해야 한다. 이 함수는 보유구조나 모멘텀 증거를 만들지 않고 기존
    값을 그대로 보존한다.
    """
    from analyzers.strategy_transition import build_structure_transition_plan
    from analyzers.user_constraints import load_effective_user_constraints
    from config import ADAPTIVE_GROWTH_POLICY, LIVE_STRATEGY_POLICY

    policy_version = str(ADAPTIVE_GROWTH_POLICY["policy_version"])
    target_phase = str(ADAPTIVE_GROWTH_POLICY["migration_phase"])
    target_mode = str(ADAPTIVE_GROWTH_POLICY["mode"])
    now = _now_kst()
    constraints = load_effective_user_constraints()
    with db_session(write=True) as con:
        policy_row = con.execute(
            """
            SELECT as_of_date, policy_json
            FROM strategy_policy_snapshot
            WHERE policy_version=? AND as_of_date<=?
            ORDER BY as_of_date DESC LIMIT 1
            """,
            (policy_version, kst_today().isoformat()),
        ).fetchone()
        if not policy_row:
            raise RuntimeError("adaptive 정책 스냅샷이 없어 생산 전환을 중단합니다.")
        try:
            snapshot = json.loads(policy_row[1])
        except (TypeError, json.JSONDecodeError) as exc:
            raise RuntimeError("최신 adaptive 정책 스냅샷 JSON이 손상되었습니다.") from exc
        if snapshot.get("policy_version") != policy_version:
            raise RuntimeError("최신 정책 스냅샷 버전이 adaptive 정본과 다릅니다.")
        validate_kst_iso_date(
            policy_row[0], field_name="strategy activation as_of_date")
        if str(snapshot.get("as_of_date") or "") != str(policy_row[0]):
            raise RuntimeError("최신 정책 스냅샷 기준일과 저장 키가 다릅니다.")

        state_row = con.execute(
            """
            SELECT phase, evidence_json
            FROM strategy_migration_state
            WHERE policy_version=?
            """,
            (policy_version,),
        ).fetchone()
        if not state_row:
            raise RuntimeError("adaptive 마이그레이션 상태가 없어 생산 전환을 중단합니다.")
        previous_phase = str(state_row[0])
        try:
            evidence = json.loads(state_row[1]) if state_row[1] else {}
        except (TypeError, json.JSONDecodeError):
            evidence = {}
        promotion = evidence.get("promotion_evidence")
        if not isinstance(promotion, dict):
            promotion = {}
        prior_activation = promotion.get("production_transition_activation")
        if not isinstance(prior_activation, dict):
            prior_activation = {}
        promotion["production_transition_activation"] = {
            "approved_by": str(prior_activation.get("approved_by") or approved_by),
            "activated_at": str(prior_activation.get("activated_at") or now),
            "last_verified_at": now,
            "previous_phase": str(
                prior_activation.get("previous_phase") or previous_phase),
            "phase": target_phase,
            "mode": target_mode,
            "orders_enabled": False,
            "readiness_flags_modified": False,
        }

        snapshot.update({
            "live_policy_version": LIVE_STRATEGY_POLICY["policy_version"],
            "mode": target_mode,
            "migration_phase": target_phase,
            "orders_enabled": False,
            "orders": [],
            "source_sha256": ADAPTIVE_GROWTH_POLICY["source_sha256"],
            "policy_authority": "PRODUCTION_TRANSITION",
        })
        # 전환 재검증 시에도 오래된 3종 고정 초안을 남기지 않는다. 현재 정책 밴드와
        # 저장된 비용 설정으로 모든 영구 코어 Hard Cap을 다시 계산한다.
        snapshot["transition_plan"] = build_structure_transition_plan(
            snapshot, user_constraints=constraints)
        evidence["promotion_evidence"] = promotion
        evidence["transition_plan"] = snapshot["transition_plan"]
        policy_json = json.dumps(snapshot, ensure_ascii=False, sort_keys=True)
        con.execute(
            """
            UPDATE strategy_policy_snapshot
            SET live_policy_version=?, mode=?, migration_phase=?, source_sha256=?,
                policy_json=?, created_at=?
            WHERE as_of_date=? AND policy_version=?
            """,
            (
                LIVE_STRATEGY_POLICY["policy_version"], target_mode,
                target_phase, ADAPTIVE_GROWTH_POLICY["source_sha256"],
                policy_json, now, policy_row[0], policy_version,
            ),
        )
        con.execute(
            """
            UPDATE strategy_migration_state
            SET phase=?, fully_live=0, evidence_json=?, updated_at=?
            WHERE policy_version=?
            """,
            (
                target_phase,
                json.dumps(evidence, ensure_ascii=False, sort_keys=True),
                now,
                policy_version,
            ),
        )
    return {
        "activated": True,
        "policy_version": policy_version,
        "previous_phase": previous_phase,
        "phase": target_phase,
        "mode": target_mode,
        "orders_enabled": False,
        "as_of_date": str(policy_row[0]),
        "activated_at": now,
    }


def load_latest_strategy_policy_snapshot(
    policy_version: str | None = None,
    *, connection=None,
) -> dict | None:
    """KST 오늘 이하의 가장 최근 그림자 정책 스냅샷을 읽는다."""
    if policy_version is None:
        from config import ADAPTIVE_GROWTH_POLICY
        policy_version = str(ADAPTIVE_GROWTH_POLICY["policy_version"])
    from contextlib import nullcontext
    with (nullcontext(connection) if connection is not None else db_session(write=False)) as con:
        row = con.execute("""
            SELECT as_of_date, policy_json FROM strategy_policy_snapshot
            WHERE policy_version=? AND as_of_date<=?
            ORDER BY as_of_date DESC LIMIT 1
        """, (policy_version, kst_today().isoformat())).fetchone()
    if not row:
        return None
    try:
        as_of_date = validate_kst_iso_date(
            row[0], field_name="stored strategy policy as_of_date")
        snapshot = json.loads(row[1])
        if not isinstance(snapshot, dict):
            return None
        if str(snapshot.get("as_of_date") or "") != as_of_date:
            return None
        if str(snapshot.get("policy_version") or "") != str(policy_version):
            return None
        return snapshot
    except (TypeError, ValueError, json.JSONDecodeError):
        return None


def load_adaptive_hard_cap_streaks(
    policy_version: str | None = None,
    *,
    completed_months: int = 24,
) -> dict[str, int]:
    """완료된 월의 마지막 정책 스냅샷으로 Hard Cap 연속 초과 월을 계산한다.

    현재 진행 중인 달은 월말 지속성에 포함하지 않는다. 일별 정책 행을 추가
    저장하거나 schema를 바꾸지 않는 읽기 전용 파생값이다.
    """
    if policy_version is None:
        from config import ADAPTIVE_GROWTH_POLICY
        policy_version = str(ADAPTIVE_GROWTH_POLICY["policy_version"])
    current_month = _now_kst()[:7]
    with db_session(write=False) as con:
        rows = con.execute("""
            SELECT as_of_date, policy_json
            FROM strategy_policy_snapshot
            WHERE policy_version=? AND substr(as_of_date, 1, 7) < ?
            ORDER BY as_of_date DESC
        """, (policy_version, current_month)).fetchall()
    monthly = []
    seen_months = set()
    for as_of_date, raw in rows:
        month = str(as_of_date)[:7]
        if month in seen_months:
            continue
        seen_months.add(month)
        try:
            monthly.append(json.loads(raw))
        except (TypeError, json.JSONDecodeError):
            continue
        if len(monthly) >= max(1, int(completed_months)):
            break

    tickers = set()
    for snapshot in monthly:
        tickers.update((snapshot.get("bands") or {}).keys())
    streaks = {}
    for ticker in tickers:
        streak = 0
        for snapshot in monthly:
            accounting = snapshot.get("portfolio_accounting") or {}
            weights = accounting.get("weights_pct") or {}
            band = (snapshot.get("bands") or {}).get(ticker) or {}
            current = finite_or_none(weights.get(ticker))
            cap = finite_or_none(band.get("hard_cap"))
            if ticker == "QLD":
                effective = finite_or_none(
                    (snapshot.get("qld_effective_cap") or {}).get("cap"))
                if effective is not None:
                    cap = min(cap, effective) if cap is not None else effective
            if current is None or cap is None or current <= cap * 100.0 + 1e-9:
                break
            streak += 1
        streaks[str(ticker).upper()] = streak
    return streaks


def load_strategy_migration_state(
    policy_version: str | None = None,
) -> dict | None:
    """현재 정책 마이그레이션 상태를 읽는다."""
    if policy_version is None:
        from config import ADAPTIVE_GROWTH_POLICY
        policy_version = str(ADAPTIVE_GROWTH_POLICY["policy_version"])
    with db_session(write=False) as con:
        row = con.execute("""
            SELECT policy_version, phase, structure_ready_streak,
                   structure_ready, momentum_ready, execution_ready,
                   fully_live, evidence_json, updated_at
            FROM strategy_migration_state WHERE policy_version=?
        """, (policy_version,)).fetchone()
    if not row:
        return None
    keys = (
        "policy_version", "phase", "structure_ready_streak",
        "structure_ready", "momentum_ready", "execution_ready",
        "fully_live", "evidence_json", "updated_at",
    )
    out = dict(zip(keys, row))
    try:
        out["evidence"] = json.loads(out.pop("evidence_json"))
    except (TypeError, json.JSONDecodeError):
        out["evidence"] = {}
    return out


# ──────────────────────────────────────────────
# v2026.05.22 Phase 12-① — early_warning_log CRUD
# ──────────────────────────────────────────────

_EARLY_COLS = [
    "date",
    "icsa_4w_ma", "icsa_52w_low", "icsa_pct_above", "icsa_triggered",
    "nfci_leverage", "nfci_weeks_above", "nfci_triggered",
    "vix3m", "vix", "vix_term_ratio", "vix_term_days_inv", "vix_term_triggered",
    "indeed_index", "indeed_yoy_pct", "indeed_triggered",
    "layer0_score", "layer0_active",
]


def save_early_warning(date_str: str, row: dict) -> bool:
    """early_warning_log 단일 행 UPSERT."""
    con = get_connection()
    try:
        cols = list(_EARLY_COLS)
        placeholders = ",".join(["?"] * len(cols))
        update_set = ",".join(f"{c} = excluded.{c}" for c in cols if c != "date")
        vals = [row.get(c) for c in cols]
        vals[0] = date_str    # date 강제 override
        sql = f"""
            INSERT INTO early_warning_log ({",".join(cols)})
            VALUES ({placeholders})
            ON CONFLICT(date) DO UPDATE SET {update_set}
        """
        con.execute(sql, vals)
        con.commit()
        return True
    except Exception as e:
        try: con.rollback()
        except Exception: pass
        print(f"[database] early_warning_log 저장 실패: {e}")
        return False
    finally:
        con.close()


def load_early_warning(start_date: str | None = None,
                        end_date: str | None = None,
                        limit: int | None = None) -> list[dict]:
    """early_warning_log 시계열 조회."""
    con = get_connection()
    try:
        cols = ",".join(_EARLY_COLS)
        sql = f"SELECT {cols} FROM early_warning_log"
        params, conds = [], []
        if start_date:
            conds.append("date >= ?"); params.append(start_date)
        if end_date:
            conds.append("date <= ?"); params.append(end_date)
        if conds:
            sql += " WHERE " + " AND ".join(conds)
        sql += " ORDER BY date ASC"
        if limit:
            sql += f" LIMIT {int(limit)}"
        rows = con.execute(sql, params).fetchall()
        return [dict(zip(_EARLY_COLS, r)) for r in rows]
    except Exception as e:
        print(f"[database] early_warning_log 조회 실패: {e}")
        return []
    finally:
        con.close()


def get_latest_early_warning() -> dict | None:
    """가장 최근 early_warning_log 1건."""
    con = get_connection()
    try:
        cols = ",".join(_EARLY_COLS)
        row = con.execute(
            f"SELECT {cols} FROM early_warning_log WHERE date<=? "
            "ORDER BY date DESC LIMIT 1",
            (kst_today().isoformat(),),
        ).fetchone()
        return dict(zip(_EARLY_COLS, row)) if row else None
    except Exception:
        return None
    finally:
        con.close()


# ──────────────────────────────────────────────
# v2026.05.01 Phase 9-① — period_document CRUD
# ──────────────────────────────────────────────
# 계층적 누적 문서: period_snapshot(일별 원천) → period_document(주/월/분기/연간 회고)
# JSON 컬럼: quadrant_distribution, self_evaluation, key_events
# ──────────────────────────────────────────────

# 자동 생성 시 채워질 수치/JSON 필드 (수동 commander_note 와 분리)
_DOC_AUTO_FIELDS = (
    "start_date", "end_date",
    "quadrant_dominant", "quadrant_distribution",
    "growth_avg", "growth_start", "growth_end", "growth_change",
    "inflation_avg", "inflation_start", "inflation_end", "inflation_change",
    "quadrant_changes",
    "bubble_z_avg", "bubble_z_max", "bubble_z_end",
    "bubble_tier_dominant", "bubble_qld_max_end",
    "vix_avg", "vix_max", "move_avg", "move_max", "hy_avg", "hy_max",
    "credit_state_dominant", "vix_weather_dominant",
    "regime_changes", "phase_dominant",
    "self_evaluation", "key_events", "fleet_state", "summary",
    "snapshot_count", "generated_at",
)


def save_period_document_in_transaction(con, period_type: str,
                          period_key: str,
                          doc: dict,
                          touch_commander_note: bool = False) -> bool:
    """
    Phase 9-① period_document UPSERT.

    `doc` 의 키 중 _DOC_AUTO_FIELDS 에 해당하는 항목만 저장 (자동 생성 영역).
    commander_note 는 touch_commander_note=True 일 때만 갱신 (수동 메모 보존).

    Args:
        period_type : 'daily' | 'weekly' | 'monthly' | 'quarterly' | 'yearly'
        period_key  : 'YYYY-MM-DD' / 'YYYY-Wnn' / 'YYYY-MM' / 'YYYY-Qn' / 'YYYY'
        doc         : snapshot_engine 결과 dict
        touch_commander_note : True 이면 doc["commander_note"] 갱신/덮어쓰기

    Returns:
        True / False
    """
    import json as _json
    if not con.in_transaction:
        raise ValueError("owning transaction required")

    if period_type not in ("daily", "weekly", "monthly", "quarterly", "yearly"):
        print(f"[database] period_document: 잘못된 period_type={period_type}")
        return False

    # JSON 직렬화 필요 컬럼
    def _ser(v):
        if v is None: return None
        if isinstance(v, (dict, list)):
            return _json.dumps(v, ensure_ascii=False)
        return v

    # generated_at 자동 채움
    now = datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S")
    if "generated_at" not in doc:
        doc["generated_at"] = now

    # INSERT 컬럼 / 값 구성
    cols = ["period_type", "period_key"] + list(_DOC_AUTO_FIELDS)
    if touch_commander_note:
        cols.append("commander_note")

    vals = [period_type, period_key]
    for f in _DOC_AUTO_FIELDS:
        v = doc.get(f)
        if f in ("quadrant_distribution", "self_evaluation", "key_events",
                 "fleet_state"):
            v = _ser(v)
        vals.append(v)
    if touch_commander_note:
        vals.append(doc.get("commander_note"))

    placeholders = ",".join(["?"] * len(cols))
    col_list = ",".join(cols)

    # ON CONFLICT UPDATE 절 (commander_note 보존 패턴)
    update_cols = [c for c in cols if c not in ("period_type", "period_key")]
    update_set = ",\n              ".join(
        f"{c} = excluded.{c}" for c in update_cols
    )

    sql = f"""
        INSERT INTO period_document ({col_list})
        VALUES ({placeholders})
        ON CONFLICT(period_type, period_key) DO UPDATE SET
              {update_set},
              updated_at = datetime('now','localtime')
    """

    con.execute(sql, vals)
    return True


def save_period_document(period_type: str, period_key: str, doc: dict, touch_commander_note: bool = False) -> bool:
    """Legacy explicit save shares the atomic transaction adapter."""
    try:
        with db_session(write=True) as con:
            return save_period_document_in_transaction(con, period_type, period_key, doc, touch_commander_note)
    except Exception as exc:
        print(f"[database] period_document 저장 실패: {exc}")
        return False


def update_commander_note_in_transaction(con, period_type: str, period_key: str, note: str) -> bool:
    """Change only the note; a nonexistent document is not a successful save."""
    if not con.in_transaction:
        raise ValueError("owning transaction required")
    row = con.execute("UPDATE period_document SET commander_note=?,updated_at=datetime('now','localtime') "
                      "WHERE period_type=? AND period_key=?", (note, period_type, period_key))
    if row.rowcount != 1:
        raise ValueError("메모를 저장할 결산이 없습니다. 먼저 결산을 생성하세요.")
    return True


def update_commander_note(period_type: str, period_key: str, note: str) -> bool:
    try:
        with db_session(write=True) as con:
            return update_commander_note_in_transaction(con, period_type, period_key, note)
    except Exception as exc:
        print(f"[database] commander_note 갱신 실패: {exc}")
        return False


def _row_to_document(r: tuple, columns: list[str]) -> dict:
    """row → dict (JSON 컬럼 자동 파싱)"""
    import json as _json
    JSON_COLS = {"quadrant_distribution", "self_evaluation", "key_events",
                 "fleet_state"}
    out = {}
    for i, col in enumerate(columns):
        v = r[i]
        if col in JSON_COLS and v:
            try:
                out[col] = _json.loads(v)
            except Exception:
                out[col] = v
        else:
            out[col] = v
    return out


_DOC_SELECT_COLS = [
    "period_type", "period_key", "start_date", "end_date",
    "quadrant_dominant", "quadrant_distribution",
    "growth_avg", "growth_start", "growth_end", "growth_change",
    "inflation_avg", "inflation_start", "inflation_end", "inflation_change",
    "quadrant_changes",
    "bubble_z_avg", "bubble_z_max", "bubble_z_end",
    "bubble_tier_dominant", "bubble_qld_max_end",
    "vix_avg", "vix_max", "move_avg", "move_max", "hy_avg", "hy_max",
    "credit_state_dominant", "vix_weather_dominant",
    "regime_changes", "phase_dominant",
    "self_evaluation", "key_events", "fleet_state",
    "summary", "commander_note",
    "snapshot_count", "generated_at", "created_at", "updated_at",
]


def load_period_document(period_type: str, period_key: str) -> dict | None:
    """단건 조회"""
    con = get_connection()
    try:
        col_list = ",".join(_DOC_SELECT_COLS)
        row = con.execute(f"""
            SELECT {col_list} FROM period_document
             WHERE period_type = ? AND period_key = ?
        """, (period_type, period_key)).fetchone()
        return _row_to_document(row, _DOC_SELECT_COLS) if row else None
    except Exception as e:
        print(f"[database] period_document 조회 실패: {e}")
        return None
    finally:
        con.close()


def list_period_documents(period_type: str | None = None,
                           limit: int | None = 24) -> list[dict]:
    """
    리스트 조회 (UI 셀렉터/타임라인용).
    최신순(updated_at DESC)으로 반환.
    """
    con = get_connection()
    try:
        col_list = ",".join(_DOC_SELECT_COLS)
        if period_type:
            sql = f"SELECT {col_list} FROM period_document WHERE period_type = ? ORDER BY end_date DESC"
            params = (period_type,)
        else:
            sql = f"SELECT {col_list} FROM period_document ORDER BY end_date DESC"
            params = ()
        if limit:
            sql += f" LIMIT {int(limit)}"
        rows = con.execute(sql, params).fetchall()
        return [_row_to_document(r, _DOC_SELECT_COLS) for r in rows]
    except Exception as e:
        print(f"[database] period_document 리스트 조회 실패: {e}")
        return []
    finally:
        con.close()


def delete_period_document(period_type: str, period_key: str) -> bool:
    """단건 삭제 (재생성 강제용)"""
    con = get_connection()
    try:
        con.execute(
            "DELETE FROM period_document WHERE period_type = ? AND period_key = ?",
            (period_type, period_key),
        )
        con.commit()
        return True
    except Exception as e:
        try: con.rollback()
        except Exception: pass
        print(f"[database] period_document 삭제 실패: {e}")
        return False
    finally:
        con.close()

# ──────────────────────────────────────────────
# P25-Q1: DB 기록자 스탬프 (멀티 PC Drive 포크 조기 적발)
# ──────────────────────────────────────────────

def writer_stamp_path(db_path: str | None = None) -> str:
    """기록자 스탬프 파일 경로 — DB 본체 옆 <DB>.writer.json."""
    return (db_path or require_database_path()) + ".writer.json"


def record_writer_stamp(db_path: str | None = None) -> None:
    """수집(스케줄러 권위 쓰기) 종료 시 '마지막 기록자' 스탬프 기록.

    health_check 가 "다른 PC가 방금 기록(동기화 미완 가능성)" 을 [WARN] 하는
    근거 데이터. 정보성 — 실패해도 수집을 막지 않는다.
    """
    import json
    import socket
    try:
        target = db_path or require_database_path()
        path = target + ".writer.json"
        payload = {
            "hostname":   socket.gethostname(),
            "written_at": datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S"),
            "db_size":    os.path.getsize(target) if os.path.exists(target) else None,
        }
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp, path)     # 원자적 교체 — 반쯤 쓰인 스탬프 방지
    except Exception as e:
        print(f"[database] writer 스탬프 기록 실패(무시): {e}")


# ──────────────────────────────────────────────
# P23: 반사실 그림자 원장 — 스키마 + CRUD (관찰 전용, 격발 미연결)
# ──────────────────────────────────────────────

def migrate_shadow_ledger():
    """P23 테이블 3종 생성 (이미 있으면 무시)."""
    con = get_connection()
    try:
        con.executescript("""
            -- 그림자 포트폴리오 일별 상태 (B0_hold / B1_band)
            CREATE TABLE IF NOT EXISTS shadow_portfolio_state (
                date              TEXT NOT NULL,
                variant           TEXT NOT NULL
                                  CHECK(variant IN ('B0_hold','B1_band')),
                ticker            TEXT NOT NULL,
                shares            REAL,
                price             REAL,      -- portfolio_daily_state 재사용 (재호출 금지)
                market_value_usd  REAL,
                weight_pct        REAL,
                stale_price       INTEGER DEFAULT 0,   -- 전일가 이월 시 1
                created_at        TEXT DEFAULT (datetime('now','localtime')),
                UNIQUE(date, variant, ticker)
            );

            -- 현금흐름 미러 로그 (flow_delay_bd 지연 누적 조정 방식 — 자기 치유)
            CREATE TABLE IF NOT EXISTS shadow_cashflow_log (
                date            TEXT NOT NULL,
                variant         TEXT NOT NULL,
                inflow_usd      REAL,        -- 그 날 미러한 순유입 (음수=인출)
                allocation_json TEXT,        -- 배분 내역 or D0_seed 메타
                UNIQUE(date, variant)
            );

            -- 룰 격발 귀속 원장 (에피소드 단위 — 지속 발동은 last_seen 만 갱신)
            CREATE TABLE IF NOT EXISTS rule_attribution (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                fired_date       TEXT NOT NULL,
                last_seen_date   TEXT,
                rule_id          TEXT NOT NULL,   -- config.RULE_TAXONOMY 키
                action           TEXT,            -- BUY/SELL/WATCH/HOLD
                ticker           TEXT,
                delta_weight_pct REAL,            -- target-current (%p, 산정 불가 NULL)
                replaced_ticker  TEXT DEFAULT 'SGOV',
                executed         INTEGER DEFAULT 0,   -- action_log 대조 (후속 배선)
                pnl_30d_pctp     REAL,            -- Δw×(r_t − r_repl) 1차 근사
                pnl_90d_pctp     REAL,
                status           TEXT DEFAULT 'open',
                created_at       TEXT DEFAULT (datetime('now','localtime'))
            );
            CREATE INDEX IF NOT EXISTS idx_rule_attr_open
                ON rule_attribution(status, rule_id);
        """)
        con.commit()
    finally:
        con.close()


def save_shadow_state(date_str: str, variant: str, rows: list[dict]) -> bool:
    """그림자 일별 상태 UPSERT (rows: ticker/shares/price/… dict 목록)."""
    con = get_connection()
    try:
        for r in rows:
            con.execute(
                """INSERT OR REPLACE INTO shadow_portfolio_state
                   (date, variant, ticker, shares, price, market_value_usd,
                    weight_pct, stale_price)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (date_str, variant, r["ticker"], r.get("shares"),
                 r.get("price"), r.get("market_value_usd"),
                 r.get("weight_pct"), int(r.get("stale_price", 0))))
        con.commit()
        return True
    except Exception as e:
        try: con.rollback()
        except Exception: pass
        print(f"[database] shadow_portfolio_state 저장 실패: {e}")
        return False
    finally:
        con.close()


def save_shadow_cashflow(date_str: str, variant: str,
                         inflow_usd: float, allocation_json: str) -> None:
    con = get_connection()
    try:
        con.execute(
            "INSERT OR REPLACE INTO shadow_cashflow_log VALUES (?,?,?,?)",
            (date_str, variant, inflow_usd, allocation_json))
        con.commit()
    except Exception as e:
        print(f"[database] shadow_cashflow_log 저장 실패: {e}")
    finally:
        con.close()


def upsert_rule_attribution(fired_date: str, rule_id: str, action: str | None,
                            ticker: str | None, delta_weight_pct: float | None,
                            episode_gap_days: int = 11) -> str:
    """룰 격발 기록 — 에피소드 단위.

    같은 (rule_id, ticker) 의 최근 행 last_seen 이 episode_gap_days(달력일 —
    영업일 7 ≈ 달력 11) 이내면 지속 발동으로 보고 last_seen 만 갱신,
    아니면 새 에피소드 INSERT. 반환: "continued" / "new".
    """
    con = get_connection()
    try:
        row = con.execute(
            """SELECT id, COALESCE(last_seen_date, fired_date)
               FROM rule_attribution
               WHERE rule_id = ? AND COALESCE(ticker,'') = COALESCE(?,'')
               ORDER BY fired_date DESC, id DESC LIMIT 1""",
            (rule_id, ticker)).fetchone()
        if row:
            try:
                from datetime import date as _d
                gap = (_d.fromisoformat(fired_date)
                       - _d.fromisoformat(row[1][:10])).days
            except ValueError:
                gap = 10 ** 6
            if 0 <= gap <= episode_gap_days:
                con.execute(
                    "UPDATE rule_attribution SET last_seen_date = ? WHERE id = ?",
                    (fired_date, row[0]))
                con.commit()
                return "continued"
        con.execute(
            """INSERT INTO rule_attribution
               (fired_date, last_seen_date, rule_id, action, ticker,
                delta_weight_pct)
               VALUES (?,?,?,?,?,?)""",
            (fired_date, fired_date, rule_id, action, ticker,
             finite_or_none(delta_weight_pct)))
        con.commit()
        return "new"
    except Exception as e:
        try: con.rollback()
        except Exception: pass
        print(f"[database] rule_attribution 기록 실패: {e}")
        return "error"
    finally:
        con.close()


# ──────────────────────────────────────────────
# R2 (2026-07-05): 배당/분배금 기록 — §2-G 금융소득 종합과세 감시
# ──────────────────────────────────────────────

def save_external_cash_in_transaction(con, *, date_str, direction, amount_usd,
                                      fx_rate, amount_krw=None, memo=""):
    """Same EXTERNAL_CASH leg as the ledger UI; caller owns facts/receipt commit."""
    from record_taxonomy import EXTERNAL_CASH_DIRECTIONS
    actions = {"DEPOSIT": "BUY", "WITHDRAWAL": "SELL"}
    if not con.in_transaction:
        raise RuntimeError("external cash requires an owning transaction")
    day = validate_kst_iso_date(date_str, field_name="cash event date")
    if direction not in EXTERNAL_CASH_DIRECTIONS or direction not in actions:
        raise ValueError("invalid external cash direction")
    usd, fx = float(amount_usd), float(fx_rate)
    krw = usd * fx if amount_krw is None else float(amount_krw)
    if any(not math.isfinite(value) or value <= 0 for value in (usd, fx, krw)):
        raise ValueError("external cash amounts and FX must be finite and positive")
    if abs(krw / fx - usd) > max(0.01, usd * 0.01):
        raise ValueError("cash USD/KRW/FX do not reconcile")
    group = create_trade_group(con, [dict(date=day, ticker="CASH",
        action=actions[direction], quantity=usd, price=1.0,
        amount_krw=krw, memo=f"[현금] {EXTERNAL_CASH_DIRECTIONS[direction]} | {memo}",
        leg_type="EXTERNAL_CASH")])
    mark_portfolio_snapshot_dirty(con=con)
    return {"trade_group_id": group, "amount_usd": usd, "amount_krw": krw, "direction": direction}


def save_available_cash_balance_in_transaction(con, *, as_of_date, available_cash_usd,
                                               adjustment_type, memo=""):
    """Today's one-USD confirmation; preserve existing cash reconciliation math."""
    if as_of_date != kst_today().isoformat():
        raise ValueError("available cash confirmation must use KST today")
    result, _, _ = save_strategy_cash_reconciliation_in_transaction(con, as_of_date,
        cash_usd=available_cash_usd, cash_krw=0.0, settled_cash_available_usd=available_cash_usd,
        adjustment_type=adjustment_type, memo=memo, confirmation_source="USER_CONFIRMED")
    mark_portfolio_snapshot_dirty(con=con)
    return result


def save_dividend_in_transaction(con, date_str, source_ticker, amount_usd, fx_rate, memo=""):
    """Net cash only. Structured gross/withholding evidence is owned by the command audit."""
    if not con.in_transaction:
        raise RuntimeError("dividend requires an owning transaction")
    day = validate_kst_iso_date(date_str, field_name="dividend date")
    source = str(source_ticker or "").strip().upper()
    amount, fx = float(amount_usd), float(fx_rate)
    if not source or any(not math.isfinite(v) or v <= 0 for v in (amount, fx, amount * fx)):
        raise ValueError("dividend source, net amount and FX are required")
    row = con.execute(
        "INSERT INTO trades (date,ticker,action,quantity,price,amount_krw,memo,leg_type) "
        "VALUES (?, 'CASH', 'BUY', ?, 1.0, ?, ?, 'DIVIDEND')",
        (day, amount, amount * fx, f"[배당] {source} {memo}".strip()))
    mark_portfolio_snapshot_dirty(con=con)
    return {"trade_id": row.lastrowid, "source_ticker": source, "net_cash_usd": amount,
            "fx_rate": fx, "amount_krw": amount * fx}


def save_dividend(date_str: str, source_ticker: str, amount_usd: float,
                  fx_rate: float | None, memo: str = "") -> bool:
    """배당/분배금 입금 — CASH BUY + leg_type='DIVIDEND'.

    현금 원장에 자연 유입(포지션/FIFO 무영향), 그림자 미러 제외.
    memo 규약 '[배당] {ticker}' — get_dividend_summary 가 파싱.
    """
    try:
        date_str = validate_kst_iso_date(date_str, field_name="dividend date")
        with db_session(write=True) as con:
            save_dividend_in_transaction(con, date_str, source_ticker, amount_usd, fx_rate, memo)
        return True
    except Exception as e:
        print(f"[database] 배당 기록 실패: {e}")
        return False


def get_dividend_summary(year: int) -> dict:
    """연간 배당 합계 + 원천별 분해 (§2-G 한도 2,000만 대비 소진율 카드용)."""
    con = get_connection()
    try:
        rows = con.execute(
            "SELECT amount_krw, memo FROM trades "
            "WHERE leg_type = 'DIVIDEND' AND date LIKE ? AND date<=?",
            (f"{year}-%", kst_today().isoformat())).fetchall()
    finally:
        con.close()
    total = 0.0
    by_src: dict = {}
    for krw, memo in rows:
        v = float(krw) if krw is not None else 0.0
        total += v
        parts = (memo or "").split(" ")
        src = parts[1] if len(parts) >= 2 and parts[0] == "[배당]" else "?"
        by_src[src] = by_src.get(src, 0.0) + v
    return {"year": year, "total_krw": round(total),
            "by_source": by_src, "n": len(rows)}
