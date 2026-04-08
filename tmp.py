# tmp.py
from database import DB_PATH, get_connection
import os

print('DB 경로:', DB_PATH)
print('DB 존재:', os.path.exists(DB_PATH))

con = get_connection()
tables = con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
print('테이블 목록:', [t[0] for t in tables])
con.close()