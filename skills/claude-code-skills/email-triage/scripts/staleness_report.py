"""Surface stale items in a MASTER_TASKS.md-style index and stale project-tracker files.

Why this exists: a "sweep weekly" cadence depends on someone remembering it's
a thing -- and that kind of cadence lapses. This script makes staleness
visible without requiring memory: run it, and it tells you what's gone quiet.

Two signals, both compared against a business-day threshold (default 5,
Mon-Fri only -- no holiday calendar, a known/accepted simplification):

1. Project-tracker files at the project root (one .md per large/multi-step
   thread, e.g. FSDNET_AUDIT.md, ANNUAL_REVIEW.md, WEEK_*.md) -- flagged by
   last-touched date, preferring `git log` over filesystem mtime so a
   checkout/clone doesn't look falsely fresh or falsely stale.
2. Individual bullets inside the master-tasks file -- each bullet (a
   top-level "- " line plus its indented continuation lines) is scanned for
   every date-like token it contains; the latest one found is that item's
   "last touched" date. Bullets with no date at all are flagged first and
   separately, since there's no way to tell how old they are without a
   human look -- that's the highest-risk case, not a lower one.

   Known limitation, and how this script works around it: "latest date
   mentioned" isn't the same as "latest real update." An item that's
   genuinely stuck but gets a recurring "still blocked" / "checked again"
   note will read as fresh by a naive max()-of-all-dates approach, even
   though nothing actually moved. Two mitigations:

   a. An explicit **progress: YYYY-MM-DD** tag, written into a bullet by
      hand, overrides every other date in that bullet -- it means "this is
      when something actually happened," as opposed to "this is when
      someone last mentioned it." Bullets that have one are judged only
      against that date. This requires discipline going forward (add the
      tag whenever you make real progress on something, not just when you
      re-confirm it's still stuck) but removes the ambiguity entirely for
      tagged items.
   b. For untagged bullets, this script also tracks the *earliest* date
      mentioned and reports a separate "long-running" list: bullets whose
      earliest mention is old even though a recent re-check date keeps
      them out of the plain staleness list. This catches the
      re-confirmed-but-not-progressed pattern (e.g. "stalled since X" bullets
      that get a fresh "blocked" note every week) without requiring the tag.

Usage:
    python -I staleness_report.py [--root PATH] [--master-tasks FILENAME]
                                   [--threshold-days N] [--today YYYY-MM-DD]

Defaults assume it's run from the project root (--root defaults to cwd,
--master-tasks defaults to MASTER_TASKS.md inside --root).
"""

import argparse
import io
import re
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

# Windows consoles default to a legacy codepage that can't encode em-dashes,
# arrows, etc. that show up verbatim in task-index bullets.
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

SWEEP_MARKER_RE = re.compile(r"\*\*Last staleness sweep:\s*(\d{4}-\d{2}-\d{2})\*\*")
PROGRESS_TAG_RE = re.compile(r"\*\*progress:\s*(\d{4}-\d{2}-\d{2})\*\*")

ISO_DATE_RE = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")
SLASH_DATE_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b")

# A bullet only earns a spot on the "long-running" list (earliest mention
# is old, but a recent re-check date is masking that) once the gap between
# its earliest and latest mention clears this multiple of --threshold-days.
# Otherwise every multi-date bullet with totally normal turnaround would
# qualify, which would make the list noise instead of signal.
LONG_RUNNING_MULTIPLIER = 2


def business_days_between(start: date, end: date) -> int:
    """Count Mon-Fri days strictly between start and end (exclusive of start)."""
    if end <= start:
        return 0
    count = 0
    current = start + timedelta(days=1)
    while current <= end:
        if current.weekday() < 5:
            count += 1
        current += timedelta(days=1)
    return count


def parse_dates_in_text(text: str, today: date) -> list:
    """Return every date found in text, resolving ambiguous M/D forms against today's year.

    ISO dates are matched first and their spans are masked out before the
    slash-date pass runs. Without this, something like "2026-11-06/07"
    (shorthand for "the 6th or 7th") gets double-counted: the ISO regex
    correctly finds 2026-11-06, but a naive slash-date pass over the same
    text would *also* match the trailing "06/07" as its own month/day pair
    and manufacture a phantom date that was never actually written.
    """
    found = []
    iso_spans = []
    for m in ISO_DATE_RE.finditer(text):
        y, mo, d = (int(x) for x in m.groups())
        iso_spans.append(m.span())
        try:
            found.append(date(y, mo, d))
        except ValueError:
            continue

    masked = text
    for start, end in iso_spans:
        masked = masked[:start] + (" " * (end - start)) + masked[end:]

    for m in SLASH_DATE_RE.finditer(masked):
        mo_s, d_s, y_s = m.groups()
        mo, d = int(mo_s), int(d_s)
        if not (1 <= mo <= 12 and 1 <= d <= 31):
            continue
        if y_s:
            y = int(y_s)
            if y < 100:
                y += 2000
        else:
            y = today.year
        try:
            found.append(date(y, mo, d))
        except ValueError:
            continue
    return found


def split_bullets(lines: list) -> list:
    """Group master-tasks lines into (header_text, full_text) bullets.

    A bullet starts at a top-level "- " line and absorbs every following
    line until the next top-level "- " or a markdown heading.
    """
    bullets = []
    current = None
    for line in lines:
        is_top_level_bullet = re.match(r"^- ", line) is not None
        is_heading = line.startswith("#")
        if is_top_level_bullet or is_heading:
            if current is not None:
                bullets.append("\n".join(current))
            current = [line] if is_top_level_bullet else None
        elif current is not None:
            current.append(line)
    if current is not None:
        bullets.append("\n".join(current))
    return bullets


def bullet_label(bullet_text: str, max_len: int = 90) -> str:
    first_line = bullet_text.splitlines()[0]
    clean = re.sub(r"^- ", "", first_line)
    clean = re.sub(r"\*\*|`", "", clean)  # strip bold/code markers only, not filename underscores
    return clean[:max_len] + ("..." if len(clean) > max_len else "")


def file_last_touched(path: Path, repo_root: Path) -> date | None:
    try:
        result = subprocess.run(
            ["git", "log", "-1", "--format=%ad", "--date=short", "--", str(path)],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=True,
        )
        out = result.stdout.strip()
        if out:
            return datetime.strptime(out, "%Y-%m-%d").date()
    except (subprocess.CalledProcessError, FileNotFoundError, ValueError):
        pass
    try:
        return date.fromtimestamp(path.stat().st_mtime)
    except OSError:
        return None


def project_tracker_files(root: Path, skip_names: set) -> list:
    return sorted(
        p
        for p in root.glob("*.md")
        if p.name not in skip_names
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=str, default=".", help="project root containing the master-tasks file (default: cwd)")
    parser.add_argument("--master-tasks", type=str, default="MASTER_TASKS.md", help="filename within --root (default: MASTER_TASKS.md)")
    parser.add_argument("--runbook", type=str, default="RUNBOOK.md", help="filename within --root to exclude from the project-tracker scan")
    parser.add_argument("--threshold-days", type=int, default=5)
    parser.add_argument("--today", type=str, default=None, help="Override today's date (YYYY-MM-DD), for testing")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    master_tasks = root / args.master_tasks
    skip_names = {args.master_tasks, args.runbook}

    today = date.fromisoformat(args.today) if args.today else date.today()

    if not master_tasks.exists():
        print(f"error: {master_tasks} not found", file=sys.stderr)
        sys.exit(1)

    text = master_tasks.read_text(encoding="utf-8")

    marker_match = SWEEP_MARKER_RE.search(text)
    if marker_match:
        last_sweep = date.fromisoformat(marker_match.group(1))
        elapsed = business_days_between(last_sweep, today)
        print(f"Last staleness sweep recorded: {last_sweep.isoformat()} "
              f"({elapsed} business day(s) ago).")
        if elapsed >= args.threshold_days:
            print(f"  >> SWEEP OVERDUE (threshold: {args.threshold_days} business days)\n")
        else:
            print()
    else:
        print(f"No '**Last staleness sweep: YYYY-MM-DD**' marker found in {master_tasks.name} "
              "-- add one so this check can track the cadence.\n")

    bullets = split_bullets(text.splitlines())

    no_date = []
    stale = []
    long_running = []
    for bullet in bullets:
        label = bullet_label(bullet)
        progress_match = PROGRESS_TAG_RE.search(bullet)

        if progress_match:
            # An explicit progress tag is authoritative -- ignore every
            # other date in the bullet, including a more recent "still
            # blocked" re-check, since that's exactly the ambiguity the
            # tag exists to remove.
            last_touched = date.fromisoformat(progress_match.group(1))
            elapsed = business_days_between(last_touched, today)
            if elapsed >= args.threshold_days:
                stale.append((elapsed, last_touched, label + " [progress-tagged]"))
            continue

        dates = parse_dates_in_text(bullet, today)
        if not dates:
            no_date.append(label)
            continue

        earliest, last_touched = min(dates), max(dates)
        elapsed_since_latest = business_days_between(last_touched, today)
        elapsed_since_earliest = business_days_between(earliest, today)

        if elapsed_since_latest >= args.threshold_days:
            stale.append((elapsed_since_latest, last_touched, label))
        elif elapsed_since_earliest >= args.threshold_days * LONG_RUNNING_MULTIPLIER:
            # Not stale by the "silence" measure (something recent got
            # mentioned), but the gap between first and last mention is
            # wide -- likely a repeatedly re-confirmed, not-actually-moving
            # item. Surfaced separately so it doesn't get lost among
            # bullets with normal, healthy date churn.
            long_running.append((elapsed_since_earliest, earliest, last_touched, label))

    stale.sort(key=lambda t: -t[0])
    long_running.sort(key=lambda t: -t[0])

    print(f"=== No date found at all ({len(no_date)}) -- check manually, highest risk ===")
    if not no_date:
        print("  (none)")
    for label in no_date:
        print(f"  - {label}")

    print(f"\n=== Stale by last-mentioned date, >= {args.threshold_days} business days ({len(stale)}) ===")
    if not stale:
        print("  (none)")
    for elapsed, last_touched, label in stale:
        print(f"  - [{elapsed}d since {last_touched.isoformat()}] {label}")

    print(f"\n=== Long-running, repeatedly re-checked but possibly not progressing "
          f"(first mention >= {args.threshold_days * LONG_RUNNING_MULTIPLIER} business days ago, "
          f"masked by a more recent mention) ({len(long_running)}) ===")
    if not long_running:
        print("  (none)")
    for elapsed_since_earliest, earliest, last_touched, label in long_running:
        print(f"  - [first mentioned {earliest.isoformat()}, {elapsed_since_earliest}d ago; "
              f"last mentioned {last_touched.isoformat()}] {label}")
        print(f"    consider adding **progress: YYYY-MM-DD** if real progress happened, "
              f"or confirm it's genuinely still stuck")

    print("\n=== Project-tracker files, by last-touched date ===")
    for path in project_tracker_files(root, skip_names):
        touched = file_last_touched(path, root)
        if touched is None:
            print(f"  - {path.name}: unknown (couldn't determine)")
            continue
        elapsed = business_days_between(touched, today)
        flag = "  >> STALE" if elapsed >= args.threshold_days else ""
        print(f"  - {path.name}: last touched {touched.isoformat()} ({elapsed}d ago){flag}")


if __name__ == "__main__":
    main()
