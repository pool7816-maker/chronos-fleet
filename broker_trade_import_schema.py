"""Optional migration 16. Prior migrations and the production v14 stay intact."""
VERSION = 16
NAME = "broker_trade_import"
STATEMENTS = [
    """CREATE TABLE broker_trade_version (
        account_uuid TEXT NOT NULL, event_key TEXT NOT NULL,
        revision INTEGER NOT NULL CHECK(revision>0),
        operation TEXT NOT NULL CHECK(operation IN
          ('BROKER_MERITZ_TRADE_IMPORT','BROKER_MERITZ_TRADE_REVISE','BROKER_MERITZ_TRADE_VOID')),
        content_sha256 TEXT NOT NULL CHECK(length(content_sha256)=64),
        source_sha256 TEXT NOT NULL CHECK(length(source_sha256)=64),
        principal TEXT NOT NULL, request_id TEXT NOT NULL,
        facts_json TEXT NOT NULL,
        PRIMARY KEY(account_uuid,event_key,revision), UNIQUE(principal,request_id),
        FOREIGN KEY(principal,request_id) REFERENCES platform_command_receipt(principal,request_id))""",
    """CREATE TABLE broker_trade_link (
        account_uuid TEXT NOT NULL, event_key TEXT NOT NULL, revision INTEGER NOT NULL,
        trade_id INTEGER NOT NULL UNIQUE,
        leg_type TEXT NOT NULL CHECK(leg_type IN ('ASSET','AUTO_CASH')),
        PRIMARY KEY(account_uuid,event_key,leg_type),
        FOREIGN KEY(account_uuid,event_key,revision) REFERENCES broker_trade_version(account_uuid,event_key,revision),
        FOREIGN KEY(trade_id) REFERENCES trades(id))""",
    """CREATE TRIGGER broker_trade_version_receipt BEFORE INSERT ON broker_trade_version
        WHEN NOT EXISTS(SELECT 1 FROM platform_command_receipt WHERE principal=NEW.principal
          AND request_id=NEW.request_id AND command=NEW.operation)
        BEGIN SELECT RAISE(ABORT,'BROKER_TRADE_RECEIPT_REQUIRED'); END""",
    """CREATE TRIGGER broker_trade_version_no_replace BEFORE INSERT ON broker_trade_version
        WHEN EXISTS(SELECT 1 FROM broker_trade_version WHERE
          (account_uuid=NEW.account_uuid AND event_key=NEW.event_key AND revision=NEW.revision)
          OR (principal=NEW.principal AND request_id=NEW.request_id))
        BEGIN SELECT RAISE(ABORT,'BROKER_TRADE_APPEND_ONLY'); END""",
]
for operation in ("UPDATE", "DELETE"):
    STATEMENTS.append(f"CREATE TRIGGER broker_trade_version_no_{operation.lower()} BEFORE {operation} "
                      "ON broker_trade_version BEGIN SELECT RAISE(ABORT,'BROKER_TRADE_APPEND_ONLY'); END")
for operation in ("UPDATE", "DELETE", "INSERT"):
    row = "NEW" if operation == "INSERT" else "OLD"
    STATEMENTS.append(f"CREATE TRIGGER broker_trade_guard_{operation.lower()} BEFORE {operation} ON trades "
                      f"WHEN EXISTS(SELECT 1 FROM broker_trade_link WHERE trade_id={row}.id) "
                      "BEGIN SELECT RAISE(ABORT,'BROKER_TRADE_LINKED'); END")
SQL = ";\n".join(STATEMENTS) + ";"


def apply(con):
    for statement in STATEMENTS:
        con.execute(statement)


def validate(con):
    def normalize(sql):
        return " ".join(sql.rstrip(";").split()).casefold()
    issues = []
    for statement in STATEMENTS:
        name = statement.split()[2]
        row = con.execute("SELECT sql FROM sqlite_master WHERE name=?", (name,)).fetchone()
        if not row or not row[0] or normalize(row[0]) != normalize(statement):
            issues.append(f"guard mismatch: {name}")
    return issues
