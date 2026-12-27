#!/usr/bin/env python3
"""
Flag calendar blocks that were set aside for a specific task but have no
corroborating evidence any work actually happened in (or near) that window.

This is a DETECTION tool only. It never concludes a block "didn't happen" --
plenty of real work (reading, a hallway conversation, manual testing with no
ADO touch) leaves no digital trace. A "no signal found" result means "worth
asking about," nothing stronger. Output is local/session-only by design; never
written anywhere employer-facing, never auto-logged as a fact.

Corroborating signal sources checked, per task-specific block:
  1. A Claude Code session burst (any project) overlapping the block, +/- a
     tolerance window. Reuses capacity-burst-analysis's own event-scanning
     logic so burst detection stays defined in exactly one place.
  2. An Azure DevOps work-item change (ChangedDate or a comment) near the
     block's window, for any work-item ID the block's name/description
     appears to reference. Reuses the ado-read skill's shared client.
  3. (Optional) a git commit timestamp near the block's window, if --repo is
     given.

Usage:
    python -I planned_vs_actual.py --calendar export.csv
    python -I planned_vs_actual.py --calendar export.csv --ado-org humanservices-vermont
    python -I planned_vs_actual.py --calendar export.csv --repo "C:\\path\\to\\repo"
    python -I planned_vs_actual.py --calendar export.csv --json

Run with `python -I` (isolated mode) per this environment's convention.
"""
import argparse
import contextlib
import csv
import io
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

# -- capacity-burst-analysis reuse (sibling skill) --------------------------
_BURST_SCRIPT_DIR = Path.home() / ".claude" / "skills" / "capacity-burst-analysis" / "scripts"
if str(_BURST_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_BURST_SCRIPT_DIR))
try:
    from burst_analysis import collect_day_events, find_bursts, default_projects_dir
except ImportError:
    collect_day_events = find_bursts = default_projects_dir = None  # handled at runtime

# -- ado-read reuse (sibling skill) ------------------------------------------
_ADO_SCRIPT_DIR = Path.home() / ".claude" / "skills" / "ado-read" / "scripts"
if str(_ADO_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_ADO_SCRIPT_DIR))
try:
    from ado_client import load_pat, get_work_items_batch, get_comments
except ImportError:
    load_pat = get_work_items_batch = get_comments = None  # handled at runtime


DEFAULT_EXCLUDE_KEYWORDS = [
    "lunch", "standup", "stand up", "scrum", "8 am", "8am", "log daily tasks",
    "watercooler", "out of office", "ooo", "holiday", "sick", "annl", "pers",
    "training", "retro", "sprint planning", "1-1", "1:1", "all hands",
    "culture across", "team meeting",
]

WORK_ITEM_ID_RE = re.compile(r"\b(\d{4,6})\b")


def parse_calendar(csv_path: Path):
    """Parse an outlook-calendar-export CSV into a list of block dicts."""
    blocks = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            name = (row.get("Event Name") or "").strip()
            try:
                start = datetime.strptime(
                    f"{row['Start Date']} {row['Start Time']}", "%m/%d/%Y %I:%M:%S %p"
                )
                end = datetime.strptime(
                    f"{row['End Date']} {row['End Time']}", "%m/%d/%Y %I:%M:%S %p"
                )
            except (KeyError, ValueError):
                continue
            blocks.append(
                {
                    "name": name,
                    "start": start,
                    "end": end,
                    "description": (row.get("Description") or "").strip(),
                    "category": (row.get("Task Profile ID") or "").strip(),
                }
            )
    return blocks


def is_generic(block, exclude_keywords):
    text = f"{block['name']} {block['category']}".lower()
    return any(kw in text for kw in exclude_keywords)


def candidate_work_item_ids(block):
    """Event-Name only, deliberately -- a Description field often contains a
    forwarded email's full text (dates, phone numbers, meeting IDs), which
    produces mostly-bogus candidate IDs and wastes ADO round-trips. A block
    actually scoped to a specific work item almost always names it in the
    title (e.g. "CIS 98221", "Bug 102528 fix"), not buried in a quoted email."""
    return sorted(set(int(m) for m in WORK_ITEM_ID_RE.findall(block["name"])))


def find_burst_overlap(block, bursts, tolerance_minutes):
    tol = timedelta(minutes=tolerance_minutes)
    win_start, win_end = block["start"] - tol, block["end"] + tol
    for b in bursts:
        if b["start"] <= win_end and b["end"] >= win_start:
            return b
    return None


def find_ado_signal(block, work_items_by_id, comments_by_id, tolerance_minutes):
    tol = timedelta(minutes=tolerance_minutes)
    win_start, win_end = block["start"] - tol, block["end"] + tol
    for wid in candidate_work_item_ids(block):
        item = work_items_by_id.get(wid)
        if item:
            changed = _parse_ado_date(item.get("fields", {}).get("System.ChangedDate"))
            if changed and win_start <= changed <= win_end:
                return ("changed", wid, changed)
        for c in comments_by_id.get(wid, []):
            created = _parse_ado_date(c.get("createdDate"))
            if created and win_start <= created <= win_end:
                return ("comment", wid, created)
    return None


def _parse_ado_date(raw):
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def find_git_signal(block, repo_path, tolerance_minutes):
    if not repo_path:
        return None
    tol = timedelta(minutes=tolerance_minutes)
    since = (block["start"] - tol).strftime("%Y-%m-%d %H:%M:%S")
    until = (block["end"] + tol).strftime("%Y-%m-%d %H:%M:%S")
    try:
        out = subprocess.run(
            ["git", "-C", str(repo_path), "log", f"--since={since}", f"--until={until}",
             "--pretty=format:%H %ad", "--date=iso-strict"],
            capture_output=True, text=True, timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    line = out.stdout.strip().splitlines()[0] if out.stdout.strip() else None
    return line


def gather_ado_data(org, ids):
    """Returns (work_items_by_id, comments_by_id). Empty dicts if no PAT/org.

    Calendar text regularly contains numbers that look like work-item IDs but
    aren't (phone extensions, meeting IDs, years) -- ADO's workitemsbatch call
    fails its *entire* batch if even one ID is invalid or inaccessible, so a
    single bad match can't be allowed to take down every real one. Try the
    batch call first (fast path); on any failure, fall back to one call per ID
    so a single bad number only drops that one ID, not the whole result set.
    """
    if not (load_pat and org and ids):
        return {}, {}
    pat = load_pat()
    if not pat:
        return {}, {}
    fields = ["System.Id", "System.Title", "System.ChangedDate", "System.AreaPath"]
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            items = get_work_items_batch(pat, org, ids, fields)
    except Exception:
        # Per-ID fallback is expected to hit several invalid/inaccessible IDs
        # (ado_client prints each HTTP error to stderr unconditionally) --
        # that's normal noise here, not a real failure worth surfacing each time.
        items = []
        for wid in ids:
            try:
                with contextlib.redirect_stderr(io.StringIO()):
                    items.extend(get_work_items_batch(pat, org, [wid], fields))
            except Exception:
                continue  # not a real/accessible work item -- silently excluded, not a crash
    work_items_by_id = {item["id"]: item for item in items}
    comments_by_id = {}
    for item in items:
        area = item.get("fields", {}).get("System.AreaPath", "")
        project = area.split("\\")[0] if area else None
        if project:
            try:
                comments_by_id[item["id"]] = get_comments(pat, org, project, item["id"])
            except Exception:
                comments_by_id[item["id"]] = []
    return work_items_by_id, comments_by_id


def fmt(dt: datetime) -> str:
    hour12 = dt.hour % 12 or 12
    ampm = "AM" if dt.hour < 12 else "PM"
    return f"{dt.strftime('%a %m/%d')} {hour12}:{dt.minute:02d} {ampm}"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--calendar", required=True, help="Path to an outlook-calendar-export CSV")
    parser.add_argument("--ado-org", default=None, help="ADO org name, e.g. humanservices-vermont")
    parser.add_argument("--repo", default=None, help="Optional local git repo path to also check for commits")
    parser.add_argument("--projects-dir", default=None, help="Override ~/.claude/projects (for burst detection)")
    parser.add_argument("--tolerance-minutes", type=float, default=30.0,
                         help="How far outside a block's own window to still count a signal as corroborating (default 30)")
    parser.add_argument("--exclude-keywords", default=None,
                         help="Comma-separated keywords (case-insensitive) marking a block as generic/non-task-specific, "
                              "replacing the built-in default list rather than adding to it")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    exclude_keywords = (
        [k.strip().lower() for k in args.exclude_keywords.split(",")]
        if args.exclude_keywords else DEFAULT_EXCLUDE_KEYWORDS
    )

    calendar_path = Path(args.calendar)
    if not calendar_path.exists():
        print(f"Calendar file not found: {calendar_path}", file=sys.stderr)
        sys.exit(1)

    all_blocks = parse_calendar(calendar_path)
    task_blocks = [b for b in all_blocks if not is_generic(b, exclude_keywords)]

    if not task_blocks:
        print("No task-specific calendar blocks found after filtering generic/recurring entries.")
        return

    # Burst detection: scan every date the task blocks span.
    bursts = []
    if collect_day_events and find_bursts:
        projects_dir = Path(args.projects_dir) if args.projects_dir else default_projects_dir()
        dates = sorted({b["start"].date() for b in task_blocks})
        all_events = []
        for d in dates:
            all_events.extend(collect_day_events(projects_dir, d))
        all_events.sort(key=lambda e: e[0])
        bursts = find_bursts(all_events, gap_minutes=6.0)
    else:
        print("Warning: capacity-burst-analysis not found, skipping Claude-session burst signal.", file=sys.stderr)

    # ADO detection: gather every candidate work-item ID across all blocks up front.
    all_ids = sorted(set(wid for b in task_blocks for wid in candidate_work_item_ids(b)))
    work_items_by_id, comments_by_id = ({}, {})
    if args.ado_org and all_ids:
        if load_pat is None:
            print("Warning: ado-read skill not found, skipping ADO signal.", file=sys.stderr)
        else:
            work_items_by_id, comments_by_id = gather_ado_data(args.ado_org, all_ids)

    results = []
    for b in task_blocks:
        burst = find_burst_overlap(b, bursts, args.tolerance_minutes)
        ado_signal = find_ado_signal(b, work_items_by_id, comments_by_id, args.tolerance_minutes)
        git_signal = find_git_signal(b, args.repo, args.tolerance_minutes) if args.repo else None
        ids = candidate_work_item_ids(b)

        if burst or ado_signal or git_signal:
            status = "corroborated"
        elif not ids:
            status = "unmatched"  # couldn't identify a work item to check against ADO at all
        else:
            status = "no_signal"

        results.append({
            "name": b["name"], "start": b["start"], "end": b["end"],
            "work_item_ids": ids, "status": status,
            "burst": burst, "ado_signal": ado_signal, "git_signal": git_signal,
        })

    if args.json:
        def ser(r):
            out = {k: v for k, v in r.items() if k not in ("burst",)}
            out["start"], out["end"] = r["start"].isoformat(), r["end"].isoformat()
            if r["burst"]:
                out["burst"] = {"start": r["burst"]["start"].isoformat(), "end": r["burst"]["end"].isoformat()}
            if r["ado_signal"]:
                out["ado_signal"] = list(r["ado_signal"][:2]) + [r["ado_signal"][2].isoformat()]
            return out
        print(json.dumps([ser(r) for r in results], indent=2))
        return

    flagged = [r for r in results if r["status"] == "no_signal"]
    corroborated = [r for r in results if r["status"] == "corroborated"]
    unmatched = [r for r in results if r["status"] == "unmatched"]

    print(f"# Planned-vs-actual check — {calendar_path.name}\n")
    print(
        "**Read this carefully before acting on it:** \"no signal found\" means no corroborating "
        "evidence was found in the sources this tool checks — it is NOT a conclusion that the work "
        "didn't happen. Real work (reading, a conversation, manual testing with no ADO touch) can "
        "leave no trace here. Treat every flagged item below as something worth asking about, never "
        "as a verdict.\n"
    )
    print(f"**{len(flagged)} flagged, {len(corroborated)} corroborated, {len(unmatched)} unmatched "
          f"(no identifiable work-item ID, skipped rather than guessed) — out of {len(task_blocks)} "
          f"task-specific blocks checked.**\n")

    if flagged:
        print("## Flagged — worth asking about\n")
        for r in flagged:
            ids_str = f" (work item(s): {', '.join(map(str, r['work_item_ids']))})" if r["work_item_ids"] else ""
            print(f"- **{r['name']}**{ids_str} — {fmt(r['start'])}\u2013{fmt(r['end'])}")
        print()

    if corroborated:
        print("## Corroborated — evidence found, no action needed\n")
        for r in corroborated:
            source = "Claude session" if r["burst"] else ("ADO" if r["ado_signal"] else "git commit")
            print(f"- {r['name']} — {fmt(r['start'])} ({source})")


if __name__ == "__main__":
    main()
