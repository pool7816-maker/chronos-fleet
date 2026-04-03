from database import get_connection

con = get_connection()

# SGOV SELL 보정 삭제 (잘못된 상쇄)
con.execute(
    "DELETE FROM trades WHERE ticker='SGOV' AND action='SELL' AND date='2026-03-26'"
)
con.commit()

rows = con.execute("""
    SELECT ticker,
           SUM(CASE WHEN action='BUY'  THEN quantity ELSE 0 END) -
           SUM(CASE WHEN action='SELL' THEN quantity ELSE 0 END) as net
    FROM trades
    GROUP BY ticker
    HAVING net > 0.001
    ORDER BY ticker
""").fetchall()
con.close()

print(f"{'티커':10s} {'순보유수량':>12s}")
print("-" * 25)
for r in rows:
    print(f"{r[0]:10s} {r[1]:>12.4f}주")