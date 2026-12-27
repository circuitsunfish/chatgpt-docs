---
name: outlook-calendar-export
description: Export a day or date range of Outlook calendar events straight from the desktop client (via COM) to a minimal CSV — Event Name, Start/End Date/Time, and a category/tag column — without a manual File > Export step. A shared tool so other skills/projects (timesheet reconciliation, daily planning review) don't reinvent Outlook COM automation from scratch. Use when asked to "pull today's calendar", "export my Outlook events", "get calendar events for a date", or when a timesheet/planning workflow needs fresh calendar data and the user doesn't want to run Outlook's manual export dialog every time.
---

# Outlook calendar export

A single canonical place for pulling calendar events out of Outlook
programmatically, so a new project doesn't reinvent COM automation, date
filtering, and CSV-quoting each time. If you're about to write
`New-Object -ComObject Outlook.Application` from scratch — stop, this
already exists. Use it instead of writing a new copy.

## Why this exists

A timesheet-reconciliation workflow originally required a manual Outlook
File > Export CSV step before any reconciliation script could run. That's
an extra bit of execution overhead on a daily-planning cadence — this skill
replaces the manual export with one script call that talks to Outlook
directly.

## What it does — and doesn't do

- **Read-only.** `Restrict()` and `.Categories` reads don't modify the
  mailbox in any way.
- **Local client automation, not a network workaround.** It attaches to
  (or launches) your own already-authenticated desktop Outlook over COM —
  the same access level as clicking File > Export yourself, just scripted.
  If a project's own notes mention a *published ICS feed* getting blocked
  when fetched over plain HTTP, that's a different mechanism (an
  unauthenticated request against Exchange's backend) and a different
  finding — this skill doesn't touch that path at all, and being blocked
  there says nothing about whether this COM approach will work.
- **Launches Outlook if it isn't running**, with its window visible (COM
  automation normally launches a background instance with *no* window at
  all, which would otherwise look like nothing happened). This can only
  ever launch classic Outlook — COM automation isn't supported by "new
  Outlook."
- **Minimal columns only**: Event Name, Start Date, Start Time, End Date,
  End Time, and one tag column pulled from Outlook's stock `Categories`
  field (a comma-joined string of every category assigned to an item).
  Deliberately excludes meeting body text and attendee lists — those bloat
  file size and can carry more sensitive content than a lightweight
  planning/timesheet pull needs.

## Using it

**Ad hoc, no new script needed:**

```powershell
powershell -File "$HOME\.claude\skills\outlook-calendar-export\scripts\export_outlook_calendar.ps1"
```

Exports today into the current directory as `<yy-M-d>.csv`.

```powershell
powershell -File "$HOME\.claude\skills\outlook-calendar-export\scripts\export_outlook_calendar.ps1" `
  -Date 12/10/2026 -OutDir C:\some\folder
```

```powershell
powershell -File "$HOME\.claude\skills\outlook-calendar-export\scripts\export_outlook_calendar.ps1" `
  -Start 12/14/2026 -End 12/17/2026 -OutDir C:\some\folder
```

**From a project's own wrapper script** (preferred when a project has its
own output-folder/naming convention — keeps that convention in the
project's wrapper rather than duplicating the Outlook COM logic):

```powershell
# project-local wrapper, e.g. scripts/export_outlook_calendar.ps1
param([datetime]$Date = (Get-Date).Date, [datetime]$Start, [datetime]$End)
$myOutDir = Join-Path (Split-Path -Parent $PSScriptRoot) (Join-Path $Date.ToString("yyyy-MM") "raw")
& "$HOME\.claude\skills\outlook-calendar-export\scripts\export_outlook_calendar.ps1" `
    -Date $Date -Start $Start -End $End -OutDir $myOutDir
```

## Parameters

| Param | Default | Notes |
|---|---|---|
| `-Date` | today | Single day. Ignored if `-Start`/`-End` given. |
| `-Start` / `-End` | — | Inclusive date range for a multi-day pull into one file. |
| `-OutDir` | current directory | Created if it doesn't exist. |
| `-OutFile` | `<yy-M-d>.csv` (or `<start>_to_<end>.csv` for a range) | Override the exact filename. |
| `-CategoryColumnName` | `"Task Profile ID"` | Header label for the tag column — rename if a downstream parser expects something else (e.g. `"Billing Code"`). |

## Overwrite behavior — deliberate, not a gap

Re-running against a day that already has an exported file **silently
overwrites it**. This is intentional: the calendar's current state is the
closest available source of truth for time attestation — a corrected or
updated event should always win over a stale earlier export, so "latest
run wins" is the correct default here, not a bug to guard against.

## Known gotcha: the tag/category field

Whatever a project calls its billing/category column (e.g. "Task Profile
ID"), it's read from Outlook's stock `Categories` field, not a custom
property — multiple categories on one item come through as one
comma-joined string, passed through unmodified. A downstream parser that
substring-searches the tag text handles that fine; one that expects
exactly one discrete value will need to split on `,` itself.

## Extending this — keep it read-only

This script makes no write calls into Outlook (no `.Save()`, no
category/field mutation) — deliberate, not an oversight. If a future need
wants to *write* back into Outlook (e.g. auto-tagging events), that's a
separate, explicit decision each time, not something to bolt onto this
shared script, the same read/write boundary [[ado-read]] draws for ADO
access.
