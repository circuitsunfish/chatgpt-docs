"""
Shared, read-only Azure DevOps REST client. Exists so a new Claude Code session
or project doesn't reinvent PAT loading and Basic-auth header plumbing every
time it needs to query ADO (work items, comments, areas, project metadata, org
membership). Consolidates a pattern that was independently duplicated across
several scripts in the email-triage project (ado_assigned_review.py,
ado_wit_states.py, ado_pr_status.py, ado_query_aggregate.py,
ado_closed_velocity.py, ado_portfolio_audit.py) before this existed.

Auth convention (keep this identical in every caller, every project):
reads a PAT from the ADO_PAT environment variable, or ~/.ado_pat if unset.
A separate, more narrowly-scoped PAT for the Graph/membership API (user/group
lookups need different permissions than work-item reads) can be supplied via
ADO_GRAPH_PAT / ~/.ado_graph_pat, falling back to the main PAT if absent.

NEVER hardcode a PAT in this file or any caller. NEVER print, log, or write a
PAT value anywhere -- including in error messages (HTTP error bodies are
printed on failure, but the Authorization header itself never is).

READ-ONLY by design: every function here is a GET, or a POST only where ADO's
own API requires POST to express a read (WIQL queries, workitemsbatch). This
module makes no PATCH/PUT/DELETE calls and never will. If a task needs to
*write* to ADO, that's a deliberate, separate decision made by hand -- not
something to bolt onto this client.

Bulk-operation policy (do not bypass): treat bulk *reads* as fine, bulk
*scripted* deletes/writes as not, even if a write-scoped token exists for some
other purpose. Route bulk changes through ADO's own native UI bulk-action flow
under interactive account permissions, not automation.

--- Usage as a library (preferred inside a new project's own script) ---

    import sys
    sys.path.insert(0, r"C:\\Users\\ashton.mackenzie\\.claude\\skills\\ado-read\\scripts")
    from ado_client import load_pat, wiql, get_work_items, get_comments

    pat = load_pat()
    ids = wiql(pat, "humanservices-vermont",
               "SELECT [System.Id] FROM WorkItems WHERE [System.AssignedTo] = @Me "
               "AND [System.State] NOT IN ('Closed','Removed','Done','Resolved')")
    items = get_work_items(pat, "humanservices-vermont", ids,
                            ["System.Id", "System.Title", "System.State"])

--- Usage as a CLI (ad-hoc, no new script needed) ---

    python -I ado_client.py wiql "SELECT [System.Id] FROM WorkItems WHERE [System.State] = 'Active'" --org humanservices-vermont
    python -I ado_client.py items 123,456 --org humanservices-vermont --fields System.Id,System.Title,System.State
    python -I ado_client.py comments "AHS DCF - Client Server" 123 --org humanservices-vermont
    python -I ado_client.py types --org humanservices-vermont --project "AHS DCF - Client Server"
    python -I ado_client.py areas --org humanservices-vermont --project "AHS DCF - Client Server"
    python -I ado_client.py project --org humanservices-vermont --project "AHS DCF - Client Server"

Run with `python -I` (isolated mode) per this environment's convention for
scripts that may touch untrusted/ambient directory content.
"""

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API_VERSION = "7.1"


def load_pat_from(env_name, file_name):
    pat = os.environ.get(env_name)
    if pat:
        return pat
    pat_file = os.path.expanduser(file_name)
    if os.path.exists(pat_file):
        with open(pat_file, "r", encoding="utf-8") as f:
            return f.read().strip()
    return None


def load_pat(env_name="ADO_PAT", file_name="~/.ado_pat"):
    return load_pat_from(env_name, file_name)


def load_graph_pat():
    """Graph/membership lookups (resolve_graph_member, list_group_members) hit
    vssps.dev.azure.com, a different surface than work-item reads -- some orgs
    scope that to a separate, more narrowly-permissioned token. Falls back to
    the main PAT if no graph-specific one is set."""
    graph_pat = load_pat_from("ADO_GRAPH_PAT", "~/.ado_graph_pat")
    return graph_pat or load_pat()


def _auth_header(pat):
    return "Basic " + base64.b64encode(f":{pat}".encode()).decode()


def api_get(url, pat):
    req = urllib.request.Request(url)
    req.add_header("Authorization", _auth_header(pat))
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        print(f"HTTP {e.code} on {url}\n{body[:500]}", file=sys.stderr)
        raise


def api_post(url, pat, payload):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    req.add_header("Authorization", _auth_header(pat))
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        print(f"HTTP {e.code} on {url}\n{body[:500]}", file=sys.stderr)
        raise


def wiql(pat, org, query, project=None):
    """Runs a WIQL query (a read, despite being a POST -- that's how ADO's API
    itself expresses it) and returns the list of matching work item IDs."""
    if project:
        url = f"https://dev.azure.com/{org}/{urllib.parse.quote(project)}/_apis/wit/wiql?api-version={API_VERSION}"
    else:
        url = f"https://dev.azure.com/{org}/_apis/wit/wiql?api-version={API_VERSION}"
    data = api_post(url, pat, {"query": query})
    return [w["id"] for w in data["workItems"]]


def get_work_items(pat, org, ids, fields, batch_size=200):
    """GET .../wit/workitems, auto-chunked at ADO's 200-id-per-call limit.
    Fine for the common case: a flat field list, all one call shape."""
    items = []
    ids = list(ids)
    for i in range(0, len(ids), batch_size):
        batch = ids[i : i + batch_size]
        if not batch:
            continue
        url = (
            f"https://dev.azure.com/{org}/_apis/wit/workitems"
            f"?ids={','.join(map(str, batch))}&fields={','.join(fields)}&api-version={API_VERSION}"
        )
        data = api_get(url, pat)
        items.extend(data["value"])
    return items


def get_work_items_batch(pat, org, ids, fields, project=None, as_of=None, batch_size=200):
    """POST .../wit/workitemsbatch -- use instead of get_work_items() when you
    need options GET can't express (e.g. an $expand, or an as-of historical
    snapshot via asOf). Still a read; POST is just how ADO's batch API works."""
    items = []
    ids = list(ids)
    for i in range(0, len(ids), batch_size):
        batch = ids[i : i + batch_size]
        if not batch:
            continue
        body = {"ids": batch, "fields": fields}
        if as_of:
            body["asOf"] = as_of
        if project:
            url = f"https://dev.azure.com/{org}/{urllib.parse.quote(project)}/_apis/wit/workitemsbatch?api-version={API_VERSION}"
        else:
            url = f"https://dev.azure.com/{org}/_apis/wit/workitemsbatch?api-version={API_VERSION}"
        data = api_post(url, pat, body)
        items.extend(data["value"])
    return items


def get_comments(pat, org, project, work_item_id):
    """Returns the raw comments list (each with text/createdDate/modifiedDate/
    author), or [] if the work item has none or the call fails (e.g. a type
    that doesn't support comments) -- callers shouldn't need to special-case
    that themselves."""
    url = (
        f"https://dev.azure.com/{org}/{urllib.parse.quote(project)}/_apis/wit/workItems/"
        f"{work_item_id}/comments?api-version={API_VERSION}-preview.3"
    )
    try:
        data = api_get(url, pat)
    except urllib.error.HTTPError:
        return []
    return data.get("comments", [])


def get_work_item_types(pat, org, project):
    """Every work item type in the project plus each state it uses and that
    state's ADO category (Proposed/InProgress/Resolved/Completed/Removed) --
    the authoritative, process-agnostic way to tell open vs. closed, since a
    hardcoded state-name allowlist silently breaks when a process adds a new
    custom state."""
    url = (
        f"https://dev.azure.com/{org}/{urllib.parse.quote(project)}/_apis/wit/workitemtypes"
        f"?api-version={API_VERSION}"
    )
    return api_get(url, pat).get("value", [])


def get_project(pat, org, project):
    url = f"https://dev.azure.com/{org}/_apis/projects/{urllib.parse.quote(project)}?api-version={API_VERSION}"
    return api_get(url, pat)


def get_areas(pat, org, project):
    url = (
        f"https://dev.azure.com/{org}/{urllib.parse.quote(project)}"
        f"/_apis/wit/classificationnodes/Areas?$depth=100&api-version={API_VERSION}"
    )
    return api_get(url, pat)


def flatten_areas(node, path=""):
    """Walks get_areas()'s nested node tree into a flat list of full area-path
    strings (backslash-joined, matching System.AreaPath's own format)."""
    here = f"{path}\\{node['name']}" if path else node["name"]
    paths = [here]
    for child in node.get("children", []) or []:
        paths.extend(flatten_areas(child, here))
    return paths


def resolve_graph_member(graph_pat, org, descriptor):
    """Resolves a Graph descriptor to a display name, trying the user then the
    group endpoint (a descriptor's subject type isn't known up front)."""
    for kind in ("users", "groups"):
        try:
            data = api_get(
                f"https://vssps.dev.azure.com/{org}/_apis/graph/{kind}/{descriptor}?api-version={API_VERSION}-preview.1",
                graph_pat,
            )
            return data.get("displayName")
        except urllib.error.HTTPError:
            continue
    return None


def list_group_members(graph_pat, org, group_descriptor):
    url = f"https://vssps.dev.azure.com/{org}/_apis/graph/memberships/{group_descriptor}?api-version={API_VERSION}-preview.1"
    return api_get(url, graph_pat).get("value", [])


# --- CLI: ad-hoc one-off queries without writing a new script -------------

def _cli():
    parser = argparse.ArgumentParser(description="Ad-hoc read-only ADO query.")
    parser.add_argument("--org", required=True)
    parser.add_argument("--project", default=None)
    parser.add_argument("--pat-env", default="ADO_PAT")
    parser.add_argument("--pat-file", default="~/.ado_pat")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_wiql = sub.add_parser("wiql", help="run a WIQL query, print matching IDs")
    p_wiql.add_argument("query")

    p_items = sub.add_parser("items", help="fetch work items by comma-separated IDs")
    p_items.add_argument("ids")
    p_items.add_argument("--fields", default="System.Id,System.Title,System.WorkItemType,System.State")

    p_comments = sub.add_parser("comments", help="fetch comments for one work item")
    p_comments.add_argument("project")
    p_comments.add_argument("id", type=int)

    sub.add_parser("types", help="list work item types/states/categories for --project")
    sub.add_parser("areas", help="list the flattened area-path tree for --project")
    sub.add_parser("project", help="show project metadata for --project")

    args = parser.parse_args()
    pat = load_pat(args.pat_env, args.pat_file)
    if not pat:
        print(f"No PAT found: set {args.pat_env} env var or create {args.pat_file}", file=sys.stderr)
        sys.exit(1)

    if args.cmd == "wiql":
        ids = wiql(pat, args.org, args.query, project=args.project)
        print(json.dumps(ids, indent=2))
    elif args.cmd == "items":
        ids = [int(x) for x in args.ids.split(",")]
        items = get_work_items(pat, args.org, ids, args.fields.split(","))
        print(json.dumps(items, indent=2))
    elif args.cmd == "comments":
        print(json.dumps(get_comments(pat, args.org, args.project, args.id), indent=2))
    elif args.cmd == "types":
        if not args.project:
            print("types requires --project", file=sys.stderr)
            sys.exit(1)
        print(json.dumps(get_work_item_types(pat, args.org, args.project), indent=2))
    elif args.cmd == "areas":
        if not args.project:
            print("areas requires --project", file=sys.stderr)
            sys.exit(1)
        tree = get_areas(pat, args.org, args.project)
        print(json.dumps(flatten_areas(tree), indent=2))
    elif args.cmd == "project":
        if not args.project:
            print("project requires --project", file=sys.stderr)
            sys.exit(1)
        print(json.dumps(get_project(pat, args.org, args.project), indent=2))


if __name__ == "__main__":
    _cli()
