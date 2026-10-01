"""Optional v9 immutable evidence; runtime imports never execute DDL."""
VERSION = 9
NAME = "decision_evidence"
STATEMENTS = [
    """CREATE TABLE decision_evidence (
        event_id TEXT PRIMARY KEY NOT NULL,
        recorded_at TEXT NOT NULL,
        packet_id TEXT NOT NULL,
        plan_id TEXT,
        payload_json TEXT NOT NULL CHECK(json_valid(payload_json) AND length(payload_json)<=8000000),
        sha256 TEXT NOT NULL CHECK(length(sha256)=64),
        FOREIGN KEY(event_id) REFERENCES decision_event(event_id))""",
    """CREATE TRIGGER decision_evidence_parent BEFORE INSERT ON decision_evidence
       WHEN NOT EXISTS(SELECT 1 FROM decision_event WHERE event_id=NEW.event_id)
       BEGIN SELECT RAISE(ABORT,'DECISION_EVENT_MISSING'); END""",
    "CREATE INDEX decision_evidence_date ON decision_evidence(recorded_at)",
]
for operation in ("UPDATE", "DELETE"):
    STATEMENTS.append(f"CREATE TRIGGER decision_evidence_no_{operation.lower()} BEFORE {operation} ON decision_evidence "
                      "BEGIN SELECT RAISE(ABORT,'DECISION_EVIDENCE_APPEND_ONLY'); END")
SQL = ";\n".join(STATEMENTS) + ";"


def apply(con):
    for sql in STATEMENTS:
        con.execute(sql)


def validate(con):
    issues = []
    normalize = lambda sql: " ".join(sql.rstrip(";").split()).casefold()
    for statement in STATEMENTS:
        name = statement.split()[2]
        row = con.execute("SELECT sql FROM sqlite_master WHERE name=?", (name,)).fetchone()
        if not row or normalize(row[0]) != normalize(statement):
            issues.append("guard mismatch: " + name)
    return issues
