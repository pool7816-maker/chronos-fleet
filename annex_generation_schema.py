"""Optional v11, separate normalized generation history. No load-time DDL."""
from annex_journal_schema import require_temporary
from research_observations import ResearchError

VERSION = 11
NAME = "annex_generation_history"
MAX_EVENTS = 100000  # Storage ceiling, not a measured replay-performance claim.
TABLES = ("agop_generation", "agop_record", "agop_batch", "agop_event", "agop_publication", "agop_head")
STATEMENTS = [
    """CREATE TABLE agop_generation (id TEXT PRIMARY KEY NOT NULL CHECK(length(id)=64),
       runtime_sha TEXT NOT NULL CHECK(length(runtime_sha)=64),
       payload TEXT NOT NULL CHECK(json_valid(payload) AND length(payload)<=131072))""",
    """CREATE TABLE agop_record (sha TEXT PRIMARY KEY NOT NULL CHECK(length(sha)=64),
       kind TEXT NOT NULL, payload TEXT NOT NULL CHECK(json_valid(payload) AND length(payload)<=4000000))""",
    """CREATE TABLE agop_batch (sha TEXT PRIMARY KEY NOT NULL CHECK(length(sha)=64),
       generation TEXT NOT NULL REFERENCES agop_generation(id), decision_at TEXT NOT NULL,
       raw_sha TEXT NOT NULL CHECK(length(raw_sha)=64),
       payload TEXT NOT NULL CHECK(json_valid(payload) AND length(payload)<=4000000))""",
    """CREATE TABLE agop_event (sha TEXT PRIMARY KEY NOT NULL CHECK(length(sha)=64),
       generation TEXT NOT NULL REFERENCES agop_generation(id),
       sequence INTEGER NOT NULL CHECK(sequence BETWEEN 1 AND 100000), previous TEXT REFERENCES agop_event(sha),
       batch TEXT NOT NULL REFERENCES agop_batch(sha),
       payload TEXT NOT NULL CHECK(json_valid(payload) AND length(payload)<=4000000),
       UNIQUE(generation,sequence),
       CHECK((sequence=1 AND previous IS NULL) OR (sequence>1 AND previous IS NOT NULL)))""",
    """CREATE TABLE agop_publication (sha TEXT PRIMARY KEY NOT NULL CHECK(length(sha)=64),
       event TEXT UNIQUE NOT NULL REFERENCES agop_event(sha),
       generation TEXT NOT NULL REFERENCES agop_generation(id),
       payload TEXT NOT NULL CHECK(json_valid(payload) AND length(payload)<=131072))""",
    """CREATE TABLE agop_head (generation TEXT PRIMARY KEY NOT NULL REFERENCES agop_generation(id),
       sha TEXT NOT NULL REFERENCES agop_event(sha), sequence INTEGER NOT NULL CHECK(sequence BETWEEN 1 AND 100000))""",
    """CREATE TRIGGER agop_batch_link BEFORE INSERT ON agop_batch
       WHEN NOT EXISTS(SELECT 1 FROM agop_generation WHERE id=NEW.generation)
       OR EXISTS(SELECT 1 FROM json_each(NEW.payload,'$.batch.records') AS refs
         WHERE NOT EXISTS(SELECT 1 FROM agop_record WHERE sha=refs.value))
       BEGIN SELECT RAISE(ABORT,'AGOP_BATCH_LINK'); END""",
    """CREATE TRIGGER agop_event_link BEFORE INSERT ON agop_event
       WHEN NOT EXISTS(SELECT 1 FROM agop_batch WHERE sha=NEW.batch AND generation=NEW.generation)
       OR (NEW.sequence>1 AND NOT EXISTS(SELECT 1 FROM agop_event WHERE sha=NEW.previous
         AND generation=NEW.generation AND sequence=NEW.sequence-1))
       BEGIN SELECT RAISE(ABORT,'AGOP_EVENT_LINK'); END""",
    """CREATE TRIGGER agop_publication_link BEFORE INSERT ON agop_publication
       WHEN NOT EXISTS(SELECT 1 FROM agop_event WHERE sha=NEW.event AND generation=NEW.generation)
       BEGIN SELECT RAISE(ABORT,'AGOP_PUBLICATION_LINK'); END""",
    """CREATE TRIGGER agop_head_insert BEFORE INSERT ON agop_head
       WHEN NEW.sequence<>1 OR EXISTS(SELECT 1 FROM agop_head WHERE generation=NEW.generation) OR NOT EXISTS(SELECT 1 FROM agop_event
         WHERE sha=NEW.sha AND generation=NEW.generation AND sequence=1)
       BEGIN SELECT RAISE(ABORT,'AGOP_HEAD'); END""",
    """CREATE TRIGGER agop_head_update BEFORE UPDATE ON agop_head
       WHEN NEW.generation<>OLD.generation OR NEW.sequence<>OLD.sequence+1
       OR NOT EXISTS(SELECT 1 FROM agop_event WHERE sha=NEW.sha AND generation=OLD.generation
         AND sequence=NEW.sequence AND previous=OLD.sha)
       BEGIN SELECT RAISE(ABORT,'AGOP_CAS'); END""",
    """CREATE TRIGGER agop_head_delete BEFORE DELETE ON agop_head
       BEGIN SELECT RAISE(ABORT,'AGOP_APPEND_ONLY'); END""",
]
for table in TABLES[:-1]:
    key = "id" if table == "agop_generation" else "sha"
    for op in ("UPDATE", "DELETE"):
        STATEMENTS.append(f"CREATE TRIGGER {table}_{op.lower()} BEFORE {op} ON {table} "
                          "BEGIN SELECT RAISE(ABORT,'AGOP_APPEND_ONLY'); END")
    STATEMENTS.append(f"CREATE TRIGGER {table}_replace BEFORE INSERT ON {table} "
                      f"WHEN EXISTS(SELECT 1 FROM {table} WHERE {key}=NEW.{key}) "
                      "BEGIN SELECT RAISE(ABORT,'AGOP_NO_REPLACE'); END")
SQL = ";\n".join(STATEMENTS)+";"


def apply(con):
    if not con.in_transaction:
        raise ResearchError("AGOP_SCHEMA_TRANSACTION_REQUIRED")
    for sql in STATEMENTS:
        con.execute(sql)


def apply_temporary(con):
    require_temporary(con)
    apply(con)


def installed(con):
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE name='agop_head' AND type='table'").fetchone())


def validate(con):
    norm=lambda sql:" ".join(sql.rstrip(";").split()).casefold()
    issues=[]
    for sql in STATEMENTS:
        name=sql.split()[2]
        row=con.execute("SELECT sql FROM sqlite_master WHERE name=?",(name,)).fetchone()
        if not row or norm(row[0])!=norm(sql):issues.append("guard mismatch: "+name)
    return issues
