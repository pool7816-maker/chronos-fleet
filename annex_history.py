"""Normalized shadow history with streaming full replay and externally pinned audit.

No source authentication and no prefix skipping: every checkpoint is rebuilt
from UNKNOWN. A caller-supplied prior audit pin detects truncation/rewriting;
loading a self-hash from the same DB does not establish that trust.
"""
from copy import deepcopy
import sqlite3
import time
from analyzers.annex_state import project, rules_sha256, _hash
from research_observations import ResearchError, digest, encode, read_json, keys, instant
import annex_sources as sources
import annex_history_schema as schema

STORAGE_CONTRACT = "chronos.annex_shadow_storage.v1"
AUDIT_CONTRACT = "chronos.annex_shadow_audit.v1"
PUBLICATION_CONTRACT = "chronos.annex_shadow_publication.v1"
MAX_RECORDS = 19002
MAX_BYTES = sources.MAX_BYTES


def check_deadline(deadline):
    if deadline is not None and time.monotonic() >= deadline:
        raise ResearchError("ANNEX_SHADOW_BUDGET_EXCEEDED")


def _json(raw):
    return read_json(raw.encode("utf-8"))


def _require_schema(con):
    if not con.in_transaction:
        raise ResearchError("ANNEX_JOURNAL_TRANSACTION_REQUIRED")
    if not schema.installed(con) or schema.validate(con):
        raise ResearchError("ANNEX_HISTORY_SCHEMA_UNAVAILABLE")


def pack(batch):
    sources.validate_batch(batch)
    return _pack_validated(batch)


def _pack_validated(batch):
    body = deepcopy(batch["payload"])
    del body["raw"]
    return {"storage_contract": STORAGE_CONTRACT, "batch": body}


def _batch(con, sha):
    row = con.execute("SELECT decision_at,source_sha256,payload_json FROM annex_shadow_batch WHERE sha256=?", (sha,)).fetchone()
    if not row:
        raise ResearchError("ANNEX_BATCH_MISSING")
    packed = _json(row[2])
    keys(packed, ("storage_contract", "batch"))
    if packed["storage_contract"] != STORAGE_CONTRACT or "raw" in packed["batch"]:
        raise ResearchError("ANNEX_HISTORY_STORAGE_CONTRACT")
    body = packed["batch"]
    refs = body["records"]
    if not isinstance(refs, list) or not 1 <= len(refs) <= MAX_RECORDS:
        raise ResearchError("ANNEX_HISTORY_RECORD_LIMIT")
    raw = {"schemas": None, "rows": {table: [] for table in sources.COLUMNS}}
    records, encoded_bytes, last_kind = [], 0, -1
    kinds = ("SCHEMA", *sources.COLUMNS)
    cursor = con.execute("SELECT refs.value,r.kind,r.payload_json FROM json_each(?) AS refs LEFT JOIN annex_shadow_record AS r ON r.sha256=refs.value ORDER BY CAST(refs.key AS INTEGER)", (encode(refs).decode(),))
    for record_sha, kind, payload_json in cursor:
        _hash(record_sha)
        if kind not in kinds or payload_json is None:
            raise ResearchError("ANNEX_RECORD_MISSING")
        rank = kinds.index(kind)
        if rank < last_kind:
            raise ResearchError("ANNEX_HISTORY_RECORD_ORDER")
        last_kind = rank
        encoded_bytes += len(payload_json.encode("utf-8"))
        if encoded_bytes > MAX_BYTES:
            raise ResearchError("ANNEX_SOURCE_SIZE")
        value = _json(payload_json)
        item = {"kind": kind, "payload": value}
        if digest(item) != record_sha:
            raise ResearchError("ANNEX_RECORD_HASH")
        records.append({**item, "sha256": record_sha})
        if kind == "SCHEMA":
            if raw["schemas"] is not None:
                raise ResearchError("ANNEX_HISTORY_RECORD_ORDER")
            raw["schemas"] = value
        else:
            if not isinstance(value, list) or len(value) != len(sources.COLUMNS[kind]):
                raise ResearchError("ANNEX_HISTORY_RECORD_SHAPE")
            raw["rows"][kind].append(value)
    if raw["schemas"] is None:
        raise ResearchError("ANNEX_HISTORY_RECORD_ORDER")
    body = {**body, "raw": raw}
    if digest(body) != sha or body["decision_at"] != row[0] or body["source_sha256"] != row[1]:
        raise ResearchError("ANNEX_BATCH_INDEX")
    return sources.validate_batch({"payload": body, "sha256": sha, "records": records})


def _publication(con, checkpoint, batch):
    row = con.execute("SELECT sha256,payload_json FROM annex_shadow_publication WHERE checkpoint_sha256=?", (checkpoint["sha256"],)).fetchone()
    if not row:
        raise ResearchError("ANNEX_PUBLICATION_MISSING")
    body = _json(row[1])
    keys(body, ("contract", "checkpoint_sha256", "batch_sha256", "writer", "published_at", "scope", "execution_authority", "production_connected"))
    if (digest(body) != row[0] or body["contract"] != PUBLICATION_CONTRACT
            or body["checkpoint_sha256"] != checkpoint["sha256"] or body["batch_sha256"] != batch["sha256"]
            or body["scope"] != "SHADOW_ONLY" or body["execution_authority"] is not False
            or body["production_connected"] is not False
            or instant(body["published_at"]) < instant(checkpoint["payload"]["decision_at"])):
        raise ResearchError("ANNEX_PUBLICATION_CONTRACT")
    writer = body["writer"]
    fields = ("mode", "owner_id", "run_id", "source", "hostname", "pid", "acquired_at")
    keys(writer, (*fields, "source_run_id") if writer.get("mode") == "MANUAL_DIAGNOSTIC" else fields)
    if writer["mode"] == "TEMP_TEST":
        if any(writer[k] is not None for k in writer if k != "mode"):
            raise ResearchError("ANNEX_PUBLICATION_WRITER")
    elif writer["mode"] in ("LEASE_GUARDED_SHADOW", "MANUAL_DIAGNOSTIC"):
        if (any(not isinstance(writer[k], str) or not writer[k] for k in ("owner_id", "run_id", "source", "hostname"))
                or type(writer["pid"]) is not int or writer["pid"] <= 0
                or writer["source"] not in ("scheduler", "dashboard_manual", "cli_manual", "test")
                or instant(writer["acquired_at"]) > instant(body["published_at"])):
            raise ResearchError("ANNEX_PUBLICATION_WRITER")
        runs = batch["payload"]["raw"]["rows"]["collection_run"]
        if writer["mode"] == "MANUAL_DIAGNOSTIC":
            if (writer["source"] not in ("cli_manual", "test")
                    or not writer["run_id"].startswith("shadow-diagnostic-")
                    or writer["run_id"] == writer["source_run_id"]
                    or writer["source_run_id"] != (runs[0][0] if runs else None)
                    or not instant(writer["acquired_at"]) <= instant(batch["payload"]["decision_at"]) <= instant(body["published_at"])
                    or checkpoint["payload"]["sequence"] != 1
                    or checkpoint["payload"]["market_state"] != "BLOCKED_DATA"):
                raise ResearchError("ANNEX_PUBLICATION_DIAGNOSTIC")
        elif not runs or runs[0][0] != writer["run_id"]:
            raise ResearchError("ANNEX_PUBLICATION_RUN")
    else:
        raise ResearchError("ANNEX_PUBLICATION_WRITER")
    return row[0], len(row[1].encode("utf-8"))


def audit(con, pin=None, *, deadline=None):
    """Read one snapshot, stream every batch. Pin is from an external trusted audit.

    Rows older than the pin are still checked. No unbounded payload list/cache.
    Returned totals are logical UTF-8 payload bytes, not disk/RAM measurements.
    """
    check_deadline(deadline)
    _require_schema(con)
    if pin is not None:
        keys(pin, ("sequence", "sha256"))
        if type(pin["sequence"]) is not int or not 1 <= pin["sequence"] <= schema.MAX_CHECKPOINTS:
            raise ResearchError("ANNEX_AUDIT_PIN")
        _hash(pin["sha256"])
    rules, producer = rules_sha256(), sources.producer_identity()
    heads = con.execute("SELECT rules_sha256,sha256,sequence FROM annex_shadow_head").fetchall()
    if len(heads) > 1 or any(r[0] != rules for r in heads):
        raise ResearchError("ANNEX_RULES_CHANGED")
    if not heads:
        if con.execute("SELECT 1 FROM annex_shadow_checkpoint LIMIT 1").fetchone() or pin:
            raise ResearchError("ANNEX_AUDIT_TRUNCATED")
        return {"checkpoint": None, "batch": None, "receipt": None}
    if con.execute("SELECT 1 FROM annex_shadow_checkpoint WHERE rules_sha256<>? LIMIT 1", (rules,)).fetchone():
        raise ResearchError("ANNEX_RULES_CHANGED")
    head = heads[0]
    if type(head[2]) is not int or not 1 <= head[2] <= schema.MAX_CHECKPOINTS or (pin and pin["sequence"] > head[2]):
        raise ResearchError("ANNEX_AUDIT_TRUNCATED")
    previous, last_batch, receipt, prefix = None, None, None, digest({"contract": AUDIT_CONTRACT, "rules_sha256": rules})
    count = replay_bytes = stored_bytes = 0
    pin_verified = pin is None
    cursor = con.execute("SELECT sha256,sequence,decision_at,previous_sha256,batch_sha256,payload_json FROM annex_shadow_checkpoint WHERE rules_sha256=? ORDER BY sequence LIMIT ?", (rules, schema.MAX_CHECKPOINTS+1))
    for row in cursor:
        check_deadline(deadline)
        count += 1
        if count > schema.MAX_CHECKPOINTS:
            raise ResearchError("ANNEX_HISTORY_LIMIT")
        batch = _batch(con, row[4])
        candidate = project(previous, batch["payload"]["snapshot"])
        body = candidate["payload"]
        if (candidate != {"payload": _json(row[5]), "sha256": row[0]} or row[1] != count
                or row[1] != body["sequence"] or row[2] != body["decision_at"] or row[3] != body["previous_sha256"]):
            raise ResearchError("ANNEX_JOURNAL_REPLAY_MISMATCH")
        publication_sha, publication_bytes = _publication(con, candidate, batch)
        prefix = digest({"previous": prefix, "checkpoint": row[0], "batch": row[4], "publication": publication_sha})
        replay_bytes += len(encode(batch["payload"]))
        stored_bytes += len(encode(_pack_validated(batch))) + len(row[5].encode("utf-8")) + publication_bytes
        rb = {"contract": AUDIT_CONTRACT, "rules_sha256": rules, "producer_identity": producer,
              "sequence": count, "checkpoint_sha256": row[0], "batch_sha256": row[4], "prefix_sha256": prefix,
              "replayed_batch_bytes": replay_bytes, "stored_event_bytes": stored_bytes,
              "scope": "FULL_SHADOW_REPLAY_ONLY", "execution_authority": False, "production_connected": False}
        receipt = {"payload": rb, "sha256": digest(rb)}
        if pin and count == pin["sequence"]:
            if receipt["sha256"] != pin["sha256"]:
                raise ResearchError("ANNEX_AUDIT_PIN_MISMATCH")
            pin_verified = True
        previous, last_batch = candidate, batch
    check_deadline(deadline)
    if not count or count != head[2] or previous["sha256"] != head[1] or not pin_verified:
        raise ResearchError("ANNEX_JOURNAL_HEAD_MISMATCH")
    if producer != sources.producer_identity():
        raise ResearchError("ANNEX_ENGINE_CHANGED_DURING_AUDIT")
    return {"checkpoint": previous, "batch": last_batch, "receipt": receipt}



_ISSUER = object()


def _stamp(con):
    # Only a real, single-database connection can issue a reusable capability.
    if not isinstance(con, sqlite3.Connection) or len(con.execute("PRAGMA database_list").fetchall()) != 1:
        raise ResearchError("ANNEX_VERIFIED_CURSOR_CONNECTION")
    return (con.total_changes, con.execute("PRAGMA data_version").fetchone()[0],
            con.execute("PRAGMA schema_version").fetchone()[0])


class VerifiedCursor:
    """Process-local capability from a full audit; never serialize/import as trust.

    SQLite change counters invalidate it after other-connection writes or any
    non-owned local mutation (including a rolled-back one). No disk pin shortcut.
    Trusted Python code is in the boundary; this is not a cryptographic credential.
    """
    __slots__ = ("_connection", "_stamp", "_result", "_producer")

    def __init__(self, issuer, con, result):
        if issuer is not _ISSUER:
            raise ResearchError("ANNEX_VERIFIED_CURSOR_ISSUER")
        self._connection, self._stamp = con, _stamp(con)
        self._result, self._producer = deepcopy(result), sources.producer_identity()

    @property
    def receipt(self):
        return deepcopy(self._result["receipt"])

    def _read(self, con, pin):
        _require_schema(con)
        if con is not self._connection or _stamp(con) != self._stamp or sources.producer_identity() != self._producer:
            raise ResearchError("ANNEX_VERIFIED_CURSOR_STALE")
        if pin is not None:
            keys(pin, ("sequence", "sha256"))
            receipt = self._result["receipt"]
            if not receipt or pin != {"sequence": receipt["payload"]["sequence"], "sha256": receipt["sha256"]}:
                raise ResearchError("ANNEX_VERIFIED_CURSOR_PIN_REAUDIT")
        heads = con.execute("SELECT rules_sha256,sha256,sequence FROM annex_shadow_head").fetchall()
        checkpoint = self._result["checkpoint"]
        expected = [(checkpoint["payload"]["rules_sha256"], checkpoint["sha256"], checkpoint["payload"]["sequence"])] if checkpoint else []
        if [tuple(row) for row in heads] != expected:
            raise ResearchError("ANNEX_VERIFIED_CURSOR_STALE")
        return deepcopy(self._result)

    def _next_result(self, checkpoint, batch, publication_sha, publication_bytes):
        # Compute/validate the reusable result before the commit can succeed.
        old = self._result["receipt"]
        rules = checkpoint["payload"]["rules_sha256"]
        old_prefix = old["payload"]["prefix_sha256"] if old else digest({"contract": AUDIT_CONTRACT, "rules_sha256": rules})
        rb = {"contract": AUDIT_CONTRACT, "rules_sha256": rules, "producer_identity": self._producer,
              "sequence": checkpoint["payload"]["sequence"], "checkpoint_sha256": checkpoint["sha256"], "batch_sha256": batch["sha256"],
              "prefix_sha256": digest({"previous": old_prefix, "checkpoint": checkpoint["sha256"], "batch": batch["sha256"], "publication": publication_sha}),
              "replayed_batch_bytes": (old["payload"]["replayed_batch_bytes"] if old else 0)+len(encode(batch["payload"])),
              "stored_event_bytes": (old["payload"]["stored_event_bytes"] if old else 0)+len(encode(_pack_validated(batch)))+len(encode(checkpoint["payload"]))+publication_bytes,
              "scope": "FULL_SHADOW_REPLAY_ONLY", "execution_authority": False, "production_connected": False}
        return {"checkpoint": deepcopy(checkpoint), "batch": deepcopy(batch), "receipt": {"payload": rb, "sha256": digest(rb)}}

    def _accept_commit(self, con, result):
        # Optional cache failure cannot turn a committed write into an apparent
        # rollback. Old counters leave the token stale and require a full audit.
        try:
            stamp = _stamp(con)
        except (ResearchError, sqlite3.Error):
            return
        if stamp[1:] == self._stamp[1:]:
            self._result, self._stamp = result, stamp


def verified_cursor(con, pin=None, *, deadline=None):
    """Caller owns the transaction; mandatory initial full audit."""
    before = _stamp(con)
    result = audit(con, pin, deadline=deadline)
    if before != _stamp(con):
        raise ResearchError("ANNEX_VERIFIED_CURSOR_STALE")
    return VerifiedCursor(_ISSUER, con, result)


def _previous(con, pin, verified):
    if verified is None:
        return audit(con, pin)
    if type(verified) is not VerifiedCursor:
        raise ResearchError("ANNEX_VERIFIED_CURSOR_ISSUER")
    return verified._read(con, pin)

def prepare(con, decision_at, weekly_age_limits=None, pin=None, verified=None):
    previous = _previous(con, pin, verified)
    batch = sources.build_batch(sources.capture_raw(con, decision_at), decision_at, weekly_age_limits)
    head = previous["checkpoint"]
    return {"expected_head_sha256": head["sha256"] if head else None, "batch": batch,
            "checkpoint": project(head, batch["payload"]["snapshot"])}


def _insert(con, table, values):
    existing = con.execute(f"SELECT * FROM {table} WHERE sha256=?", (values[0],)).fetchone()
    if existing:
        if tuple(existing) != tuple(values):
            raise ResearchError("ANNEX_CONTENT_ADDRESS_COLLISION")
        return
    con.execute(f"INSERT INTO {table} VALUES({','.join('?' for _ in values)})", values)


def _publish(con, candidate, guard, pin, verified=None):
    if con.in_transaction:
        raise ResearchError("ANNEX_PUBLICATION_OWNS_TRANSACTION")
    keys(candidate, ("expected_head_sha256", "batch", "checkpoint"))
    candidate = deepcopy(candidate)
    batch = sources.validate_batch(candidate["batch"])
    body = batch["payload"]
    con.execute("BEGIN IMMEDIATE")
    try:
        writer, published_at = guard(con, batch)
        previous = _previous(con, pin, verified)
        head = previous["checkpoint"]
        if digest(sources.capture_raw(con, body["decision_at"])) != body["source_sha256"]:
            raise ResearchError("ANNEX_SOURCE_CHANGED")
        if head == candidate["checkpoint"] and previous["batch"] == batch:
            guard(con, batch)
            con.rollback()
            return deepcopy(head)
        if (head["sha256"] if head else None) != candidate["expected_head_sha256"]:
            raise ResearchError("ANNEX_HEAD_CHANGED")
        checkpoint = project(head, body["snapshot"])
        if checkpoint != candidate["checkpoint"]:
            raise ResearchError("ANNEX_CANDIDATE_MISMATCH")
        p = checkpoint["payload"]
        if p["sequence"] > schema.MAX_CHECKPOINTS:
            raise ResearchError("ANNEX_HISTORY_LIMIT")
        for record in batch["records"]:
            _insert(con, "annex_shadow_record", (record["sha256"], record["kind"], encode(record["payload"]).decode()))
        _insert(con, "annex_shadow_batch", (batch["sha256"], body["decision_at"], body["source_sha256"], encode(_pack_validated(batch)).decode()))
        _insert(con, "annex_shadow_checkpoint", (checkpoint["sha256"], p["rules_sha256"], p["sequence"], p["decision_at"], p["previous_sha256"], batch["sha256"], encode(p).decode()))
        publication = {"contract": PUBLICATION_CONTRACT, "checkpoint_sha256": checkpoint["sha256"], "batch_sha256": batch["sha256"],
                       "writer": writer, "published_at": published_at, "scope": "SHADOW_ONLY", "execution_authority": False, "production_connected": False}
        _insert(con, "annex_shadow_publication", (digest(publication), checkpoint["sha256"], encode(publication).decode()))
        if head:
            changed = con.execute("UPDATE annex_shadow_head SET sha256=?,sequence=? WHERE rules_sha256=? AND sha256=? AND sequence=?", (checkpoint["sha256"], p["sequence"], p["rules_sha256"], head["sha256"], head["payload"]["sequence"])).rowcount
            if changed != 1:
                raise ResearchError("ANNEX_HEAD_CHANGED")
        else:
            con.execute("INSERT INTO annex_shadow_head VALUES(?,?,?)", (p["rules_sha256"], checkpoint["sha256"], p["sequence"]))
        _publication(con, checkpoint, batch)
        if body["producer_identity"] != sources.producer_identity():
            raise ResearchError("ANNEX_ENGINE_CHANGED_DURING_PUBLISH")
        next_verified = verified._next_result(checkpoint, batch, digest(publication), len(encode(publication))) if verified is not None else None
        guard(con, batch)  # Final TTL/owner/host/schema check immediately before commit.
        con.commit()
        if verified is not None:
            verified._accept_commit(con, next_verified)
        return deepcopy(checkpoint)
    except BaseException:
        con.rollback()
        raise


def publish_temporary(con, candidate, pin=None, verified=None):
    schema.require_temporary(con)
    def guard(con, batch):
        schema.require_temporary(con)
        return {"mode": "TEMP_TEST", **dict.fromkeys(("owner_id", "run_id", "source", "hostname", "pid", "acquired_at"))}, batch["payload"]["decision_at"]
    return _publish(con, candidate, guard, pin, verified)
