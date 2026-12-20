"""Run the automatic updates. GitHub Actions calls this on a schedule; you can also run it by hand.

Run:  python update.py daily      (weekday evenings: new prices, shock detector, event study)
      python update.py weekly     (Saturdays: daily steps + TradeStat trade data + sensitivity + risk classifier)
      python update.py monthly    (3rd of each month: World Bank Pink Sheet prices)

Each step is logged to the update_log table, which the dashboard reads to show "last updated".
If a step fails, the later steps still run (so one broken source does not stop everything), and
the script exits with an error at the end so GitHub marks the run as failed and emails you.
"""
import subprocess
import sys
import time
from datetime import date, timedelta

from db import connect

SINCE = (date.today() - timedelta(days=14)).isoformat()   # re-download two weeks to catch revisions

DAILY = [
    ["fetch_market.py", "--since", SINCE],
    ["fetch_daily_commodities.py", "--since", SINCE],
    ["detect_shocks.py", "--method", "maxmove", "--contamination", "0.03"],
    ["event_study.py"],
]
STEPS = {
    "daily": DAILY,
    "weekly": DAILY + [["fetch_tradestat.py"], ["sensitivity.py"], ["risk_classifier.py"]],
    "monthly": [["fetch_pink_sheet.py"]],
}


def log(mode: str, step: str, status: str, seconds: float, message: str) -> None:
    try:
        with connect() as conn:
            conn.execute("INSERT INTO update_log (mode, step, status, seconds, message) "
                         "VALUES (%s, %s, %s, %s, %s)",
                         (mode, step, status, round(seconds, 1), message[-2000:]))
            conn.commit()
    except Exception as exc:                              # logging must never stop the update
        print(f"  (could not write to update_log: {exc})")


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in STEPS:
        raise SystemExit("Usage: python update.py daily | weekly | monthly")
    mode = sys.argv[1]
    failed = []
    for step in STEPS[mode]:
        name = " ".join(step)
        print(f"\n=== {name} ===", flush=True)
        start = time.time()
        result = subprocess.run([sys.executable, *step], capture_output=True, text=True)
        output = (result.stdout + result.stderr).strip()
        print(output)
        status = "ok" if result.returncode == 0 else "failed"
        if status == "failed":
            failed.append(name)
        tail = "\n".join(output.splitlines()[-8:])
        log(mode, name, status, time.time() - start, tail)
    if failed:
        raise SystemExit(f"\nFailed steps: {'; '.join(failed)}")
    print(f"\nAll {mode} steps finished.")


if __name__ == "__main__":
    main()
