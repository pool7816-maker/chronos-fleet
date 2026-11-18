"""Optional migration 18: immutable native FX day versions and currency legs."""
VERSION=18
NAME='broker_fx_cash_journal'
STATEMENTS=[
    """CREATE TABLE broker_fx_day_version (
        provider TEXT NOT NULL CHECK(provider IN ('meritz','toss')),
        account_uuid TEXT NOT NULL CHECK(length(account_uuid)=36),
        cash_day TEXT NOT NULL CHECK(length(cash_day)=10),
        revision INTEGER NOT NULL CHECK(revision>0),
        operation TEXT NOT NULL CHECK(operation IN ('BROKER_FX_DAY_IMPORT','BROKER_FX_DAY_REVISE')),
        content_sha256 TEXT NOT NULL CHECK(length(content_sha256)=64),
        source_sha256 TEXT NOT NULL CHECK(length(source_sha256)=64),
        projection_sha256 TEXT NOT NULL CHECK(length(projection_sha256)=64),
        principal TEXT NOT NULL,
        request_id TEXT NOT NULL CHECK(length(request_id)=36),
        facts_json TEXT NOT NULL,
        PRIMARY KEY(provider,account_uuid,cash_day,revision),
        UNIQUE(principal,request_id)
    )""",
    """CREATE TABLE broker_fx_leg (
        provider TEXT NOT NULL,
        account_uuid TEXT NOT NULL,
        cash_day TEXT NOT NULL,
        revision INTEGER NOT NULL,
        ordinal INTEGER NOT NULL CHECK(ordinal>=0),
        currency TEXT NOT NULL CHECK(currency IN ('KRW','USD')),
        direction TEXT NOT NULL CHECK(direction IN ('IN','OUT')),
        amount_text TEXT NOT NULL,
        source_reference TEXT NOT NULL CHECK(length(source_reference)=64),
        pair_reference TEXT CHECK(pair_reference IS NULL OR length(pair_reference)=64),
        leg_json TEXT NOT NULL,
        PRIMARY KEY(provider,account_uuid,cash_day,revision,ordinal),
        FOREIGN KEY(provider,account_uuid,cash_day,revision)
            REFERENCES broker_fx_day_version(provider,account_uuid,cash_day,revision)
    )""",
    'CREATE INDEX idx_broker_fx_day ON broker_fx_day_version(cash_day,provider)',
]
SQL=';\n'.join(STATEMENTS)+';'
COLUMNS={
    'broker_fx_day_version':{'provider','account_uuid','cash_day','revision','operation','content_sha256',
        'source_sha256','projection_sha256','principal','request_id','facts_json'},
    'broker_fx_leg':{'provider','account_uuid','cash_day','revision','ordinal','currency','direction',
        'amount_text','source_reference','pair_reference','leg_json'},
}


def apply(con):
    for statement in STATEMENTS:con.execute(statement)


def validate(con):
    issues=[]
    for table,expected in COLUMNS.items():
        actual={r[1] for r in con.execute('PRAGMA table_info('+table+')')}
        if not expected<=actual:issues.append('missing columns: '+table)
    indexes={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    if 'idx_broker_fx_day' not in indexes:issues.append('missing index: idx_broker_fx_day')
    return issues
