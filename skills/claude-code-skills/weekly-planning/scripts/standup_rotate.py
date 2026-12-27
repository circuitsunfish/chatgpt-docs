"""Rotate the "Daily standup" section at the top of a WEEK_<date>.md file,
and flag when the same named item has sat as "today's main focus" for too
many consecutive standups in a row.

Why this exists: a daily standup section only stays honest if yesterday's
content doesn't just get silently overwritten -- otherwise there's no record
to notice "this is the fourth day in a row this same thing hasn't moved."
This script makes that mechanical: it archives the old block into a
"Standup history" section at the bottom of the file, inserts a fresh
(blank, Claude-filled-in) block at the top, and re-checks the full history
for same-item streaks every time it runs.

Section shape expected at the top of the file (right after the H1 title):

    ## Daily standup -- 2026-12-17

    **What to say at today's standup:**
    - Yesterday: <short summary of what got done>
    - Blockers: <current blockers, or "none">
    - Away today/tomorrow: <same-day or next-day time away, or "none">
    - Today's main focus: **item: <short stable label>** -- <description>

The `**item: <label>**` tag on the "Today's main focus" line is what makes
streak detection possible -- free-text wording changes day to day even when
the underlying task hasn't moved, so streaks are tracked by this stable tag,
not by comparing full sentences. This mirrors the **progress: YYYY-MM-DD**
tag convention already used in MASTER_TASKS.md staleness tracking (see the
email-triage skill's staleness_report.py) -- same idea, applied to "what's
today's main focus" instead of "when did this last get touched."

Usage:
    python -I standup_rotate.py <week_file.md> [--date YYYY-MM-DD]
                                 [--streak-threshold N] [--check-only]

Defaults: --date is today; --streak-threshold is 3 (flag an item that's
been "today's main focus" for 3+ consecutive standups without changing).
--check-only skips rotation and just reports streaks from whatever's
already in the file (top block + history) -- useful for a mid-week check
without disturbing today's entry.
"""

import argparse
import io
import re
import sys
from datetime import date, timedelta
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

STANDUP_HEADING_RE = re.compile(r"^## Daily standup — (\d{4}-\d{2}-\d{2})\s*$")
HISTORY_HEADING = "## Standup history"
HEADING_RE = re.compile(r"^## ")
ITEM_TAG_RE = re.compile(r"\*\*item:\s*([^*]+?)\*\*")

TEMPLATE = """## Daily standup — {date}

**What to say at today's standup:**
- Yesterday: <fill in — short summary of what got done>
- Blockers: <fill in, or "none">
- Away today/tomorrow: <fill in, or "none">
- Today's main focus: **item: <short stable label>** — <fill in>
"""


def business_days_between(start: date, end: date) -> int:
    if end <= start:
        return 0
    count = 0
    current = start + timedelta(days=1)
    while current <= end:
        if current.weekday() < 5:
            count += 1
        current += timedelta(days=1)
    return count


def extract_block(lines: list, start_idx: int) -> tuple:
    """Return (block_lines, end_idx) for the section starting at start_idx,
    running until the next '## ' heading or EOF. end_idx is exclusive."""
    end = start_idx + 1
    while end < len(lines) and not HEADING_RE.match(lines[end]):
        end += 1
    return lines[start_idx:end], end


def find_top_standup_block(lines: list):
    """Find the first '## Daily standup -- ...' block in the file, wherever
    it is (normally right after the H1 title). Returns (date, block, start, end)
    or None."""
    for i, line in enumerate(lines):
        m = STANDUP_HEADING_RE.match(line)
        if m:
            block, end = extract_block(lines, i)
            return date.fromisoformat(m.group(1)), block, i, end
    return None


def find_history_entries(lines: list) -> list:
    """Return [(date, block_lines)] for every standup block inside the
    '## Standup history' section, in file order (newest-archived-first --
    each rotation inserts right after the heading -- not re-sorted here;
    callers that need chronological order should sort by date themselves,
    as report_streaks() does)."""
    entries = []
    in_history = False
    i = 0
    while i < len(lines):
        if lines[i].strip() == HISTORY_HEADING:
            in_history = True
            i += 1
            continue
        if in_history:
            m = STANDUP_HEADING_RE.match(lines[i])
            if m:
                block, end = extract_block(lines, i)
                entries.append((date.fromisoformat(m.group(1)), block))
                i = end
                continue
        i += 1
    return entries


def insert_point_after_title(lines: list) -> int:
    """Index to insert a fresh standup block at: right after the H1 title
    and its one blank line, with no accumulating extra blank lines on
    repeated runs."""
    idx = 1 if lines and lines[0].startswith("# ") else 0
    while idx < len(lines) and lines[idx].strip() == "":
        idx += 1
    return idx


def main_focus_item(block: list) -> str | None:
    for line in block:
        if "Today's main focus" in line:
            m = ITEM_TAG_RE.search(line)
            if m:
                return m.group(1).strip()
    return None


def report_streaks(dated_blocks: list, threshold: int):
    """dated_blocks: [(date, block_lines)], chronological order (oldest first).
    Flags runs of >= threshold consecutive business-day standups carrying the
    same **item: ...** tag with no gap bigger than one business day between
    them (tolerates weekends, not a multi-day silent gap)."""
    tagged = [(d, main_focus_item(b)) for d, b in dated_blocks]
    tagged = [(d, item) for d, item in tagged if item]
    tagged.sort(key=lambda t: t[0])

    if not tagged:
        print("No **item: ...**-tagged standup entries found yet -- nothing to check.")
        return

    streaks = []
    run_start_idx = 0
    for i in range(1, len(tagged) + 1):
        broke = (
            i == len(tagged)
            or tagged[i][1].lower() != tagged[run_start_idx][1].lower()
            or business_days_between(tagged[i - 1][0], tagged[i][0]) > 1
        )
        if broke:
            run_len = i - run_start_idx
            if run_len >= threshold:
                streaks.append((tagged[run_start_idx][1], tagged[run_start_idx][0], tagged[i - 1][0], run_len))
            run_start_idx = i

    print(f"=== Same-item streaks, >= {threshold} consecutive standups ===")
    if not streaks:
        print("  (none -- nothing has sat as the main focus for that long without changing)")
    for label, first, last, run_len in streaks:
        print(f"  - \"{label}\": {run_len} consecutive standups ({first.isoformat()} to {last.isoformat()})")
        print(f"    This hasn't moved in {run_len} standups. Worth asking directly: "
              f"still genuinely the main focus, blocked and not labeled as a blocker, "
              f"or does today's entry need a different item?")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("week_file", type=str)
    parser.add_argument("--date", type=str, default=None)
    parser.add_argument("--streak-threshold", type=int, default=3)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()

    path = Path(args.week_file)
    if not path.exists():
        print(f"error: {path} not found", file=sys.stderr)
        sys.exit(1)

    today = date.fromisoformat(args.date) if args.date else date.today()
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()

    top = find_top_standup_block(lines)
    history = find_history_entries(lines)

    if args.check_only:
        all_blocks = history + ([(top[0], top[1])] if top else [])
        report_streaks(all_blocks, args.streak_threshold)
        return

    if top is not None:
        top_date, top_block, top_start, top_end = top
        if top_date == today:
            print(f"Today's standup entry ({today.isoformat()}) already exists -- not overwriting. "
                  f"Edit it in place, or pass --date for a different date.")
            all_blocks = history + [(top_date, top_block)]
            report_streaks(all_blocks, args.streak_threshold)
            return

        # Archive the existing top block into history, insert a fresh one.
        del lines[top_start:top_end]

        history_heading_idx = next((i for i, l in enumerate(lines) if l.strip() == HISTORY_HEADING), None)
        archived = top_block
        if history_heading_idx is None:
            if lines and lines[-1].strip() != "":
                lines.append("")
            lines.append(HISTORY_HEADING)
            lines.append("")
            lines.extend(archived)
        else:
            # Newest-archived-first: insert right after the heading, having
            # first stripped any blank lines already sitting there so runs
            # don't accumulate extra blank lines over time.
            insert_at = history_heading_idx + 1
            while insert_at < len(lines) and lines[insert_at].strip() == "":
                del lines[insert_at]
            lines[insert_at:insert_at] = ["", *archived, ""]

        new_block = TEMPLATE.format(date=today.isoformat()).splitlines()
        insert_idx = insert_point_after_title(lines)
        lines[insert_idx:insert_idx] = [*new_block, ""]
        print(f"Archived {top_date.isoformat()}'s standup entry into '{HISTORY_HEADING}', "
              f"inserted a fresh {today.isoformat()} block at the top.")
    else:
        new_block = TEMPLATE.format(date=today.isoformat()).splitlines()
        insert_idx = insert_point_after_title(lines)
        lines[insert_idx:insert_idx] = [*new_block, ""]
        print(f"No existing standup section found -- inserted a fresh {today.isoformat()} block at the top.")

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    history = find_history_entries(lines)
    report_streaks(history, args.streak_threshold)


if __name__ == "__main__":
    main()
