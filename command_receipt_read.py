"""Verify immutable financial receipts and audits without importing writers."""
import json
from research_observations import digest


def available(con):
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='platform_command_receipt'").fetchone())


def find(con, principal, request_id):
    if not available(con):
        return None
    row = con.execute("SELECT command,request_sha256,response_json,response_sha256 FROM platform_command_receipt "
                      "WHERE principal=? AND request_id=?", (principal, request_id)).fetchone()
    if row is None:
        return None
    try:
        receipt = json.loads(row[2])
        if (digest(receipt) != row[3] or receipt["request_id"] != request_id
                or receipt["command"] != row[0] or receipt["request_sha256"] != row[1]
                or digest(receipt["request"]) != row[1]):
            raise ValueError("receipt")
        audits = con.execute("SELECT object_type,object_key,before_json,before_sha256,after_json,after_sha256,reason "
                             "FROM platform_command_audit WHERE principal=? AND request_id=? ORDER BY sequence",
                             (principal, request_id)).fetchall()
        if len(audits) != 1:
            raise ValueError("audit count")
        kind, key, before, before_hash, after, after_hash, reason = audits[0]
        before, after = json.loads(before), json.loads(after)
        audit = dict(object_type=kind, object_key=key, before=before, after=after, reason=reason)
        if digest(before) != before_hash or digest(after) != after_hash or digest(audit) != receipt["audit_sha256"]:
            raise ValueError("audit")
    except (ValueError, TypeError, KeyError):
        raise ValueError("RECEIPT_INTEGRITY") from None
    return row[0], row[1], receipt


