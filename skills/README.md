# Skills — for showing a home companion AI what's been working

Ashe asked for this folder after seeing real success running a structured triage system at work (the
`email-triage` project) and wanting the same for personal life, with a different, home-based AI companion.
There are two subfolders here, and they serve different purposes — read this before assuming either one is
directly usable on its own.

## `playbook/` — start here

`playbook/life-triage-method.md` is the actually portable part: a plain-language write-up of the *method*
that makes the work project succeed — one current-state task index, an asymmetric "flag as open when
unsure" default, a scheduled staleness sweep instead of relying on memory, and a few supporting habits
(credential hygiene, watching for export-scope gaps, naming a "supertask" explicitly). None of it depends
on Claude Code, ADO, or any specific tool — any AI (or a person with a notebook) can follow it. This is the
piece worth actually handing to a home companion AI.

## `claude-code-skills/` — raw reference copies, inert outside Claude Code

These are direct copies of Ashe's own custom-built Claude Code skills (`~/.claude/skills/` on this
machine), kept here for reference and to show the shape of what got built, **not because they'll run
anywhere else.** A Claude Code "skill" is a packaged set of instructions plus scripts that only function
inside the Claude Code CLI, with access to this machine's filesystem, installed tools (Python, PowerShell),
and — for several of these — a live Azure DevOps connection tied to Ashe's work account. Outside that
environment, a `SKILL.md` file is just text; the scripts won't execute against a different AI's own tooling
without real adaptation work.

What's here, and roughly what each does:

- **`ado-read/`** — shared read-only Azure DevOps query library (work items, comments, project metadata).
- **`ahs-sql-standards-review/`** — reviews SQL scripts against a specific state-agency standards document.
  (The actual standards PDF was intentionally left out of this copy — internal government reference
  material, not something that needs to travel into a personal-life folder.)
- **`capacity-burst-analysis/`** — measures sustained-effort patterns from session transcripts, originally
  built to support TBI-recovery workload pacing. Probably the single most directly relevant one to a
  personal-life use case, since it's already about personal capacity, not work output.
- **`email-triage/`** — the source project this whole playbook is generalized from.
- **`onboarding-doc/`** — generates narrative onboarding guides for new team members from codebase analysis.
- **`outlook-calendar-export/`** — pulls Outlook calendar data via COM automation.
- **`timesheet-reconcile/`** — turns a calendar export into a reconciled timesheet, with an independent
  arithmetic check before submission.
- **`vt-data-profiling/`** — profiles and generates privacy-safe synthetic replacements for raw datasets.
- **`weekly-planning/`** — generates and maintains a weekly plan file, with a staleness sweep and a rotating
  standup-prep section.
- **`weekly-thread-contact/`** — lets one Claude Code session register itself as the "main" weekly-planning
  thread so other sessions can report back to it.

A few of these (the ADO-dependent and state-agency ones especially) are entirely work-specific and won't
translate to a home context at all. They're included anyway because the ask was to show the full shape of
what's been built, not a pre-filtered subset — but `capacity-burst-analysis/` and the general pattern behind
`weekly-planning/`'s staleness sweep are the ones most worth actually pointing a companion AI at.

## A note on what's not here

Nothing in either folder contains a live credential, token, or PAT value — every script references *where*
a credential lives (an environment variable or a file path outside this repo), never the value itself, by
the same discipline documented in the work project's `RUNBOOK.md`. If you ever adapt one of these scripts
for real use elsewhere, keep that discipline: reference the credential's location, never paste the value
into a tracked file.
