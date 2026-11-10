"""Optional migration 15 for durable broker dividend receipts."""

VERSION = 15
NAME = "broker_dividend_import"
COMMAND = "BROKER_TOSS_DIVIDEND_DAY_IMPORT"
MAX_ROWS = 64

STATEMENTS = [
    f"""CREATE TABLE broker_dividend_day (
        account_uuid TEXT NOT NULL CHECK(length(account_uuid)=36),
        settlement_day TEXT NOT NULL CHECK(length(settlement_day)=10),
        account_scope_sha256 TEXT NOT NULL CHECK(length(account_scope_sha256)=64),
        evidence_sha256 TEXT NOT NULL CHECK(length(evidence_sha256)=64),
        content_sha256 TEXT NOT NULL CHECK(length(content_sha256)=64),
        events_sha256 TEXT NOT NULL CHECK(length(events_sha256)=64),
        principal TEXT NOT NULL, request_id TEXT NOT NULL,
        row_count INTEGER NOT NULL CHECK(row_count BETWEEN 1 AND {MAX_ROWS}),
        PRIMARY KEY(account_uuid,settlement_day),
        UNIQUE(principal,request_id),
        FOREIGN KEY(principal,request_id) REFERENCES platform_command_receipt(principal,request_id))""",
    f"""CREATE TABLE broker_dividend_event (
        account_uuid TEXT NOT NULL,
        settlement_day TEXT NOT NULL,
        occurrence INTEGER NOT NULL CHECK(occurrence BETWEEN 1 AND {MAX_ROWS}),
        source_ticker TEXT NOT NULL CHECK(length(source_ticker) BETWEEN 1 AND 12),
        net_usd_text TEXT NOT NULL CHECK(length(net_usd_text) BETWEEN 1 AND 32),
        rate_text TEXT NOT NULL CHECK(length(rate_text) BETWEEN 1 AND 32),
        trade_id INTEGER NOT NULL UNIQUE,
        PRIMARY KEY(account_uuid,settlement_day,occurrence),
        FOREIGN KEY(account_uuid,settlement_day) REFERENCES broker_dividend_day(account_uuid,settlement_day),
        FOREIGN KEY(trade_id) REFERENCES trades(id))""",
    """CREATE INDEX broker_dividend_event_ticker_day ON broker_dividend_event(source_ticker,settlement_day)""",
    f"""CREATE TRIGGER broker_dividend_day_require_receipt BEFORE INSERT ON broker_dividend_day
        WHEN NOT EXISTS(SELECT 1 FROM platform_command_receipt WHERE principal=NEW.principal
                        AND request_id=NEW.request_id AND command='{COMMAND}')
        BEGIN SELECT RAISE(ABORT,'BROKER_DIVIDEND_RECEIPT_REQUIRED'); END""",
    """CREATE TRIGGER broker_dividend_event_require_parents BEFORE INSERT ON broker_dividend_event
        WHEN NOT EXISTS(SELECT 1 FROM broker_dividend_day WHERE account_uuid=NEW.account_uuid
                        AND settlement_day=NEW.settlement_day AND row_count>=NEW.occurrence)
          OR NOT EXISTS(SELECT 1 FROM trades WHERE id=NEW.trade_id AND date=NEW.settlement_day
                        AND ticker='CASH' AND action='BUY' AND leg_type='DIVIDEND')
        BEGIN SELECT RAISE(ABORT,'BROKER_DIVIDEND_PARENT_REQUIRED'); END""",
    """CREATE TRIGGER broker_dividend_day_no_replace BEFORE INSERT ON broker_dividend_day
        WHEN EXISTS(SELECT 1 FROM broker_dividend_day WHERE (account_uuid=NEW.account_uuid
                    AND settlement_day=NEW.settlement_day) OR (principal=NEW.principal AND request_id=NEW.request_id))
        BEGIN SELECT RAISE(ABORT,'BROKER_DIVIDEND_APPEND_ONLY'); END""",
    """CREATE TRIGGER broker_dividend_event_no_replace BEFORE INSERT ON broker_dividend_event
        WHEN EXISTS(SELECT 1 FROM broker_dividend_event WHERE (account_uuid=NEW.account_uuid
                    AND settlement_day=NEW.settlement_day AND occurrence=NEW.occurrence) OR trade_id=NEW.trade_id)
        BEGIN SELECT RAISE(ABORT,'BROKER_DIVIDEND_APPEND_ONLY'); END""",
    """CREATE TRIGGER broker_dividend_trade_no_update BEFORE UPDATE ON trades
        WHEN EXISTS(SELECT 1 FROM broker_dividend_event WHERE trade_id=OLD.id)
        BEGIN SELECT RAISE(ABORT,'BROKER_DIVIDEND_LINKED_TRADE'); END""",
    """CREATE TRIGGER broker_dividend_trade_no_delete BEFORE DELETE ON trades
        WHEN EXISTS(SELECT 1 FROM broker_dividend_event WHERE trade_id=OLD.id)
        BEGIN SELECT RAISE(ABORT,'BROKER_DIVIDEND_LINKED_TRADE'); END""",
    """CREATE TRIGGER broker_dividend_trade_no_replace BEFORE INSERT ON trades
        WHEN EXISTS(SELECT 1 FROM broker_dividend_event WHERE trade_id=NEW.id)
        BEGIN SELECT RAISE(ABORT,'BROKER_DIVIDEND_LINKED_TRADE'); END""",
]

for table in ("broker_dividend_day", "broker_dividend_event"):
    for operation in ("UPDATE", "DELETE"):
        STATEMENTS.append(f"CREATE TRIGGER {table}_no_{operation.lower()} BEFORE {operation} ON {table} "
                          "BEGIN SELECT RAISE(ABORT,'BROKER_DIVIDEND_APPEND_ONLY'); END")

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
