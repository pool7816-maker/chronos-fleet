"""Phase117 temporary-only Annex journal schema; NOT in migration registry.

No runtime DDL. A future shared-DB migration needs separate writer/lease/backup
integration and approval; this prototype cannot apply to an operational DB.
"""
from pathlib import Path
import tempfile
from research_observations import ResearchError

VERSION = 10  # Proposed optional number only; deliberately not registered.
NAME = "annex_shadow_journal"
TABLES = ("annex_source_record", "annex_source_batch", "annex_state_checkpoint", "annex_state_head")
STATEMENTS = [
    """CREATE TABLE annex_source_record (
        sha256 TEXT PRIMARY KEY NOT NULL CHECK(length(sha256)=64),
        kind TEXT NOT NULL,
        payload_json TEXT NOT NULL CHECK(json_valid(payload_json) AND length(payload_json)<=4000000))""",
    """CREATE TABLE annex_source_batch (
        sha256 TEXT PRIMARY KEY NOT NULL CHECK(length(sha256)=64),
        decision_at TEXT NOT NULL,
        source_sha256 TEXT NOT NULL CHECK(length(source_sha256)=64),
        payload_json TEXT NOT NULL CHECK(json_valid(payload_json) AND length(payload_json)<=4000000))""",
    """CREATE TABLE annex_state_checkpoint (
        sha256 TEXT PRIMARY KEY NOT NULL CHECK(length(sha256)=64),
        rules_sha256 TEXT NOT NULL CHECK(length(rules_sha256)=64),
        sequence INTEGER NOT NULL CHECK(sequence BETWEEN 1 AND 500),
        decision_at TEXT NOT NULL,
        previous_sha256 TEXT REFERENCES annex_state_checkpoint(sha256),
        batch_sha256 TEXT NOT NULL REFERENCES annex_source_batch(sha256),
        payload_json TEXT NOT NULL CHECK(json_valid(payload_json) AND length(payload_json)<=4000000),
        UNIQUE(rules_sha256,sequence), UNIQUE(rules_sha256,decision_at),
        CHECK((sequence=1 AND previous_sha256 IS NULL) OR (sequence>1 AND previous_sha256 IS NOT NULL)))""",
    """CREATE TABLE annex_state_head (
        rules_sha256 TEXT PRIMARY KEY NOT NULL,
        sha256 TEXT NOT NULL REFERENCES annex_state_checkpoint(sha256),
        sequence INTEGER NOT NULL CHECK(sequence BETWEEN 1 AND 500))""",
    """CREATE TRIGGER annex_batch_records BEFORE INSERT ON annex_source_batch
        WHEN EXISTS(SELECT 1 FROM json_each(NEW.payload_json,'$.records') AS refs
          WHERE NOT EXISTS(SELECT 1 FROM annex_source_record WHERE sha256=refs.value))
        BEGIN SELECT RAISE(ABORT,'ANNEX_SOURCE_RECORD_MISSING'); END""",
    """CREATE TRIGGER annex_checkpoint_link BEFORE INSERT ON annex_state_checkpoint
        WHEN (NEW.sequence>1 AND NOT EXISTS(SELECT 1 FROM annex_state_checkpoint
          WHERE sha256=NEW.previous_sha256 AND rules_sha256=NEW.rules_sha256 AND sequence=NEW.sequence-1))
          OR NOT EXISTS(SELECT 1 FROM annex_source_batch WHERE sha256=NEW.batch_sha256)
        BEGIN SELECT RAISE(ABORT,'ANNEX_CHECKPOINT_LINK'); END""",
    """CREATE TRIGGER annex_head_insert BEFORE INSERT ON annex_state_head
        WHEN NEW.sequence<>1 OR EXISTS(SELECT 1 FROM annex_state_head WHERE rules_sha256=NEW.rules_sha256)
          OR NOT EXISTS(SELECT 1 FROM annex_state_checkpoint WHERE sha256=NEW.sha256
            AND rules_sha256=NEW.rules_sha256 AND sequence=1 AND previous_sha256 IS NULL)
        BEGIN SELECT RAISE(ABORT,'ANNEX_HEAD_INITIALIZATION'); END""",
    """CREATE TRIGGER annex_head_update BEFORE UPDATE ON annex_state_head
        WHEN NEW.rules_sha256<>OLD.rules_sha256 OR NEW.sequence<>OLD.sequence+1
          OR NOT EXISTS(SELECT 1 FROM annex_state_checkpoint WHERE sha256=NEW.sha256
            AND rules_sha256=OLD.rules_sha256 AND sequence=NEW.sequence AND previous_sha256=OLD.sha256)
        BEGIN SELECT RAISE(ABORT,'ANNEX_HEAD_CAS'); END""",
    """CREATE TRIGGER annex_head_no_delete BEFORE DELETE ON annex_state_head
        BEGIN SELECT RAISE(ABORT,'ANNEX_HEAD_NO_DELETE'); END""",
]
for table in TABLES[:3]:
    for op in ("UPDATE", "DELETE"):
        STATEMENTS.append(f"CREATE TRIGGER {table}_no_{op.lower()} BEFORE {op} ON {table} "
                          "BEGIN SELECT RAISE(ABORT,'ANNEX_APPEND_ONLY'); END")
    # SQLite REPLACE can bypass DELETE triggers when recursive_triggers is OFF.
    STATEMENTS.append(f"CREATE TRIGGER {table}_no_replace BEFORE INSERT ON {table} "
                      f"WHEN EXISTS(SELECT 1 FROM {table} WHERE sha256=NEW.sha256) "
                      "BEGIN SELECT RAISE(ABORT,'ANNEX_NO_REPLACE'); END")
SQL = ";\n".join(STATEMENTS) + ";"


def require_temporary(con):
    databases = con.execute("PRAGMA database_list").fetchall()
    if len(databases) != 1 or databases[0][1] != "main":
        raise ResearchError("ANNEX_TEMP_DATABASE_ONLY")
    name = databases[0][2]
    if name:
        path = Path(name).resolve()
        root = Path(tempfile.gettempdir()).resolve()
        if root not in path.parents or "chronos-fleet-db" in {p.casefold() for p in path.parts}:
            raise ResearchError("ANNEX_TEMP_DATABASE_ONLY")


def apply_temporary(con):
    require_temporary(con)
    if not con.in_transaction:
        raise ResearchError("ANNEX_SCHEMA_TRANSACTION_REQUIRED")
    for statement in STATEMENTS:
        con.execute(statement)


def installed(con):
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE name='annex_state_head' AND type='table'").fetchone())


def validate(con):
    normalize = lambda sql: " ".join(sql.rstrip(";").split()).casefold()
    issues = []
    for statement in STATEMENTS:
        name = statement.split()[2]
        row = con.execute("SELECT sql FROM sqlite_master WHERE name=?", (name,)).fetchone()
        if not row or normalize(row[0]) != normalize(statement):
            issues.append("guard mismatch: " + name)
    return issues
