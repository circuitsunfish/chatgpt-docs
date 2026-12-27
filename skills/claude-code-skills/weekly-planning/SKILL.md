---
name: weekly-planning
description: Generate and maintain a WEEK_<date>.md weekly plan file from calendar + MASTER_TASKS.md state, keep it honest with a staleness sweep, manage a rotating "daily standup" section at the top that flags when the same item has sat as today's main focus for too many days running without moving, and check/nudge CAPACITY_LOG.md at the same daily moment since its own automation is currently unreliable. Use when asked to "write this week's plan", "set up the week file", "do my standup prep", "what should I say at standup", "rotate the standup section", "check if anything's gone stale this week", or "did I log capacity yesterday".
---

# Weekly planning

Generalizes the `WEEK_<date>.md` convention built and refined in Ashe's `email-triage` project (see that project's `RUNBOOK.md`). Works alongside the **email-triage** skill (for `MASTER_TASKS.md` and the mail pipeline) and **capacity-burst-analysis** (for the actual burst measurement and for calibrating how much a week can realistically hold) if either is installed — this skill owns the week-level plan document and the daily standup ritual, not task triage or capacity measurement themselves. It does, however, actively *check on* capacity logging daily (section 2a) rather than treating it as someone else's concern, since that log's own unattended automation can't currently be trusted to run on its own.

**Core principle, shared with email-triage:** when unsure whether something moved, don't assume it did. A week file is a living document — update it in place as the week goes, don't just discuss changes in a session and let the file go stale.

## 1. Writing a new week's plan file

Create `WEEK_<start-date>.md` (e.g. `WEEK_2026-12-15.md`) in the project's current month/period folder, from:
- a fresh calendar export for the week's date range (for fixed commitments: meetings, standing blocks, time away) — use the **outlook-calendar-export** skill rather than a manual File > Export:
  ```
  powershell -File "$HOME\.claude\skills\outlook-calendar-export\scripts\export_outlook_calendar.ps1" -Start <mon> -End <fri> -OutDir <project-root>/<period-folder>/raw
  ```
  Re-running this overwrites the prior export for that range by design (latest calendar state wins) — fine to re-run mid-week if commitments shift and the plan needs a refreshed read.
- current state in `MASTER_TASKS.md` and any named project tracker files
- a live ADO sweep if one's been run recently (don't re-run one just for this)
- a self-rated capacity level for the week (high / medium / medium-low / low / catastrophic) — calibrate scope to this, not to a best-case day

Template shape (adapt sections to what's actually true that week — don't force empty sections):

```markdown
# Week plan — <date range>

Written <date>, from <sources used>. Calibrated to <capacity level>.

## 🔴 Top of mind — check this section first

- Real blockers (waiting on someone else's answer — nothing to do until it resolves)
- Open questions that need asking (named: who, about what)
- Real deadlines (with the actual date, not "soon")

## Fixed calendar commitments — today and tomorrow only

- recurring standing blocks (standup, lunch, offset-schedule block, etc.)
- today's and tomorrow's one-off meetings

## <Named project> — N sessions this week

- [ ] specific, named sub-tasks — never "work on the project," always 2-3 concrete items per session

## Smaller tasks — grouped by project/type, not by when they were found

- [ ] ...

## Not on this week's list, on purpose

Name what's deliberately deferred and why — this is as important as what's included, so a later staleness check doesn't misread "not mentioned" as "forgotten."

## History — earlier days this week, calendar detail only

Once a day has passed, compress its calendar-commitment bullet down to one line here rather than carrying the full detail forward in the live section above.
```

**Why "Top of mind" is its own section, separate from the daily standup block below:** the standup block gets rewritten fresh every morning and its old version gets archived — it's for what to say *today*. But a blocker, an unanswered question, or a deadline a few days out needs to stay visibly open across multiple mornings until it's actually resolved, not get swept into yesterday's archived standup text where it's easy to lose track of. Keep the two separate: "Top of mind" persists and gets edited in place as things resolve; the standup block rotates daily and only reflects that one day.

**Dedup discipline — a single real gap found 2026-12-17, worth guarding against every time:** the same item (an IOMC setup task, a header-icon bug check, a printer ticket) had drifted into two or three different sections over a week of incremental edits, each with its own slightly different status. Before closing an item out or updating its status, **search the whole file for other mentions of it** and reconcile all of them together — don't leave a stale copy of the old status sitting in a different section. Don't maintain more than one "pick this off later" bucket, either (the original ad hoc version of this file had three overlapping ones — "needs a quick look," "at risk of being forgotten," "quick wins" — and the overlap between them is exactly what caused the duplication). One section for not-yet-done smaller items, organized by project/type, is enough.

**Folding in updates from another session or a peer:** if a status update arrives from a parallel Claude session (cross-session message) or gets reported secondhand, write it into the file with enough concrete detail (branch name, commit hash, exact error, exact ADO field) that a future session with no memory of that exchange can act on it without having to re-derive context — don't just paraphrase "it's blocked now."

As the week progresses, edit this file directly — move resolved items into a "Resolved" section with the date, adjust scope live if capacity shifts mid-week (a rough day means trading out heavy items for lighter ones, not pushing through the original list).

**Any task item with a real URL behind it (an LMS login, a form portal, a SharePoint doc, anything requiring a visit somewhere) gets that URL written directly into the item as a markdown link** — not a description of where to go find it. Strip tracking/safelink wrappers (e.g. `gcc02.safelinks.protection.outlook.com/?url=...`) down to the real destination first. This matters specifically because switching windows/apps to go dig up a link from an original email is exactly the kind of context-switch that risks losing the thread mid-task — the whole point of this file is to remove that round-trip, not leave it in place.

## 2. Daily standup section

A section at the very top of the current week file (right after the H1 title), rewritten fresh each morning, containing exactly what to say at that day's standup:

```markdown
## Daily standup — 2026-12-17

**What to say at today's standup:**
- Yesterday: <short summary of what got done>
- Blockers: <current blockers, or "none">
- Away today/tomorrow: <same-day or next-day time away, or "none">
- Today's main focus: **item: <short stable label>** — <description>
```

The `**item: <label>**` tag is mandatory on the "Today's main focus" line — pick a short label that stays the same across days while the underlying task is still the same (e.g. `FSDNet audit session`, not a different sentence each day), even though the description after the dash can and should change day to day. This tag is what makes streak detection possible; free-text wording drifts daily even when nothing actually moved, so detection can't rely on comparing full sentences.

**Rotation, each morning:**
```
python -I <skill-path>/scripts/standup_rotate.py <path-to-WEEK-file> --date YYYY-MM-DD
```
(`--date` defaults to today if omitted.) This:
1. Finds the existing standup block at the top (if any) and, if it's not already today's, archives it unchanged into a `## Standup history` section at the bottom of the file — **never overwrites it in place**. History is kept newest-archived-first.
2. Inserts a fresh, blank/templated block at the top stamped with today's date, for the content to actually be written during this session (from the calendar export, yesterday's own archived entry, and any blockers surfaced in other tracking — this part is judgment, not scripted).
3. Re-scans the full history (plus today's block) and reports any `**item: ...**` label that's shown up as "today's main focus" for `--streak-threshold` (default 3) or more **consecutive** standups in a row (tolerating weekend gaps, not a longer silent gap) without changing.

**When a streak is flagged, raise it directly rather than letting it pass quietly** — this is the whole point of the feature: Ashe has said explicitly they don't trust colleagues to notice their own stale work, so this is meant to do what a colleague's casual "hey, didn't you say that yesterday too?" would do, consistently, every single day, not just when someone happens to notice. Don't soften this into just logging it; say it out loud in the session. A flagged streak isn't automatically a problem — it might be a genuinely multi-day task that's fine — but it needs an explicit "yes, still right" or "no, this needs to change" rather than silent continuation.

Running the rotation script is the mechanical half of this feature. Filling in the fresh block's four lines, and deciding what to do about a flagged streak, is Claude's job in the live session — the script never guesses at content. For the "Away today/tomorrow" line specifically, a quick single-day (or today+tomorrow range) pull via **outlook-calendar-export** is the fastest way to confirm actual time-away blocks rather than relying on memory of what the week file said days ago:
```
powershell -File "$HOME\.claude\skills\outlook-calendar-export\scripts\export_outlook_calendar.ps1" -Start <today> -End <tomorrow> -OutDir <project-root>/<period-folder>/raw
```

**Mid-week check without rotating:** `--check-only` reports streaks from whatever's currently in the file (today's block + history) without archiving or inserting anything. Useful for "has anything gone stale this week" without disturbing today's entry.

**If the week file doesn't have a standup section yet** (new week, or converting an old-style week file), the script just inserts the first block — no history section is created until the first rotation.

## 2a. Capacity-log check, same moment as the rotation — do this every time, not as an afterthought

**Why this lives here and isn't optional:** `CAPACITY_LOG.md`'s unattended Windows-Task-Scheduler automation (see the **capacity-burst-analysis** skill, if installed) has been checked and confirmed **reliably broken** — every scheduled run from 2026-11-21 through at least 2026-12-17 failed with the same auth error, meaning the log currently gets *no* unattended rows at all. Logging capacity (and the triggers/causal factors behind low- or high-capacity days) is itself one of the concrete mechanisms Ashe is using to recover capacity, not a side project — so a silently-broken automation here is a real gap, not a cosmetic one. Reliably remembering to log it by hand is exactly the kind of thing a TBI makes harder, which is the whole reason this check belongs inside an *already-happening* daily ritual (the standup rotation) rather than depending on a separate reminder to log capacity on its own.

Run right after the standup rotation, same morning:
```
python -I <skill-path>/scripts/capacity_check.py --date <yesterday's-date>
```
(`--date` defaults to yesterday if omitted — today's day isn't finalized yet.) This reports one of three things, read-only, no guessing:
1. **No row found for that date** — currently the expected case, not a rare gap. Offer to run the **capacity-burst-analysis** skill's `burst_analysis.py` for that date right then, in-session, rather than waiting on the broken cron to eventually catch it.
2. **A row exists but is still skeletal** (self-rating still reads `*not self-rated yet*`/`*not measured*`) — ask directly, in this same conversation, for the self-rated day type, physiological notes, and what filled the rest of the day, then write them into the row. Never fill these from guesswork, per the capacity-burst-analysis skill's own rule — only Ashe can say what yesterday actually felt like.
3. **A row exists and is already filled in** — nothing to do, move on.

This is read-only on its own — it never edits `CAPACITY_LOG.md` itself. Writing the actual row (new or filled-in) is Claude's job in the live session, same division of labor as the standup block's content.

## 2b. Lead-organizer-thread registration, same moment as the rotation

**Why this lives here too:** Ashe often has other Claude sessions working on individual items (a bug fix, an audit sweep) that should report status back to whichever thread is actively running the week file — but `ListAgents` only shows bare session names, with no "this one's the lead organizer" marker. Folding registration into the same daily moment as the standup rotation (section 2) means the role-claim re-asserts itself automatically every morning this thread is the one doing the check-in, instead of depending on Ashe remembering to declare it.

This is fully self-service, no question back to Ashe required — `ListAgents`'s own output states this session's name directly, so there's nothing to confirm by asking. Uses the **weekly-thread-contact** skill, if installed:
1. Check the existing registration: `python -I <weekly-thread-contact-path>/scripts/registry.py show`.
2. **If it already points at this project and this week file, and isn't more than ~24 hours stale:** just refresh it — `python -I <weekly-thread-contact-path>/scripts/registry.py touch` — nothing to announce.
3. **If there's no registration, or it points somewhere else, or it's gone stale:** call `ListAgents` to read this session's own name, register with `registry.py register`, and **announce that it happened** (one line: "Registered this thread as the main weekly thread") rather than asking permission first — it's a local, reversible, file-only action. Full detail on exactly what to pass is in `weekly-thread-contact`'s own `SKILL.md` — don't duplicate that logic here, follow it directly.

If `weekly-thread-contact` isn't installed, skip this step silently — it's an enhancement to cross-session coordination, not a requirement for the week file itself to be useful.

## 2c. Sprint/quarter boundary check, same moment as the rotation

**Why this lives here too:** sprint and quarter changeovers are easy to lose track of day-to-day (a real instance 2026-12-22: the CIS Rewrite team's Sprint 10 was believed to end "Thursday" but actually ended the same day this got checked) — folding it into the same daily ritual as the capacity-log check means it surfaces automatically rather than depending on remembering to look it up in Azure DevOps.

Run, same morning, right after section 2a:
```
python -I <skill-path>/scripts/sprint_boundary_check.py --org <org> --project <project> --team <team> [--warn-days 3]
```
This reports, read-only:
- the current sprint (per the team's own ADO iteration settings) and days remaining, flagged `<-- ENDING SOON` at or under `--warn-days`
- the next sprint's start date
- the same for any project-level quarter iterations (walks the classification-node tree for leaf nodes named like "Quarter 4" or "CY2026 - Q4" — a separate ADO structure from team sprints, and a project can have more than one overlapping quarter track, e.g. an "FSD" track and a "Maintenance and Operations" track covering the same dates; both get reported, not just one)

**This is dates only — it does not compare actual work against an expected pace/utilization target.** That comparison (`project_proactive_detection_idea` / quarterly-utilization follow-up) needs a separate utilization spreadsheet that, as of 2026-12-22, hasn't been located yet (known to live on a supervisor's or team OneDrive/SharePoint, not local disk) — revisit once that's found rather than guessing at what "expected pace" means.

When a sprint or quarter is flagged ending soon, raise it directly in the standup content (e.g. the "Today's main focus" line, or a note in "Top of mind") rather than letting it pass silently — same principle as the standup streak flag in section 2.

If an org/project/team's PAT, org name, or team name isn't already known for this project, check a project's existing `ado_*.py` scripts (if any) for the `ORG`/`PROJECT` constants first, and confirm the correct **team** specifically — a project's default team is not always the one whose sprint cadence actually matters (confirmed 2026-12-22: "AHS DCF - Client Server Team" had no iterations configured at all; the real cadence lived under "CIS Rewrite Team").

## 3. Weekly staleness sweep

Reuses the staleness-detection machinery already built for `MASTER_TASKS.md`, rather than duplicating it: if the **email-triage** skill is installed, run its script directly against this project's root —

```
python -I <email-triage-skill-path>/scripts/staleness_report.py --root <project-root>
```

This already covers `WEEK_<date>.md` files at the file level (flagged by last-touched date, via `git log` when available) alongside `MASTER_TASKS.md` bullet-level staleness. For each flagged item: confirm it's still open (refresh its date), confirm it's resolved (move to the archive), or mark it explicitly "intentionally parked" with a one-line reason — an unrecorded "why is this on hold" is exactly the gap this sweep exists to catch.

If email-triage isn't installed in this project, the same two-signal approach (file-level `git log`-based staleness for tracker files, bullet-level date-scanning for a task index) still applies conceptually — point at wherever this project's own task index lives.

## 4. Planned-vs-actual reconciliation (optional, deeper than the text-based staleness sweep)

The staleness sweep above catches items that went stale *in the file* — not mentioned recently. It can't catch something different: a calendar block was genuinely set aside for a specific task, and nothing actually happened in it, even though nothing in `MASTER_TASKS.md` or the week file looks stale yet (the item might have been "last mentioned" the same day the block existed, just with no real work behind the mention). This is a distinct, real failure mode — see `project_proactive_detection_idea` memory, confirmed by a real instance on 2026-12-17 (ADO 98221: a calendar block existed, no work started, the block eventually got reverted by a colleague with no explanation, which looked like a mystery but was actually this).

**The goal here is explicitly not "100% accounted-for productivity every day."** Ashe has described having roughly 4–6 hours of genuinely high-performance time on a given workday — the point of this reconciliation is to make sure *that* time lands on things that matter and nothing important silently stalls, not to account for every calendar minute.

Run:
```
python -I <skill-path>/scripts/planned_vs_actual.py --calendar <export.csv> --ado-org <org> [--repo <path>] [--tolerance-minutes 30]
```
This checks every task-specific calendar block (generic/recurring ones like standups and lunch are filtered out) against three corroborating-evidence sources — a Claude Code session burst in or near the window (reuses `capacity-burst-analysis`), an ADO work-item change or comment near the window (reuses the `ado-read` skill, matched against a work-item ID named in the block's own *title* — descriptions are deliberately excluded from ID-matching, since forwarded-email text pollutes it with false-positive numbers), and optionally a git commit if `--repo` is given. It never concludes a flagged block "didn't happen" — only that no evidence was found, which is explicitly weaker than that and stated as such in the script's own output.

**What to do with a flagged item — this part is Claude's judgment, not the script's:**
1. **Decompose the item into concrete steps**, using whatever real context is available (the ADO item's description, related code, prior conversation) — a genuine, specific breakdown, not a generic "investigate this" placeholder.
2. **Ask a direct, two-part diagnostic question**, close to this shape: *"This hasn't moved. Here's what I think the steps are: [list]. Are you stuck on one of these specifically, or was breaking it into steps itself the blocker?"* This distinguishes two very different holdups — a concrete technical/process obstacle on one step, versus a task that was too large/vague to start at all (a task-initiation gap, not a knowledge gap) — and the two call for completely different follow-ups.
3. **Log the answer into `capacity-tracking/CAPACITY_LOG.md`'s Notes column** for that day, phrased as a holdup-type finding (e.g. "holdup type: decomposition itself was the blocker, not any individual step" or "holdup type: specifically stuck on step 3, needs X"). This is what lets the pattern get tracked over time in `PATTERNS.md` rather than re-discovered fresh each time it recurs — don't skip this step even when the conversation feels like it resolved the immediate item, since the point is the aggregate pattern, not just this one instance.

Keep the tool's own caution in mind when relaying a flagged item to Ashe: "this looks like it might not have started" is a fair thing to say; "you didn't do this" is not something the evidence supports.

## Scaling to a new week

1. Monday (or the first working day of a short week): write the new `WEEK_<date>.md` per section 1, including an initial standup block per section 2 (first run, no history yet).
2. Each subsequent morning: rotate the standup section (section 2), then immediately run the capacity-log check (section 2a), the sprint/quarter boundary check (section 2c), and the lead-organizer-thread registration/refresh (section 2b) — do all four before anything else that day. All four are fast and mechanical, and surface or maintain something (a stale streak, an unlogged/unrated capacity day, an approaching sprint/quarter changeover, a correctly-addressable thread for peer status updates) early enough to matter that day rather than finding it a week later.
3. Periodically, or whenever a flagged item's cause genuinely isn't obvious: run the planned-vs-actual reconciliation (section 4) — this is heavier than the other two checks, so it doesn't need to happen every single morning, but shouldn't be skipped for so long that silently-stalled blocks accumulate.
4. At the week's natural end (or start of the next week): run the staleness sweep (section 3) before writing the next `WEEK_<date>.md`, so the new file doesn't inherit carried-forward items that should've been resolved or re-scoped first.
