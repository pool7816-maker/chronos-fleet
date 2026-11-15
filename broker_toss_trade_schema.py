"""Optional migration 17; preserve all previously installed migration signatures."""
from broker_trade_import_schema import STATEMENTS as _MERITZ

VERSION=17
NAME='broker_toss_trade_import'
STATEMENTS=[s.replace('broker_trade_','broker_toss_trade_').replace('BROKER_MERITZ_TRADE_','BROKER_TOSS_TRADE_') for s in _MERITZ]
SQL=';\n'.join(STATEMENTS)+';'


def apply(con):
    for statement in STATEMENTS:
        con.execute(statement)


def validate(con):
    normalize=lambda s:' '.join(s.rstrip(';').split()).casefold()
    issues=[]
    for statement in STATEMENTS:
        name=statement.split()[2]
        row=con.execute('SELECT sql FROM sqlite_master WHERE name=?',(name,)).fetchone()
        if not row or not row[0] or normalize(row[0])!=normalize(statement):
            issues.append('guard mismatch: '+name)
    return issues
