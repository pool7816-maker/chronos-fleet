"""Optional migration 13; application loads never apply this schema."""
VERSION = 13
NAME = "platform_command_audit"
STATEMENTS = [
    """CREATE TABLE platform_command_receipt (
        principal TEXT NOT NULL, request_id TEXT NOT NULL, command TEXT NOT NULL,
        request_sha256 TEXT NOT NULL CHECK(length(request_sha256)=64),
        recorded_at TEXT NOT NULL, target_json TEXT NOT NULL CHECK(json_valid(target_json)),
        expected_state_token TEXT NOT NULL CHECK(length(expected_state_token)=64),
        response_json TEXT NOT NULL CHECK(json_valid(response_json) AND length(response_json)<=262144),
        response_sha256 TEXT NOT NULL CHECK(length(response_sha256)=64),
        admission_evidence_sha256 TEXT NOT NULL CHECK(length(admission_evidence_sha256)=64),
        PRIMARY KEY(principal,request_id))""",
    """CREATE TABLE platform_command_audit (
        principal TEXT NOT NULL, request_id TEXT NOT NULL, sequence INTEGER NOT NULL CHECK(sequence>=0),
        object_type TEXT NOT NULL, object_key TEXT NOT NULL,
        before_json TEXT NOT NULL CHECK(json_valid(before_json) AND length(before_json)<=262144),
        before_sha256 TEXT NOT NULL CHECK(length(before_sha256)=64),
        after_json TEXT NOT NULL CHECK(json_valid(after_json) AND length(after_json)<=262144),
        after_sha256 TEXT NOT NULL CHECK(length(after_sha256)=64), reason TEXT NOT NULL,
        PRIMARY KEY(principal,request_id,sequence),
        FOREIGN KEY(principal,request_id) REFERENCES platform_command_receipt(principal,request_id))""",
    """CREATE TABLE platform_command_effect (
        principal TEXT NOT NULL, request_id TEXT NOT NULL, attempt_no INTEGER NOT NULL CHECK(attempt_no>=0),
        scope TEXT NOT NULL CHECK(length(scope) BETWEEN 1 AND 64),
        status TEXT NOT NULL CHECK(status IN ('pending','complete','partial')), recorded_at TEXT NOT NULL,
        result_json TEXT NOT NULL CHECK(json_valid(result_json) AND length(result_json)<=262144),
        result_sha256 TEXT NOT NULL CHECK(length(result_sha256)=64),
        PRIMARY KEY(principal,request_id,attempt_no),
        FOREIGN KEY(principal,request_id) REFERENCES platform_command_receipt(principal,request_id))""",
    """CREATE TRIGGER platform_command_namespace BEFORE INSERT ON platform_command_receipt
        WHEN EXISTS(SELECT 1 FROM platform_record_receipt WHERE principal=NEW.principal AND request_id=NEW.request_id)
        BEGIN SELECT RAISE(ABORT,'REQUEST_NAMESPACE_COLLISION'); END""",
    """CREATE TRIGGER platform_record_command_namespace BEFORE INSERT ON platform_record_receipt
        WHEN EXISTS(SELECT 1 FROM platform_command_receipt WHERE principal=NEW.principal AND request_id=NEW.request_id)
        BEGIN SELECT RAISE(ABORT,'REQUEST_NAMESPACE_COLLISION'); END""",
]
for table in ("platform_command_receipt", "platform_command_audit", "platform_command_effect"):
    for operation in ("UPDATE", "DELETE"):
        STATEMENTS.append(f"CREATE TRIGGER {table}_no_{operation.lower()} BEFORE {operation} ON {table} "
                          "BEGIN SELECT RAISE(ABORT,'COMMAND_APPEND_ONLY'); END")
for table in ("platform_command_audit", "platform_command_effect"):
    STATEMENTS.append(f"CREATE TRIGGER {table}_require_receipt BEFORE INSERT ON {table} "
        "WHEN NOT EXISTS(SELECT 1 FROM platform_command_receipt WHERE principal=NEW.principal AND request_id=NEW.request_id) "
        "BEGIN SELECT RAISE(ABORT,'COMMAND_RECEIPT_REQUIRED'); END")
for table, keys in (("platform_command_receipt", ("principal", "request_id")),
                    ("platform_command_audit", ("principal", "request_id", "sequence")),
                    ("platform_command_effect", ("principal", "request_id", "attempt_no")),
                    ("platform_record_receipt", ("principal", "request_id"))):
    condition = " AND ".join(f"{key}=NEW.{key}" for key in keys)
    STATEMENTS.append(f"CREATE TRIGGER {table}_no_replace BEFORE INSERT ON {table} "
        f"WHEN EXISTS(SELECT 1 FROM {table} WHERE {condition}) "
        "BEGIN SELECT RAISE(ABORT,'COMMAND_APPEND_ONLY'); END")
SQL = ";\n".join(STATEMENTS) + ";"


def apply(con):
    for statement in STATEMENTS:
        con.execute(statement)


def validate(con):
    normalize = lambda sql: " ".join(sql.rstrip(";").split()).casefold()
    issues = []
    for statement in STATEMENTS:
        name = statement.split()[2]
        row = con.execute("SELECT sql FROM sqlite_master WHERE name=?", (name,)).fetchone()
        if not row or normalize(row[0]) != normalize(statement):
            issues.append(f"guard mismatch: {name}")
    return issues
