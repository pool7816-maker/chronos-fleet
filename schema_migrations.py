"""Phase 31-D — 명시적 SQLite schema migration registry.

런타임은 이 모듈의 읽기 전용 compatibility 검사만 사용한다. DDL 적용은
``migrate_db.py --apply`` 또는 명시적 bootstrap에서만 수행한다.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Sequence

from database import get_connection
from write_authority import service_writer
from decision_schema import (
    SQL as _DECISION_SQL,
    apply as _apply_decisions,
    validate as _validate_decisions,
)


from decision_evidence_schema import (SQL as _EVIDENCE_SQL, apply as _apply_evidence, validate as _validate_evidence)

from annex_history_schema import (SQL as _ANNEX_HISTORY_SQL, apply as _apply_annex_history, validate as _validate_annex_history)
from annex_generation_schema import (SQL as _AGOP_SQL, apply as _apply_agop, validate as _validate_agop)
from api_receipt_schema import (SQL as _API_RECEIPT_SQL, apply as _apply_api_receipt, validate as _validate_api_receipt)
from command_receipt_schema import (SQL as _COMMAND_SQL, apply as _apply_commands, validate as _validate_commands)
from record_effect_schema import (SQL as _RECORD_EFFECT_SQL, apply as _apply_record_effects, validate as _validate_record_effects)
from broker_dividend_import_schema import (
    NAME as _BROKER_DIVIDEND_NAME, VERSION as _BROKER_DIVIDEND_VERSION, SQL as _BROKER_DIVIDEND_SQL,
    apply as _apply_broker_dividend, validate as _validate_broker_dividend,
)
from broker_trade_import_schema import (
    NAME as _BROKER_TRADE_NAME, VERSION as _BROKER_TRADE_VERSION, SQL as _BROKER_TRADE_SQL,
    apply as _apply_broker_trade, validate as _validate_broker_trade,
)
from broker_toss_trade_schema import (
    NAME as _TOSS_TRADE_NAME, VERSION as _TOSS_TRADE_VERSION, SQL as _TOSS_TRADE_SQL,
    apply as _apply_toss_trade, validate as _validate_toss_trade,
)
from broker_fx_schema import (
    NAME as _FX_NAME, VERSION as _FX_VERSION, SQL as _FX_SQL,
    apply as _apply_fx, validate as _validate_fx,
)

APP_SCHEMA_VERSION = "v2026.08.24-Phase68"

# Migration 1의 동결된 baseline 계약. 미래 schema 변경은 이 값을 고치지 말고
# 새 Migration(version=N)의 signature/apply/validate로 추가한다.
REQUIRED_SCHEMA = {
    "action_log": ("date", "suggested_action", "executed", "reason", "memo"),
    "ammo_snapshot": ("id", "light", "triggered_date", "released_date", "snap_krw"),
    "early_warning_log": ("date", "layer0_score", "layer0_active"),
    "external_intelligence": (
        "id", "date", "source", "report_type", "raw_text", "claude_summary"),
    "factor_position": ("date", "position", "switched_at"),
    "hysteresis_state": ("date", "indicator", "state", "triggered_at"),
    "ledger_exception": ("trade_id", "reason", "approved_at", "note"),
    "manual_indicators": ("id", "date", "keyword", "value", "memo"),
    "market_indicators": ("id", "date", "keyword", "value", "created_at"),
    "period_document": (
        "id", "period_type", "period_key", "fleet_state", "commander_note"),
    "period_snapshot": (
        "id", "date", "growth_score", "inflation_score", "bubble_z",
        "bubble_tier", "bubble_qld_max"),
    "portfolio_daily_state": (
        "id", "date", "ticker", "shares", "weight_pct", "daily_ret_pct"),
    "portfolio_etf": (
        "id", "date", "ticker", "price", "mdd_52w", "price_asof"),
    "portfolio_holdings": ("date", "ticker", "weight_pct", "amount_krw"),
    "portfolio_snapshot_meta": (
        "date", "status", "published_at", "source_revision", "price_asof"),
    "position_checkpoint": (
        "ticker", "as_of_date", "quantity", "cost_krw", "cost_usd"),
    "put_call_history": ("id", "date", "pc_equity", "skew"),
    "qqq_sma": ("id", "date", "current", "sma20", "status"),
    "regime_log": (
        "date", "priority", "label", "gear_state", "layer0_score",
        "layer1_score", "light_4tier", "scenario_type", "panic_release",
        "golden_signal", "skew_divergence", "vix_move_joint"),
    "rule_attribution": (
        "id", "fired_date", "rule_id", "status", "pnl_30d_pctp",
        "pnl_90d_pctp"),
    "scenario_log": ("id", "date", "scenario_type", "trigger_event"),
    "shadow_cashflow_log": ("date", "variant", "inflow_usd"),
    "shadow_portfolio_state": (
        "date", "variant", "ticker", "shares", "stale_price"),
    "smart_split_log": ("date", "base_rank1", "smart_rank1", "differs"),
    "trades": (
        "id", "date", "ticker", "action", "quantity", "price", "amount_krw",
        "trade_group_id", "leg_type"),
    "trades_revision": ("id", "rev"),
}
REQUIRED_INDEXES = {
    "idx_market_indicators_keyword_date",
    "idx_portfolio_etf_ticker_date",
    "idx_regime_log_date",
    "idx_rule_attr_open",
}
REQUIRED_TRIGGERS = {
    "trades_rev_insert",
    "trades_rev_update",
    "trades_rev_delete",
}


class SchemaMigrationError(RuntimeError):
    pass


class SchemaVersionError(SchemaMigrationError):
    pass


def _baseline_signature() -> str:
    payload = {
        "tables": {key: list(value) for key, value in REQUIRED_SCHEMA.items()},
        "indexes": sorted(REQUIRED_INDEXES),
        "triggers": sorted(REQUIRED_TRIGGERS),
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _noop_baseline(_con: sqlite3.Connection) -> None:
    """기존 current schema를 version registry에 채택한다."""


_COLLECT_LEASE_SQL = """
CREATE TABLE IF NOT EXISTS collect_lease (
    lease_name    TEXT PRIMARY KEY,
    owner_id      TEXT NOT NULL,
    hostname      TEXT NOT NULL,
    pid           INTEGER NOT NULL,
    run_id        TEXT NOT NULL,
    source        TEXT NOT NULL,
    acquired_at   TEXT NOT NULL,
    heartbeat_at  TEXT NOT NULL,
    expires_at    TEXT NOT NULL
)
""".strip()


def _apply_collect_lease(con: sqlite3.Connection) -> None:
    con.execute(_COLLECT_LEASE_SQL)


def _validate_collect_lease(con: sqlite3.Connection) -> list[str]:
    columns = {
        row[1] for row in con.execute("PRAGMA table_info(collect_lease)")}
    required = {
        "lease_name", "owner_id", "hostname", "pid", "run_id", "source",
        "acquired_at", "heartbeat_at", "expires_at",
    }
    missing = sorted(required - columns)
    return ([f"missing table: collect_lease"] if not columns else
            ([f"missing columns: collect_lease.{','.join(missing)}"]
             if missing else []))


_DATA_LINEAGE_SQL = """
CREATE TABLE IF NOT EXISTS indicator_meta (
    date                TEXT NOT NULL,
    keyword             TEXT NOT NULL,
    source              TEXT NOT NULL,
    source_series       TEXT,
    observation_date    TEXT,
    retrieved_at        TEXT NOT NULL,
    run_id              TEXT NOT NULL,
    fetch_status        TEXT NOT NULL
                        CHECK(fetch_status IN ('ok','degraded','failed')),
    derivation_version  TEXT,
    inputs_json         TEXT,
    PRIMARY KEY(date, keyword)
);
CREATE INDEX IF NOT EXISTS idx_indicator_meta_run
    ON indicator_meta(run_id);
CREATE INDEX IF NOT EXISTS idx_indicator_meta_observation
    ON indicator_meta(keyword, observation_date);
CREATE TRIGGER IF NOT EXISTS indicator_meta_invalidate_insert
AFTER INSERT ON market_indicators
BEGIN
    DELETE FROM indicator_meta
    WHERE date=NEW.date AND keyword=NEW.keyword;
END;
CREATE TRIGGER IF NOT EXISTS indicator_meta_invalidate_update
AFTER UPDATE OF value ON market_indicators
BEGIN
    DELETE FROM indicator_meta
    WHERE date=NEW.date AND keyword=NEW.keyword;
END;
CREATE TRIGGER IF NOT EXISTS indicator_meta_cleanup_delete
AFTER DELETE ON market_indicators
BEGIN
    DELETE FROM indicator_meta
    WHERE date=OLD.date AND keyword=OLD.keyword;
END;

CREATE TABLE IF NOT EXISTS collection_run (
    run_id              TEXT PRIMARY KEY,
    materialization_date TEXT NOT NULL,
    source              TEXT NOT NULL,
    hostname            TEXT NOT NULL,
    pid                 INTEGER NOT NULL,
    db_path             TEXT NOT NULL,
    lease_status        TEXT NOT NULL,
    started_at          TEXT NOT NULL,
    finished_at         TEXT NOT NULL,
    status              TEXT NOT NULL
                        CHECK(status IN ('ok','degraded','failed')),
    exit_code           INTEGER NOT NULL,
    missing_keys_json   TEXT NOT NULL DEFAULT '[]',
    fallback_keys_json  TEXT NOT NULL DEFAULT '[]',
    source_asof_json    TEXT NOT NULL DEFAULT '{}',
    error               TEXT
);
CREATE INDEX IF NOT EXISTS idx_collection_run_finished
    ON collection_run(finished_at);

CREATE TABLE IF NOT EXISTS collection_stage (
    run_id              TEXT NOT NULL,
    name                TEXT NOT NULL,
    status              TEXT NOT NULL
                        CHECK(status IN ('ok','degraded','failed')),
    critical            INTEGER NOT NULL CHECK(critical IN (0,1)),
    rows_written        INTEGER NOT NULL DEFAULT 0,
    error               TEXT,
    PRIMARY KEY(run_id, name),
    FOREIGN KEY(run_id) REFERENCES collection_run(run_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_collection_stage_status
    ON collection_stage(status, name);
""".strip()


def _apply_data_lineage(con: sqlite3.Connection) -> None:
    # executescript는 열린 transaction을 암묵 commit할 수 있으므로 migration의
    # 단일 BEGIN IMMEDIATE/rollback 계약을 보존하도록 완결 문장별 execute한다.
    # complete_statement는 trigger BEGIN...END 내부 세미콜론도 안전하게 묶는다.
    statement = ""
    for line in _DATA_LINEAGE_SQL.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            con.execute(statement)
            statement = ""
    if statement.strip():
        raise SchemaMigrationError("incomplete data_lineage migration SQL")


def _validate_data_lineage(con: sqlite3.Connection) -> list[str]:
    required = {
        "indicator_meta": {
            "date", "keyword", "source", "source_series", "observation_date",
            "retrieved_at", "run_id", "fetch_status", "derivation_version",
            "inputs_json",
        },
        "collection_run": {
            "run_id", "materialization_date", "source", "hostname", "pid",
            "db_path", "lease_status", "started_at", "finished_at", "status",
            "exit_code", "missing_keys_json", "fallback_keys_json",
            "source_asof_json", "error",
        },
        "collection_stage": {
            "run_id", "name", "status", "critical", "rows_written", "error",
        },
    }
    issues = []
    for table, columns in required.items():
        actual = {
            row[1] for row in con.execute(f"PRAGMA table_info({table})")}
        if not actual:
            issues.append(f"missing table: {table}")
            continue
        missing = sorted(columns - actual)
        if missing:
            issues.append(f"missing columns: {table}.{','.join(missing)}")
    expected_indexes = {
        "idx_indicator_meta_run",
        "idx_indicator_meta_observation",
        "idx_collection_run_finished",
        "idx_collection_stage_status",
    }
    actual_indexes = {
        row[0] for row in con.execute(
            "SELECT name FROM sqlite_master WHERE type='index'")}
    for index in sorted(expected_indexes - actual_indexes):
        issues.append(f"missing index: {index}")
    expected_triggers = {
        "indicator_meta_invalidate_insert",
        "indicator_meta_invalidate_update",
        "indicator_meta_cleanup_delete",
    }
    actual_triggers = {
        row[0] for row in con.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'")}
    for trigger in sorted(expected_triggers - actual_triggers):
        issues.append(f"missing trigger: {trigger}")
    return issues


_STRATEGY_POLICY_SQL = """
CREATE TABLE IF NOT EXISTS strategy_policy_snapshot (
    as_of_date          TEXT NOT NULL,
    policy_version      TEXT NOT NULL,
    live_policy_version TEXT NOT NULL,
    mode                TEXT NOT NULL CHECK(mode IN ('adaptive_shadow','adaptive_live')),
    migration_phase     TEXT NOT NULL,
    market_state        TEXT NOT NULL CHECK(market_state IN ('Green','Amber','Orange','Red')),
    data_quality_level  TEXT NOT NULL,
    source_sha256       TEXT NOT NULL,
    policy_json         TEXT NOT NULL,
    readiness_json      TEXT NOT NULL,
    created_at          TEXT NOT NULL,
    PRIMARY KEY(as_of_date, policy_version)
);
CREATE INDEX IF NOT EXISTS idx_strategy_policy_snapshot_latest
    ON strategy_policy_snapshot(policy_version, as_of_date DESC);

CREATE TABLE IF NOT EXISTS strategy_migration_state (
    policy_version          TEXT PRIMARY KEY,
    phase                   TEXT NOT NULL,
    structure_ready_streak  INTEGER NOT NULL DEFAULT 0,
    structure_ready         INTEGER NOT NULL DEFAULT 0 CHECK(structure_ready IN (0,1)),
    momentum_ready          INTEGER NOT NULL DEFAULT 0 CHECK(momentum_ready IN (0,1)),
    execution_ready         INTEGER NOT NULL DEFAULT 0 CHECK(execution_ready IN (0,1)),
    fully_live              INTEGER NOT NULL DEFAULT 0 CHECK(fully_live IN (0,1)),
    evidence_json           TEXT NOT NULL DEFAULT '{}',
    updated_at              TEXT NOT NULL
);
""".strip()


_SATELLITE_METADATA_SQL = """
CREATE TABLE IF NOT EXISTS satellite_asset_metadata (
    ticker                       TEXT PRIMARY KEY,
    concentration_group          TEXT NOT NULL DEFAULT '',
    risk_exposure_tags_json      TEXT NOT NULL DEFAULT '[]',
    external_evaluation_ref      TEXT,
    external_evaluation_asof     TEXT,
    classification_status        TEXT NOT NULL DEFAULT 'UNCLASSIFIED'
                                 CHECK(classification_status IN
                                       ('CONFIRMED','UNCLASSIFIED','RETIRED')),
    created_at                   TEXT NOT NULL,
    updated_at                   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS satellite_asset_metadata_history (
    id                           INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker                       TEXT NOT NULL,
    concentration_group          TEXT NOT NULL DEFAULT '',
    risk_exposure_tags_json      TEXT NOT NULL DEFAULT '[]',
    external_evaluation_ref      TEXT,
    external_evaluation_asof     TEXT,
    classification_status        TEXT NOT NULL,
    changed_at                   TEXT NOT NULL,
    change_note                  TEXT
);
CREATE INDEX IF NOT EXISTS idx_satellite_metadata_group
    ON satellite_asset_metadata(concentration_group, classification_status);
CREATE INDEX IF NOT EXISTS idx_satellite_metadata_history_ticker
    ON satellite_asset_metadata_history(ticker, changed_at DESC);

INSERT OR IGNORE INTO satellite_asset_metadata(
    ticker, concentration_group, risk_exposure_tags_json,
    classification_status, created_at, updated_at)
SELECT DISTINCT UPPER(ticker), '', '[]', 'UNCLASSIFIED',
       datetime('now'), datetime('now')
FROM trades
WHERE memo LIKE '%[SATELLITE]%' AND UPPER(ticker) NOT IN ('CASH','CASH_EQUIV');
""".strip()


def _apply_satellite_metadata(con: sqlite3.Connection) -> None:
    statement = ""
    for line in _SATELLITE_METADATA_SQL.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            con.execute(statement)
            statement = ""
    if statement.strip():
        raise SchemaMigrationError("incomplete satellite_metadata migration SQL")


def _validate_satellite_metadata(con: sqlite3.Connection) -> list[str]:
    required = {
        "satellite_asset_metadata": {
            "ticker", "concentration_group", "risk_exposure_tags_json",
            "external_evaluation_ref", "external_evaluation_asof",
            "classification_status", "created_at", "updated_at",
        },
        "satellite_asset_metadata_history": {
            "id", "ticker", "concentration_group", "risk_exposure_tags_json",
            "external_evaluation_ref", "external_evaluation_asof",
            "classification_status", "changed_at", "change_note",
        },
    }
    issues = []
    for table, columns in required.items():
        actual = {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
        if not actual:
            issues.append(f"missing table: {table}")
            continue
        missing = sorted(columns - actual)
        if missing:
            issues.append(f"missing columns: {table}.{','.join(missing)}")
    indexes = {
        row[0] for row in con.execute(
            "SELECT name FROM sqlite_master WHERE type='index'")}
    for name in (
        "idx_satellite_metadata_group",
        "idx_satellite_metadata_history_ticker",
    ):
        if name not in indexes:
            issues.append(f"missing index: {name}")
    return issues


def _apply_strategy_policy(con: sqlite3.Connection) -> None:
    statement = ""
    for line in _STRATEGY_POLICY_SQL.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            con.execute(statement)
            statement = ""
    if statement.strip():
        raise SchemaMigrationError("incomplete strategy_policy migration SQL")


def _validate_strategy_policy(con: sqlite3.Connection) -> list[str]:
    required = {
        "strategy_policy_snapshot": {
            "as_of_date", "policy_version", "live_policy_version", "mode",
            "migration_phase", "market_state", "data_quality_level",
            "source_sha256", "policy_json", "readiness_json", "created_at",
        },
        "strategy_migration_state": {
            "policy_version", "phase", "structure_ready_streak",
            "structure_ready", "momentum_ready", "execution_ready",
            "fully_live", "evidence_json", "updated_at",
        },
    }
    issues = []
    for table, columns in required.items():
        actual = {
            row[1] for row in con.execute(f"PRAGMA table_info({table})")}
        if not actual:
            issues.append(f"missing table: {table}")
            continue
        missing = sorted(columns - actual)
        if missing:
            issues.append(f"missing columns: {table}.{','.join(missing)}")
    indexes = {
        row[0] for row in con.execute(
            "SELECT name FROM sqlite_master WHERE type='index'")}
    if "idx_strategy_policy_snapshot_latest" not in indexes:
        issues.append("missing index: idx_strategy_policy_snapshot_latest")
    return issues


_STRATEGY_TRANSITION_MODE_SQL = """
DROP INDEX IF EXISTS idx_strategy_policy_snapshot_latest;
ALTER TABLE strategy_policy_snapshot
    RENAME TO strategy_policy_snapshot_phase68_old;
CREATE TABLE strategy_policy_snapshot (
    as_of_date          TEXT NOT NULL,
    policy_version      TEXT NOT NULL,
    live_policy_version TEXT NOT NULL,
    mode                TEXT NOT NULL CHECK(mode IN
                        ('adaptive_shadow','adaptive_transition_live','adaptive_live')),
    migration_phase     TEXT NOT NULL,
    market_state        TEXT NOT NULL CHECK(market_state IN ('Green','Amber','Orange','Red')),
    data_quality_level  TEXT NOT NULL,
    source_sha256       TEXT NOT NULL,
    policy_json         TEXT NOT NULL,
    readiness_json      TEXT NOT NULL,
    created_at          TEXT NOT NULL,
    PRIMARY KEY(as_of_date, policy_version)
);
INSERT INTO strategy_policy_snapshot(
    as_of_date, policy_version, live_policy_version, mode, migration_phase,
    market_state, data_quality_level, source_sha256, policy_json,
    readiness_json, created_at)
SELECT as_of_date, policy_version, live_policy_version, mode, migration_phase,
       market_state, data_quality_level, source_sha256, policy_json,
       readiness_json, created_at
FROM strategy_policy_snapshot_phase68_old;
DROP TABLE strategy_policy_snapshot_phase68_old;
CREATE INDEX idx_strategy_policy_snapshot_latest
    ON strategy_policy_snapshot(policy_version, as_of_date DESC);
""".strip()


def _apply_strategy_transition_mode(con: sqlite3.Connection) -> None:
    statement = ""
    for line in _STRATEGY_TRANSITION_MODE_SQL.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            con.execute(statement)
            statement = ""
    if statement.strip():
        raise SchemaMigrationError("incomplete strategy_transition_mode migration SQL")


def _validate_strategy_transition_mode(con: sqlite3.Connection) -> list[str]:
    row = con.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' "
        "AND name='strategy_policy_snapshot'"
    ).fetchone()
    if not row:
        return ["missing table: strategy_policy_snapshot"]
    sql = str(row[0] or "")
    issues = []
    if "adaptive_transition_live" not in sql:
        issues.append("strategy_policy_snapshot mode missing adaptive_transition_live")
    issues.extend(_validate_strategy_policy(con))
    return issues


_DEEP_BUY_AMMO_CYCLE_SQL = """
CREATE TABLE IF NOT EXISTS deep_buy_ammo_cycle (
    cycle_id                    TEXT PRIMARY KEY,
    policy_version              TEXT NOT NULL,
    status                      TEXT NOT NULL CHECK(status IN ('ACTIVE','CLOSED')),
    as_of_date                  TEXT NOT NULL,
    portfolio_revision          INTEGER,
    cash_reconciliation_date    TEXT,
    cash_equiv_usd              REAL NOT NULL CHECK(cash_equiv_usd >= 0),
    defensive_sale_net_usd      REAL NOT NULL DEFAULT 0
                                 CHECK(defensive_sale_net_usd >= 0),
    initial_ammo_usd            REAL NOT NULL CHECK(initial_ammo_usd >= 0),
    source_plan_id              TEXT,
    source_plan_hash            TEXT,
    snapshot_hash               TEXT NOT NULL UNIQUE,
    evidence_json               TEXT NOT NULL DEFAULT '{}',
    approved_at                 TEXT NOT NULL,
    closed_at                   TEXT,
    close_reason                TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_deep_buy_ammo_one_active
    ON deep_buy_ammo_cycle(status) WHERE status='ACTIVE';
CREATE INDEX IF NOT EXISTS idx_deep_buy_ammo_approved
    ON deep_buy_ammo_cycle(approved_at DESC);

CREATE TABLE IF NOT EXISTS deep_buy_ammo_event (
    event_id                    TEXT PRIMARY KEY,
    cycle_id                    TEXT NOT NULL,
    event_type                  TEXT NOT NULL CHECK(event_type IN
                                 ('SUPPLEMENTAL_AMMO','TRANCHE_RECORDED')),
    amount_usd                  REAL NOT NULL CHECK(amount_usd >= 0),
    tranche                     TEXT,
    source_plan_id              TEXT,
    source_plan_hash            TEXT,
    evidence_json               TEXT NOT NULL DEFAULT '{}',
    memo                        TEXT,
    approved_at                 TEXT NOT NULL,
    FOREIGN KEY(cycle_id) REFERENCES deep_buy_ammo_cycle(cycle_id)
);
CREATE INDEX IF NOT EXISTS idx_deep_buy_ammo_event_cycle
    ON deep_buy_ammo_event(cycle_id, approved_at);
""".strip()


def _apply_deep_buy_ammo_cycle(con: sqlite3.Connection) -> None:
    statement = ""
    for line in _DEEP_BUY_AMMO_CYCLE_SQL.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            con.execute(statement)
            statement = ""
    if statement.strip():
        raise SchemaMigrationError("incomplete deep_buy_ammo_cycle migration SQL")


def _validate_deep_buy_ammo_cycle(con: sqlite3.Connection) -> list[str]:
    required = {
        "deep_buy_ammo_cycle": {
            "cycle_id", "policy_version", "status", "as_of_date",
            "portfolio_revision", "cash_reconciliation_date",
            "cash_equiv_usd", "defensive_sale_net_usd", "initial_ammo_usd",
            "source_plan_id", "source_plan_hash", "snapshot_hash",
            "evidence_json", "approved_at", "closed_at", "close_reason",
        },
        "deep_buy_ammo_event": {
            "event_id", "cycle_id", "event_type", "amount_usd", "tranche",
            "source_plan_id", "source_plan_hash", "evidence_json", "memo",
            "approved_at",
        },
    }
    issues = []
    for table, columns in required.items():
        actual = {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
        if not actual:
            issues.append(f"missing table: {table}")
            continue
        missing = sorted(columns - actual)
        if missing:
            issues.append(f"missing columns: {table}.{','.join(missing)}")
    indexes = {
        row[0] for row in con.execute(
            "SELECT name FROM sqlite_master WHERE type='index'")
    }
    for name in (
        "idx_deep_buy_ammo_one_active",
        "idx_deep_buy_ammo_approved",
        "idx_deep_buy_ammo_event_cycle",
    ):
        if name not in indexes:
            issues.append(f"missing index: {name}")
    return issues


def _validate_current_contract(con: sqlite3.Connection) -> list[str]:
    issues = []
    objects = {
        (row[0], row[1])
        for row in con.execute(
            "SELECT type, name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")
    }
    for table, required in REQUIRED_SCHEMA.items():
        if ("table", table) not in objects:
            issues.append(f"missing table: {table}")
            continue
        columns = {
            row[1] for row in con.execute(f'PRAGMA table_info("{table}")')}
        missing = sorted(set(required) - columns)
        if missing:
            issues.append(f"missing columns: {table}.{','.join(missing)}")
    for name in sorted(REQUIRED_INDEXES):
        if ("index", name) not in objects:
            issues.append(f"missing index: {name}")
    for name in sorted(REQUIRED_TRIGGERS):
        if ("trigger", name) not in objects:
            issues.append(f"missing trigger: {name}")
    return issues


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    signature: str
    apply: Callable[[sqlite3.Connection], None]
    validate: Callable[[sqlite3.Connection], list[str]]
    required_for_runtime: bool = True

    @property
    def checksum(self) -> str:
        raw = f"{self.version}\0{self.name}\0{self.signature}".encode()
        return hashlib.sha256(raw).hexdigest()


MIGRATIONS = (
    Migration(
        version=1,
        name="adopt_current_schema",
        signature=_baseline_signature(),
        apply=_noop_baseline,
        validate=_validate_current_contract,
    ),
    Migration(
        version=2,
        name="collect_lease",
        signature=_COLLECT_LEASE_SQL,
        apply=_apply_collect_lease,
        validate=_validate_collect_lease,
    ),
    Migration(
        version=3,
        name="data_lineage",
        signature=_DATA_LINEAGE_SQL,
        apply=_apply_data_lineage,
        validate=_validate_data_lineage,
    ),
    Migration(
        version=4,
        name="adaptive_strategy_policy",
        signature=_STRATEGY_POLICY_SQL,
        apply=_apply_strategy_policy,
        validate=_validate_strategy_policy,
    ),
    Migration(
        version=5,
        name="satellite_asset_metadata",
        signature=_SATELLITE_METADATA_SQL,
        apply=_apply_satellite_metadata,
        validate=_validate_satellite_metadata,
    ),
    Migration(
        version=6,
        name="adaptive_transition_mode",
        signature=_STRATEGY_TRANSITION_MODE_SQL,
        apply=_apply_strategy_transition_mode,
        validate=_validate_strategy_transition_mode,
    ),
    Migration(
        version=7,
        name="deep_buy_ammo_cycle",
        signature=_DEEP_BUY_AMMO_CYCLE_SQL,
        apply=_apply_deep_buy_ammo_cycle,
        validate=_validate_deep_buy_ammo_cycle,
    ),
    Migration(
        version=8,
        name="decision_event_journal",
        signature=_DECISION_SQL,
        apply=_apply_decisions,
        validate=_validate_decisions,
        required_for_runtime=False,
    ),
    Migration(version=9, name="decision_evidence", signature=_EVIDENCE_SQL,
              apply=_apply_evidence, validate=_validate_evidence, required_for_runtime=False),
    Migration(version=10, name="annex_shadow_history", signature=_ANNEX_HISTORY_SQL,
              apply=_apply_annex_history, validate=_validate_annex_history, required_for_runtime=False),
    Migration(version=11, name="annex_generation_history", signature=_AGOP_SQL,
              apply=_apply_agop, validate=_validate_agop, required_for_runtime=False),
    Migration(version=12, name="platform_record_receipts", signature=_API_RECEIPT_SQL,
              apply=_apply_api_receipt, validate=_validate_api_receipt, required_for_runtime=False),
    Migration(version=13, name="platform_command_audit", signature=_COMMAND_SQL,
              apply=_apply_commands, validate=_validate_commands, required_for_runtime=False),
    Migration(version=14, name="platform_record_effects", signature=_RECORD_EFFECT_SQL,
              apply=_apply_record_effects, validate=_validate_record_effects, required_for_runtime=False),
    Migration(version=_BROKER_DIVIDEND_VERSION, name=_BROKER_DIVIDEND_NAME, signature=_BROKER_DIVIDEND_SQL,
              apply=_apply_broker_dividend, validate=_validate_broker_dividend, required_for_runtime=False),
    Migration(version=_BROKER_TRADE_VERSION, name=_BROKER_TRADE_NAME, signature=_BROKER_TRADE_SQL,
              apply=_apply_broker_trade, validate=_validate_broker_trade, required_for_runtime=False),
    Migration(version=_TOSS_TRADE_VERSION, name=_TOSS_TRADE_NAME, signature=_TOSS_TRADE_SQL,
              apply=_apply_toss_trade, validate=_validate_toss_trade, required_for_runtime=False),
    Migration(version=_FX_VERSION, name=_FX_NAME, signature=_FX_SQL,
              apply=_apply_fx, validate=_validate_fx, required_for_runtime=False),
)
EXPECTED_SCHEMA_VERSION = MIGRATIONS[-1].version


@dataclass(frozen=True)
class SchemaStatus:
    compatible: bool
    current_version: int
    expected_version: int
    pending_versions: tuple[int, ...]
    issues: tuple[str, ...]
    reason: str


def _metadata_exists(con: sqlite3.Connection) -> bool:
    return con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' "
        "AND name='schema_migrations'").fetchone() is not None


def _create_metadata(con: sqlite3.Connection) -> None:
    con.execute("""
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version      INTEGER PRIMARY KEY,
            name         TEXT NOT NULL,
            checksum     TEXT NOT NULL,
            applied_at   TEXT NOT NULL,
            app_version  TEXT
        )
    """)


def inspect_schema(
    con: sqlite3.Connection | None = None,
    migrations: Sequence[Migration] = MIGRATIONS,
) -> SchemaStatus:
    """SELECT/PRAGMA만으로 schema version/checksum/contract를 점검한다."""
    own = con is None
    con = con or get_connection()
    try:
        expected = migrations[-1].version if migrations else 0
        applied = {}
        if _metadata_exists(con):
            applied = {
                row[0]: (row[1], row[2])
                for row in con.execute(
                    "SELECT version, name, checksum FROM schema_migrations "
                    "ORDER BY version")
            }
        known = {migration.version: migration for migration in migrations}
        issues = []
        # 미버전 DB는 첫 migration의 채택 조건을, 버전 DB는 적용된 migration의
        # 계약을 모두 재검증한다. pending migration의 사후조건은 적용 전 검사하지 않는다.
        validation_targets = (
            [known[version] for version in sorted(applied) if version in known]
            if applied else list(migrations[:1])
        )
        for migration in validation_targets:
            issues.extend(
                f"migration {migration.version}: {issue}"
                for issue in migration.validate(con)
            )
        for version, (name, checksum) in applied.items():
            migration = known.get(version)
            if migration is None:
                issues.append(f"unknown applied migration: {version}")
            elif name != migration.name or checksum != migration.checksum:
                issues.append(f"checksum mismatch: migration {version}")
        pending = tuple(m.version for m in migrations if m.version not in applied)
        current = max(applied, default=0)
        required_pending = tuple(m.version for m in migrations
                                 if m.required_for_runtime and m.version in pending)
        compatible = not issues and not required_pending
        reason = ("compatible; optional migration pending" if pending else "compatible") if compatible else (
            "migration required" if not issues else "schema migration mismatch")
        return SchemaStatus(
            compatible, current, expected, pending, tuple(issues), reason)
    finally:
        if own:
            con.close()


def require_schema_compatible() -> SchemaStatus:
    status = inspect_schema()
    if not status.compatible:
        detail = "; ".join(status.issues) or f"pending={status.pending_versions}"
        raise SchemaVersionError(
            f"DB schema {status.current_version}/{status.expected_version}: "
            f"{status.reason} ({detail}). "
            "python -X utf8 migrate_db.py --plan 후 --apply 하세요."
        )
    return status


@service_writer("MIGRATION")
def apply_migrations(
    *,
    backup: bool = True,
    migrations: Sequence[Migration] = MIGRATIONS,
) -> SchemaStatus:
    """미적용 migration을 한 트랜잭션으로 적용하고 checksum을 기록한다."""
    from database import require_database_target
    target = require_database_target(write=True)
    if target.mode == "shared":
        from collect_lease import assert_primary_writer
        assert_primary_writer()
    preflight = inspect_schema(migrations=migrations)
    if preflight.compatible and not preflight.pending_versions:
        return preflight
    if preflight.issues:
        raise SchemaMigrationError("; ".join(preflight.issues))

    if backup:
        check = get_connection()
        try:
            result = check.execute("PRAGMA integrity_check").fetchone()
        finally:
            check.close()
        if not result or result[0] != "ok":
            raise SchemaMigrationError(f"integrity_check failed: {result}")
        from backup_db import backup_db
        backup_path = backup_db()
        if not backup_path:
            raise SchemaMigrationError("pre-migration backup failed")

    con = get_connection()
    try:
        con.execute("BEGIN IMMEDIATE")
        _create_metadata(con)
        applied = {
            row[0]: (row[1], row[2])
            for row in con.execute(
                "SELECT version, name, checksum FROM schema_migrations")
        }
        for migration in migrations:
            if migration.version in applied:
                name, checksum = applied[migration.version]
                if name != migration.name or checksum != migration.checksum:
                    raise SchemaMigrationError(
                        f"checksum mismatch: migration {migration.version}")
                continue
            migration.apply(con)
            issues = migration.validate(con)
            if issues:
                raise SchemaMigrationError(
                    f"migration {migration.version} validation failed: "
                    + "; ".join(issues))
            con.execute(
                "INSERT INTO schema_migrations"
                "(version,name,checksum,applied_at,app_version) VALUES(?,?,?,?,?)",
                (migration.version, migration.name, migration.checksum,
                 datetime.now().astimezone().isoformat(timespec="seconds"),
                 APP_SCHEMA_VERSION),
            )
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

    post = inspect_schema(migrations=migrations)
    if not post.compatible or post.pending_versions:
        raise SchemaMigrationError(
            f"post-migration schema incompatible: {post.reason} {post.issues}")
    return post
