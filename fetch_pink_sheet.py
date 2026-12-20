"""Download the latest World Bank Pink Sheet monthly prices file, then load it.

Run:  python fetch_pink_sheet.py

The file's web address changes every year, so this script opens the World Bank commodity
markets page and takes the current link to the monthly prices file (CMO-Historical-Data-Monthly.xlsx)
from it. It saves the file as data/prices/pink_sheet_monthly.xlsx and runs load_commodity_prices.py.
If the page layout changes and no link is found, it stops with a clear error: download the
file by hand (see load_commodity_prices.py) and tell the scheduled job to skip this step.
"""
import re
from pathlib import Path
from urllib.parse import urljoin

import requests

import load_commodity_prices

PAGE = "https://www.worldbank.org/en/research/commodity-markets"
TARGET = Path(load_commodity_prices.FILE)
HEADERS = {"User-Agent": "Mozilla/5.0 (India Global Shock Monitor; personal research project)"}


def find_link() -> str:
    html = requests.get(PAGE, headers=HEADERS, timeout=60).text
    links = re.findall(r'href="([^"]*CMO-Historical-Data-Monthly\.xlsx[^"]*)"', html, flags=re.I)
    if not links:
        raise SystemExit(f"No monthly prices link found on {PAGE}. The page layout may have changed.")
    return urljoin(PAGE, links[0])


def main() -> None:
    url = find_link()
    print(f"Downloading {url}")
    response = requests.get(url, headers=HEADERS, timeout=120)
    response.raise_for_status()
    if not response.content.startswith(b"PK"):          # .xlsx files are zip archives
        raise SystemExit("The download is not an Excel file. Check the link by hand.")
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_bytes(response.content)
    print(f"Saved {len(response.content) / 1e6:.1f} MB to {TARGET}")
    load_commodity_prices.main()


if __name__ == "__main__":
    main()
