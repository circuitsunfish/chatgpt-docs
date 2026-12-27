---
name: ado-read
description: Read-only Azure DevOps (ADO) access via a Personal Access Token (PAT) — a shared auth/query library so a new Claude Code session doesn't reinvent PAT loading, Basic-auth headers, and WIQL/work-item/comment queries from scratch each time. Use whenever a task needs to query ADO work items, comments, areas, project metadata, or org membership — "pull my ADO items", "query work items", "what's assigned to me", "check ADO state", "read from Azure DevOps" — in any project, not just one that already has its own ADO scripts.
---

# ADO read access

A single canonical place for the PAT-auth pattern that kept getting reinvented
slightly differently across sessions/projects. If you're about to write `import
base64`, a `load_pat()` helper, and a `urllib.request` Basic-auth call for an
ADO query — stop, this already exists. Use it instead of writing a new copy.

## Why this exists

Before this skill, the same ~15-line PAT-loading-and-Basic-auth block was
independently duplicated across six different scripts in one project alone
(`ado_assigned_review.py`, `ado_wit_states.py`, `ado_pr_status.py`,
`ado_query_aggregate.py`, `ado_closed_velocity.py`, `ado_portfolio_audit.py`).
Each copy was a chance to drift — a slightly different env-var name, a missed
error-body truncation, an accidentally-printed token. One library, one place to
get it right.

## Auth convention — keep this identical everywhere

- A PAT is read from the `ADO_PAT` environment variable, or `~/.ado_pat` if
  unset. Never hardcode a PAT in a script. Never print, log, or write a PAT
  value anywhere, including in error output — only the HTTP error *body* gets
  printed on failure, never the Authorization header.
- The Graph/membership API (`vssps.dev.azure.com` — resolving a descriptor to a
  display name, listing group members) is a different permission surface than
  work-item reads. If a project uses a separately-scoped token for it, set
  `ADO_GRAPH_PAT` / `~/.ado_graph_pat`; otherwise it falls back to the main PAT.
- Every PAT this skill touches should be **read-only scoped** in ADO itself,
  not just read-only by convention in the code. Scope it at token creation.

## Using it

**From a new project's own script** (preferred — keeps the project's script
focused on its own logic, not auth plumbing):

```python
import sys
sys.path.insert(0, r"C:\Users\ashton.mackenzie\.claude\skills\ado-read\scripts")
from ado_client import load_pat, wiql, get_work_items, get_comments

pat = load_pat()
if not pat:
    sys.exit("No ADO PAT found (ADO_PAT env var or ~/.ado_pat)")

ids = wiql(pat, "humanservices-vermont",
           "SELECT [System.Id] FROM WorkItems WHERE [System.AssignedTo] = @Me "
           "AND [System.State] NOT IN ('Closed','Removed','Done','Resolved')")
items = get_work_items(pat, "humanservices-vermont", ids,
                        ["System.Id", "System.Title", "System.State"])
```

**Ad hoc, no new script needed** — for a one-off question in a session that
doesn't already have an ADO script:

```
python -I C:\Users\ashton.mackenzie\.claude\skills\ado-read\scripts\ado_client.py wiql \
  "SELECT [System.Id] FROM WorkItems WHERE [System.State] = 'Active'" --org humanservices-vermont

python -I C:\Users\ashton.mackenzie\.claude\skills\ado-read\scripts\ado_client.py items 123,456 \
  --org humanservices-vermont --fields System.Id,System.Title,System.State

python -I C:\Users\ashton.mackenzie\.claude\skills\ado-read\scripts\ado_client.py comments \
  "AHS DCF - Client Server" 123 --org humanservices-vermont

python -I C:\Users\ashton.mackenzie\.claude\skills\ado-read\scripts\ado_client.py types \
  --org humanservices-vermont --project "AHS DCF - Client Server"
```

Run with `python -I` (isolated mode) — this environment's standing convention,
so a planted same-named module elsewhere on `sys.path`/cwd can't get imported
by accident.

## What's in `ado_client.py`

| Function | Covers |
|---|---|
| `load_pat()` / `load_pat_from()` | env-var-then-file PAT loading |
| `load_graph_pat()` | same, for the separately-scoped Graph token |
| `api_get()` / `api_post()` | raw calls with the Basic-auth header wired in, error body printed (never the token) on failure |
| `wiql()` | run a WIQL query, get back matching work item IDs |
| `get_work_items()` | fetch by ID list, auto-chunked at ADO's 200-id limit (GET) |
| `get_work_items_batch()` | same, via `workitemsbatch` (POST) — use when you need `$expand` or an `asOf` historical snapshot that GET can't express |
| `get_comments()` | a work item's comment history |
| `get_work_item_types()` | every type/state/category in a project — the process-agnostic way to tell open vs. closed, since a hardcoded state-name list silently breaks when a process adds a new state |
| `get_project()` | project metadata |
| `get_areas()` / `flatten_areas()` | the area-path tree, flattened to full path strings |
| `resolve_graph_member()` / `list_group_members()` | descriptor-to-name and group-membership lookups |

Anything not listed (e.g. git repos/PRs, build pipelines) isn't wrapped yet —
call `api_get()`/`api_post()` directly with the right `_apis/...` URL (see
[Azure DevOps REST API docs](https://learn.microsoft.com/en-us/rest/api/azure/devops/)),
the same auth plumbing still applies. If a pattern gets reused a third time,
fold it into this file rather than copying it again.

## Read-only by design — do not extend this into a write client

This module makes no PATCH/PUT/DELETE calls, and that's deliberate, not an
oversight to "fix" later. If a task needs to *write* to ADO:

- That's a separate, explicit decision each time — not something to bolt onto
  this shared client, since a write added here would silently become available
  to every project that imports it.
- **Bulk reads are fine; bulk *scripted* writes/deletes are not**, even where a
  write-scoped token exists for some other purpose. Route multi-item changes
  through ADO's own native UI bulk-action flow under interactive account
  permissions, not automation — this holds regardless of what a token's write
  scope technically allows.
- A single, deliberate write the user has explicitly asked for (e.g. applying
  one tag by hand through the UI after this skill helped identify which item
  needs it) is a different situation from a scripted bulk operation — the
  concern here is automation at scale, not "never touch ADO."

## Migrating an existing project's duplicated auth code (optional)

Existing scripts that predate this skill (e.g. in the `email-triage` project)
don't need to be rewritten just because this now exists — don't go patch them
proactively. But if you're already touching one of them for an unrelated
reason, swapping its local `load_pat()`/`api_get()`/`api_post()` copy for an
import from here is a reasonable small cleanup, not scope creep — confirm with
the user first since it touches a file outside this skill.
