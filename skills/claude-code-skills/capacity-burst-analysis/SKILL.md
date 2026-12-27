---
name: capacity-burst-analysis
description: Measure "sustained effort" from Claude Code session transcripts for a given day — longest continuous burst, total engaged time, and all bursts worth logging as STATE_BLOCKS.md candidates — for Ashe's ongoing TBI-recovery capacity tracking in C:\Users\ashton.mackenzie\Documents\capacity-tracking. Use when asked to "log capacity for [date]", "run burst analysis", "measure today's/yesterday's sustained effort", "what was my longest burst on [date]", or when a new day needs adding to CAPACITY_LOG.md. Also use the same measurement as an input to conservative quarterly-capacity estimation (e.g. "what's realistically achievable this quarter" when reviewing ADO backlogs) — see the capacity-informed-estimation use case below.
---

# Capacity burst analysis

Reproduces the method in `C:\Users\ashton.mackenzie\Documents\capacity-tracking\METHOD.md`: pull every Claude Code session-transcript timestamp for a given local (Eastern) day, find gaps larger than ~6 minutes, and treat each gap-bounded run of events as one continuous "burst" of engagement. The longest burst is the day's headline sustained-effort number; the sum of all bursts is total engaged time.

**What this measures and what it doesn't:** this is *Claude-session engagement only*. It does not see meetings, whiteboarding, solo reading, or any work that didn't route through a Claude Code session. It's a genuinely useful proxy (so much current work goes through these sessions) but not a complete picture of a day — see `METHOD.md`'s own stated limitation before treating a number as definitive.

## 1. Run the script

```
python scripts/burst_analysis.py YYYY-MM-DD
```

Scans **every** project folder under `~/.claude/projects` by default (not just one), matching the content of each `.jsonl` file (not file mtime) against the target date in Eastern time. This matters because real days commonly span multiple working directories or parallel sessions — `METHOD.md` and `CAPACITY_LOG.md` both note this explicitly, and restricting to one project folder would silently undercount a mixed day.

Useful flags:
- `--project <substring>` — restrict to one project folder (e.g. `--project CIS`) if a specific day's scope is known and multi-project noise isn't wanted.
- `--gap-minutes 6` — the gap threshold that ends a burst (default matches `METHOD.md`'s "~5-6 minutes is normal back-and-forth").
- `--state-block-minutes 15` — minimum burst length to flag as a `STATE_BLOCKS.md` candidate (default matches that file's "candidate threshold: 15+ min").
- `--json` — machine-readable output if the result needs further processing instead of being pasted into a log file directly.

The script is dependency-free (stdlib only) — deliberately avoids requiring the `tzdata` package, which isn't installed by default on this Windows Python, by hardcoding the US Eastern DST rule (2nd Sunday March → 1st Sunday November, stable federal law) instead of relying on `zoneinfo`.

## 2. Reconcile before writing anything into the log

The script's markdown output ends with a **CAPACITY_LOG.md row** template, pre-filled with the measured numbers and `*placeholder*` markers for everything the script cannot know: self-rated day type, task type, physiological notes, what filled the rest of the day, and general notes. **Do not fill those placeholders from guesswork** — ask Ashe directly for the self-rating and context, same as every existing logged row does. The measured numbers are the objective half of the row; the subjective half has to come from Ashe.

Also reconcile, per `METHOD.md`'s standing rules, before treating the result as final:
- **If the script reports zero events**, do not log the day as "no work" or "very low capacity" without confirming with Ashe first — a zero could mean a genuine non-work day, or it could mean work happened entirely outside Claude sessions (meetings, a call, reading). This applies to weekends too — never assume a Saturday/Sunday had no work without running the check.
- **If a burst's surrounding gaps look odd** (e.g. a long unexplained gap sitting right before the day's biggest burst), ask what filled it rather than labeling it "break" or "still working" by default — an unexplained gap is just unexplained.

## 3. Bursts ≥ the state-block threshold → offer to add to STATE_BLOCKS.md too

Any burst the script flags under "candidate STATE_BLOCKS.md entries" is a separate, denser log `STATE_BLOCKS.md` maintains alongside `CAPACITY_LOG.md` — one row per *burst*, not per day, tracking what preceded/followed each high-productivity stretch (meal timing, task type, what happened right after). If more than one qualifying burst shows up for the day, offer to log each one there too, not just the day's single longest burst in `CAPACITY_LOG.md`.

## 4. Known limitations to carry forward into any write-up

- **Multi-session days are approximate, not exact.** Merging timestamps across parallel sessions in different projects is the best available reconstruction, but `CAPACITY_LOG.md` itself notes some days were "backfilled... multi-session work makes clean burst reconstruction impractical after the fact" — treat the script's output as the best current measurement, not a guarantee of ground truth, and say so if a day clearly involved heavy multi-session juggling.
- **One method, building a growing dataset.** `METHOD.md` is explicit that conclusions like "~20-25 min is the ceiling on a medium-low day" need many more data points spanning the self-rated range before they're trustworthy as planning rules — don't present a single day's number as a settled capacity ceiling.

## Daily automation (Windows Task Scheduler, 12:45 PM) — ⚠️ currently broken, do not rely on it

Set up 2026-11-20, per Ashe's request, to avoid missing a day's data if a session doesn't happen to run `burst_analysis.py` that day. **Originally scheduled for 5 AM, moved to 12:45 PM on 2026-11-24** after three consecutive failed runs (11/21, 11/22, 11/23, all "Not logged in · Please run /login") — 5 AM fell outside Ashe's Windows logon window, so the headless `claude -p` invocation couldn't reach stored credentials. 12:45 PM was picked specifically because Ashe is reliably logged in then (lunch) and it's a low-collision time (no other process competing for the machine, same as 5 AM, but logged in).

**Status, checked 2026-12-17: still broken, has never recovered.** Every single log in `scripts/logs/` from 2026-11-21 through 2026-12-17 shows the identical "Not logged in · Please run /login" failure (a few show no output at all past the start line — never even reached that error, let alone "Finished"). This includes every day *after* the 12:45 PM reschedule, not just the three pre-reschedule failures that originally prompted it — so the reschedule's diagnosis (5 AM falling outside the Windows logon window) was incomplete or wrong, exactly as the 2026-11-25 `CAPACITY_LOG.md` entry already suspected ("Still broken, needs real investigation, not just another time change"), and that suspicion was never followed up on until this check. **In practice this means CAPACITY_LOG.md currently gets zero unattended rows** — every row present was either backfilled manually in a session or added by directly running `burst_analysis.py`. Don't assume a day will show up in the log just because the task fired; treat "no row for yesterday" as the expected normal case right now, not a rare gap, until this is actually fixed (likely `claude -p`'s own CLI auth not being reachable from a Task Scheduler context at all, independent of Windows login state — the next thing to actually test, not another time change).

- **Task name:** `ClaudeCapacityBurstDaily`, registered via `schtasks`, fires daily at 12:45 PM local time, logon mode "Interactive only" (needs the Windows session logged in, does NOT need VSCode/Claude Code itself open, and does NOT store a Windows password — that's the more conservative option versus "run whether logged on or not"). **Note:** the prompt still computes and logs *yesterday's* data (see below) — running at lunchtime doesn't change that, since today's data is still incomplete at that hour either way.
- **What it runs:** `C:\Users\ashton.mackenzie\Documents\capacity-tracking\scripts\daily_burst_cron.cmd`, which pipes `daily_burst_prompt.txt` into a headless, non-interactive `claude -p` invocation (installed via `npm install -g @anthropic-ai/claude-code`) with `--allowedTools "Bash Edit Read" --permission-mode dontAsk --permission-prompts none` — scoped tool access, nothing left able to hang waiting on a human who isn't there. The CLI auth step is exactly what's currently failing (see status note above) — installation itself was confirmed working 2026-11-20, that's not in question.
- **What the prompt is designed to do** (not currently happening, see status above): computes "yesterday," checks whether `CAPACITY_LOG.md` already has a row for that date (skips if so — idempotent, safe to leave running even on days a normal session already logged the day by hand), otherwise runs the burst script and inserts one new row at the top of `CAPACITY_LOG.md` plus any qualifying (≥15 min) bursts into `STATE_BLOCKS.md`. Self-rating, physiological notes, and "what filled the rest" are explicitly left as `*not self-rated yet — ask Ashe*`-style placeholders — the unattended run never guesses the subjective half of a row, same rule as every interactive run.
- **Logs:** each run writes a timestamped file to `C:\Users\ashton.mackenzie\Documents\capacity-tracking\scripts\logs\` — check there if a day looks like it didn't get picked up, or to audit what an unattended run actually did before trusting it. Checking this directly, rather than trusting this section's narrative, is exactly what surfaced the "still broken" finding above — re-verify from the logs again before trusting any future claim that this has been fixed.
- **To disable or remove:** `schtasks /delete /tn ClaudeCapacityBurstDaily /f`. To inspect: `schtasks /query /tn ClaudeCapacityBurstDaily /v /fo list`.
- **Known limitation:** rows it adds are intentionally skeletal (objective numbers only) — they still need a human pass later to fill in self-rating and context, same as any other backfilled row in this log. Currently moot given the task isn't successfully adding rows at all.

## Secondary use case: capacity-informed quarterly estimation

This same burst measurement is also the input to a conservative-estimation workflow Ashe uses when scoping what's realistically achievable in a quarter (e.g. reviewing an ADO backlog of assigned work items and estimating how much of it can actually get done). The idea, in Ashe's own words: *"what precedes low-capacity vs. high-productivity stretches, to help conservatively estimate what's realistically achievable."*

When asked to help size a quarter's worth of work against real capacity (not just raw hours):
1. Run burst analysis across the relevant recent date range (not just one day) to get a realistic distribution of sustained-effort durations, not a single best-case or worst-case day.
2. Cross-reference `PATTERNS.md` for any confirmed or tentative patterns already identified (e.g. recurring low-capacity triggers) that should discount the estimate for a specific upcoming period.
3. Bias the estimate toward the lower/median end of the observed distribution, not the best day on record — the whole point of this method is to replace optimism-driven estimates with measured ones.
4. State the estimate's actual basis plainly (e.g. "based on N measured days averaging X min of sustained effort, with Y low-capacity days excluded/included") so it can be sanity-checked rather than taken as a black-box number.

This use case does not yet have its own script — it's a judgment-and-reconciliation workflow layered on top of the same `burst_analysis.py` measurements, run across more than one day.
