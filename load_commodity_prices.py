"""Step 3: load monthly world commodity prices from the World Bank Pink Sheet.

Before running:
  1. Search "World Bank Commodity Markets Pink Sheet" and open the World Bank commodity markets page.
  2. Download the monthly historical prices Excel file (often named CMO-Historical-Data-Monthly.xlsx).
  3. Save it as data/prices/pink_sheet_monthly.xlsx

Run:  python load_commodity_prices.py

The script finds the header row and the month rows itself (months look like 2026M03), so small
layout changes in the file should not break it. It prints any series it could not find.
"""
import re

import pandas as pd

from db import connect, upsert

FILE = "data/prices/pink_sheet_monthly.xlsx"
SHEET = "Monthly Prices"
START_YEAR = 2015

# Our commodity -> the Pink Sheet column names to look for (matched case-insensitively).
SERIES = {
    "crude": ["Crude oil, Brent"],
    "gold": ["Gold"],
    "edible_oils": ["Palm oil", "Soybean oil", "Sunflower oil"],
    "coal": ["Coal, Australian"],
    "fertilisers": ["Urea", "DAP"],
}
MONTH = re.compile(r"^(\d{4})M(\d{2})$")


def main() -> None:
    raw = pd.read_excel(FILE, sheet_name=SHEET, header=None)

    # Find the header row: the first row that contains "Crude oil, Brent".
    def as_text(row) -> list[str]:
        return ["" if pd.isna(x) else str(x).strip() for x in row]

    header_idx = next(i for i, row in raw.iterrows()
                      if any("crude oil, brent" in cell.lower() for cell in as_text(row)))
    headers = as_text(raw.iloc[header_idx])
    units = as_text(raw.iloc[header_idx + 1])

    def find_col(name: str):
        for i, h in enumerate(headers):
            if h.lower().startswith(name.lower()):
                return i
        return None

    rows = []
    for commodity_id, names in SERIES.items():
        for name in names:
            col = find_col(name)
            if col is None:
                print(f"  Not found in the file: {name}")
                continue
            for _, r in raw.iloc[header_idx + 2:].iterrows():
                match = MONTH.match(str(r.iloc[0]).strip())
                if not match or int(match.group(1)) < START_YEAR:
                    continue
                value = pd.to_numeric(r.iloc[col], errors="coerce")
                if pd.isna(value):
                    continue
                month = pd.Timestamp(int(match.group(1)), int(match.group(2)), 1).date()
                rows.append((month, commodity_id, headers[col], float(value), units[col]))

    with connect() as conn:
        n = upsert(conn, "commodity_prices", ["month", "commodity_id", "series", "price", "unit"],
                   rows, key=["month", "series"])
    print(f"Loaded {n} monthly price rows.")


if __name__ == "__main__":
    main()
