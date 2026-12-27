#!/usr/bin/env python3
"""
Measure "sustained effort" bursts from Claude Code session transcripts for a given
local (Eastern) calendar date. Implements the method documented in
C:\\Users\\ashton.mackenzie\\Documents\\capacity-tracking\\METHOD.md.

Usage:
    python burst_analysis.py 2026-11-19
    python burst_analysis.py 2026-11-19 --projects-dir "C:\\Users\\ashton.mackenzie\\.claude\\projects"
    python burst_analysis.py 2026-11-19 --gap-minutes 6 --state-block-minutes 15
    python burst_analysis.py 2026-11-19 --json

Reads every .jsonl transcript under every project folder (not just one project) by
default, since real days commonly span multiple working directories / parallel
sessions. Pass --project to restrict to one project folder name if needed.
"""
import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

UTC = timezone.utc


def _nth_sunday(year: int, month: int, n: int) -> datetime:
    d = datetime(year, month, 1, tzinfo=UTC)
    first_sunday = 1 + (6 - d.weekday()) % 7  # Python weekday(): Mon=0..Sun=6
    day = first_sunday + 7 * (n - 1)
    return datetime(year, month, day, tzinfo=UTC)


def utc_to_eastern(dt_utc: datetime) -> datetime:
    """
    Dependency-free US Eastern conversion (no zoneinfo/tzdata needed on hosts that
    lack the tzdata package, e.g. stock Windows Python installs). DST: 2 AM local
    on the 2nd Sunday of March to 2 AM local on the 1st Sunday of November, per the
    US Energy Policy Act of 2005 — stable federal rule, safe to hardcode.
    """
    year = dt_utc.year
    dst_start = _nth_sunday(year, 3, 2) + timedelta(hours=7)  # 2 AM EST = 07:00 UTC
    dst_end = _nth_sunday(year, 11, 1) + timedelta(hours=6)  # 2 AM EDT = 06:00 UTC
    offset_hours = -4 if dst_start <= dt_utc < dst_end else -5
    # Naive datetime representing Eastern wall-clock time (tzinfo intentionally
    # dropped so callers/JSON consumers don't mistake this for UTC or attach the
    # wrong offset).
    return (dt_utc + timedelta(hours=offset_hours)).replace(tzinfo=None)


def default_projects_dir() -> Path:
    return Path.home() / ".claude" / "projects"


def iter_timestamps(jsonl_path: Path):
    """Yield (utc_datetime, raw_line_type) for every parseable timestamp in a transcript file."""
    try:
        with jsonl_path.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                ts = obj.get("timestamp")
                if not ts:
                    continue
                try:
                    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                except ValueError:
                    continue
                yield dt.astimezone(UTC), obj.get("type", "unknown")
    except OSError:
        return


def collect_day_events(projects_dir: Path, target_date, project_filter=None):
    """
    Scan every .jsonl under projects_dir, return a sorted list of
    (eastern_datetime, project_folder_name, line_type) for events falling on target_date
    in Eastern time. Scans file *content*, not just mtime, since a resumed session's
    mtime reflects its last write, not every day it was touched.
    """
    events = []
    if not projects_dir.exists():
        return events
    for project_folder in sorted(projects_dir.iterdir()):
        if not project_folder.is_dir():
            continue
        if project_filter and project_filter not in project_folder.name:
            continue
        for jsonl_path in project_folder.glob("*.jsonl"):
            for utc_dt, line_type in iter_timestamps(jsonl_path):
                eastern_dt = utc_to_eastern(utc_dt)
                if eastern_dt.date() == target_date:
                    events.append((eastern_dt, project_folder.name, line_type))
    events.sort(key=lambda e: e[0])
    return events


def find_bursts(events, gap_minutes: float):
    """
    Segment a sorted list of (eastern_datetime, project, type) into continuous bursts.
    A gap strictly larger than gap_minutes between consecutive events ends a burst.
    Returns a list of dicts: start, end, duration_minutes, event_count, projects (set).
    """
    if not events:
        return []
    gap = timedelta(minutes=gap_minutes)
    bursts = []
    current = [events[0]]
    for prev, this in zip(events, events[1:]):
        if this[0] - prev[0] > gap:
            bursts.append(current)
            current = [this]
        else:
            current.append(this)
    bursts.append(current)

    result = []
    for b in bursts:
        start, end = b[0][0], b[-1][0]
        duration = (end - start).total_seconds() / 60
        result.append(
            {
                "start": start,
                "end": end,
                "duration_minutes": round(duration, 1),
                "event_count": len(b),
                "projects": sorted({p for _, p, _ in b}),
            }
        )
    return result


def fmt_time(dt: datetime, with_seconds: bool = False) -> str:
    """Cross-platform no-leading-zero 12-hour time (Windows lacks %-I/%#I portability)."""
    hour12 = dt.hour % 12 or 12
    ampm = "AM" if dt.hour < 12 else "PM"
    if with_seconds:
        return f"{hour12}:{dt.minute:02d}:{dt.second:02d} {ampm}"
    return f"{hour12}:{dt.minute:02d} {ampm}"


def format_row(target_date, bursts, state_block_minutes):
    if not bursts:
        return (
            f"No Claude Code session events found for {target_date.isoformat()}.\n"
            "Do NOT log this as a zero-capacity or non-workday without confirming with "
            "Ashe first — this only measures Claude-session engagement, not all work "
            "(meetings, whiteboarding, solo reading). Per METHOD.md's standing rule, "
            "this applies on weekends too: only log 'not a workday' after confirming "
            "zero events, which this scan has now done for the transcript side only."
        )

    longest = max(bursts, key=lambda b: b["duration_minutes"])
    total_engaged = round(sum(b["duration_minutes"] for b in bursts), 1)
    state_blocks = [b for b in bursts if b["duration_minutes"] >= state_block_minutes]

    lines = [
        f"## {target_date.isoformat()} — burst analysis",
        "",
        f"- **Longest continuous burst:** {longest['duration_minutes']} min "
        f"({fmt_time(longest['start'])}–{fmt_time(longest['end'])})",
        f"- **Total engaged time:** {total_engaged} min across {len(bursts)} burst(s)",
        f"- **Projects touched:** {', '.join(sorted({p for b in bursts for p in b['projects']}))}",
        "",
        "### All bursts (gap > threshold ends a burst)",
        "",
        "| Start | End | Duration (min) | Events | Project(s) |",
        "|---|---|---|---|---|",
    ]
    for b in bursts:
        lines.append(
            f"| {fmt_time(b['start'], with_seconds=True)} | {fmt_time(b['end'], with_seconds=True)} "
            f"| {b['duration_minutes']} | {b['event_count']} | {', '.join(b['projects'])} |"
        )

    if state_blocks:
        lines += [
            "",
            f"### Bursts ≥{state_block_minutes} min (candidate STATE_BLOCKS.md entries)",
            "",
        ]
        for b in state_blocks:
            lines.append(
                f"- {fmt_time(b['start'])}–{fmt_time(b['end'])} "
                f"({b['duration_minutes']} min) — {', '.join(b['projects'])}"
            )

    lines += [
        "",
        "### CAPACITY_LOG.md row (fill in the parts this script can't know)",
        "",
        f"| {target_date.isoformat()} | *self-rate* | **{longest['duration_minutes']} min** "
        f"({fmt_time(longest['start'])}–{fmt_time(longest['end'])}) "
        f"| {total_engaged} min | *task type* | *physiological notes* | *what filled the rest* | *notes* |",
    ]
    return "\n".join(lines)


def main():
    # Windows consoles often default to cp1252, which can't encode the en-dash/≥
    # used in the markdown output below; force utf-8 so this works in any terminal.
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("date", help="Target date, YYYY-MM-DD, interpreted in US/Eastern")
    parser.add_argument("--projects-dir", default=str(default_projects_dir()), help="Override ~/.claude/projects")
    parser.add_argument("--project", default=None, help="Substring filter on project folder name (default: scan all)")
    parser.add_argument("--gap-minutes", type=float, default=6.0, help="Gap threshold that ends a burst (default 6)")
    parser.add_argument(
        "--state-block-minutes", type=float, default=15.0,
        help="Minimum burst length to flag as a STATE_BLOCKS.md candidate (default 15)",
    )
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON instead of a markdown report")
    args = parser.parse_args()

    try:
        target_date = datetime.strptime(args.date, "%Y-%m-%d").date()
    except ValueError:
        print(f"Invalid date: {args.date!r} — expected YYYY-MM-DD", file=sys.stderr)
        sys.exit(1)

    projects_dir = Path(args.projects_dir)
    events = collect_day_events(projects_dir, target_date, project_filter=args.project)
    bursts = find_bursts(events, args.gap_minutes)

    if args.json:
        payload = {
            "date": target_date.isoformat(),
            "gap_minutes": args.gap_minutes,
            "state_block_minutes": args.state_block_minutes,
            "bursts": [
                {
                    "start": b["start"].isoformat(),
                    "end": b["end"].isoformat(),
                    "duration_minutes": b["duration_minutes"],
                    "event_count": b["event_count"],
                    "projects": b["projects"],
                }
                for b in bursts
            ],
            "longest_burst_minutes": max((b["duration_minutes"] for b in bursts), default=0),
            "total_engaged_minutes": round(sum(b["duration_minutes"] for b in bursts), 1),
        }
        print(json.dumps(payload, indent=2))
    else:
        print(format_row(target_date, bursts, args.state_block_minutes))


if __name__ == "__main__":
    main()
