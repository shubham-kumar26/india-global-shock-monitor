"""Shared database helper: connects to Neon using DATABASE_URL from .env."""
import os

import psycopg
from dotenv import load_dotenv


def connect() -> psycopg.Connection:
    load_dotenv()
    url = os.getenv("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL is missing. Copy .env.example to .env and add your Neon link.")
    return psycopg.connect(url)


def upsert(conn: psycopg.Connection, table: str, columns: list[str], rows: list[tuple],
           key: list[str]) -> int:
    """Insert rows; on a key clash, update the other columns. Returns the number of rows sent."""
    if not rows:
        return 0
    cols = ", ".join(columns)
    marks = ", ".join(["%s"] * len(columns))
    updates = [c for c in columns if c not in key]
    on_conflict = (
        f"DO UPDATE SET " + ", ".join(f"{c} = EXCLUDED.{c}" for c in updates)
        if updates else "DO NOTHING"
    )
    sql = (f"INSERT INTO {table} ({cols}) VALUES ({marks}) "
           f"ON CONFLICT ({', '.join(key)}) {on_conflict}")
    with conn.cursor() as cur:
        cur.executemany(sql, rows)
    conn.commit()
    return len(rows)
