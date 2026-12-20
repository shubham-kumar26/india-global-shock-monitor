"""Test the database connection from Python, without the Neon website.

Run:  python test_connection.py

It wakes the database if it is asleep (retrying for up to about 1 minute) and prints
the PostgreSQL version if the connection works.
"""
import time

import psycopg

from db import connect

for attempt in range(1, 7):
    try:
        with connect() as conn:
            version = conn.execute("SELECT version()").fetchone()[0]
        print("Connected successfully.")
        print(version)
        break
    except psycopg.OperationalError as error:
        print(f"Attempt {attempt} failed: {error}".strip())
        if attempt < 6:
            print("  Waiting 10 seconds (the database may be waking up)...")
            time.sleep(10)
else:
    print("\nCould not connect after 6 tries. Send this whole output to Claude.")
