"""Optional migration 14: append-only recovery for the original v12 receipts.

Never change the SQL/signatures of migrations 12/13 or fabricate command receipts.
"""
VERSION = 14
NAME = 'platform_record_effects'
STATEMENTS = [
    """CREATE TABLE platform_record_effect (
        principal TEXT NOT NULL, request_id TEXT NOT NULL, attempt_no INTEGER NOT NULL CHECK(attempt_no>=0),
        scope TEXT NOT NULL CHECK(scope IN ('NONE','PORTFOLIO')),
        status TEXT NOT NULL CHECK(status IN ('pending','complete','partial')), recorded_at TEXT NOT NULL,
        result_json TEXT NOT NULL CHECK(json_valid(result_json) AND length(result_json)<=262144),
        result_sha256 TEXT NOT NULL CHECK(length(result_sha256)=64),
        PRIMARY KEY(principal,request_id,attempt_no),
        FOREIGN KEY(principal,request_id) REFERENCES platform_record_receipt(principal,request_id))""",
    """CREATE TRIGGER platform_record_effect_require_receipt BEFORE INSERT ON platform_record_effect
        WHEN NOT EXISTS(SELECT 1 FROM platform_record_receipt WHERE principal=NEW.principal AND request_id=NEW.request_id)
        BEGIN SELECT RAISE(ABORT,'RECORD_RECEIPT_REQUIRED'); END""",
    """CREATE TRIGGER platform_record_effect_no_replace BEFORE INSERT ON platform_record_effect
        WHEN EXISTS(SELECT 1 FROM platform_record_effect WHERE principal=NEW.principal
            AND request_id=NEW.request_id AND attempt_no=NEW.attempt_no)
        BEGIN SELECT RAISE(ABORT,'RECORD_EFFECT_APPEND_ONLY'); END""",
]
for operation in ('UPDATE', 'DELETE'):
    STATEMENTS.append(f'CREATE TRIGGER platform_record_effect_no_{operation.lower()} BEFORE {operation} '
                      "ON platform_record_effect BEGIN SELECT RAISE(ABORT,'RECORD_EFFECT_APPEND_ONLY'); END")
SQL = ';\n'.join(STATEMENTS) + ';'


def apply(con):
    for statement in STATEMENTS:
        con.execute(statement)


def validate(con):
    normalize = lambda sql: ' '.join(sql.rstrip(';').split()).casefold()
    issues = []
    for statement in STATEMENTS:
        name = statement.split()[2]
        row = con.execute('SELECT sql FROM sqlite_master WHERE name=?', (name,)).fetchone()
        if not row or normalize(row[0]) != normalize(statement):
            issues.append(f'guard mismatch: {name}')
    return issues
