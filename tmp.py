# tmp.py
from database import get_connection
con = get_connection()
rows = con.execute("""
    SELECT DISTINCT indicator FROM hysteresis_state
""").fetchall()
print(rows)
con.close()