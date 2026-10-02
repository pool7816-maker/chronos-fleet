"""Explicit temporary shadow journal, atomic publication and full source replay.

No import/load writes; no operational writer is enabled. Reads verify from
UNKNOWN instead of trusting a checkpoint's self-hash or a mutable head.
"""
from copy import deepcopy
from research_observations import ResearchError, digest, encode, read_json, keys
from analyzers.annex_state import project, rules_sha256
import annex_sources as sources
import annex_journal_schema as schema

MAX_CHECKPOINTS = 500


def _require_schema(con):
    if not schema.installed(con) or schema.validate(con):
        raise ResearchError("ANNEX_JOURNAL_SCHEMA_UNAVAILABLE")


def _json(raw):
    return read_json(raw.encode("utf-8"))


def _batch(con, sha):
    row = con.execute("SELECT decision_at,source_sha256,payload_json FROM annex_source_batch WHERE sha256=?", (sha,)).fetchone()
    if not row:
        raise ResearchError("ANNEX_BATCH_MISSING")
    body = _json(row[2])
    if digest(body) != sha or body["decision_at"] != row[0] or body["source_sha256"] != row[1]:
        raise ResearchError("ANNEX_BATCH_INDEX")
    records = []
    for record_hash in body["records"]:
        record = con.execute("SELECT kind,payload_json FROM annex_source_record WHERE sha256=?", (record_hash,)).fetchone()
        if not record:
            raise ResearchError("ANNEX_RECORD_MISSING")
        item = {"kind": record[0], "payload": _json(record[1])}
        if digest(item) != record_hash:
            raise ResearchError("ANNEX_RECORD_HASH")
        records.append({**item, "sha256": record_hash})
    return sources.validate_batch({"payload": body, "sha256": sha, "records": records})


def read_head(con):
    """Caller owns read transaction. Verify every link and recompute each batch."""
    if not con.in_transaction:
        raise ResearchError("ANNEX_JOURNAL_TRANSACTION_REQUIRED")
    _require_schema(con)
    rules = rules_sha256()
    all_heads = con.execute("SELECT rules_sha256,sha256,sequence FROM annex_state_head").fetchall()
    if any(r[0] != rules for r in all_heads):
        raise ResearchError("ANNEX_RULES_CHANGED")
    heads = [r for r in all_heads if r[0] == rules]
    rows = con.execute("SELECT sha256,sequence,decision_at,previous_sha256,batch_sha256,payload_json FROM annex_state_checkpoint WHERE rules_sha256=? ORDER BY sequence LIMIT ?",
                       (rules, MAX_CHECKPOINTS+1)).fetchall()
    if not heads:
        if rows:
            raise ResearchError("ANNEX_ORPHAN_CHECKPOINT")
        return None
    if len(rows) > MAX_CHECKPOINTS or not rows or heads[0][2] != len(rows):
        raise ResearchError("ANNEX_JOURNAL_SEQUENCE")
    previous, last_batch = None, None
    cache = {}
    for expected_sequence, row in enumerate(rows, 1):
        checkpoint = {"payload": _json(row[5]), "sha256": row[0]}
        if row[4] not in cache:
            cache[row[4]] = _batch(con, row[4])
        batch = cache[row[4]]
        candidate = project(previous, batch["payload"]["snapshot"])
        body = candidate["payload"]
        if (candidate != checkpoint or row[1] != expected_sequence or row[1] != body["sequence"]
                or row[2] != body["decision_at"] or row[3] != body["previous_sha256"]):
            raise ResearchError("ANNEX_JOURNAL_REPLAY_MISMATCH")
        previous, last_batch = candidate, batch
    if previous["sha256"] != heads[0][1]:
        raise ResearchError("ANNEX_JOURNAL_HEAD_MISMATCH")
    return {"checkpoint": previous, "batch": last_batch}


def prepare(con, decision_at, weekly_age_limits=None):
    """Read-only candidate; no transaction creation and no persistence."""
    previous = read_head(con)
    raw = sources.capture_raw(con, decision_at)
    batch = sources.build_batch(raw, decision_at, weekly_age_limits)
    return {"expected_head_sha256": previous["checkpoint"]["sha256"] if previous else None,
            "batch": batch, "checkpoint": project(previous["checkpoint"] if previous else None, batch["payload"]["snapshot"])}


def _insert_immutable(con, table, values):
    existing = con.execute(f"SELECT * FROM {table} WHERE sha256=?", (values[0],)).fetchone()
    if existing:
        if tuple(existing) != tuple(values):
            raise ResearchError("ANNEX_CONTENT_ADDRESS_COLLISION")
        return
    con.execute(f"INSERT INTO {table} VALUES({','.join('?' for _ in values)})", values)


def publish_temporary(con, candidate):
    """Own BEGIN IMMEDIATE, compare source+head, publish all or rollback. Temp only."""
    schema.require_temporary(con)
    if con.in_transaction:
        raise ResearchError("ANNEX_PUBLICATION_OWNS_TRANSACTION")
    keys(candidate, ("expected_head_sha256", "batch", "checkpoint"))
    # Freeze caller-owned structures before validation; never mutate them.
    candidate = deepcopy(candidate)
    batch = sources.validate_batch(candidate["batch"])
    body = batch["payload"]
    con.execute("BEGIN IMMEDIATE")
    try:
        previous = read_head(con)
        head = previous["checkpoint"] if previous else None
        raw = sources.capture_raw(con, body["decision_at"])
        if digest(raw) != body["source_sha256"]:
            raise ResearchError("ANNEX_SOURCE_CHANGED")
        # Concurrent retry of an already committed identical candidate is a no-op.
        if head == candidate["checkpoint"] and previous["batch"] == batch:
            con.rollback()
            return deepcopy(head)
        if (head["sha256"] if head else None) != candidate["expected_head_sha256"]:
            raise ResearchError("ANNEX_HEAD_CHANGED")
        checkpoint = project(head, body["snapshot"])
        if checkpoint != candidate["checkpoint"]:
            raise ResearchError("ANNEX_CANDIDATE_MISMATCH")
        if head == checkpoint:
            con.rollback()
            return deepcopy(checkpoint)
        p = checkpoint["payload"]
        if p["sequence"] > MAX_CHECKPOINTS:
            raise ResearchError("ANNEX_TEMP_JOURNAL_LIMIT")
        for record in batch["records"]:
            _insert_immutable(con, "annex_source_record", (record["sha256"], record["kind"], encode(record["payload"]).decode()))
        _insert_immutable(con, "annex_source_batch", (batch["sha256"], body["decision_at"], body["source_sha256"], encode(body).decode()))
        _insert_immutable(con, "annex_state_checkpoint", (checkpoint["sha256"], p["rules_sha256"], p["sequence"], p["decision_at"],
                                                       p["previous_sha256"], batch["sha256"], encode(p).decode()))
        if head:
            count = con.execute("UPDATE annex_state_head SET sha256=?,sequence=? WHERE rules_sha256=? AND sha256=? AND sequence=?",
                                (checkpoint["sha256"], p["sequence"], p["rules_sha256"], head["sha256"], head["payload"]["sequence"])).rowcount
            if count != 1:
                raise ResearchError("ANNEX_HEAD_CHANGED")
        else:
            con.execute("INSERT INTO annex_state_head VALUES(?,?,?)", (p["rules_sha256"], checkpoint["sha256"], p["sequence"]))
        if body["producer_identity"] != sources.producer_identity():
            raise ResearchError("ANNEX_ENGINE_CHANGED_DURING_PUBLISH")
        con.commit()
        return deepcopy(checkpoint)
    except Exception:
        con.rollback()
        raise
