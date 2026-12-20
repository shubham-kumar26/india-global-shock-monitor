"""Create the seven tables by running schema.sql from Python (no Neon website needed).

Run:  python setup_db.py
"""
from pathlib import Path

from db import connect

sql = Path("schema.sql").read_text(encoding="utf-8")
with connect() as conn:
    conn.execute(sql)
    conn.commit()
    tables = conn.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = 'public' ORDER BY table_name"
    ).fetchall()
print("Tables in the database:", ", ".join(t[0] for t in tables))
