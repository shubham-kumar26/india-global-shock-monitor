"""Run a .sql file against your database (the one in .env), without the Neon SQL Editor.

Test the connection:   python run_sql.py --test
Create the tables:     python run_sql.py schema.sql
Run the week 1 checks: python run_sql.py check_week1.sql
"""
import sys

from db import connect


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python run_sql.py --test   or   python run_sql.py <file.sql>")

    with connect() as conn, conn.cursor() as cur:
        if sys.argv[1] == "--test":
            cur.execute("SELECT version()")
            print("Connected. Database:", cur.fetchone()[0])
            return

        sql = open(sys.argv[1], encoding="utf-8").read()
        # Run each statement in turn and print any results.
        for statement in [s.strip() for s in sql.split(";") if s.strip()]:
            lines = [l for l in statement.splitlines() if not l.strip().startswith("--")]
            if not "".join(lines).strip():
                continue
            cur.execute(statement)
            if cur.description:
                headers = [d.name for d in cur.description]
                print(" | ".join(headers))
                for row in cur.fetchall():
                    print(" | ".join("" if v is None else str(v) for v in row))
                print()
        conn.commit()
        print(f"Finished running {sys.argv[1]}.")


if __name__ == "__main__":
    main()
