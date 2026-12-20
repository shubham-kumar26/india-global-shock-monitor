"""Step 4: load monthly trade data downloaded from TradeStat.

TradeStat (tradestat.commerce.gov.in) lets you download reports, but its file layout can change,
so this script reads a TIDY CSV that you prepare from each download. One file per download is fine.

Put your files in data/trade/ with exactly these columns:

    month,hs_code,country,direction,value_usd_mn,quantity,quantity_unit
    2026-03-01,2709,Russia,import,4521.3,10234.5,TON
    2026-03-01,2709,Iraq,import,2310.8,5120.0,TON

Rules:
  - month = first day of the month (YYYY-MM-DD)
  - hs_code = a 4-digit HS code (for example 2709) OR a TradeStat principal commodity code
    (for example S5 for crude oil). Both are listed in data/commodities.csv.
  - direction = import or export
  - value_usd_mn = value in US$ million. If you downloaded in Rs crore or US$ thousand, convert first,
    and use ONE unit for every file.
  - quantity and quantity_unit can be left empty.

Run:  python load_trade.py
"""
from pathlib import Path

import pandas as pd

from db import connect, upsert

REQUIRED = ["month", "hs_code", "country", "direction", "value_usd_mn"]


def code_to_commodity() -> dict[str, str]:
    """Map both HS codes (e.g. 2709) and TradeStat principal commodity codes (e.g. S5) to our commodity."""
    commodities = pd.read_csv("data/commodities.csv", dtype=str).fillna("")
    lookup = {}
    for r in commodities.itertuples():
        for code in r.hs_codes.split(";") + r.tradestat_codes.split(";"):
            if code.strip():
                lookup[code.strip().upper()] = r.commodity_id
    return lookup


def main() -> None:
    files = sorted(Path("data/trade").glob("*.csv"))
    if not files:
        raise SystemExit("No CSV files in data/trade/. See the instructions at the top of this script.")

    lookup = code_to_commodity()
    rows, skipped = [], 0
    for path in files:
        df = pd.read_csv(path, dtype={"hs_code": str})
        missing = [c for c in REQUIRED if c not in df.columns]
        if missing:
            raise SystemExit(f"{path.name} is missing columns: {missing}")
        for r in df.itertuples():
            code = str(r.hs_code).strip().upper()
            commodity = lookup.get(code) or lookup.get(code[:4])
            if commodity is None or r.direction not in ("import", "export"):
                skipped += 1
                continue
            quantity = getattr(r, "quantity", None)
            unit = getattr(r, "quantity_unit", None)
            rows.append((
                pd.to_datetime(r.month).date().replace(day=1), commodity, code,
                str(r.country).strip(), r.direction, float(r.value_usd_mn),
                None if pd.isna(quantity) else float(quantity),
                None if pd.isna(unit) else str(unit),
            ))
        print(f"  {path.name}: read")

    cols = ["month", "commodity_id", "hs_code", "country", "direction",
            "value_usd_mn", "quantity", "quantity_unit"]
    with connect() as conn:
        n = upsert(conn, "trade_monthly", cols, rows,
                   key=["month", "hs_code", "country", "direction"])
    print(f"Loaded {n} trade rows. Skipped {skipped} rows with an unknown HS code or direction.")


if __name__ == "__main__":
    main()
