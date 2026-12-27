"""
Reconcile an Outlook calendar CSV export (Event Name, Start/End Date/Time,
Task Profile ID / billing-code tag column) into a per-day, per-code hour
breakdown ready for timesheet entry.

This reads the CSV directly and does the aggregation itself -- it does not
rely on anyone hand-transcribing resolved segments, which is the failure
mode that produces real arithmetic errors in a manual pass (a reviewer at
one site caught errors in 5 of 10 days in a single pay period before this
script existed). The independent, programmatic arithmetic check is the
point of this tool, not an optional nicety.

Org-specific details (valid billing codes, which codes count as leave, the
default/generic code to fall back to, which recurring calendar events are
always excluded, the standard workday length) are NOT hardcoded here -- they
come from a JSON config file (see config.example.json) so this script can be
copied to a different employer/timesheet system without editing Python.

Rules encoded here (see SKILL.md for the human-readable version):
  - Always-excluded event names (from config, e.g. 'Lunch', an out-of-hours
    self-block) are never counted as work or leave.
  - Any event whose name starts with "Canceled:" is excluded entirely (it
    didn't happen).
  - A Task Profile ID / tag containing a configured leave-code token is
    LEAVE, not work. Leave blocks take absolute priority over anything else
    overlapping them (if an appointment happens during a work block, that
    time is leave).
  - Duplicate rows (same event name + exact same start/end) are deduplicated
    -- counted once, not once per duplicate row (handles the "sorry for the
    second invite" double-invite artifacts seen in real exports).
  - For genuine overlaps between two DIFFERENT non-leave events: an event
    with an explicit, specific billing code (anything other than a bare/
    blank tag) wins over a vague/blank one for the overlapping minutes.
  - CONTAINMENT CASE (not a conflict): if a shorter event's entire span
    falls inside a longer event's span (e.g. a 15-minute standup inside a
    2-hour task block), the shorter one is treated as a genuine interruption
    -- it wins for its own window, and the longer block keeps the rest of
    its time uninterrupted. This is the dominant real-world pattern (daily
    standups nested inside bigger work blocks) and is not flagged.
  - GENUINE CONFLICT (flagged, not resolved automatically): when two
    DIFFERENT specifically-coded events overlap WITHOUT one fully
    containing the other (partial overlap, or equal/near-equal spans),
    this script does NOT silently guess -- it prints a CONFLICT warning
    for manual review rather than picking one.
  - A tag string is parsed for its billing code by matching against the
    code list loaded from config (plus a generic numeric/word-token
    pattern as a fallback for codes not yet in the list). A tag with no
    recognizable code, or a blank tag, is treated as GENERIC and falls
    back to the config's default code.
  - Manual day-level overrides/truncations (e.g. "actually left at 3:45 PM
    on this day, later calendar blocks were planned but not real") are
    applied as an explicit, separate, printed list via CLI flags -- never
    silently baked into the parsing logic, so they stay auditable.

Usage:
  python -I timesheet_reconcile.py <csv_path> <start MM/DD/YYYY> <end MM/DD/YYYY> \\
      [--config path/to/config.json] \\
      [--truncate MM/DD/YYYY=HH:MM] \\
      [--override MM/DD/YYYY=HH:MM-HH:MM=CODE]

If --config is omitted, looks for timesheet_config.json in the current
directory, then falls back to permissive built-in defaults (see
load_config() below) with a warning printed to stderr.
"""
import csv
import json
import re
import sys
from datetime import datetime, timedelta

# ---------------------------------------------------------------------------
# Config loading -- everything org-specific lives here, not in the logic below
# ---------------------------------------------------------------------------

DEFAULT_CONFIG = {
    "valid_codes_file": None,
    "leave_codes": [],
    "default_code": "GENERIC",
    "always_excluded_event_names": ["Lunch"],
    "standard_workday_hours": 8.0,
    "standard_lunch_hours": 1.0,
    "billing_increment_minutes": 15,
    "code_token_pattern": None,
}


def load_config(path):
    """Load a JSON config, filling in any missing keys from DEFAULT_CONFIG.
    A missing/unreadable file is not an error -- it just means every org-
    specific choice falls back to a permissive, generic default, which is
    safe but almost certainly not what any real employer's codes look like.
    Print a warning so that's never silent."""
    cfg = dict(DEFAULT_CONFIG)
    if path:
        try:
            with open(path, encoding="utf-8") as f:
                user_cfg = json.load(f)
            cfg.update(user_cfg)
        except FileNotFoundError:
            print(f"[timesheet_reconcile] WARNING: config file '{path}' not found -- "
                  f"using built-in generic defaults (no real billing codes, no leave "
                  f"codes). See config.example.json.", file=sys.stderr)
    else:
        print("[timesheet_reconcile] WARNING: no --config given and no "
              "timesheet_config.json found in the current directory -- using "
              "built-in generic defaults. See config.example.json.", file=sys.stderr)
    return cfg


def find_default_config():
    import os
    if os.path.exists("timesheet_config.json"):
        return "timesheet_config.json"
    return None


LEAVE_CODES = ()
VALID_CODES = set()
DEFAULT_CODE = "GENERIC"
ALWAYS_EXCLUDED = {"Lunch"}
STANDARD_WORKDAY_HOURS = 8.0
STANDARD_LUNCH_HOURS = 1.0
BILLING_INCREMENT_MINUTES = 15
CODE_TOKEN_RE = re.compile(r"\b([A-Z0-9][A-Z0-9_-]{2,})\b", re.IGNORECASE)
CODE_ALIASES = {}


def apply_config(cfg):
    """Populate the module-level settings the rest of the script reads.
    Kept as globals (rather than threading cfg through every function) to
    match the structure of the original single-employer version of this
    script -- simplest change that makes the org-specific parts swappable."""
    global LEAVE_CODES, VALID_CODES, DEFAULT_CODE, ALWAYS_EXCLUDED
    global STANDARD_WORKDAY_HOURS, STANDARD_LUNCH_HOURS, BILLING_INCREMENT_MINUTES
    global CODE_TOKEN_RE, CODE_ALIASES

    CODE_ALIASES = {k.upper(): v.upper() for k, v in cfg.get("code_aliases", {}).items()}
    LEAVE_CODES = tuple(cfg["leave_codes"])
    DEFAULT_CODE = cfg["default_code"]
    ALWAYS_EXCLUDED = set(cfg["always_excluded_event_names"])
    STANDARD_WORKDAY_HOURS = float(cfg["standard_workday_hours"])
    STANDARD_LUNCH_HOURS = float(cfg["standard_lunch_hours"])
    BILLING_INCREMENT_MINUTES = int(cfg["billing_increment_minutes"])

    if cfg.get("code_token_pattern"):
        CODE_TOKEN_RE = re.compile(cfg["code_token_pattern"], re.IGNORECASE)

    VALID_CODES = set()
    codes_file = cfg.get("valid_codes_file")
    if codes_file:
        try:
            with open(codes_file, encoding="utf-8") as f:
                next(f)  # header
                for line in f:
                    parts = line.split()
                    if parts:
                        VALID_CODES.add(parts[0])
        except FileNotFoundError:
            print(f"[timesheet_reconcile] WARNING: valid_codes_file '{codes_file}' "
                  f"not found -- code normalization will pass codes through as-is.",
                  file=sys.stderr)
    VALID_CODES.update(LEAVE_CODES)


def round_to_billing_increment(raw_minutes):
    """Round a code's per-day minute total to the nearest billable increment
    and return it as hours. Rounding happens per code, per day -- not on the
    day's grand total -- so itemized minute-level detail stays exact for
    audit purposes and only the reported/billed figure is rounded."""
    rounded_minutes = round(raw_minutes / BILLING_INCREMENT_MINUTES) * BILLING_INCREMENT_MINUTES
    return round(rounded_minutes / 60, 2)


def parse_tag(tag: str):
    """Return the specific billing code found in a tag, or None if the tag
    is only generic/blank. Normalizes against VALID_CODES so a loosely-typed
    tag (e.g. extra spacing) still resolves to a real configured code where
    possible, rather than failing to match due to formatting alone."""
    if not tag:
        return None
    m = CODE_TOKEN_RE.search(tag)
    if not m:
        return None
    code = m.group(1).upper()
    code = CODE_ALIASES.get(code, code)
    if code in VALID_CODES:
        return code
    # Try a couple of cheap normalizations before giving up and passing the
    # raw token through (unrecognized codes are not silently dropped -- they
    # just won't match VALID_CODES, which is visible in the output).
    for candidate in VALID_CODES:
        if candidate.upper() == code:
            return candidate
    return code


def is_leave(tag: str):
    for code in LEAVE_CODES:
        if code.upper() in (tag or "").upper():
            return code
    return None


def load_events(csv_path, start, end):
    events = []
    with open(csv_path, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        tag_field = "Task Profile ID" if "Task Profile ID" in (reader.fieldnames or []) else None
        if tag_field is None:
            for candidate in ("Billing Code", "Category", "Task Profile ID"):
                if candidate in (reader.fieldnames or []):
                    tag_field = candidate
                    break
        for row in reader:
            try:
                sd = datetime.strptime(row["Start Date"] + " " + row["Start Time"], "%m/%d/%Y %I:%M:%S %p")
                ed = datetime.strptime(row["End Date"] + " " + row["End Time"], "%m/%d/%Y %I:%M:%S %p")
            except Exception:
                continue
            if not (start <= sd <= end):
                continue
            name = row["Event Name"]
            tag = (row.get(tag_field, "") if tag_field else "") or ""
            if name in ALWAYS_EXCLUDED:
                continue
            if name.startswith("Canceled:"):
                continue
            events.append((sd, ed, name, tag))
    # Dedupe identical (name, start, end) rows
    seen = set()
    deduped = []
    for e in events:
        key = (e[2], e[0], e[1])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(e)
    deduped.sort(key=lambda e: e[0])
    return deduped


def reconcile_day(day_events, truncate_at=None):
    """day_events: list of (start, end, name, tag) all on the same calendar day.
    Returns (worked_by_code: dict, leave_by_code: dict, conflicts: list, itemized: list).

    Processing order: leave events first (absolute priority, always wins).
    Then specific-coded events, LONGEST duration first -- a later (shorter)
    specific event can cleanly overwrite minutes only if those minutes are
    currently claimed by exactly one single existing specific event (true
    containment -- the "15-minute standup inside a 2-hour task block" case).
    If a shorter event's span only partially overlaps an existing specific
    claim (not full containment), that's flagged as a genuine conflict and
    the existing (longer, already-placed) claim is kept for the disputed
    minutes, with the conflict printed for manual review.
    Generic (no specific code) events only fill minutes nothing else claims.
    """
    if truncate_at is not None:
        day_events = [e for e in day_events if e[0] < truncate_at]
        day_events = [(s, min(e, truncate_at), n, t) for s, e, n, t in day_events]

    if not day_events:
        return {}, {}, [], []
    day_start = min(e[0] for e in day_events)
    day_end = max(e[1] for e in day_events)
    total_minutes = int((day_end - day_start).total_seconds() // 60)
    owner = [None] * total_minutes  # (priority, label_code, name) per minute

    def minute_index(t):
        return int((t - day_start).total_seconds() // 60)

    conflicts = []

    leave_events = []
    specific_events = []
    generic_events = []
    for sd, ed, name, tag in day_events:
        leave_code = is_leave(tag)
        code = parse_tag(tag)
        if leave_code:
            leave_events.append((sd, ed, name, leave_code))
        elif code:
            specific_events.append((sd, ed, name, code))
        else:
            generic_events.append((sd, ed, name, DEFAULT_CODE))

    # 1. Leave -- absolute priority
    for sd, ed, name, code in leave_events:
        s_i, e_i = minute_index(sd), minute_index(ed)
        for m in range(max(s_i, 0), min(e_i, total_minutes)):
            owner[m] = (2, code, name, 0)

    # 2. Specific-coded events, longest first. Owner entries for this tier
    # store (1, code, name, orig_duration_minutes) so a later same/longer
    # -duration event can't silently "contain" an earlier one of equal size.
    specific_events.sort(key=lambda e: (e[1] - e[0]), reverse=True)
    for sd, ed, name, code in specific_events:
        s_i, e_i = minute_index(sd), minute_index(ed)
        span = range(max(s_i, 0), min(e_i, total_minutes))
        this_duration = e_i - s_i
        existing_specific_owners = set()
        free_minutes = []
        leave_minutes = 0
        strictly_longer_single_owner = True
        for m in span:
            cur = owner[m]
            if cur is None:
                free_minutes.append(m)
            elif cur[0] == 2:
                leave_minutes += 1
            elif cur[0] == 1:
                existing_specific_owners.add((cur[1], cur[2]))
                if cur[3] <= this_duration:
                    strictly_longer_single_owner = False
            else:
                free_minutes.append(m)  # generic, can be overwritten freely

        if not existing_specific_owners:
            for m in span:
                if owner[m] is None or owner[m][0] < 1:
                    owner[m] = (1, code, name, this_duration)
        elif (len(existing_specific_owners) == 1 and len(free_minutes) == 0
              and leave_minutes == 0 and strictly_longer_single_owner):
            # True containment: entire span covered by exactly one other
            # specific event that is STRICTLY LONGER -- carve-out, not a conflict.
            for m in span:
                owner[m] = (1, code, name, this_duration)
        else:
            # Genuine conflict: partial overlap, equal-duration overlap, or a
            # mix of containment + free minutes in an ambiguous way. Keep
            # existing claims for disputed minutes; claim only the free ones.
            reported = False
            for m in span:
                cur = owner[m]
                if cur is None or cur[0] < 1:
                    owner[m] = (1, code, name, this_duration)
                elif cur[0] == 1 and cur[1] != code and not reported:
                    for other_code, other_name in existing_specific_owners:
                        conflicts.append((day_start + timedelta(minutes=m), name, code, other_name, other_code))
                    reported = True

    # 3. Generic events -- fill only what's still unclaimed
    for sd, ed, name, code in generic_events:
        s_i, e_i = minute_index(sd), minute_index(ed)
        for m in range(max(s_i, 0), min(e_i, total_minutes)):
            if owner[m] is None:
                owner[m] = (0, code, name, 0)

    worked_by_code = {}
    leave_by_code = {}
    for m in range(total_minutes):
        if owner[m] is None:
            continue
        priority, label_code = owner[m][0], owner[m][1]
        bucket = leave_by_code if priority == 2 else worked_by_code
        bucket[label_code] = bucket.get(label_code, 0) + 1

    worked_by_code = {k: round_to_billing_increment(v) for k, v in worked_by_code.items()}
    leave_by_code = {k: round_to_billing_increment(v) for k, v in leave_by_code.items()}

    # Itemized, collapsed runs of same code for human review
    itemized = []
    run_start = None
    run_code = None
    for m in range(total_minutes):
        o = owner[m]
        code = o[1] if o else None
        if code != run_code:
            if run_code is not None:
                itemized.append((day_start + timedelta(minutes=run_start), day_start + timedelta(minutes=m), run_code))
            run_start = m
            run_code = code
    if run_code is not None:
        itemized.append((day_start + timedelta(minutes=run_start), day_start + timedelta(minutes=total_minutes), run_code))

    return worked_by_code, leave_by_code, conflicts, itemized


def main():
    args = sys.argv[1:]
    config_path = None
    positional = []
    i = 0
    while i < len(args):
        if args[i] == "--config" and i + 1 < len(args):
            config_path = args[i + 1]
            i += 2
        else:
            positional.append(args[i])
            i += 1

    if len(positional) < 3:
        print("Usage: python -I timesheet_reconcile.py <csv_path> <start MM/DD/YYYY> <end MM/DD/YYYY> "
              "[--config path.json] [--truncate MM/DD/YYYY=HH:MM] [--override MM/DD/YYYY=HH:MM-HH:MM=CODE]",
              file=sys.stderr)
        sys.exit(1)

    cfg = load_config(config_path or find_default_config())
    apply_config(cfg)

    csv_path, start_s, end_s = positional[0], positional[1], positional[2]
    start = datetime.strptime(start_s, "%m/%d/%Y")
    end = datetime.strptime(end_s, "%m/%d/%Y") + timedelta(hours=23, minutes=59, seconds=59)

    truncations = {}
    overrides = {}  # (date) -> list of (start_min, end_min, new_code) manual corrections
    i = 0
    while i < len(args):
        if args[i] == "--truncate" and i + 1 < len(args):
            date_part, time_part = args[i + 1].split("=")
            dt = datetime.strptime(date_part + " " + time_part, "%m/%d/%Y %H:%M")
            truncations[dt.date()] = dt
            i += 2
        elif args[i] == "--override" and i + 1 < len(args):
            # --override MM/DD/YYYY=HH:MM-HH:MM=CODE
            date_part, rest = args[i + 1].split("=", 1)
            time_part, new_code = rest.split("=")
            t_start, t_end = time_part.split("-")
            d = datetime.strptime(date_part, "%m/%d/%Y").date()
            sh, sm = map(int, t_start.split(":"))
            eh, em = map(int, t_end.split(":"))
            overrides.setdefault(d, []).append((sh * 60 + sm, eh * 60 + em, new_code))
            i += 2
        else:
            i += 1

    events = load_events(csv_path, start, end)

    by_day = {}
    for e in events:
        by_day.setdefault(e[0].date(), []).append(e)

    grand_worked = {}
    grand_leave = {}
    per_day_worked = {}  # date -> {code: hours}
    per_day_leave = {}
    for day in sorted(by_day):
        truncate_at = truncations.get(day)
        worked, leave, conflicts, itemized = reconcile_day(by_day[day], truncate_at)

        for s_min, e_min, new_code in overrides.get(day, []):
            # Find which code currently holds this window (from itemized) and move it.
            # new_code == "EXCLUDE" means drop the hours entirely rather than
            # reassigning them -- for leave that was substituted by separate
            # make-up work elsewhere that day, the appointment window itself
            # isn't billable work, so it shouldn't be credited to any project code.
            for s, e, code in itemized:
                day_start_dt = datetime.combine(day, datetime.min.time())
                s_m = int((s - day_start_dt).total_seconds() // 60)
                e_m = int((e - day_start_dt).total_seconds() // 60)
                overlap = max(0, min(e_m, e_min) - max(s_m, s_min))
                if overlap <= 0:
                    continue
                bucket = worked if code in worked else (leave if code in leave else None)
                if bucket is None:
                    continue
                moved = min(overlap / 60, bucket[code])
                bucket[code] = round(bucket[code] - moved, 2)
                if bucket[code] <= 0:
                    del bucket[code]
                if new_code != "EXCLUDE":
                    dest = leave if new_code in LEAVE_CODES else worked
                    if new_code in LEAVE_CODES and moved > STANDARD_WORKDAY_HOURS:
                        moved = round(moved - STANDARD_LUNCH_HOURS, 2)
                    dest[new_code] = round(dest.get(new_code, 0) + moved, 2)

        label = day.strftime("%a %m/%d")
        if truncate_at:
            label += f" (truncated at {truncate_at.strftime('%H:%M')})"
        if day in overrides:
            label += " (manual override applied)"
        print(f"=== {label} ===")
        for s, e, code in itemized:
            dur = (e - s).total_seconds() / 3600
            print(f"  {s.strftime('%H:%M')}-{e.strftime('%H:%M')}  {dur:5.2f}h  {code}")
        for code, h in sorted(worked.items()):
            grand_worked[code] = grand_worked.get(code, 0) + h
        for code, h in sorted(leave.items()):
            grand_leave[code] = grand_leave.get(code, 0) + h
        per_day_worked[day] = worked
        per_day_leave[day] = leave
        day_worked_total = sum(worked.values())
        day_leave_total = sum(leave.values())
        day_total = day_worked_total + day_leave_total
        print(f"  WORKED: {day_worked_total:.2f}h | LEAVE: {day_leave_total:.2f}h | DAY TOTAL: {day_total:.2f}h")
        for t, name, code1, src1, code2 in conflicts:
            print(f"  !!! CONFLICT at {t.strftime('%H:%M')}: '{name}' ({code1}) overlaps '{src1}' ({code2}) -- resolve manually")
        # Every day is expected to net to a standard workday (worked + leave
        # combined). A day that doesn't is a sign of a double-counted overlap
        # or an uncovered gap -- flag it for manual review rather than letting
        # a wrong total pass silently.
        if abs(day_total - STANDARD_WORKDAY_HOURS) > 0.001:
            print(f"  !!! FLAG: day total {day_total:.2f}h != {STANDARD_WORKDAY_HOURS:.2f}h expected -- review this day's raw calendar before billing it")
        print()

    # Timesheet-system-style grid: one row per code, columns = each day Sun-Sat, Total column
    all_days = sorted(by_day)
    if all_days:
        weeks = {}
        for d in all_days:
            # ISO: Monday=0..Sunday=6; we want Sunday-start weeks
            days_since_sunday = (d.weekday() + 1) % 7
            wk_start = d - timedelta(days=days_since_sunday)
            weeks.setdefault(wk_start, set()).add(d)

        worked_codes = sorted(grand_worked.keys())
        leave_codes = sorted(grand_leave.keys())
        for wk_start in sorted(weeks):
            wk_days = [wk_start + timedelta(days=i) for i in range(7)]
            print(f"=== Weekly grid, week of {wk_start.strftime('%m/%d/%Y')} (Sun-Sat) ===")
            header = ("Type".ljust(16) + "Code".ljust(16)
                      + "".join(d.strftime('%a %m/%d').rjust(10) for d in wk_days) + "Total".rjust(10))
            print(header)
            for code in worked_codes:
                row_vals = []
                row_total = 0
                for d in wk_days:
                    h = per_day_worked.get(d, {}).get(code, 0)
                    row_vals.append(h)
                    row_total += h
                if row_total == 0:
                    continue
                row = ("WORK".ljust(16) + code.ljust(16)
                       + "".join((f"{v:.2f}" if v else "").rjust(10) for v in row_vals)
                       + f"{row_total:.2f}".rjust(10))
                print(row)
            for code in leave_codes:
                row_vals = []
                row_total = 0
                for d in wk_days:
                    h = per_day_leave.get(d, {}).get(code, 0)
                    row_vals.append(h)
                    row_total += h
                if row_total == 0:
                    continue
                row = (code.ljust(16) + "LEAVE".ljust(16)
                       + "".join((f"{v:.2f}" if v else "").rjust(10) for v in row_vals)
                       + f"{row_total:.2f}".rjust(10))
                print(row)
            week_total = sum(
                per_day_worked.get(d, {}).get(c, 0) for d in wk_days for c in worked_codes
            ) + sum(
                per_day_leave.get(d, {}).get(c, 0) for d in wk_days for c in leave_codes
            )
            print("WEEK TOTAL".ljust(32) + "".rjust(10 * 7) + f"{week_total:.2f}".rjust(10))
            print()

    print("=== GRAND TOTALS ===")
    for code, h in sorted(grand_worked.items()):
        print(f"  WORKED {code}: {h:.2f}h")
    for code, h in sorted(grand_leave.items()):
        print(f"  LEAVE  {code}: {h:.2f}h")
    print(f"  TOTAL WORKED: {sum(grand_worked.values()):.2f}h")
    print(f"  TOTAL LEAVE:  {sum(grand_leave.values()):.2f}h")


if __name__ == "__main__":
    main()
