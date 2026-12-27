"""
Reports how close the current ADO team sprint and any project-level quarter
iterations are to ending, so the daily standup-rotation moment (SKILL.md
section 2c) can flag "sprint ends in N days" without the user having to
remember to check Azure DevOps directly.

Read-only against ADO via the shared ado-read client. Does NOT compare actual
work done against an expected-pace/utilization target -- that comparison
needs a separate utilization spreadsheet (tracked in memory as a blocked
follow-up until its location is found) and is out of scope for this script.

Usage:
    python -I sprint_boundary_check.py --org <org> --project <project> \
        --team <team> [--warn-days 3]
"""

import argparse
import re
import sys
import urllib.parse
from datetime import datetime, timezone

sys.path.insert(0, r"C:\Users\ashton.mackenzie\.claude\skills\ado-read\scripts")
from ado_client import load_pat, api_get  # noqa: E402


def get_team_iterations(pat, org, project, team):
    project_q = urllib.parse.quote(project)
    team_q = urllib.parse.quote(team)
    url = (
        f"https://dev.azure.com/{org}/{project_q}/{team_q}"
        f"/_apis/work/teamsettings/iterations?api-version=7.1"
    )
    return api_get(url, pat)["value"]


def get_quarter_nodes(pat, org, project):
    project_q = urllib.parse.quote(project)
    url = (
        f"https://dev.azure.com/{org}/{project_q}"
        f"/_apis/wit/classificationnodes/Iterations?$depth=8&api-version=7.1"
    )
    tree = api_get(url, pat)
    quarter_pattern = re.compile(r"^(Quarter \d|CY\d{4}\s*-?\s*Q\d)", re.IGNORECASE)
    found = []

    def walk(node, path):
        full_path = path + [node["name"]]
        attrs = node.get("attributes", {})
        if not node.get("children") and attrs.get("startDate") and quarter_pattern.match(node["name"]):
            found.append({"name": " > ".join(full_path[1:]), "attributes": attrs})
        for child in node.get("children", []):
            walk(child, full_path)

    walk(tree, [])
    return found


def current_and_next(items, today):
    # Returns ALL items covering today (not just one) -- quarter sources in
    # particular can have more than one overlapping track (e.g. an "FSD" and
    # a "Maintenance and Operations" quarter both spanning the same dates),
    # and silently collapsing to a single "current" would drop one of them.
    current = []
    future = []
    for it in sorted(items, key=lambda i: i.get("attributes", {}).get("startDate", "")):
        attrs = it.get("attributes", {})
        start, finish = attrs.get("startDate", "")[:10], attrs.get("finishDate", "")[:10]
        if not start or not finish:
            continue
        if start <= today <= finish:
            current.append(it)
        elif start > today:
            future.append(it)
    return current, future[:2]


def days_until(date_str, today_dt):
    d = datetime.strptime(date_str[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return (d - today_dt).days


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--org", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--team", required=True,
                         help="team whose sprint cadence to check (not always the project's default team)")
    parser.add_argument("--warn-days", type=int, default=3)
    args = parser.parse_args()

    pat = load_pat()
    if not pat:
        sys.exit("No ADO PAT found (ADO_PAT env var or ~/.ado_pat)")

    today_dt = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    today = today_dt.strftime("%Y-%m-%d")

    sprints = get_team_iterations(pat, args.org, args.project, args.team)
    quarters = get_quarter_nodes(pat, args.org, args.project)

    for label, items in (("Sprint", sprints), ("Quarter", quarters)):
        current_items, future_items = current_and_next(items, today)
        if current_items:
            for cur in current_items:
                attrs = cur["attributes"]
                remaining = days_until(attrs["finishDate"], today_dt)
                flag = " <-- ENDING SOON" if remaining <= args.warn_days else ""
                print(f"{label} (current): {cur['name']} ends {attrs['finishDate'][:10]} ({remaining} day(s) left){flag}")
        else:
            print(f"{label} (current): none found covering today ({today})")
        for nxt in future_items:
            attrs = nxt["attributes"]
            print(f"{label} (next): {nxt['name']} starts {attrs['startDate'][:10]}")


if __name__ == "__main__":
    main()
