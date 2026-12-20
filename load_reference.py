"""Step 1: load the commodity and company lists into Neon.

Run:  python load_reference.py
"""
import pandas as pd

from db import connect, upsert


def main() -> None:
    commodities = pd.read_csv("data/commodities.csv", dtype=str)
    companies = pd.read_csv("data/companies.csv", dtype=str).fillna("")

    commodity_rows = [
        (r.commodity_id, r.name, r.hs_codes.split(";"), r.direction)
        for r in commodities.itertuples()
    ]
    company_rows = [
        (r.ticker, r.company_name, r.sector, r.linked_commodity or None, r.oil_role or None)
        for r in companies.itertuples()
    ]

    with connect() as conn:
        n1 = upsert(conn, "commodities", ["commodity_id", "name", "hs_codes", "direction"],
                    commodity_rows, key=["commodity_id"])
        n2 = upsert(conn, "companies",
                    ["ticker", "company_name", "sector", "linked_commodity", "oil_role"],
                    company_rows, key=["ticker"])
    print(f"Loaded {n1} commodities and {n2} companies.")


if __name__ == "__main__":
    main()
