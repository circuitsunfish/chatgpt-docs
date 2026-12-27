"""Check whether a given day's row in CAPACITY_LOG.md still has unfilled
self-rating placeholders, so the daily standup rotation can surface that
alongside the stale-item check instead of it going unnoticed until a
separate capacity-tracking session happens to look.

This is deliberately read-only and makes no judgment calls -- it only
reports what it finds. Per the capacity-burst-analysis skill's own rule,
the self-rating/physiological/"what filled the rest" fields must come from
Ashe directly, never be guessed or filled in by a script.

Usage:
    python -I capacity_check.py [--date YYYY-MM-DD] [--log-file PATH]

--date defaults to yesterday (the most recently completed day -- today's
row, if any, won't be finalized yet). --log-file defaults to Ashe's fixed
capacity-tracking log location.
"""

import argparse
import io
import re
import sys
from datetime import date, timedelta
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

DEFAULT_LOG = Path(r"C:\Users\ashton.mackenzie\Documents\capacity-tracking\CAPACITY_LOG.md")

PLACEHOLDER_RE = re.compile(r"not self-rated|not measured", re.IGNORECASE)


def find_row(text: str, target: date) -> str | None:
    """Return the raw table row whose first cell starts with the target
    ISO date, or None if no such row exists yet."""
    prefix = target.isoformat()
    for line in text.splitlines():
        if line.startswith("|") and prefix in line.split("|")[1]:
            return line
    return None


def row_cells(row: str) -> list:
    # Split on "|", drop the leading/trailing empty strings from the
    # leading/trailing pipe characters.
    return [c.strip() for c in row.split("|")[1:-1]]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--date", type=str, default=None)
    parser.add_argument("--log-file", type=str, default=str(DEFAULT_LOG))
    args = parser.parse_args()

    target = date.fromisoformat(args.date) if args.date else date.today() - timedelta(days=1)
    log_path = Path(args.log_file)

    if not log_path.exists():
        print(f"error: {log_path} not found -- is capacity-tracking installed at this location?", file=sys.stderr)
        sys.exit(1)

    text = log_path.read_text(encoding="utf-8")
    row = find_row(text, target)

    if row is None:
        print(f"No CAPACITY_LOG.md row found yet for {target.isoformat()}.")
        print("The scheduled burst-analysis task has been confirmed unreliable (every run "
              "2026-11-21 through 2026-12-17 failed with a login/auth error) -- treat a missing "
              "row as the expected case, not a rare gap. Offer to run the capacity-burst-analysis "
              "skill's burst_analysis.py for this date right now instead of waiting on the cron.")
        return

    cells = row_cells(row)
    if len(cells) < 2:
        print(f"Found a row for {target.isoformat()} but couldn't parse its columns -- inspect it directly:")
        print(f"  {row}")
        return

    date_cell, self_rating = cells[0], cells[1]
    print(f"Row found for {target.isoformat()}: {date_cell}")

    if PLACEHOLDER_RE.search(self_rating):
        print(f"  >> STILL SKELETAL -- self-rating placeholder: \"{self_rating}\"")
        print("     Ask directly for: self-rated day type, physiological notes, what filled the rest of the day.")
    else:
        print(f"  Self-rating already filled in: \"{self_rating}\"")


if __name__ == "__main__":
    main()
