"""
Pulls every open (non-Closed/Removed/Done/Resolved) ADO work item assigned to
the PAT's own identity, org-wide, and checks each one's comment recency against
a business-day threshold.

Auth: reads a PAT from the ADO_PAT environment variable or ~/.ado_pat (never
hardcode the token or print it). Override the env var / file name with
--pat-env / --pat-file if a project uses a differently-scoped PAT.

Capacity-tag recommendations (the "should this be Q1/Q4/obsolete" column) are
driven entirely by an optional external --config JSON file, NOT by anything
hardcoded in this script. That's deliberate: which specific work items have an
individually-discussed recommendation, which area paths look obsolete because
of some one-time event (a migration, a reorg), and which IDs are misclassified
by the keyword scan are all point-in-time facts that go stale. Keeping them in
a project-local config file means each project edits its own current state
instead of this script silently re-asserting a frozen snapshot forever. See
ado_review_config.example.json alongside this script for the schema.

For turning this review into a quarterly capacity estimate (not just a list of
stale items), see the separate capacity-burst-analysis skill/method -- this
script only reports ADO state, it does not estimate what's realistically
achievable against actual measured capacity.

Usage:
    python -I ado_assigned_review.py --root <project_dir> [--config FILE]
                                      [--threshold-days N] [--today YYYY-MM-DD]
                                      [--org ORG] [--pat-env VAR] [--pat-file FILE]
"""

import argparse
import base64
import io
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

# Substring match against title+tags (lowercased) -- not a tags-only check,
# since some genuinely accessibility-related items don't carry an
# "Accessibility" tag in ADO at all. --config can extend this list.
DEFAULT_ACCESSIBILITY_KEYWORDS = [
    "accessib",
    "screen reader",
    "screen-reader",
    "contrast",
    "wcag",
    "aria",
    "landmark",
    "nvda",
    "keyboard navigat",
    "alt text",
    "focus order",
    "tab order",
]

CAPACITY_TAG_RE = re.compile(r"\bQ([1-4])\s*-?\s*CY\s*(\d{2})\b", re.IGNORECASE)


def load_config(path):
    """Project-local overrides. Every key is optional; an absent config (or a
    missing file) just means no overrides -- the script still runs, it simply
    reports actual tags/keyword classification with no recommendations layered
    on top.

    Schema (see ado_review_config.example.json):
    {
      "org": "my-ado-org",
      "excluded_id_ranges": [[98927, 99038]],
      "excluded_label": "FSDNet NVDA-audit Tasks",
      "excluded_detail_file": "FSDNET_AUDIT.md",
      "excluded_summary_note": "free-text note appended under the excluded count",
      "extra_accessibility_keywords": ["..."],
      "misclassified_accessibility_ids": [89086, 89157],
      "individual_recommendations": {
        "96303": {"tag": "Q1", "reason": "stuck in PR review 14+ business days"}
      },
      "obsolete_rules": [
        {"area_path": "Some Project", "item_type": null, "reason": "superseded by completed migration"},
        {"area_path": null, "item_type": "Test Case", "area_label": "FSDNet", "reason": "abandoned Test Plan #93038"}
      ]
    }
    """
    if not path or not Path(path).exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def area_label(area_path):
    """Leaf segment of an area path, for a short section heading."""
    return area_path.split("\\")[-1] if area_path else "(no area path)"


def is_accessibility(title, tags, keywords):
    text = f"{title or ''} {tags or ''}".lower()
    return any(kw in text for kw in keywords)


def actual_capacity_tag(tags):
    """Return 'Q4CY26'/'Q1CY27'-style string if the item is already tagged, else None."""
    if not tags:
        return None
    m = CAPACITY_TAG_RE.search(tags)
    if not m:
        return None
    return f"Q{m.group(1)}CY{m.group(2)}"


def recommended_tag(item_id, is_access, area_path, item_type, config):
    """Returns ('Q4'|'Q1'|'OBSOLETE'|None, reason), driven entirely by --config."""
    individual = config.get("individual_recommendations", {})
    rec = individual.get(str(item_id))
    if rec:
        return rec["tag"], rec.get("reason", "individually discussed")

    for rule in config.get("obsolete_rules", []):
        if rule.get("area_path") and rule["area_path"] != area_path:
            continue
        if rule.get("area_label") and rule["area_label"] != area_label(area_path):
            continue
        if rule.get("item_type") and rule["item_type"] != item_type:
            continue
        if is_access and not rule.get("applies_to_accessibility", False):
            continue
        return "OBSOLETE", rule.get("reason", "flagged obsolete by project config")

    misclassified = set(config.get("misclassified_accessibility_ids", []))
    if is_access or item_id in misclassified:
        return config.get("accessibility_default_tag", "Q1"), config.get(
            "accessibility_default_reason", "accessibility remediation"
        )
    return None, None


def capacity_tag_column(tags, item_id, is_access, area_path, item_type, config):
    actual = actual_capacity_tag(tags)
    if actual:
        return actual
    rec, reason = recommended_tag(item_id, is_access, area_path, item_type, config)
    if rec == "OBSOLETE":
        return f"Not tagged — recommend: flag as obsolete, don't tag ({reason})"
    if rec:
        year_guess = "26" if rec == "Q4" else "27"
        return f"Not tagged — recommend {rec}CY{year_guess} ({reason})"
    return "Not tagged"


def load_pat_from(env_name, file_name):
    import os

    pat = os.environ.get(env_name)
    if pat:
        return pat
    pat_file = os.path.expanduser(file_name)
    if os.path.exists(pat_file):
        with open(pat_file, "r", encoding="utf-8") as f:
            return f.read().strip()
    return None


def api_get(url, pat):
    req = urllib.request.Request(url)
    auth = base64.b64encode(f":{pat}".encode()).decode()
    req.add_header("Authorization", f"Basic {auth}")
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
    auth = base64.b64encode(f":{pat}".encode()).decode()
    req.add_header("Authorization", f"Basic {auth}")
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode())


def business_days_between(start: date, end: date) -> int:
    """Count Mon-Fri days strictly between start and end (exclusive of start)."""
    if end <= start:
        return 0
    count = 0
    current = start + timedelta(days=1)
    while current <= end:
        if current.weekday() < 5:
            count += 1
        current += timedelta(days=1)
    return count


def fetch_assigned_ids(org, pat):
    wiql = {
        "query": (
            "SELECT [System.Id] FROM WorkItems "
            "WHERE [System.AssignedTo] = @Me "
            "AND [System.State] NOT IN ('Closed','Removed','Done','Resolved') "
            "ORDER BY [System.ChangedDate] DESC"
        )
    }
    url = f"https://dev.azure.com/{org}/_apis/wit/wiql?api-version=7.1"
    data = api_post(url, pat, wiql)
    return [w["id"] for w in data["workItems"]]


def fetch_items(org, pat, ids, fields):
    items = []
    for i in range(0, len(ids), 200):
        batch = ids[i : i + 200]
        if not batch:
            continue
        url = (
            f"https://dev.azure.com/{org}/_apis/wit/workitems"
            f"?ids={','.join(map(str, batch))}&fields={','.join(fields)}&api-version=7.1"
        )
        data = api_get(url, pat)
        items.extend(data["value"])
    return items


def fetch_last_comment_date(org, pat, project, work_item_id):
    project_quoted = urllib.parse.quote(project)
    url = (
        f"https://dev.azure.com/{org}/{project_quoted}/_apis/wit/workItems/"
        f"{work_item_id}/comments?api-version=7.1-preview.3"
    )
    try:
        data = api_get(url, pat)
    except urllib.error.HTTPError:
        return None
    comments = data.get("comments", [])
    if not comments:
        return None
    # Use the latest of createdDate/modifiedDate across all comments -- an
    # edit to an old comment is still a sign of recent attention, not just a
    # brand-new comment.
    latest = None
    for c in comments:
        for key in ("createdDate", "modifiedDate"):
            ts = c.get(key)
            if not ts:
                continue
            d = datetime.fromisoformat(ts.replace("Z", "+00:00")).date()
            if latest is None or d > latest:
                latest = d
    return latest


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=str, default=".", help="where to write ADO_ASSIGNED_REVIEW_<date>.md (default: cwd)")
    parser.add_argument("--config", type=str, default=None, help="path to a project-local overrides JSON file (see schema in this file's docstring)")
    parser.add_argument("--threshold-days", type=int, default=5)
    parser.add_argument("--today", type=str, default=None)
    parser.add_argument("--org", type=str, default=None, help="ADO org name; overrides config's \"org\" key")
    parser.add_argument("--pat-env", type=str, default="ADO_PAT")
    parser.add_argument("--pat-file", type=str, default="~/.ado_pat")
    args = parser.parse_args()

    today = date.fromisoformat(args.today) if args.today else date.today()
    root = Path(args.root).resolve()
    config = load_config(args.config)
    org = args.org or config.get("org")
    if not org:
        print("error: no ADO org given -- pass --org or set \"org\" in --config", file=sys.stderr)
        sys.exit(1)

    keywords = DEFAULT_ACCESSIBILITY_KEYWORDS + config.get("extra_accessibility_keywords", [])
    misclassified = set(config.get("misclassified_accessibility_ids", []))

    excluded_ranges = [range(lo, hi + 1) for lo, hi in config.get("excluded_id_ranges", [])]
    excluded_label = config.get("excluded_label", "Excluded items")
    excluded_detail_file = config.get("excluded_detail_file")

    pat = load_pat_from(args.pat_env, args.pat_file)
    if not pat:
        print(f"No ADO PAT found ({args.pat_env} env var or {args.pat_file})", file=sys.stderr)
        sys.exit(1)

    def in_excluded_range(item_id):
        return any(item_id in r for r in excluded_ranges)

    all_ids = fetch_assigned_ids(org, pat)
    excluded_ids = [i for i in all_ids if in_excluded_range(i)]
    other_ids = [i for i in all_ids if not in_excluded_range(i)]

    fields = [
        "System.Id",
        "System.Title",
        "System.WorkItemType",
        "System.State",
        "System.AreaPath",
        "System.TeamProject",
        "System.ChangedDate",
        "System.CreatedDate",
        "System.Tags",
    ]
    items = fetch_items(org, pat, other_ids, fields)

    # Cheap (no per-item comment fetch) pass over whatever's excluded, just to
    # report actual-tag status in aggregate -- these stay out of the per-item
    # table by design (that detail is expected to live in its own project file).
    excluded_items = fetch_items(org, pat, excluded_ids, ["System.Id", "System.Tags"])
    excluded_tag_counts = Counter(
        actual_capacity_tag(it["fields"].get("System.Tags")) or "Not tagged"
        for it in excluded_items
    )

    rows = []
    for idx, item in enumerate(items):
        f = item["fields"]
        last_comment = fetch_last_comment_date(org, pat, f["System.TeamProject"], item["id"])
        changed = datetime.fromisoformat(
            f["System.ChangedDate"].replace("Z", "+00:00")
        ).date()
        reference_date = last_comment or changed
        elapsed = business_days_between(reference_date, today)
        commented_recently = elapsed <= args.threshold_days
        title = f.get("System.Title")
        tags = f.get("System.Tags")
        accessibility = is_accessibility(title, tags, keywords) or item["id"] in misclassified
        rows.append(
            {
                "id": item["id"],
                "title": title,
                "tags": tags,
                "type": f.get("System.WorkItemType"),
                "state": f.get("System.State"),
                "area_path": f.get("System.AreaPath"),
                "project": f.get("System.TeamProject"),
                "last_comment": last_comment.isoformat() if last_comment else None,
                "changed_date": changed.isoformat(),
                "elapsed_business_days": elapsed,
                "commented_recently": commented_recently,
                "accessibility": accessibility,
                "is_tagged": actual_capacity_tag(tags) is not None,
                "capacity_tag": capacity_tag_column(
                    tags, item["id"], accessibility,
                    f.get("System.AreaPath"), f.get("System.WorkItemType"), config,
                ),
            }
        )
        if (idx + 1) % 20 == 0:
            print(f"...checked {idx + 1}/{len(items)}", file=sys.stderr)

    rows.sort(key=lambda r: (not r["commented_recently"], -r["elapsed_business_days"]))

    def write_table(out, group_rows):
        out.write(
            "| ID | Type | Title | State | Last comment | Last changed | Business days since | Commented recently? | Capacity tag |\n"
        )
        out.write("|---|---|---|---|---|---|---|---|---|\n")
        for r in group_rows:
            flag = "✅ yes" if r["commented_recently"] else "⚠️ NO"
            out.write(
                f"| [{r['id']}](https://dev.azure.com/{org}/{r['project'].replace(' ', '%20')}/_workitems/edit/{r['id']}) "
                f"| {r['type']} | {r['title']} | {r['state']} | "
                f"{r['last_comment'] or '(none)'} | {r['changed_date']} | "
                f"{r['elapsed_business_days']} | {flag} | {r['capacity_tag']} |\n"
            )
        out.write("\n")

    def write_grouped_section(out, heading, group_rows, suffix):
        if not group_rows:
            return
        out.write(f"## {heading}\n\n")
        by_area = {}
        for r in group_rows:
            by_area.setdefault(r["area_path"], []).append(r)
        for area_path in sorted(by_area, key=area_label):
            area_rows = by_area[area_path]
            out.write(f"### {area_label(area_path)} — {suffix} ({len(area_rows)})\n\n")
            out.write(f"*Full area path: `{area_path}`*\n\n")
            write_table(out, area_rows)

    out_path = root / f"ADO_ASSIGNED_REVIEW_{today.isoformat()}.md"
    with open(out_path, "w", encoding="utf-8") as out:
        out.write(f"# ADO assigned-items review — {today.isoformat()}\n\n")
        out.write(
            "Every open (non-Closed/Removed/Done/Resolved) work item assigned to the "
            "PAT holder, org-wide, queried live via ADO WIQL. Grouped by area path, "
            "non-accessibility-related items first (so a quick skim surfaces general "
            "work before any accessibility-audit backlog).\n\n"
        )
        if excluded_ids:
            note = f" {config['excluded_summary_note']}" if config.get("excluded_summary_note") else ""
            detail_ref = f" tracked in detail in `{excluded_detail_file}`," if excluded_detail_file else ""
            out.write(
                f"**{excluded_label}:** {len(excluded_ids)} open,{detail_ref} excluded from the "
                "comment-recency check below and not listed item-by-item here. "
                "Capacity-tag status: "
                + ", ".join(f"{k} ({v})" for k, v in excluded_tag_counts.items())
                + f".{note}\n\n"
            )
        by_project = Counter(r["project"] for r in rows)
        by_type = Counter(r["type"] for r in rows)
        out.write(
            f"**{len(rows)} other open items**, by project: "
            + ", ".join(f"{k} ({v})" for k, v in by_project.items())
            + f". By type: "
            + ", ".join(f"{k} ({v})" for k, v in by_type.items())
            + ".\n\n"
        )
        stale_count = sum(1 for r in rows if not r["commented_recently"])
        out.write(
            f"**{stale_count} of {len(rows)} have NOT been commented on in the last "
            f"{args.threshold_days} business days** (within each area-path table below, "
            "these are listed first, since those are the ones most likely to need an "
            "actual look rather than just appearing on this list).\n\n"
        )

        non_access = [r for r in rows if not r["accessibility"]]
        access = [r for r in rows if r["accessibility"]]
        out.write(
            f"**{len(non_access)} non-accessibility-related, {len(access)} "
            "accessibility-related** (classified by a keyword match against title/tags, "
            "not a tags-only check, since some accessibility items don't carry an "
            "explicit tag -- see --config's extra_accessibility_keywords / "
            "misclassified_accessibility_ids to tune this).\n\n"
        )
        out.write(
            "**Capacity tag column:** shows the item's actual ADO tag if it already "
            "carries a `Q4CY26`/`Q1CY27`-style tag; otherwise `Not tagged`, or "
            "`Not tagged — recommend <tag> (<reason>)` where --config supplies a "
            "recommendation. **Nothing here is written to ADO** -- this script is "
            "read-only by design. For sizing a recommendation against actual measured "
            "capacity rather than guesswork, see the capacity-burst-analysis skill.\n\n"
        )

        tagged = [r for r in rows if r["is_tagged"]]
        untagged = [r for r in rows if not r["is_tagged"]]
        out.write(
            f"**Tagged vs. untagged: {len(tagged)} already carry a real Q-tag** (these "
            f"are things to work sooner — kept under their normal headings up top), "
            f"**{len(untagged)} don't** (genuine backlog — moved to their own 'untagged' "
            "headings at the bottom).\n\n"
        )

        tagged_non_access = [r for r in tagged if not r["accessibility"]]
        tagged_access = [r for r in tagged if r["accessibility"]]
        write_grouped_section(out, "Non-accessibility-related", tagged_non_access, "items")
        write_grouped_section(out, "Accessibility-related", tagged_access, "accessibility")

        out.write("## Untagged backlog\n\n")
        out.write(
            "Everything below has no actual Q-tag yet — not things to work on sooner, "
            "just the remaining backlog. Same area-path grouping as above, same "
            "recommendation logic in the Capacity tag column.\n\n"
        )
        untagged_non_access = [r for r in untagged if not r["accessibility"]]
        untagged_access = [r for r in untagged if r["accessibility"]]
        write_grouped_section(out, "Non-accessibility-related, untagged", untagged_non_access, "items, untagged")
        write_grouped_section(out, "Accessibility-related, untagged", untagged_access, "accessibility, untagged")

    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
