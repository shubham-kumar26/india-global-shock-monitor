"""Download new monthly trade data from TradeStat (Ministry of Commerce) and load it into Neon.

Run:  python fetch_tradestat.py                    (new months since the latest one in the database)
      python fetch_tradestat.py --since 2026-01    (re-download from a given month)

How it works
- For each series in data/commodities.csv (TradeStat principal commodity code x import/export), it
  sends the same search form you would fill in on the "Commodity-wise all countries" pages, in
  US$ million, one month at a time. TradeStat issues a new security token on every page, so the
  script opens the form page before each search to get a fresh one.
- It re-downloads the last 2 months already in the database, because recent months are provisional
  and get revised. Each result page also shows the same month one year earlier, so that month's
  final figures are refreshed too.
- A month that TradeStat has not published yet comes back empty and is skipped.
- Safety check: for months already in the database, at least 80% of the stored rows must be found
  in the download with the same codes and country names. Otherwise nothing is written, so a change
  in TradeStat's naming can never double-count imports.
- It waits 1 second between searches to be polite to the site. If the site stops it (for example
  with a CAPTCHA or a block), the script stops and reports it; it does not try to get around it.
"""
import argparse
import re
import time
from datetime import date

import pandas as pd
import requests
from bs4 import BeautifulSoup

from db import connect, upsert
from load_trade import code_to_commodity

BASE = "https://tradestat.commerce.gov.in"
FORMS = {"import": ("/ftspcc/import_commodity_wise_all_countries", "Aci"),
         "export": ("/ftspcc/export_commodity_wise_all_countries", "Ace")}
USD_MILLION = "2"
REVISION_MONTHS = 2
MIN_KEY_MATCH = 0.8
HEADERS = {"User-Agent": "Mozilla/5.0 (India Global Shock Monitor; personal research project)"}


def series_list() -> list[tuple[str, str]]:
    """(direction, TradeStat code) pairs, e.g. ('import', 'S5')."""
    df = pd.read_csv("data/commodities.csv", dtype=str).fillna("")
    out = []
    for r in df.itertuples():
        directions = ["import", "export"] if r.direction == "both" else [r.direction]
        for code in [c.strip() for c in r.tradestat_codes.split(";") if c.strip()]:
            out += [(d, code) for d in directions]
    return out


def number(text: str):
    text = text.replace(",", "").strip()
    if text in ("", "-"):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def parse(html: str) -> tuple[dict, dict]:
    """Returns ({country: value for the chosen month}, {country: value a year earlier})."""
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table", id="example1")
    current, year_ago = {}, {}
    if table is None:
        return current, year_ago
    for tr in table.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        if len(cells) < 5 or not cells[0].strip().isdigit():
            continue                                   # header, totals or empty rows
        country = re.sub(r"\s+", " ", cells[1]).strip()
        if (v := number(cells[4])) is not None:
            current[country] = v
        if (v := number(cells[2])) is not None:
            year_ago[country] = v
    return current, year_ago


class TradeStat:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update(HEADERS)

    def search(self, direction: str, code: str, year: int, month: int) -> str:
        path, suffix = FORMS[direction]
        for attempt in range(2):
            page = self.s.get(BASE + path, timeout=60)
            page.raise_for_status()
            if "captcha" in page.text.lower():
                raise SystemExit("TradeStat is showing a CAPTCHA. Stopping: download this month by hand.")
            token = BeautifulSoup(page.text, "lxml").find("input", {"name": "_token"})
            if token is None:
                raise SystemExit("TradeStat's form has changed (no security token found).")
            form = {"_token": token["value"], f"Month{suffix}": str(month), f"Year{suffix}": str(year),
                    f"PCommodity{suffix}": code, f"ReportVal{suffix}": USD_MILLION}
            time.sleep(1)
            r = self.s.post(BASE + path, data=form, timeout=120)
            if r.status_code == 419 and attempt == 0:       # token expired: get a fresh one and retry
                time.sleep(2)
                continue
            r.raise_for_status()
            return r.text
        raise SystemExit("TradeStat kept rejecting the security token (HTTP 419).")


def month_range(start: date, end: date) -> list[date]:
    return [d.date() for d in pd.date_range(start, end, freq="MS")]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--since", help="first month to download, YYYY-MM (default: automatic)")
    args = parser.parse_args()

    lookup = code_to_commodity()
    last_month = (pd.Timestamp(date.today().replace(day=1)) - pd.DateOffset(months=1)).date()
    site = TradeStat()
    rows, new_months, checks = [], set(), []

    with connect() as conn:
        for direction, code in series_list():
            commodity = lookup.get(code.upper())
            latest = conn.execute(
                "SELECT MAX(month) FROM trade_monthly WHERE hs_code = %s AND direction = %s",
                (code, direction)).fetchone()[0]
            if args.since:
                start = pd.Timestamp(args.since + "-01").date()
            elif latest:
                start = (pd.Timestamp(latest) - pd.DateOffset(months=REVISION_MONTHS)).date()
            else:
                start = (pd.Timestamp(last_month) - pd.DateOffset(months=11)).date()
            for m in month_range(start, last_month):
                current, year_ago = parse(site.search(direction, code, m.year, m.month))
                if not current:
                    print(f"  {direction} {code} {m:%b %Y}: not published yet")
                    continue
                prev = m.replace(year=m.year - 1)
                for month, values in ((m, current), (prev, year_ago)):
                    rows += [(month, commodity, code, country, direction, value, None, None)
                             for country, value in values.items()]
                if latest is None or m > latest:
                    new_months.add(m)
                print(f"  {direction} {code} {m:%b %Y}: {len(current)} countries, "
                      f"US${sum(current.values()):,.0f} mn")

        if not rows:
            print("No new or revised TradeStat data.")
            return

        # Keep the latest copy of each key (a month can appear as 'current' and as 'a year earlier').
        df = pd.DataFrame(rows, columns=["month", "commodity_id", "hs_code", "country", "direction",
                                         "value_usd_mn", "quantity", "quantity_unit"])
        df = df.drop_duplicates(subset=["month", "hs_code", "country", "direction"], keep="first")

        # Safety check: for months already stored, the stored countries must still be found in the
        # download. If TradeStat renamed its countries or codes, almost none would be, and we stop
        # before writing anything (otherwise every row would be added twice under new names).
        series_months = df[["month", "hs_code", "direction"]].drop_duplicates()
        stored = pd.DataFrame(conn.execute(
            "SELECT month, hs_code, country, direction FROM trade_monthly WHERE month >= %s",
            (df.month.min(),)).fetchall(), columns=["month", "hs_code", "country", "direction"])
        stored = stored.merge(series_months, on=["month", "hs_code", "direction"])
        if len(stored):
            fetched_keys = set(df[["month", "hs_code", "country", "direction"]].astype(str)
                               .itertuples(index=False, name=None))
            found = sum(k in fetched_keys for k in stored.astype(str).itertuples(index=False, name=None))
            share = found / len(stored)
            print(f"\nSafety check: {found} of {len(stored)} stored rows for these months were found "
                  f"in the download with the same codes and country names ({share:.0%}).")
            if share < MIN_KEY_MATCH:
                raise SystemExit("Too few stored rows were found in the download, so nothing was written. "
                                 "TradeStat may have changed its country names or codes.")

        n = upsert(conn, "trade_monthly", list(df.columns),
                   [tuple(r) for r in df.itertuples(index=False)],
                   key=["month", "hs_code", "country", "direction"])
    print(f"Loaded {n} trade rows. New months: {', '.join(f'{m:%b %Y}' for m in sorted(new_months)) or 'none (revisions only)'}.")


if __name__ == "__main__":
    main()
