---
name: email-triage
description: Turn a batch of exported mail (Outlook print-to-PDF, or saved .eml/.msg/.ics files) into a reviewed, de-duplicated task list, then keep that list honest over time with a staleness sweep and a live ADO assigned-items review. Use when asked to "triage this mail export", "process the new batch", "fold this into MASTER_TASKS", "run the staleness sweep", "check what's stale", or "pull my open ADO items". Also the right skill to reach for when setting up a brand-new mail-triage project from scratch, not just running an established one.
---

# Email / task triage

Reproduces a workflow originally built and refined in Ashe's `email-triage` project directory. The method generalizes to any inbox-triage project; the specific scripts here are parameterized so they don't assume a particular repo layout, mailbox owner name, or ADO org.

**Core principle, non-negotiable across every step below:** when unsure whether something is done, flag it as open. A false "still needs attention" costs a few seconds to dismiss on the next pass. A false "done" silently drops the exact thing this whole process exists to catch. Never conclude something is resolved based on weak signals — a later unrelated message implying things moved on, or silence on a sensitive topic.

## 0. First time in a new project: set up the folder layout

If there's no `MASTER_TASKS.md` yet, this is a fresh project. Create:

```
<project-root>/
  raw/                  original exports (PDF, .eml, .msg, .ics) -- read-only, never edited
  extracted/             intermediate parsed output -- regenerable from raw/, safe to delete and redo
  MASTER_TASKS.md        current-state index of everything open -- kept SHORT, not a history
  <PROJECT_NAME>.md       one file per large/multi-step thread, broken out once it clutters the index
  DONE.md (or dated <month>/DONE.md folders)  confirmed-resolved items, archived out of MASTER_TASKS.md
  eml-saves/
    processed/            .eml/.msg/.ics already triaged
    extracted/            parsed output from those
```

Ask the user to confirm the project root and the mailbox owner's name as Outlook prints it in a PDF export header (needed for `split_emails.py --banner`) before running the pipeline for the first time.

## 1. Extracting a new batch

**PDF export (full mailbox sweep):**
```
pdftotext "raw/<name>.pdf" "extracted/<name>.rawmode.txt"
python -I scripts/split_emails.py "extracted/<name>.rawmode.txt" "extracted/<name>.extracted.md" "<name>.pdf" --banner "Last, First"
```
Use **plain mode, never `-layout`**. `-layout` mode shifts the From/Sent/To/Subject label column by one row relative to the values on Outlook print-to-PDF exports and silently mislabels every field — plain mode keeps header values in correct order on one line. This has cost real debugging time before; don't reintroduce it.

The script prints a self-check: banner-line count vs. messages-written count. If it says anything other than "match," something is wrong with this file's structure — investigate before trusting the output. It also flags any `⚠ NON-STANDARD HEADER` messages (usually true meeting-invite blocks with `When:`/`Where:` fields instead of `From:`/`Sent:`/etc.) — these are kept with raw body text intact, not dropped; read them directly.

Run with `python -I` — the script decodes with `errors="replace"` since these exports can contain non-UTF-8 bytes (soft hyphens from Word-pasted content).

**A handful of specific messages (not a full sweep):** save as `.eml` and use `parse_eml.py` instead — dramatically cleaner, since it uses Python's stdlib `email` module with zero PDF/OCR-style corruption, proper structured From/To/Cc/Subject/Date, no header-shape guessing.
```
python -I scripts/parse_eml.py <folder_with_eml_files> <output.extracted.md>
```
Why this isn't a full pipeline replacement: Outlook typically only supports saving `.eml` one message at a time with no bulk export — fine for a handful of messages, impractical for a monthly inbox sweep of hundreds. Keep the PDF pipeline for full-mailbox batches; reach for `.eml` when deliberately saving a small, specific set.

New `.eml`/`.msg`/`.ics` saves land in the project root until triaged — check the root for anything not yet in `eml-saves/processed/` before starting other work; that's the signal a batch is waiting. Once read and folded into a task list (or explicitly marked non-actionable), move the file into `eml-saves/processed/` so the root stays clear. File `parse_eml.py`'s intermediate output into `eml-saves/extracted/`, not loose in `eml-saves/`.

## 2. Reading and triaging

Read the `.extracted.md` output in full, in chunks if it exceeds a single read (use offset/limit — don't skip). For every message, identify:
- explicit requests/commitments directed at the user or made by them
- open questions never visibly answered later in the same thread
- anything assigned to the user by a manager/colleague

Do **not** flag plain calendar RSVPs, routine timesheet entries, or newsletter/FYI content as tasks — note interesting ones in a separate non-task awareness list instead.

If there's a specific ongoing effort worth worrying got dropped (a known "supertask"), name it explicitly before processing and have every batch search for it independently, reporting a clear found/not-found either way — absence across files is itself a meaningful signal, not something to skip silently.

**Known caveats to carry into every read:**
- **Sensitive-content export gap:** some emails (e.g. anything touching individually-identifiable data) get blocked by DLP/retention policy from printing to PDF at all. Their absence is not evidence either way about whether related work happened.
- **Chat-resolved items look "not done" in email:** things resolved verbally or over a chat platform (Teams, Slack) won't appear in any mail export. A flagged "stalled" item turning out to already be handled is expected, not a parsing failure — confirm rather than assume either way.
- **Export-scope gaps are a real risk, not just a parsing concern.** If something expected (e.g. an ADO assignment notification) isn't in the export, check the mail rule/folder that produced the export before concluding the item doesn't exist.

Write `TASKS_<name>.md` per source file, then fold everything into a consolidated `MASTER_TASKS.md`, grouped by recurring project/theme (the same threads tend to span multiple batches) rather than by source file.

## 3. Maintaining MASTER_TASKS.md

Keep it a **current-state index, not a history**. Once a task is confirmed done, move its writeup into the relevant archive (`DONE.md` or a dated folder's `DONE.md`) rather than leaving it marked "resolved" in place — the index should only ever show what's still open.

Once an open thread grows subtasks, a history trail, or enough context that it clutters the index, break it into its own `<NAME>.md` file at the project root and leave a one-line pointer in `MASTER_TASKS.md` instead. Don't do this for small one-off items — a dedicated file per tiny task makes things harder to track, not easier.

## 4. Weekly staleness sweep

Add a line near the top of `MASTER_TASKS.md`: `**Last staleness sweep: YYYY-MM-DD**`. Then run:
```
python -I scripts/staleness_report.py --root <project-root>
```
Read the report top to bottom. For each flagged item:
1. Confirm it's still open — add a fresh date note so it stops showing as stale.
2. Confirm it's resolved — move it into the archive.
3. Mark it explicitly **"intentionally parked"** with a one-line reason — don't leave a block reason unrecorded; an unrecorded "why is this on hold" is exactly the gap this sweep exists to catch.

Also reconcile any named-project one-liner in `MASTER_TASKS.md` against that project's own detail file — the index and the detail file drift out of sync if only one gets updated. Check the project root for untriaged `.eml`/`.msg`/`.ics` files per the convention in step 1. Then update the `**Last staleness sweep**` line — the script reads it itself and reports how many business days have elapsed, so just running it at the start of a session surfaces "this is overdue" without depending on memory.

Flags worth knowing: `--threshold-days N` (default 5, business days), `--today YYYY-MM-DD` (testing/backfill), `--master-tasks <filename>` if the index isn't literally named `MASTER_TASKS.md`.

An **explicit `**progress: YYYY-MM-DD**` tag** inside a bullet overrides every other date mentioned in it — use this whenever real progress happens on a long-running item, not just when re-confirming it's still stuck. Without it, a repeatedly re-confirmed-but-not-moving item can look falsely fresh; the script's "long-running" section exists specifically to catch that pattern even without the tag.

## 5. ADO assigned-items review (optional — only if the project tracks Azure DevOps work)

A live complement to the staleness sweep: pulls directly from ADO rather than from dates mentioned in `MASTER_TASKS.md` text, so it catches items that were never written up at all, not just ones that went stale after being written up.

```
python -I scripts/ado_assigned_review.py --root <project-root> --org <ado-org> [--config <project>/ado_review_config.json]
```

Auth reads a PAT from `ADO_PAT` env var or `~/.ado_pat` (override with `--pat-env`/`--pat-file` for a differently-scoped token). **Never hardcode or print a PAT.** This script is read-only by design — it never writes to ADO.

**Set up a project-local config file** (copy `ado_review_config.example.json`, don't edit the script) for anything that's a negotiated, point-in-time judgment call rather than a stable rule: individually-discussed tag recommendations for specific work-item IDs, area paths that look obsolete because of a one-time event, IDs the keyword accessibility-classifier misses, a block of IDs tracked in detail elsewhere (e.g. a dedicated audit file) that should be summarized rather than listed item-by-item. Keeping these in the config means the project can update its own current state as things change, instead of the script re-asserting a frozen snapshot forever — the same staleness problem the sweep above exists to catch, just one level up.

**Don't fold "what's realistically achievable" estimation into this script.** It reports live ADO state only. For sizing a quarter's backlog against actual measured capacity rather than optimism, hand off to the separate **capacity-burst-analysis** skill (if installed) — it measures sustained-effort bursts from session history and biases estimates toward the lower/median end of a real distribution rather than a best-case day.

## 6. Credential and access-control conventions

- Store API tokens/PATs as plain files outside the repo (e.g. `~/.ado_pat`), read via an env-var-first-then-file helper, never hardcoded or printed. Keep a short cross-project reference note (e.g. `~/PAT_USAGE.md`) documenting what each scoped token covers, so a new project doesn't have to rediscover which token does what.
- **Respect bulk-operation policy regardless of what a token's write scope technically allows.** If an acceptable-use policy (or just good judgment) treats bulk reads as fine but bulk *scripted* deletes/writes as not, don't write or offer to write a multi-item destructive script even if a write-scoped credential exists for some other purpose — route multi-item changes through the system's own native UI bulk-action flow, under interactive account permissions, not automation.
- A calendar feed or similar bearer-link credential (not a scoped API token) deserves *more* caution, not less — there's no way to scope it down further. Rotate it whenever its value gets written somewhere new (pasted into a chat, a script, a doc); rotation cuts off future access for holders of the old value but does nothing retroactively.
- Never write a live credential value into any tracked file, task index, or memory — only its storage location should ever be documented.

## Scaling to a new batch

1. Make a new dated subfolder (`raw/`, `extracted/`) if the project organizes by month/period.
2. Run step 1 for each new source file — parallel background agents work well for several large files, one per file, each writing its own `TASKS_<name>.md`.
3. Fold new findings into `MASTER_TASKS.md`, cross-referencing recurring project threads from prior batches.
4. Review the new `TASKS_<name>.md` files together, batch by batch, confirming/correcting each guess — same as every prior batch.
