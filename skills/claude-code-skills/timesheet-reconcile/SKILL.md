---
name: timesheet-reconcile
description: Turn an Outlook (or similar) calendar export into a reconciled, per-code hour breakdown for timesheet entry, with an independent programmatic arithmetic check before anything gets submitted. Use when asked to "reconcile my timesheet", "do my hours for this pay period", "check my timesheet math", or "turn my calendar into a timesheet". Requires a one-time, employer-specific config file (see config.example.json) before first use.
---

# Timesheet reconciliation

Reproduces a calendar-to-timesheet workflow originally built for a state-government job that bills time against dozens of project codes from a shared Outlook calendar. The core problem this solves: hand-totaling a week of calendar events reliably produces arithmetic errors (a real review once caught mistakes on 5 of 10 days in a single pay period) — this script does the summing in code instead, so the arithmetic itself is never the weak link.

**This skill needs one piece of employer-specific setup before it's useful** — see Step 0. Everything else works the same regardless of whose timesheet system it feeds.

## 0. One-time setup: your own `timesheet_config.json`

Copy `scripts/config.example.json` to a project-local `timesheet_config.json` (in whatever folder you run the script from) and fill in your own employer's real values:

- **`valid_codes_file`** — a text file listing your real billing/project codes, one per line (`CODE<tab>description`). If your employer doesn't publish one, just list the codes you actually use.
- **`leave_codes`** — the tokens your calendar tags use for sick/vacation/personal/holiday time.
- **`default_code`** — whatever you bill generic/untagged meetings to.
- **`always_excluded_event_names`** — events that are never work or leave (lunch block, an out-of-hours self-block, etc).
- **`standard_workday_hours`** — usually 8, adjust if your schedule differs.

Nothing in this config is sensitive by itself, but don't commit it somewhere a project's shared `.gitignore` wouldn't already allow — project codes and leave patterns can reveal more about your schedule/health than you'd want in a public repo (see this skill's own project's `RUNBOOK.md`-style default-deny convention for an example of keeping exactly this kind of file out of a shared repo while still tracking the reusable scripts).

## 1. Export the calendar

Export the pay period's calendar from Outlook as CSV (File → Save Calendar, or similar — exact steps vary by Outlook version/client). You need at minimum these columns: `Event Name`, `Start Date`, `Start Time`, `End Date`, `End Time`, and a tag/category column holding your billing code (the script looks for `Task Profile ID` first, falling back to `Billing Code` or `Category` if present).

**Known gotcha:** a CSV export can occasionally drop a day entirely (e.g. a MAPI error on export) even though the events are really there in Outlook. If a day looks suspiciously empty or short, cross-check against a PDF/print export or the Outlook calendar view directly before trusting the CSV alone.

## 2. Run the reconciliation

```
python -I scripts/timesheet_reconcile.py <csv_path> <start MM/DD/YYYY> <end MM/DD/YYYY> [--config path/to/timesheet_config.json]
```

If `--config` is omitted, it looks for `timesheet_config.json` in the current directory; if that's missing too, it runs with permissive generic defaults and prints a loud warning — it will not silently guess your employer's real codes.

The script handles, automatically, without you needing to pre-resolve anything by hand:
- **Always-excluded events** (lunch, out-of-hours self-blocks) dropped entirely.
- **Canceled events** (`Canceled: ...` in the name) dropped entirely.
- **Duplicate rows** (same event, same start/end, appearing twice — a common double-invite export artifact) counted once.
- **Leave** (sick/vacation/personal/holiday) given absolute priority over anything else scheduled in the same window.
- **Nested events** (e.g. a 15-minute standup inside a longer work block) treated as a genuine interruption — the standup gets its own code for its own window, the surrounding block keeps the rest.
- **Genuine overlapping conflicts** (two different specifically-coded events overlapping without one fully containing the other) are NOT silently resolved — they're printed as `!!! CONFLICT` lines for you to resolve by hand, because guessing wrong here means mis-billing real project time.
- **A per-day total check**: every day is expected to net to your configured standard workday (worked + leave combined). A day that doesn't gets a `!!! FLAG` — this is what catches a double-counted overlap or an uncovered gap before it becomes a wrong number on a real timesheet.

Output ends with a weekly grid (one row per code, one column per day, Sun–Sat) and grand totals — read straight off that into your actual timesheet system.

## 3. Handle real-world exceptions with explicit flags, never by editing the script

Two flags exist specifically so one-off corrections stay auditable rather than silently baked into the logic:

- **`--truncate MM/DD/YYYY=HH:MM`** — if you actually left early/stopped early on a day, truncate that day's events at the real end time (later calendar blocks were planned but didn't happen).
- **`--override MM/DD/YYYY=HH:MM-HH:MM=CODE`** — manually reassign a specific window to a different code (or `EXCLUDE` it entirely, e.g. a medical appointment window that was covered by separate make-up time elsewhere, so the appointment slot itself shouldn't be billed to any code).

Only use these after confirming the real-world fact directly (what time you actually left, what really happened in that window) — never to make an inconvenient `!!! FLAG` or `!!! CONFLICT` go away without understanding why it fired.

## 4. Before submitting anything: read every FLAG and CONFLICT line

Do not treat the script's raw output as submission-ready without reading top to bottom:
- Every `!!! CONFLICT` needs a real decision (which event actually gets the time) — add an `--override` once you know the answer and re-run.
- Every `!!! FLAG` needs the underlying day's raw calendar checked before trusting that day's numbers.
- The grand-totals section is the actual arithmetic check — if your own employer requires hours to foot to a specific total (e.g. 80 hrs/pay period), confirm the script's total matches before entering anything, rather than trusting a hand-recount.

This script exists specifically so the arithmetic step is never done by hand again — treat "did I actually run this before submitting" as the one non-negotiable step, even on a day you're confident you remember correctly.
