---
name: vt-data-profiling
description: Profile a raw dataset (tabular or spatial, sensitive or not) and produce a narrative profile.md plus a profile_stats.json of raw numbers, then use that profile to generate a realistic, privacy-safe synthetic replacement dataset (via column-type/PII classification, joint-structure-preserving resampling, and utility/privacy validation). Use whenever a new or updated dataset needs characterizing before cleaning, joining, or analysis, or whenever the goal is a synthetic/de-identified stand-in for a real dataset. Triggers include "profile this dataset", "profile [folder]", "characterize this data", "data profile", "is this data sensitive", "generate synthetic data", "make a fake/de-identified version of this dataset", or dropping a new raw file into a data-wrangling workspace.
---

# VT Data Profiling

Produce an honest, narrative characterization of a raw dataset — not just a
dump of summary statistics — and use it as the foundation for a realistic
synthetic replacement dataset when one is wanted. The bar is: could someone
who has never opened the file make correct decisions about how to clean,
join, or analyze it after reading `profile.md` alone? And if the data is
sensitive: could someone with only the *logs of this conversation*
reconstruct or re-identify anything about a real individual? Both bars must
be met — profiling and synthetic generation are two phases of one skill, not
separate tools, because a synthetic dataset is only as trustworthy as the
profiling and PII classification that fed it.

## 0. Mandatory gate — ask before touching data

Do not assume anything about format or sensitivity from the filename,
directory name, or "it came from an open-data portal." Open-data portals
publish individual-level PII too (e.g. voter files, assessor records). Ask
explicitly, every time:

**A. Is this spatial data?**
Check the file extension first (`.geojson`, `.shp`, `.gpkg`, `.kml` → spatial;
`.csv`, `.xlsx`, `.json`, `.parquet` → probably tabular). If it's tabular but
has columns that look geographic (lat/lon, address, town/county boundaries
implied), ask the user whether it should be treated as spatial. Only import
`geopandas`/`shapely` once spatial is confirmed — don't pull spatial
dependencies for a plain tabular file, and don't assume every dataset in this
workspace is a Vermont GIS layer.

**B. Is this dataset sensitive?**
Ask directly: does this contain information about identifiable individuals
(names, addresses, DOB, SSN, health/financial/case data, etc.), even
indirectly? If the user is unsure or doesn't answer, **default to treating it
as sensitive** — the cost of over-protecting public infrastructure data is
low; the cost of exposing PII is not. This answer selects one of two flows
below and does not change for the rest of the session without the user
re-confirming.

## Flow A — Non-sensitive data

Sample viewing is fine. Read the metadata file (if any) first, load the data,
and spot-check with `.head()`, targeted filters, or direct file reads as
needed to sanity-check column meanings and catch encoding/format issues.
Proceed through §2–10 below normally, using direct inspection wherever it's
faster than writing a script for a one-off check.

## Flow B — Sensitive data

The model may **never view individual raw values** — not via `.head()`
output, not via a Read of the raw file, not via a script's printed sample,
not via a Bash/PowerShell command that echoes cell contents, not buried in an
error message. Permitted without restriction: column names, dtypes, row/column
counts, the metadata file, and aggregate statistics that pass the self-check
below.

**Self-check — apply before emitting any number, table, or example derived
from the data:** *"Would this let someone with only the logs of this
conversation reconstruct, narrow down, or re-identify an individual record?"*
If yes, suppress, generalize, bin, or drop it before it reaches you or the
user. Concrete rules:

- Never print sample rows, individual cells, or matched regex substrings —
  only counts, rates, and percentages.
- Never report exact min/max of a potentially identifying numeric field (age,
  income, an exact date) — use percentiles or wide bins instead, and still
  suppress any bin with a very small count.
- Any group/category count under a small-cell threshold (default k=11 — ask
  the user if they have a stricter policy) must be suppressed or folded into
  "other," never reported exactly.
- **Suppression must be complementary, not just primary.** Suppressing one
  small cell while still reporting the row/column total and every other cell
  makes the suppressed value trivially recoverable by subtraction (the total
  minus every visible cell yields it exactly). This applies to any suppressed
  bin/cell — small-cell category counts, a suppressed min/max bin (§6),
  anything in a contingency table (§12.2). Whenever a cell or bin is
  suppressed, also suppress at least one additional cell (conventionally the
  next-smallest) or withhold the row/column total, so the missing value can't
  be reconstructed arithmetically from what's shown.
- Treat exact coordinates or addresses tied to a private individual or
  property the same as any direct identifier — only aggregate/binned
  geography (e.g. county-level counts) may be reported. Public infrastructure
  geometry (road centerlines, town boundaries) is not personal data and is
  exempt from this rule — but ask if a spatial dataset's ownership is
  ambiguous (e.g. parcel points could be either).
- The same self-check applies to outbound web searches, not just numbers you
  report — see §3.
- **Track cumulative disclosure across the session, not just per release.**
  Each aggregate individually passes the self-check, but profiling plus
  synthetic generation can produce dozens of separate "vetted" releases
  (percentile sets, a correlation matrix, several contingency tables,
  per-category percentiles in §12.2) about overlapping slices of the same
  data in one session — and the combination can narrow things down further
  than any single release would. Use `log.txt` (below) as the running record
  of this instead of relying on memory; once a slice has had 3+ overlapping
  releases logged against it, treat the next one about that slice as
  higher-risk and prefer a coarser bin or ask the user before releasing it.
  This is a mitigation, not a solved problem — flag it as a known limitation
  to the user for any dataset where re-identification risk is a real
  concern, rather than treating per-release vetting as sufficient on its own.
- When a judgment call is borderline, don't publish it — ask the user first.

**Mechanically**, this means: write a script that loads the data, computes
only vetted aggregates, and writes them to `profile_stats.json` — then read
*that JSON back*, never the source file. The script runs the arithmetic; you
only ever see its filtered output. Column-type/PII classification (§9) is
exactly the tool that makes this workable without ever looking at real
values.

**Every Flow B release gets logged.** Append one line to
`[dataset-dir]/log.txt` for every piece of data-derived information that
reaches the model or the user — every aggregate read back from a script,
every number that lands in `profile.md`, every classification result, every
synthetic-generation aggregate (correlation matrix, contingency table,
fan-out distribution). Log it *as* it's released, not retroactively at the
end, so the log can't miss something because the session ended early or got
compacted. Each line should record: timestamp, what was released (the
artifact/statistic name), and enough of a description to judge overlap with
prior entries (e.g. which columns/slice it covers). `log.txt` is append-only
— never truncate or rewrite it, including across repeat profiling runs of
the same dataset (see §11's differencing-risk note, which this log is also
evidence for). See `references/audit_log.py` for a drop-in `log_release()`
helper the other reference scripts call into.

## 1. Read the metadata first (both flows)

Look for a paired metadata file (FGDC HTML export, `metadata.md`, data
dictionary, etc.) next to the raw data and read it before anything else. It
documents field meanings, coverage, and provenance that aren't obvious from
the raw file, and prevents misreading a column (e.g. treating a bare name
field as a unique identifier). Note source, extract date, and any stated
caveats (e.g. "subset only", "location only, not service availability") for
the final write-up.

## 2. Interview the user about domain knowledge

Profiling numbers can't tell you everything a data owner already knows, and
guessing wastes work or produces a wrong caveat. Ask the user what they know
about the dataset. This can happen at either point below — pick whichever
fits, and it's fine to do both (a quick round up front, then a follow-up
after something specific turns up):

- **Before profiling**, if the user is available and likely to know the
  shape of the data — cheaper to ask up front than to reverse-engineer.
- **After an initial pass** (once §5's core profile or §7's fragmentation
  check surfaces something), if it's faster to ask about a concrete finding
  than to ask generically (e.g. "column X is 40% null and looks like a
  foreign key — is that expected, or a known extraction bug?").

Skipping this step entirely is not fine even if the user seems in a hurry —
a one-round question set is cheap and prevents misreading the data.

Useful questions, adapt to the dataset at hand:

- What does this dataset represent, and what is a row?
- Are there known quirks — a deprecated field, a batch of bad rows from a
  known ETL issue, a sentinel value that means null (e.g. `-999`, `9999`)?
- Is there a grouping/join key already known that shouldn't be
  reverse-engineered from scratch (relevant to §8's name-clustering)?
- For sensitive data: what's the actual sensitivity classification, and is
  there an org policy on the small-cell suppression threshold (§Flow B uses
  k=11 by default), retention, or who's allowed to see even aggregates?
- What's the eventual use of this profile — does preserving a specific joint
  relationship between columns matter (scopes §12.2), or is this just a
  rough characterization?
- Is a synthetic dataset or a specific downstream system already anticipated
  — if so, its expected schema/typing should shape how columns are described
  in the output now, not just at generation time.

Fold answers directly into `profile.md` as attributed context (e.g. "per the
data owner, ...") rather than only into your own working notes — that's
exactly the kind of thing a future reader needs and can't get from the raw
file alone.

## 3. Ask about supplementary web research

Ask the user whether web search/fetch is allowed for this task: source
agency documentation not included locally, known issues/errata pages, schema
docs for the system the data came from, or general domain background that
would sharpen the profile or the synthetic-generation plan. Default to
asking, not assuming either way — note the answer alongside the flow
decision from §0, since it doesn't change mid-task without the user
revisiting it.

**The sensitivity flow from §0 constrains what a search may *contain*, not
just what profile.md may contain:**

- **Flow A (non-sensitive)**: a query may reference the dataset's own
  content (a specific code value, a category name, an unusual value) if that
  would improve results — nothing in the data needs protecting.
- **Flow B (sensitive)**: a search query is an egress channel exactly like
  any other output, so it must pass the same self-check as everything else
  in Flow B (§Flow B) — never build a query from a real value, a rare
  category, an exact count, or anything drawn from the data itself, even if
  it would obviously improve search relevance. Only search using information
  that was known independently of looking at the data: the source
  organization's name, the dataset's public title, its column names (if
  those aren't themselves sensitive), a system name mentioned in metadata, or
  a general domain term. If a query would only make sense by having seen a
  specific value from the data, don't run it — ask the user for that context
  instead, or do without it.

Note in `profile.md`'s provenance section whether web research was used and
for what — a claim sourced from an external page should be attributed, not
blended in as if it came from the data itself.

## 4. Dependencies and loading

**Always run profiling/generation scripts inside a virtual environment —
never install packages into a global/system Python.** Check for an existing
`.venv` (or repo-documented equivalent — see below) first; if none exists,
create one before installing anything (e.g. `python -m venv .venv`, or the
platform/launcher-appropriate equivalent) and invoke it explicitly (its
`python`/`pip` path) rather than relying on shell activation state, which
doesn't necessarily persist between tool calls. This applies regardless of
flow or format — it's about not polluting global site-packages, not about
data sensitivity.

Install/import only what the confirmed format needs, into that venv:

- Tabular: `pandas` (+ `pyarrow` for parquet). Check for a BOM
  (`encoding="utf-8-sig"`) and confirm delimiter/quoting before trusting a
  naive `pd.read_csv`.
- Spatial: `geopandas` + `shapely`, on top of pandas. Check the CRS on load —
  if geographic (lon/lat, e.g. EPSG:4326), reproject to an equal-area or
  equal-distance projected CRS before computing length/area (e.g. EPSG:6350
  NAD83 CONUS Albers for Vermont-scale work). Never compute length/area in
  degrees.
- Large files: don't load fully into context regardless of flow — use
  pandas/geopandas/DuckDB and only surface aggregates. In Flow B this is a
  hard requirement, not a performance nicety.
- Follow whatever repo convention already exists for venvs/script invocation
  (check for a CLAUDE.md at the repo root) rather than assuming one — e.g. if
  the repo already documents a `.venv` location and launcher convention, use
  that instead of creating a second, competing environment.

## 5. Core profile (both flows, subject to §Flow B rules)

- Row/feature count; column list with dtypes; geometry type counts if
  spatial (a nontrivial multipart share is itself a data-quality signal, see
  §7).
- Null/blank counts per column — cross-check against metadata claims.
- Duplicate checks: duplicate ID/key values, exact duplicate rows or
  geometries.
- Bounding box/extent for spatial data, checked against expected coverage.

## 6. Distribution profile

For any natural numeric measure (length, area, a value column): min, p05,
p25, median, mean, p75, p95, max, std — call out skew explicitly rather than
just tabulating numbers, and flag extreme-tail outliers with concrete counts.
**In Flow B**, replace exact min/max with a wide top/bottom percentile band
if the field could be identifying, and suppress any percentile bucket with a
small underlying count — and apply complementary suppression (§Flow B) when
doing so: if the total N and every other bucket are still shown, a single
suppressed bucket is recoverable by subtraction, so suppress an additional
bucket or withhold the total alongside it.

## 7. Fragmentation / multipart check (spatial line or polygon data)

Compute multipart feature share and average parts-per-feature. Identify the
most fragmented named groups (grouped by category field, filtered to a
minimum count) by value-per-segment — low values indicate choppy source
digitization more often than a real-world signal; state which is more likely
for the top offenders.

## 8. Name-based grouping caveat (spatial or categorical data)

If a descriptive name/category field is **not** a unique identifier, assume
it collapses multiple physically distinct real-world features into one
group:

1. Produce the naive name-grouped table, labeled explicitly as provisional.
2. State plainly why it's misleading (e.g. it measures name popularity, not
   any single real-world feature).
3. Re-derive a spatially honest version: buffer each feature by a gap
   threshold and union the buffers so nearby same-named features merge and
   distant ones split (`references/spatial_clustering_template.py`).
4. Name the gap threshold as a deliberate judgment call and justify it against
   the fragmentation check in §7.
5. Report total distinct clusters, average clusters-per-name, which names
   split most (artifact vs. real signal), and a corrected top-N ranking.
6. State the corrected ranking's own caveats (over/under-merge risk).

Skip this section if the grouping field is already a real unique identifier.
**In Flow B**, cluster centroids may only be reported if the underlying
features are public/non-personal (see §Flow B geography rule) — otherwise
report cluster counts and sizes only, no coordinates.

## 9. Column-type / PII classification (both flows — required before any synthetic-data work)

Purpose: identify which columns represent names, addresses, emails, phone
numbers, SSNs/national IDs, dates of birth, or other quasi-identifiers — both
so Flow B knows what needs extra protection, and so a synthetic replacement
dataset can eventually be generated without ever needing the real values
again.

- Run `references/pii_detection.py`'s `classify_columns()` against the
  loaded dataframe. It combines:
  - **Column-name heuristics** (fast path): keyword match against the column
    name itself (`ssn`, `dob`, `email`, `phone`, `address`, `name`, `zip`,
    `lat`/`lon`, a vehicle/plate field, an IP or URL field, etc.).
  - **Value-pattern heuristics**: regex match rate per column against common
    PII shapes (email, phone, SSN, ZIP, street address, date-like, IPv4/MAC,
    VIN, URL), run inside the script — never surfaced as matched substrings.
  - **Numeric-value heuristics**: plausible-range checks on numeric columns
    (age-like 0–120, year-like, ZIP-like, lat/lon-by-range, currency-like) —
    weak signals, not proof; corroborate with the name-hint before treating
    a numeric-hint match as confident.
  - **Free-text detection**: flags columns likely to be narrative text
    (long, multi-word) as `is_freetext`.
- The function returns, per column: dtype, cardinality, null %, name-hint
  type, regex-hint type, match-rate, numeric-hint, and the freetext flag —
  **never the matched values themselves, in either flow**. Treat that
  suppression as a default, not a Flow-B-only behavior, since a
  classification report is exactly the kind of artifact that ends up pasted
  somewhere later.
- Use the result to annotate `profile.md`'s column list with a likely PII
  classification and confidence, and to decide (with the user) which columns
  need Faker-style synthetic substitutes vs. which can be distribution-sampled
  directly (see §11).

**Known limitation — free text can't be mechanically cleared.** Regex/
numeric heuristics only catch *structured* PII shapes. A `notes`/`comments`/
`description` column that happens to mention a real name, address, or
diagnosis in a sentence will not match any pattern and will not be caught.
Treat any column flagged `is_freetext` as PII-risk **by default** in Flow B
— no aggregate derived from its content (word frequency, extracted entities,
anything), only structural stats like length or null-rate — unless the user
explicitly confirms it's safe (e.g. a free-text field that's actually a
controlled-vocabulary note with no individual-level content).

**Known limitation — per-column classification misses joint (quasi-identifier)
risk.** A column can classify as "not PII" and still combine with others to
re-identify someone — age, town, and gender are each unremarkable alone but
often unique together. Before releasing any joint statistic that combines
several lower-risk columns (a correlation matrix or contingency table,
§12.2), run `references/quasi_identifier_risk.py` on the candidate column
combination: it reports only the *distribution* of resulting group sizes
(min size, share of rows in groups below k=11) — never which value
combination is small, or its members. If a meaningful share of rows sit in
groups below the threshold, coarsen a column (wider age bands, town →
county) or ask the user before releasing the joint statistic.

## 10. Data quality notes (closing section, both flows)

Summarize in prose: null/duplicate findings, outliers worth a manual look
(with counts, subject to Flow B suppression), missing attributes that limit
current analysis (name what companion dataset would resolve it), and any
source-metadata scope caveats.

## 11. Outputs

- `[dataset-dir]/profile.md` — narrative write-up per §1–10, opening with
  source file name, metadata link, generation method (script path, CRS if
  spatial), and **an explicit statement of which flow (A/B) was used, whether
  web research was permitted, and why** — this is load-bearing context for
  anyone reading the file later.
- `[dataset-dir]/profile_stats.json` — every computed (and already-vetted, if
  Flow B) number.
- `[dataset-dir]/column_classification.json` — the §9 output.
- If name-clustering (§8) was done: `profile_stats_clustered.json` +
  `corridors.csv`/`clusters.csv`.
- **If Flow B was used: `[dataset-dir]/log.txt`** — the append-only audit
  trail from §Flow B of every data-derived release made during the session.
  Required whenever Flow B is used, not optional bookkeeping — it's what the
  cumulative-disclosure check and the differencing-risk note below actually
  rely on, and it's the record a reviewer would need to audit what crossed
  the raw-data boundary after the fact.
- Save the profiling script itself (repo convention permitting) rather than
  deleting it — in Flow B it is the only record of how a vetted aggregate was
  derived from data no one will look at directly again.
- **If Flow B was used, these files are safe-to-read but not necessarily
  safe-to-publish-anywhere.** Each number individually passed the
  self-check, but the file as a whole (`log.txt` especially, since it's a
  complete inventory of every release) is exactly the kind of aggregate
  collection the cumulative-disclosure note in §Flow B warns about. Treat
  `profile_stats.json`, `column_classification.json`, and `log.txt` with the
  same access controls as other sensitive-adjacent artifacts (e.g. don't
  commit them to a public repo alongside an otherwise-open-data project)
  unless the user says otherwise.
- **Re-profiling a previously-profiled sensitive dataset** (e.g. "profile
  the Q3 update") introduces a differencing risk: comparing the new
  `profile_stats.json` to an earlier one can reveal exactly which records
  changed, which is itself a disclosure even though neither snapshot alone
  violates the self-check. If a prior profile of the same or a related
  dataset exists, say so to the user before computing deltas between the
  two, and treat the delta itself as needing the same self-check as any
  other release.

## 12. Synthetic data generation

Ask the user whether they want a synthetic dataset generated now or just the
profile — this is a distinct deliverable, not an automatic last step. When
they do, treat it as its own multi-stage task, not a one-shot script.

Also ask **how many synthetic rows they want**, rather than defaulting
silently. Don't just assume "match the real row count" — a smaller sample
is often enough for testing a pipeline, while a downstream load-test or
demo might want more rows than the real dataset has. This choice can also
interact with §12.4's privacy check: a synthetic row count much larger than
the real dataset, drawn from a coarse aggregate (few percentile bins, a
short frequency table), increases the odds of generating a row that
collides with or sits suspiciously close to a real one purely by
resampling repetition — flag that tradeoff to the user if they ask for a
row count far above the real count.

### 12.1 What "realistic" means here

A synthetic dataset earns the word "realistic" along three axes, and a
generator that only nails the first is not done:

1. **Marginals** — each column's own distribution/frequency shape matches
   (already covered by §5–6's percentiles and frequency tables).
2. **Joint structure** — relationships *between* columns match. Independent
   per-column resampling (draw column A, draw column B, ignore that they
   were correlated in reality) destroys this and produces a dataset that
   looks right one column at a time but falls apart under any real analysis
   (e.g. town and zip code no longer agree; age and income are no longer
   correlated; a "start date" can land after an "end date"). This is the
   most commonly skipped step — don't skip it.
3. **Referential/logical integrity** — IDs are unique where the real data's
   were, foreign-key-style references still resolve, dates stay in valid
   order and range, categorical combinations that are logically impossible
   in the real world don't appear in the synthetic one.

### 12.2 Preserving joint structure without touching real rows

The generating script still only ever reads real data to compute *aggregate*
relationship statistics (never raw rows back to the model) — the same
constraint as §Flow B, applied one level deeper.

**Minimum-n gate, in Flow B**: a full correlation matrix or contingency
table is not automatically safe just because it's an "aggregate" — with
small n (roughly under 50 rows, fewer for a wide table) a correlation matrix
plus the marginals can narrow individual values substantially, especially
with few columns involved. Below that floor, treat correlation/contingency
statistics with the same small-cell suppression scrutiny as any other
small-cell aggregate (§Flow B) rather than releasing them as a matter of
course — coarsen (fewer categories/bins), suppress low-support cells
(applying complementary suppression, §Flow B), or ask the user before
computing them at all. Also run `references/quasi_identifier_risk.py` (§9)
on the specific column combination first — a correlation matrix or
contingency table is exactly the kind of joint statistic that check gates.

- **Numeric-numeric correlation**: compute the real correlation (or rank
  correlation) matrix as a vetted aggregate, then generate correlated draws
  via a Gaussian/rank copula seeded with that matrix and marginals from
  §12.3's percentile resampling, instead of drawing each numeric column
  independently.
- **Categorical-categorical association**: compute a joint frequency
  (contingency) table for column pairs/groups known to co-vary (e.g.
  town × zip, category × subcategory), apply the same small-cell suppression
  as any other aggregate (§Flow B), and sample *combinations* from that joint
  table rather than sampling each column separately from its own marginal.
- **Numeric-categorical association**: compute per-category percentile
  stats (e.g. income percentiles *within* each job-category group, not just
  overall) and resample within-group, so group-conditional shape survives.
- Decide which pairs matter based on what the data will be used for — you
  don't need every pairwise relationship preserved, but say explicitly in
  `profile.md`/the handoff notes which relationships were preserved and which
  were dropped to independent sampling, so downstream users don't assume
  fidelity that isn't there.

### 12.3 Column-family generation rules

- **PII-classified columns** (§9): generate fresh via `Faker`, matched to the
  classified type. These share no values with the real data at all — this is
  the one column family where "resembles the aggregate" is the wrong goal;
  the goal is "structurally the same shape of value, zero relationship to
  any real person." Set `Faker`'s locale/provider to match the real data's
  geography (e.g. a Vermont town/zip provider list) rather than defaulting to
  generic `en_US`, or the synthetic addresses will look obviously wrong.
- **Numeric columns**: resample from percentile/histogram bins (§12.2), not
  a parametric fit to exact real values, unless a named distribution was
  deliberately fit and its parameters are themselves the vetted aggregate.
- **Categorical columns**: resample from the (suppressed) frequency or joint
  table.
- **Date/time columns**: generate within the real range (as a vetted
  min/max *if* the range itself isn't identifying — otherwise use a wide
  bin), and enforce ordering constraints across related date columns
  (start ≤ end) at generation time, not as a post-hoc filter that silently
  shrinks the dataset.
- **ID/key columns**: regenerate as fresh synthetic IDs (sequential or
  random per the real ID's apparent format) — never carry a real ID value
  into the synthetic set, even though IDs are rarely PII, since a
  reappearing real ID is the easiest possible way to accidentally link a
  synthetic row back to a real one.
- Any column with no generator yet should fail loudly (see
  `synthetic_data_template.py`'s `WARNING` fallback) rather than silently
  emitting nulls or a plausible-looking fabrication with no basis.

### 12.4 Validate before handing off

Treat the first generated file as a draft, not a deliverable, until it clears
both checks below. Both run as scripts that may read the real data
internally; only their aggregate verdicts may be surfaced.

- **Utility check** — does the synthetic data actually preserve what §12.1
  claims? Compare synthetic vs. real (a) marginal summary stats per column,
  (b) the correlation/contingency structure from §12.2, and report deltas.
  Large deltas mean the generator needs adjustment, not that the check should
  be dropped.
- **Privacy/leakage check** — could any synthetic record be mistaken for, or
  used to re-derive, a real one? At minimum: confirm zero exact-duplicate
  rows between synthetic and real; for a stronger check, compute each
  synthetic record's nearest-neighbor distance to the real dataset (in a
  normalized numeric + encoded-categorical space) and flag any suspiciously
  close pairs for regeneration. Only the pass/fail counts and distance
  summary may be reported — never which real record a synthetic one was
  close to.
- See `references/synthetic_validation.py` for both checks. Iterate on the
  generator until utility deltas are acceptable *and* no privacy flags
  remain — these two goals are in tension, and closing the gap on one by
  brute-force copying real structure tends to open the other back up, so
  re-run both checks after every change, not just the one you were fixing.

### 12.5 Handoff

Ship the synthetic file alongside a short note (in `profile.md` or a
`synthetic_data_notes.md`): generation method per column family, which joint
relationships were preserved vs. independently sampled, and the validation
results from §12.4, so downstream users know exactly what fidelity they're
getting and don't over-trust it.

See `references/synthetic_data_template.py` for the generation template and
`references/synthetic_validation.py` for the validation template.

## 13. Multi-table / relational datasets

When the profiling target is actually multiple related tables (a parent
"cases" table and a child "case_events" table, or any PK/FK-structured
export), run §1–§12 per table, then add the steps below for what's specific
to relational structure: keys, fan-out, and cross-table correlation.

### 13.1 Map the schema first

- Identify primary keys and foreign keys per table from metadata/schema docs
  (§1, §3) or by asking the user (§2) — not by inferring joins from data
  content. In Flow B, inferring a join by matching real values across tables
  is exactly the kind of raw-value inspection that's disallowed.
- Note each relationship's cardinality (1:1, 1:many, many:many) and compute
  the fan-out distribution (children-per-parent) as a vetted aggregate —
  percentiles/histogram, same treatment as any other numeric distribution in
  §6.

### 13.2 Keys: fresh synthetic IDs, no real-to-synthetic linkage

- Per §12.3, regenerate every table's key columns as fresh synthetic IDs —
  never carry a real ID forward.
- Do **not** build a real-ID-to-synthetic-ID crosswalk, and do not try to
  reproduce "this specific real parent had exactly N children" on any
  specific synthetic parent. That level of per-record precision is exactly
  the over-identifying detail Flow B rules out elsewhere — a rare real
  fan-out count (one parent with 40 children when most have 2–3) could
  itself be identifying if it lines up with other known facts about that
  parent.
- Instead, generate each synthetic parent's child count independently by
  sampling from the aggregate fan-out distribution from §13.1. The synthetic
  dataset's overall fan-out shape matches; no individual synthetic parent is
  tied to any individual real parent's actual count.

### 13.3 Generate parent tables before children

- Generate each parent table fully first (§12.1–12.3), including its fresh
  synthetic IDs.
- For each synthetic parent row, draw a child count from the fan-out
  distribution (§13.2) and generate that many synthetic child rows
  referencing that parent's synthetic ID.
- For many-to-many relationships (join tables): treat the join table like
  the categorical-joint case in §12.2 — build a contingency-style aggregate
  of which parent-side entities co-occur, and sample combinations from it,
  rather than pairing parents and children independently.

### 13.4 Preserve cross-table correlation

Same principle as §12.2, extended one level: if a child attribute is known to
correlate with a parent attribute (e.g. event severity in a child table
correlates with case type in the parent), compute that as a conditional
aggregate — the child attribute's distribution *given* the parent attribute
— and sample the child conditioned on its already-generated synthetic
parent's attribute value, instead of sampling child columns independently of
which parent they'll attach to.

### 13.5 Extend validation across tables

In addition to the per-table checks in §12.4:

- **Referential integrity**: every synthetic FK resolves to an existing
  synthetic PK in the parent table; per-parent child counts roughly match
  the real fan-out distribution from §13.1.
- **Cross-table privacy check**: a synthetic (parent, child) combination that
  exactly matches a real (parent, child) combination is a leak even when
  neither row alone would trip a single-table near-duplicate check. Extend
  `synthetic_validation.py`'s duplicate/nearest-neighbor check to a joined
  view (parent columns concatenated with child columns, per relationship) so
  cross-table combinations get checked too, not just individual tables.

See `references/relational_synthetic_template.py` for a worked two-table
(one-to-many) skeleton implementing §13.2–13.4.

## Writing style for profile.md

- Lead with headline numbers, then go section by section through §5–10.
- State interpretations, not just numbers, and flag likely artifacts vs. real
  signal.
- Put a caveat immediately next to the number it qualifies, not after.
- Name follow-up work that would resolve an open question but hasn't been
  done, instead of leaving it implicit.
- Attribute domain knowledge from §2 and any web research from §3 explicitly
  (e.g. "per the data owner", "per [source]'s documentation") so a future
  reader can tell profiler-derived facts from owner-supplied or externally
  sourced ones.
- If Flow B was used, the write-up itself is a deliverable that will be read
  by people other than you — apply the same re-identification self-check to
  your own prose, not just to the numbers you compute.
