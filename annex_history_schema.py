"""Optional migration 10: normalized, immutable shadow history. No runtime DDL.

The Phase117 temporary prototype remains separate. Production state is not
activated by installing this schema. Apply through the explicit migration tool.
"""
from research_observations import ResearchError
from annex_journal_schema import require_temporary

VERSION = 10
NAME = "annex_shadow_history"
MAX_CHECKPOINTS = 100000
TABLES = ("annex_shadow_record", "annex_shadow_batch", "annex_shadow_checkpoint", "annex_shadow_head", "annex_shadow_publication")
STATEMENTS = [
    """CREATE TABLE annex_shadow_record (
        sha256 TEXT PRIMARY KEY NOT NULL CHECK(length(sha256)=64),
        kind TEXT NOT NULL,
        payload_json TEXT NOT NULL CHECK(json_valid(payload_json) AND length(payload_json)<=4000000))""",
    """CREATE TABLE annex_shadow_batch (
        sha256 TEXT PRIMARY KEY NOT NULL CHECK(length(sha256)=64),
        decision_at TEXT NOT NULL,
        source_sha256 TEXT NOT NULL CHECK(length(source_sha256)=64),
        payload_json TEXT NOT NULL CHECK(json_valid(payload_json) AND length(payload_json)<=4000000))""",
    """CREATE TABLE annex_shadow_checkpoint (
        sha256 TEXT PRIMARY KEY NOT NULL CHECK(length(sha256)=64),
        rules_sha256 TEXT NOT NULL CHECK(length(rules_sha256)=64),
        sequence INTEGER NOT NULL CHECK(sequence BETWEEN 1 AND 100000),
        decision_at TEXT NOT NULL,
        previous_sha256 TEXT REFERENCES annex_shadow_checkpoint(sha256),
        batch_sha256 TEXT NOT NULL REFERENCES annex_shadow_batch(sha256),
        payload_json TEXT NOT NULL CHECK(json_valid(payload_json) AND length(payload_json)<=4000000),
        UNIQUE(rules_sha256,sequence), UNIQUE(rules_sha256,decision_at),
        CHECK((sequence=1 AND previous_sha256 IS NULL) OR (sequence>1 AND previous_sha256 IS NOT NULL)))""",
    """CREATE TABLE annex_shadow_head (
        rules_sha256 TEXT PRIMARY KEY NOT NULL,
        sha256 TEXT NOT NULL REFERENCES annex_shadow_checkpoint(sha256),
        sequence INTEGER NOT NULL CHECK(sequence BETWEEN 1 AND 100000))""",
    """CREATE TRIGGER annex_shadow_batch_records BEFORE INSERT ON annex_shadow_batch
        WHEN EXISTS(SELECT 1 FROM json_each(NEW.payload_json,'$.batch.records') AS refs
          WHERE NOT EXISTS(SELECT 1 FROM annex_shadow_record WHERE sha256=refs.value))
        BEGIN SELECT RAISE(ABORT,'ANNEX_SOURCE_RECORD_MISSING'); END""",
    """CREATE TRIGGER annex_shadow_checkpoint_link BEFORE INSERT ON annex_shadow_checkpoint
        WHEN (NEW.sequence>1 AND NOT EXISTS(SELECT 1 FROM annex_shadow_checkpoint
          WHERE sha256=NEW.previous_sha256 AND rules_sha256=NEW.rules_sha256 AND sequence=NEW.sequence-1))
          OR NOT EXISTS(SELECT 1 FROM annex_shadow_batch WHERE sha256=NEW.batch_sha256)
        BEGIN SELECT RAISE(ABORT,'ANNEX_CHECKPOINT_LINK'); END""",
    """CREATE TRIGGER annex_shadow_head_insert BEFORE INSERT ON annex_shadow_head
        WHEN NEW.sequence<>1 OR EXISTS(SELECT 1 FROM annex_shadow_head WHERE rules_sha256=NEW.rules_sha256)
          OR NOT EXISTS(SELECT 1 FROM annex_shadow_checkpoint WHERE sha256=NEW.sha256
            AND rules_sha256=NEW.rules_sha256 AND sequence=1 AND previous_sha256 IS NULL)
        BEGIN SELECT RAISE(ABORT,'ANNEX_HEAD_INITIALIZATION'); END""",
    """CREATE TRIGGER annex_shadow_head_update BEFORE UPDATE ON annex_shadow_head
        WHEN NEW.rules_sha256<>OLD.rules_sha256 OR NEW.sequence<>OLD.sequence+1
          OR NOT EXISTS(SELECT 1 FROM annex_shadow_checkpoint WHERE sha256=NEW.sha256
            AND rules_sha256=OLD.rules_sha256 AND sequence=NEW.sequence AND previous_sha256=OLD.sha256)
        BEGIN SELECT RAISE(ABORT,'ANNEX_HEAD_CAS'); END""",
    """CREATE TRIGGER annex_shadow_head_no_delete BEFORE DELETE ON annex_shadow_head
        BEGIN SELECT RAISE(ABORT,'ANNEX_HEAD_NO_DELETE'); END""",
    """CREATE TRIGGER annex_shadow_record_no_update BEFORE UPDATE ON annex_shadow_record BEGIN SELECT RAISE(ABORT,'ANNEX_APPEND_ONLY'); END""",
    """CREATE TRIGGER annex_shadow_record_no_delete BEFORE DELETE ON annex_shadow_record BEGIN SELECT RAISE(ABORT,'ANNEX_APPEND_ONLY'); END""",
    """CREATE TRIGGER annex_shadow_record_no_replace BEFORE INSERT ON annex_shadow_record WHEN EXISTS(SELECT 1 FROM annex_shadow_record WHERE sha256=NEW.sha256) BEGIN SELECT RAISE(ABORT,'ANNEX_NO_REPLACE'); END""",
    """CREATE TRIGGER annex_shadow_batch_no_update BEFORE UPDATE ON annex_shadow_batch BEGIN SELECT RAISE(ABORT,'ANNEX_APPEND_ONLY'); END""",
    """CREATE TRIGGER annex_shadow_batch_no_delete BEFORE DELETE ON annex_shadow_batch BEGIN SELECT RAISE(ABORT,'ANNEX_APPEND_ONLY'); END""",
    """CREATE TRIGGER annex_shadow_batch_no_replace BEFORE INSERT ON annex_shadow_batch WHEN EXISTS(SELECT 1 FROM annex_shadow_batch WHERE sha256=NEW.sha256) BEGIN SELECT RAISE(ABORT,'ANNEX_NO_REPLACE'); END""",
    """CREATE TRIGGER annex_shadow_checkpoint_no_update BEFORE UPDATE ON annex_shadow_checkpoint BEGIN SELECT RAISE(ABORT,'ANNEX_APPEND_ONLY'); END""",
    """CREATE TRIGGER annex_shadow_checkpoint_no_delete BEFORE DELETE ON annex_shadow_checkpoint BEGIN SELECT RAISE(ABORT,'ANNEX_APPEND_ONLY'); END""",
    """CREATE TRIGGER annex_shadow_checkpoint_no_replace BEFORE INSERT ON annex_shadow_checkpoint WHEN EXISTS(SELECT 1 FROM annex_shadow_checkpoint WHERE sha256=NEW.sha256) BEGIN SELECT RAISE(ABORT,'ANNEX_NO_REPLACE'); END""",
    """CREATE TABLE annex_shadow_publication (
    sha256 TEXT PRIMARY KEY NOT NULL CHECK(length(sha256)=64),
    checkpoint_sha256 TEXT NOT NULL UNIQUE REFERENCES annex_shadow_checkpoint(sha256),
    payload_json TEXT NOT NULL CHECK(json_valid(payload_json) AND length(payload_json)<=4000000))""",
    """CREATE TRIGGER annex_shadow_publication_link BEFORE INSERT ON annex_shadow_publication
    WHEN NOT EXISTS(SELECT 1 FROM annex_shadow_checkpoint WHERE sha256=NEW.checkpoint_sha256)
    BEGIN SELECT RAISE(ABORT,'ANNEX_PUBLICATION_LINK'); END""",
    """CREATE TRIGGER annex_shadow_publication_no_update BEFORE UPDATE ON annex_shadow_publication BEGIN SELECT RAISE(ABORT,'ANNEX_APPEND_ONLY'); END""",
    """CREATE TRIGGER annex_shadow_publication_no_delete BEFORE DELETE ON annex_shadow_publication BEGIN SELECT RAISE(ABORT,'ANNEX_APPEND_ONLY'); END""",
    """CREATE TRIGGER annex_shadow_publication_no_replace BEFORE INSERT ON annex_shadow_publication WHEN EXISTS(SELECT 1 FROM annex_shadow_publication WHERE sha256=NEW.sha256 OR checkpoint_sha256=NEW.checkpoint_sha256) BEGIN SELECT RAISE(ABORT,'ANNEX_NO_REPLACE'); END""",
]

SQL = ";\n".join(STATEMENTS) + ";"


def apply(con):
    if not con.in_transaction:
        raise ResearchError("ANNEX_SCHEMA_TRANSACTION_REQUIRED")
    for statement in STATEMENTS:
        con.execute(statement)


def apply_temporary(con):
    require_temporary(con)
    apply(con)


def installed(con):
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE name='annex_shadow_head' AND type='table'").fetchone())


def validate(con):
    normalize = lambda sql: " ".join(sql.rstrip(";").split()).casefold()
    issues = []
    for statement in STATEMENTS:
        name = statement.split()[2]
        row = con.execute("SELECT sql FROM sqlite_master WHERE name=?", (name,)).fetchone()
        if not row or normalize(row[0]) != normalize(statement):
            issues.append("guard mismatch: " + name)
    return issues
