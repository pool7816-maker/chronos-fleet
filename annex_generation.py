"""Independent generation journal: explicit temp writes, raw replay and UNKNOWN seed.

V1 payloads/tables/producer remain untouched. This generation adopts exact Friday
Indeed sampling; numeric weekly freshness remains an explicit research policy.
No production DB migration, automatic writer, imports with side effects or orders.
"""
from copy import deepcopy
from pathlib import Path
import json

import annex_sources as v1
import annex_weekly_sampling as weekly
from annex_runtime_registry import manifest
from annex_journal_schema import require_temporary
from analyzers.annex_state import project, rules_sha256
from research_observations import ResearchError, digest, encode, instant

CONTRACT = "chronos.annex_generation.v2"
MAX_EVENTS = 500
FILES = ("annex_generation.py", "annex_weekly_sampling.py", "annex_sources.py",
         "analyzers/annex_state.py", "analyzers/execution_lineage.py",
         "analyzers/regime.py", "research_observations.py", "config.py")
TABLES = ("ag_generation", "ag_record", "ag_batch", "ag_checkpoint", "ag_publication", "ag_head")
DDL = [
    "CREATE TABLE ag_generation (id TEXT PRIMARY KEY, payload TEXT NOT NULL)",
    "CREATE TABLE ag_record (sha TEXT PRIMARY KEY, payload TEXT NOT NULL)",
    "CREATE TABLE ag_batch (sha TEXT PRIMARY KEY, generation TEXT NOT NULL REFERENCES ag_generation(id), payload TEXT NOT NULL)",
    """CREATE TABLE ag_checkpoint (sha TEXT PRIMARY KEY, generation TEXT NOT NULL REFERENCES ag_generation(id),
       sequence INTEGER NOT NULL CHECK(sequence BETWEEN 1 AND 500), previous TEXT,
       batch TEXT NOT NULL REFERENCES ag_batch(sha), payload TEXT NOT NULL, UNIQUE(generation,sequence),
       FOREIGN KEY(previous) REFERENCES ag_checkpoint(sha))""",
    """CREATE TABLE ag_publication (sha TEXT PRIMARY KEY, checkpoint TEXT UNIQUE NOT NULL REFERENCES ag_checkpoint(sha),
       generation TEXT NOT NULL REFERENCES ag_generation(id), payload TEXT NOT NULL)""",
    """CREATE TABLE ag_head (generation TEXT PRIMARY KEY REFERENCES ag_generation(id),
       sha TEXT NOT NULL REFERENCES ag_checkpoint(sha), sequence INTEGER NOT NULL)""",
    """CREATE TRIGGER ag_link BEFORE INSERT ON ag_checkpoint
       WHEN (NEW.sequence=1 AND NEW.previous IS NOT NULL) OR
       (NEW.sequence>1 AND NOT EXISTS(SELECT 1 FROM ag_checkpoint WHERE sha=NEW.previous
       AND generation=NEW.generation AND sequence=NEW.sequence-1))
       BEGIN SELECT RAISE(ABORT,'AG_LINK'); END""",
    """CREATE TRIGGER ag_head_insert BEFORE INSERT ON ag_head
       WHEN NEW.sequence<>1 OR NOT EXISTS(SELECT 1 FROM ag_checkpoint
       WHERE sha=NEW.sha AND generation=NEW.generation AND sequence=1)
       BEGIN SELECT RAISE(ABORT,'AG_HEAD'); END""",
    """CREATE TRIGGER ag_head_update BEFORE UPDATE ON ag_head
       WHEN NEW.generation<>OLD.generation OR NEW.sequence<>OLD.sequence+1 OR
       NOT EXISTS(SELECT 1 FROM ag_checkpoint WHERE sha=NEW.sha AND generation=OLD.generation
       AND sequence=NEW.sequence AND previous=OLD.sha)
       BEGIN SELECT RAISE(ABORT,'AG_CAS'); END""",
    """CREATE TRIGGER ag_head_delete BEFORE DELETE ON ag_head
       BEGIN SELECT RAISE(ABORT,'AG_APPEND_ONLY'); END""",
]
for table in TABLES[:-1]:
    key = "id" if table == "ag_generation" else "sha"
    for op in ("UPDATE", "DELETE"):
        DDL.append(f"CREATE TRIGGER {table}_{op.lower()} BEFORE {op} ON {table} "
                   "BEGIN SELECT RAISE(ABORT,'AG_APPEND_ONLY'); END")
    DDL.append(f"CREATE TRIGGER {table}_replace BEFORE INSERT ON {table} "
               f"WHEN EXISTS(SELECT 1 FROM {table} WHERE {key}=NEW.{key}) "
               "BEGIN SELECT RAISE(ABORT,'AG_NO_REPLACE'); END")


def install_temporary(con):
    require_temporary(con)
    if not con.in_transaction:
        raise ResearchError("AG_INSTALL_TRANSACTION")
    for sql in DDL:
        con.execute(sql)


def _schema(con):
    for sql in DDL:
        name = sql.split()[2]
        row = con.execute("SELECT sql FROM sqlite_master WHERE name=?", (name,)).fetchone()
        norm = lambda v: " ".join(v.split()).casefold()
        if not row or norm(row[0]) != norm(sql):
            raise ResearchError("AG_SCHEMA_UNAVAILABLE")


def descriptor(weekly_age_limits=None, v1_anchor=None):
    limits = dict(weekly_age_limits or {})
    if set(limits) - {"NFCI_LEVERAGE", "INDEED_POSTINGS"}:
        raise ResearchError("AG_POLICY_KEYS")
    if any(type(v) is not int or not 0 < v <= 365 for v in limits.values()):
        raise ResearchError("AG_POLICY_VALUE")
    if v1_anchor is not None and (set(v1_anchor) != {"sequence", "sha256"}
            or type(v1_anchor["sequence"]) is not int or v1_anchor["sequence"] < 1
            or not isinstance(v1_anchor["sha256"], str) or len(v1_anchor["sha256"]) != 64
            or any(c not in "0123456789abcdef" for c in v1_anchor["sha256"])):
        raise ResearchError("AG_V1_ANCHOR")
    root = Path(__file__).resolve().parent
    capsule, _ = manifest()
    body = {"contract": CONTRACT, "base_runtime_manifest": capsule, "producer": {f: digest((root/f).read_text(encoding="utf-8").replace("\r\n", "\n")) for f in FILES},
            "rules_sha256": rules_sha256(), "weekly_age_limits": limits,
            "sampling": "EXACT_FRIDAY_NO_FORWARD_FILL", "availability": "OPERATIONAL_KNOWN_AT",
            "v1_anchor": deepcopy(v1_anchor), "initialization": "UNKNOWN_NOT_V1_STATE_COPY",
            "historical_public_availability_certified": False, "production_connected": False,
            "execution_authority": False}
    return {"payload": body, "sha256": digest(body)}


def batch(raw, decision_at, generation):
    body = generation["payload"]
    if generation != descriptor(body["weekly_age_limits"], body["v1_anchor"]):
        raise ResearchError("AG_GENERATION_CHANGED")
    return _batch_verified(raw, decision_at, generation)


def _batch_verified(raw, decision_at, generation):
    """Internal calculator for a descriptor checked before/after an entire replay.

    Public batch() always validates identity. Operating replay owns its immutable
    descriptor and checks code at both boundaries; this is not an importable trust
    credential and must never be called on an unvalidated external descriptor.
    """
    body = generation["payload"]
    derived = v1.derive(raw, decision_at, body["weekly_age_limits"])
    sampled = weekly.project(raw, decision_at)
    s = derived["snapshot"]
    # The exact-Friday projection changes cadence, never overrides a run/source failure.
    issues = derived["diagnostics"]["INDEED_POSTINGS"]
    allowed = {"WEEKLY_AGE_POLICY_UNSET"}
    if (sampled["payload"]["sampling_state"] == "READY" and not set(issues)-allowed):
        latest = sampled["payload"]["latest_friday"]
        age = (instant(decision_at).astimezone(weekly.SOURCE_CALENDAR).date()
               - weekly.day(latest)).days
        limit = body["weekly_age_limits"].get("INDEED_POSTINGS")
        q = "FAILED" if limit is None else ("VALID" if age <= limit else "STALE")
        s["quality"]["indeed"] = q
        s["measurements"]["indeed"] = {"yoy": sampled["payload"]["candidate_yoy"]} if q == "VALID" else None
    # Distinct identity: never label the new adapter as the unchanged V1 batch.
    s["source_sha256"] = digest({"raw": digest(raw), "sampling": sampled["sha256"], "generation": generation["sha256"]})
    records = [{"kind": "SCHEMA", "payload": raw["schemas"]}]
    records += [{"kind": t, "payload": r} for t in v1.COLUMNS for r in raw["rows"][t]]
    records = [{**r, "sha256": digest(r)} for r in records]
    payload = {"generation": generation["sha256"], "decision_at": decision_at,
               "raw": deepcopy(raw), "raw_sha256": digest(raw), "snapshot": s,
               "diagnostics": derived["diagnostics"], "sampling": sampled,
               "records": [r["sha256"] for r in records]}
    if len(encode(payload)) > 4_000_000:
        raise ResearchError("AG_BATCH_LIMIT")
    return {"payload": payload, "sha256": digest(payload), "records": records}


def _decode(text):
    if len(text) > 4_000_000:
        raise ResearchError("AG_PAYLOAD_LIMIT")
    return json.loads(text)


def read(con, generation):
    if not con.in_transaction:
        raise ResearchError("AG_READ_TRANSACTION")
    _schema(con)
    g = generation["sha256"]
    stored = con.execute("SELECT payload FROM ag_generation WHERE id=?", (g,)).fetchone()
    head = con.execute("SELECT sha,sequence FROM ag_head WHERE generation=?", (g,)).fetchone()
    rows = con.execute("SELECT sha,sequence,previous,batch,payload FROM ag_checkpoint WHERE generation=? ORDER BY sequence LIMIT ?",
                       (g, MAX_EVENTS+1)).fetchall()
    if not stored:
        if head or rows:
            raise ResearchError("AG_ORPHAN")
        return None
    if _decode(stored[0]) != generation["payload"] or digest(generation["payload"]) != g:
        raise ResearchError("AG_DESCRIPTOR_MISMATCH")
    if generation != descriptor(generation["payload"]["weekly_age_limits"], generation["payload"]["v1_anchor"]):
        raise ResearchError("AG_GENERATION_CHANGED")
    if not head or not rows or len(rows)>MAX_EVENTS or head[1]!=len(rows):
        raise ResearchError("AG_HEAD_SEQUENCE")
    previous = None
    previous_event = None
    last = None
    for i, row in enumerate(rows, 1):
        b = con.execute("SELECT generation,payload FROM ag_batch WHERE sha=?", (row[3],)).fetchone()
        if not b or b[0] != g:
            raise ResearchError("AG_BATCH_MISSING")
        bp = _decode(b[1])
        rebuilt = batch(bp["raw"], bp["decision_at"], generation)
        if rebuilt["payload"] != bp or rebuilt["sha256"] != row[3]:
            raise ResearchError("AG_BATCH_REPLAY")
        for record in rebuilt["records"]:
            saved = con.execute("SELECT payload FROM ag_record WHERE sha=?", (record["sha256"],)).fetchone()
            if not saved or _decode(saved[0]) != {k:record[k] for k in ("kind", "payload")}:
                raise ResearchError("AG_RECORD_MISSING")
        checkpoint = project(previous, bp["snapshot"])
        cp = {"generation": g, "checkpoint": checkpoint, "sequence": i,
              "previous_event": previous_event, "batch": row[3]}
        sha = digest(cp)
        if tuple(row) != (sha, i, previous_event, row[3], encode(cp).decode()):
            raise ResearchError("AG_CHECKPOINT_REPLAY")
        publication = {"generation": g, "checkpoint": sha, "sequence": i,
                       "status": checkpoint["payload"]["market_state"], "production_connected": False}
        pub = con.execute("SELECT sha,generation,payload FROM ag_publication WHERE checkpoint=?", (sha,)).fetchone()
        if not pub or tuple(pub) != (digest(publication), g, encode(publication).decode()):
            raise ResearchError("AG_PUBLICATION_MISSING")
        previous, previous_event = checkpoint, sha
        last = {"event_sha256": sha, "checkpoint": checkpoint, "batch": rebuilt, "publication": publication}
    if head[0] != previous_event:
        raise ResearchError("AG_HEAD_MISMATCH")
    return last


def prepare(source_con, journal_con, decision_at, generation):
    # Both read transactions belong to the caller; never start one on app load.
    if not source_con.in_transaction:
        raise ResearchError("AG_SOURCE_TRANSACTION")
    old = read(journal_con, generation)
    b = batch(v1.capture_raw(source_con, decision_at), decision_at, generation)
    cp = project(old["checkpoint"] if old else None, b["payload"]["snapshot"])
    return {"generation": generation, "expected_head": old["event_sha256"] if old else None,
            "batch": b, "checkpoint": cp}


def publish_temporary(con, candidate, *, expected_raw_sha256):
    """CAS/append-only explicit writer. Caller checks source in its held read snapshot."""
    require_temporary(con)
    if con.in_transaction:
        raise ResearchError("AG_WRITER_OWNS_TRANSACTION")
    candidate = deepcopy(candidate)
    g = candidate["generation"]
    b = batch(candidate["batch"]["payload"]["raw"], candidate["batch"]["payload"]["decision_at"], g)
    if b != candidate["batch"] or b["payload"]["raw_sha256"] != expected_raw_sha256:
        raise ResearchError("AG_SOURCE_CHANGED")
    con.execute("BEGIN IMMEDIATE")
    try:
        old = read(con, g)
        if old and instant(b["payload"]["decision_at"]) < instant(old["batch"]["payload"]["decision_at"]):
            raise ResearchError("AG_TIME_REVERSED")
        def semantic(snapshot):
            return {k:v for k,v in snapshot.items() if k not in
                    ("decision_at", "source_sha256", "source_available_at")}
        if old and (old["batch"] == b and old["checkpoint"] == candidate["checkpoint"] or
                old["batch"]["payload"]["raw_sha256"] == b["payload"]["raw_sha256"] and
                semantic(old["batch"]["payload"]["snapshot"]) == semantic(b["payload"]["snapshot"])):
            con.rollback()
            return old
        if (old["event_sha256"] if old else None) != candidate["expected_head"]:
            raise ResearchError("AG_HEAD_CHANGED")
        cp = project(old["checkpoint"] if old else None, b["payload"]["snapshot"])
        if cp != candidate["checkpoint"]:
            raise ResearchError("AG_CANDIDATE_MISMATCH")
        sequence = cp["payload"]["sequence"]
        if sequence > MAX_EVENTS:
            raise ResearchError("AG_EVENT_LIMIT")
        def put(table, values, key):
            existing = con.execute(f"SELECT * FROM {table} WHERE {key}=?", (values[0],)).fetchone()
            if existing:
                if tuple(existing) != tuple(values):
                    raise ResearchError("AG_HASH_COLLISION")
                return
            con.execute(f"INSERT INTO {table} VALUES({','.join('?' for _ in values)})", values)
        put("ag_generation", (g["sha256"], encode(g["payload"]).decode()), "id")
        for r in b["records"]:
            put("ag_record", (r["sha256"], encode({k:r[k] for k in ("kind","payload")}).decode()), "sha")
        put("ag_batch", (b["sha256"], g["sha256"], encode(b["payload"]).decode()), "sha")
        event = {"generation":g["sha256"], "checkpoint":cp, "sequence":sequence,
                 "previous_event":candidate["expected_head"], "batch":b["sha256"]}
        sha = digest(event)
        put("ag_checkpoint", (sha, g["sha256"], sequence, candidate["expected_head"], b["sha256"], encode(event).decode()), "sha")
        pub = {"generation":g["sha256"], "checkpoint":sha, "sequence":sequence,
               "status":cp["payload"]["market_state"], "production_connected":False}
        put("ag_publication", (digest(pub), sha, g["sha256"], encode(pub).decode()), "sha")
        if old:
            n = con.execute("UPDATE ag_head SET sha=?,sequence=? WHERE generation=? AND sha=? AND sequence=?",
                            (sha,sequence,g["sha256"],old["event_sha256"],sequence-1)).rowcount
            if n != 1:
                raise ResearchError("AG_HEAD_CHANGED")
        else:
            con.execute("INSERT INTO ag_head VALUES(?,?,?)", (g["sha256"],sha,sequence))
        if g != descriptor(g["payload"]["weekly_age_limits"], g["payload"]["v1_anchor"]):
            raise ResearchError("AG_ENGINE_CHANGED")
        result = read(con,g)
        con.commit()
        return result
    except Exception:
        con.rollback()
        raise
