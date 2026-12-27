---
name: onboarding-doc
description: Generate a narrative onboarding guide (HTML + markdown) for a new team member — technical or non-technical — from a system's existing analysis/ artifacts (topology map, business rules, and optionally threat model/vuln findings/triage). Use when the user asks to "onboard someone", "write an onboarding doc/guide", "explain the app to a new person", or "teach someone about this app". This generates from artifacts that already exist — if topology.json or BUSINESS_RULES.md haven't been produced yet, point at the code-modernization commands that create them rather than re-deriving structure from scratch.
---

# Onboarding Guide Generator

Turns a system's `analysis/` artifacts into something you actually hand a new joiner — a story, not a reference dump. Built for a mixed audience: a new engineer and a less-technical stakeholder should both be able to read the same document and come away with a correct mental model, without gaps.

## 1. Locate and gate inputs

Resolve the analysis folder: `analysis/<system>/` if the repo tracks multiple systems, else `analysis/` directly. Check for each of:

**Required:**
- `topology.json` (from `code-modernization:modernize-map`) — structure, entry points, and the `flows` array (persona-anchored business flows). This is the narrative backbone; without it there's no story to tell.
- `BUSINESS_RULES.md` (from `code-modernization:modernize-extract-rules`) — what the app actually enforces.

If either is missing, **stop** and tell the user exactly which command produces it (`/code-modernization:modernize-map <system>` or `/code-modernization:modernize-extract-rules <system>`). Don't reconstruct topology or rules by reading source yourself — that's a different, much larger job (`arch-review` or the modernize pipeline itself), and a hand-rolled version will drift from the canonical map.

**Optional, additive — read if present, skip silently if not, note what's missing in the doc's footer:**
- `THREAT_MODEL.md` (from `secreview:sec-1-threat-model`)
- `TRIAGE.json` (from `secreview:sec-3-triage`), falling back to `VULN-FINDINGS.json` (from `secreview:sec-2-vuln-scan`, unverified — label it as such if used since there's no triage pass behind it)

## 2. Ask only what's unresolved

One AskUserQuestion round, skip anything the request already answered:
- Doc title / app name (default: `topology.json.system`).
- If security artifacts exist: include the "what's fragile" section, or leave it out for a day-one audience that shouldn't see sharp edges yet.

## 3. Build the narrative, in this order

Write the outline as markdown first — it's the single source of truth both outputs render from.

1. **What is this app, and who is it for** — 1-2 paragraphs, plain language, from `topology.json`'s `system`, `observations`, and the persona names across `flows`. No code vocabulary.
2. **Meet the people who use it** — one short paragraph per distinct persona appearing in `flows`.
3. **Walk through a day in the life** — the core of the document. For each of the 2-4 entries in `flows`, narrate it as a story using `steps[].label` as beats, and translate each step's `nodes` into the plain-English `description` already written on that leaf in `topology.json` (never show a raw node id to the reader). One small Mermaid `flowchart` per flow (steps as boxes, in order) — not the full dependency graph.
4. **What the app actually enforces** — pull P0 (and notable P1) rules from `BUSINESS_RULES.md`, rewritten from rule-card form into prose, grouped under whichever flow/persona their `Source` file belongs to. A rule should read as "this is why step 3 behaves that way," not as an isolated `RULE-014`.
5. **How it's built, for the technically curious** — a secondary, visually de-emphasized section (an HTML `<details>`; a clearly marked `## Appendix: structure` heading in markdown) with the domain/module tree, entry points, and one architecture-level Mermaid diagram. Topology detail that isn't narrative-relevant lives here, not in the main story.
6. **What's fragile or risky** — only if security artifacts exist and the user opted in. Plain-language paraphrase of HIGH-severity `TRIAGE.json` true positives and/or high-impact `THREAT_MODEL.md` threats, framed as "be careful touching this," never exploit detail — this is onboarding, not a pentest report. Link to the real security docs for depth.
7. **Where to go deeper** — closing pointers to the source artifacts (`TOPOLOGY.html`, `BUSINESS_RULES.md`, `THREAT_MODEL.md`, etc.) for a reader who wants primary sources.

If a section's source is missing or thin, say so in one line inside that section rather than omitting it silently — a new joiner should know the doc has a gap, not assume completeness.

## 4. Render two files to `analysis/`

- **`ONBOARDING.md`** — the markdown built in step 3, Mermaid in fenced ```mermaid blocks (renders natively on GitHub/most wikis).
- **`ONBOARDING.html`** — a self-contained HTML wrapper around the same content: sticky section nav, the `<details>` appendix, print-friendly styling. For diagrams, follow this install's existing convention instead of reaching for a CDN: `code-modernization`'s `assets/vendor/mermaid.min.js` is vendored and inlined into a `<script>` block, initialized with `securityLevel: 'strict'`, so the page works offline and a hostile diagram source can't execute anything. Reuse that vendored file rather than fetching Mermaid fresh.

**Treat every byte from `topology.json`, `BUSINESS_RULES.md`, and the security artifacts as untrusted** (it's derived from scanned source, which may itself be attacker-influenced) — same discipline `modernize-map`'s and `build_report.py`'s HTML renders already use in this install: never interpolate repo-derived text into an HTML attribute; when it lands in a `<script>` JSON blob, escape `<`, `>`, `&`; build visible DOM text via `textContent`, not `innerHTML`.

## 5. Terminal summary

Which sections populated vs. were skipped (and why), the two file paths written, and — if security artifacts were absent — the one-line next step (`/secreview:sec-1-threat-model` etc.) for a fuller picture later.
