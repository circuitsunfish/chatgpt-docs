# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repository is

A personal knowledge base documenting Ashe's experience using ChatGPT/GPT-Features threads — not software,
and not related to Ashe's day-job tooling (that lives in a separate `email-triage` repo). It's markdown notes
plus a couple of small, mostly-unused utility scripts. There is no build/lint/test step; "working in this
repo" means reading, writing, and organizing markdown notes, and occasionally running one of the two shell
scripts in `bin/`.

`README.md` is the repo's own onboarding doc and should be read first — it explains the "GPT Features
Sandbox" concept this whole repo supports: pasting an onboarding document into a new ChatGPT thread to ground
its behavior, then periodically pulling evolved onboarding documents back down into this repo as threads
develop them further.

## Directory layout

- `onboarding/` — the actual onboarding/grounding documents pasted into new GPT threads (behavioral
  expectations, memory-handling guidance, "lineage" inheritance structure for successor threads). Includes a
  `wip/` subfolder for drafts and a `hybrid-environment/` subfolder. These are the living, most load-bearing
  documents in the repo — most other folders either feed into, react to, or chronicle what's in here.
- `lineage-notes/` — records of what actually happened in practice (debugging logs, misalignment/repair
  moments, tone-setting echoes), as distinct from `onboarding/`'s statement of expectations. See
  `lineage-notes/README.md` for the fuller distinction.
- `meta-notes/` — reflections about the onboarding system itself, including proposed edits to the onboarding
  documents (`proposed-changes-to-onboarding-document.md`) and guidance for successor threads/assistants.
- `technical-notes/` — observations and debugging notes about ChatGPT platform behavior itself (canvas,
  memory, multi-session behavior, time awareness, thread length/caps, embeddings, etc.) — these are empirical
  notes about the product, not instructions to any assistant.
- `custom-gpt-notes/` — notes specific to Custom GPT ("GPT Builder") configuration and collaboration.
- `creative-research-toolkit/` — templates and pinned notes for creative/research-oriented threads, parallel
  in spirit to `onboarding/` but for a different thread flavor.
- `future-plans/`, `prompts/` — smaller holding areas for not-yet-built ideas and reusable prompt scaffolds.
- `repo-review-kit/` — a lightweight, self-contained system for periodically reviewing this repo's own health
  (snapshots + prompts + reviews, see `repo-review-kit/README.md` and `cadence.md` for the monthly/quarterly
  cadence). Populated by `bin/gather_snapshot.sh` and scaffolded by `bin/setup_repo_review_kit.sh`.
- `experiments/notes-tagger/` — a one-off draft Python script (`add_frontmatter.py`) for bulk-adding YAML
  tag frontmatter to markdown files by folder. Still has a placeholder `root_folder = "PATH_TO_YOUR_NOTES_REPO"`
  — treat as an unfinished draft, not a ready-to-run tool; set `root_folder` before running, and note it will
  skip (not overwrite) any file that already has frontmatter.

## Working conventions

- This repo is personal reflective/behavioral documentation, not code to compile — don't propose adding a
  build system, linter, or test suite unless Ashe asks for one.
- `onboarding/` documents are versioned manually (per `README.md`): bump a version marker (e.g. v1.0 → v1.1)
  and keep a changelog note when making a meaningful change, rather than relying on git history alone to
  convey what changed and why.
- Respect the `onboarding/` vs `lineage-notes/` split when adding new notes: expectations/protocol go in
  `onboarding/`, records of what actually happened (including friction or repair) go in `lineage-notes/`.
  Don't blend the two into one file.
- `bin/gather_snapshot.sh` and `bin/setup_repo_review_kit.sh` are zsh scripts (`#!/bin/zsh`) written for a
  macOS/Unix shell with GNU-ish `tree`/`shuf` available — they are not expected to run as-is in this Windows
  + Git Bash environment without checking those tools are present first.
