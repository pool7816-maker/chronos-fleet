"""Optional migration 12. Import/read paths never execute DDL."""
VERSION = 12
NAME = "platform_record_receipts"
STATEMENTS = [
    """CREATE TABLE platform_record_receipt (
        principal TEXT NOT NULL, request_id TEXT NOT NULL,
        operation TEXT NOT NULL CHECK(operation IN ('TRADE','CASH','DECISION')),
        request_sha256 TEXT NOT NULL CHECK(length(request_sha256)=64),
        recorded_at TEXT NOT NULL, response_json TEXT NOT NULL
        CHECK(json_valid(response_json) AND length(response_json)<=262144),
        response_sha256 TEXT NOT NULL CHECK(length(response_sha256)=64),
        PRIMARY KEY(principal,request_id))""",
    """CREATE TRIGGER platform_record_receipt_no_update BEFORE UPDATE ON platform_record_receipt
        BEGIN SELECT RAISE(ABORT,'RECORD_RECEIPT_APPEND_ONLY'); END""",
    """CREATE TRIGGER platform_record_receipt_no_delete BEFORE DELETE ON platform_record_receipt
        BEGIN SELECT RAISE(ABORT,'RECORD_RECEIPT_APPEND_ONLY'); END""",
]
SQL = ";\n".join(STATEMENTS) + ";"


def apply(con):
    for statement in STATEMENTS:
        con.execute(statement)


def validate(con):
    issues = []
    normalize = lambda sql: " ".join(sql.rstrip(";").split()).casefold()
    for statement in STATEMENTS:
        name = statement.split()[2]
        row = con.execute("SELECT sql FROM sqlite_master WHERE name=?", (name,)).fetchone()
        if not row or normalize(row[0]) != normalize(statement):
            issues.append(f"guard mismatch: {name}")
    return issues
