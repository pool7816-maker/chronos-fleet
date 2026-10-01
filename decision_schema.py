"""Optional decision journal schema. Only the explicit migration executes DDL."""
from __future__ import annotations

VERSION = 8
NAME = "decision_event_journal"
TABLE_COLUMNS = {
    "decision_event": ("event_id", "decision_date", "recorded_at", "ticker", "intention", "timing", "topic", "payload_json", "sha256"),
    "decision_trade_link": ("id", "event_id", "trade_id", "operation", "recorded_at", "payload_json", "sha256"),
    "decision_review": ("id", "event_id", "review_date", "recorded_at", "process_grade", "outcome_grade", "payload_json", "sha256"),
}
STATEMENTS = [
    """CREATE TABLE decision_event (
        event_id TEXT PRIMARY KEY NOT NULL, decision_date TEXT NOT NULL,
        recorded_at TEXT NOT NULL, ticker TEXT NOT NULL,
        intention TEXT NOT NULL CHECK(intention IN ('BUY','SELL','HOLD','DEFER','REBALANCE','REPLACE')),
        timing TEXT NOT NULL CHECK(timing IN ('CONTEMPORANEOUS','RETROSPECTIVE')),
        topic TEXT NOT NULL, payload_json TEXT NOT NULL CHECK(json_valid(payload_json) AND length(payload_json)<=262144),
        sha256 TEXT NOT NULL CHECK(length(sha256)=64))""",
    """CREATE TABLE decision_trade_link (
        id INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL,
        trade_id INTEGER NOT NULL, operation TEXT NOT NULL CHECK(operation IN ('LINK','UNLINK')),
        recorded_at TEXT NOT NULL,
        payload_json TEXT NOT NULL CHECK(json_valid(payload_json) AND length(payload_json)<=262144),
        sha256 TEXT NOT NULL CHECK(length(sha256)=64),
        FOREIGN KEY(event_id) REFERENCES decision_event(event_id))""",
    """CREATE TABLE decision_review (
        id INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL,
        review_date TEXT NOT NULL, recorded_at TEXT NOT NULL,
        process_grade TEXT NOT NULL CHECK(process_grade IN ('UNRATED','GOOD','BAD')),
        outcome_grade TEXT NOT NULL CHECK(outcome_grade IN ('UNRATED','GOOD','BAD')),
        payload_json TEXT NOT NULL CHECK(json_valid(payload_json) AND length(payload_json)<=262144),
        sha256 TEXT NOT NULL CHECK(length(sha256)=64),
        FOREIGN KEY(event_id) REFERENCES decision_event(event_id))""",
    "CREATE INDEX decision_event_date ON decision_event(decision_date,ticker)",
    "CREATE INDEX decision_link_event ON decision_trade_link(event_id,id)",
    "CREATE INDEX decision_review_event ON decision_review(event_id,id)",
]
for _table in TABLE_COLUMNS:
    for _operation in ("UPDATE", "DELETE"):
        STATEMENTS.append(
            f"CREATE TRIGGER {_table}_no_{_operation.lower()} BEFORE {_operation} ON {_table} "
            "BEGIN SELECT RAISE(ABORT,'DECISION_JOURNAL_APPEND_ONLY'); END")
for _table in ("decision_trade_link", "decision_review"):
    STATEMENTS.append(
        f"CREATE TRIGGER {_table}_parent BEFORE INSERT ON {_table} "
        "WHEN NOT EXISTS(SELECT 1 FROM decision_event WHERE event_id=NEW.event_id) "
        "BEGIN SELECT RAISE(ABORT,'DECISION_EVENT_MISSING'); END")
SQL = ";\n".join(STATEMENTS) + ";"


def apply(con):
    for statement in STATEMENTS:
        con.execute(statement)


def validate(con):
    issues = []
    for table, columns in TABLE_COLUMNS.items():
        actual = tuple(row[1] for row in con.execute(f"PRAGMA table_info({table})"))
        if actual != columns:
            issues.append(f"columns mismatch: {table}")
    # Check guard definitions as well as their names; a no-op replacement is unsafe.
    for statement in STATEMENTS:
        if statement.startswith("CREATE "):
            name = statement.split()[2]
            row = con.execute("SELECT sql FROM sqlite_master WHERE name=?", (name,)).fetchone()
            normalize = lambda sql: " ".join(sql.rstrip(";").split()).casefold()
            if not row or normalize(row[0]) != normalize(statement):
                issues.append(f"guard mismatch: {name}")
    return issues
