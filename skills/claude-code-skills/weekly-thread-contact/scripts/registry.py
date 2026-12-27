#!/usr/bin/env python3
"""Read/write the cross-session "main weekly thread" registry.

No Claude tool can ask a session its own ListAgents-visible name or call
ListAgents/SendMessage from a subprocess -- those only exist at the
tool-calling layer. This script only owns the on-disk registry file; the
calling session is responsible for confirming the name with the user (once)
and for doing the actual ListAgents/SendMessage calls itself.
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

DEFAULT_REGISTRY_PATH = Path.home() / ".claude" / "weekly_thread_registry.json"


def load_registry(path):
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_registry(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def cmd_show(args):
    reg = load_registry(args.registry)
    if reg is None:
        print("No registration found.")
        return
    print(json.dumps(reg, indent=2))
    try:
        age = datetime.fromisoformat(reg["registered_at"])
        hours = (datetime.now() - age).total_seconds() / 3600
        print(f"\n(registered {hours:.1f} hours ago)")
    except Exception:
        pass


def cmd_register(args):
    data = {
        "name": args.name,
        "ref": args.ref,
        "project_root": args.project_root,
        "week_file": args.week_file,
        "registered_at": datetime.now().isoformat(timespec="seconds"),
        "note": args.note,
    }
    save_registry(args.registry, data)
    print(f"Registered '{args.name}' as the main weekly thread.")


def cmd_touch(args):
    reg = load_registry(args.registry)
    if reg is None:
        print("No existing registration to touch -- run 'register' first.", file=sys.stderr)
        sys.exit(1)
    reg["registered_at"] = datetime.now().isoformat(timespec="seconds")
    if args.week_file:
        reg["week_file"] = args.week_file
    save_registry(args.registry, reg)
    print(f"Refreshed registration for '{reg['name']}' (still the main weekly thread).")


def cmd_clear(args):
    if args.registry.exists():
        args.registry.unlink()
        print("Registration cleared.")
    else:
        print("No registration to clear.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY_PATH,
                    help="Path to the registry file (default: ~/.claude/weekly_thread_registry.json)")
    sub = p.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("show", help="Print the current registration, if any")
    sp.set_defaults(func=cmd_show)

    rp = sub.add_parser("register", help="Claim/overwrite the main-weekly-thread role")
    rp.add_argument("--name", required=True, help="Exact ListAgents-visible name for this session")
    rp.add_argument("--ref", default=None, help="Optional disambiguating [ref], only if ListAgents needed one")
    rp.add_argument("--project-root", required=True)
    rp.add_argument("--week-file", required=True)
    rp.add_argument("--note", default=None)
    rp.set_defaults(func=cmd_register)

    tp = sub.add_parser("touch", help="Refresh the timestamp on an existing registration without re-confirming the name")
    tp.add_argument("--week-file", default=None, help="Update the week-file path too, if it changed")
    tp.set_defaults(func=cmd_touch)

    cp = sub.add_parser("clear", help="Remove the registration entirely")
    cp.set_defaults(func=cmd_clear)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
