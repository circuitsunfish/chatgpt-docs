"""
Flow B audit log helper (SKILL.md §Flow B).

Every piece of data-derived information released to the model or the user
in Flow B must be logged here as it happens -- not retroactively at the end
of the session, since the log needs to be complete even if the session ends
early or gets summarized/compacted. This is the durable record the
cumulative-disclosure tracking rule and the §11 differencing-risk note both
rely on: without it, "track overlapping releases per slice" has nothing to
check against.

log.txt is append-only. Never truncate, rewrite, or delete it -- including
across repeat profiling runs of the same dataset. A growing log across runs
is itself part of the record a reviewer needs to reconstruct what has ever
crossed the raw-data boundary for this dataset.

Usage (call this at the point each aggregate is computed/surfaced, in every
profiling and synthetic-generation script, not just at the end):

    from audit_log import log_release

    log_release(
        artifact="profile_stats.json",
        description="null_pct and n_unique per column",
        slice="all columns",
    )
    log_release(
        artifact="profile_stats.json",
        description="income percentiles (p05-p95)",
        slice="income column, statewide",
    )
    log_release(
        artifact="profile_stats_clustered.json",
        description="numeric-numeric correlation matrix",
        slice="age x income, statewide",
    )

`slice` should describe what subset/grouping of the data the release
concerns (a column, a column pair, a filtered group) precisely enough that a
later call can judge whether it overlaps with an earlier one -- that's what
lets the 3-plus-overlapping-releases rule in §Flow B actually be checked.
"""
import datetime

LOG_PATH = "log.txt"


def log_release(artifact: str, description: str, slice: str = "unspecified", **extra) -> None:
    """Append one line to log.txt recording a Flow B release.

    artifact: the file or output this release lands in (e.g. "profile.md",
        "profile_stats.json", "console output").
    description: what statistic/fact was released (e.g. "p05-p95 of
        segment length", "category frequency table").
    slice: what portion of the data this concerns, for overlap tracking
        (e.g. a column name, a column pair, "all rows", a filtered group).
    extra: any additional key=value context worth recording (e.g.
        n=842, threshold_k=11).
    """
    ts = datetime.datetime.now().isoformat(timespec="seconds")
    extra_str = " ".join(f"{k}={v}" for k, v in extra.items())
    line = f"{ts}\t{artifact}\t{description}\tslice={slice}"
    if extra_str:
        line += f"\t{extra_str}"
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def count_overlapping_releases(slice_substring: str) -> int:
    """Count prior log entries whose `slice` field contains
    `slice_substring` -- a quick way to check the §Flow B "3+ overlapping
    releases" threshold before deciding whether the next release about that
    slice needs a coarser bin or a check-in with the user.
    """
    try:
        with open(LOG_PATH, encoding="utf-8") as f:
            lines = f.readlines()
    except FileNotFoundError:
        return 0
    return sum(1 for line in lines if slice_substring.lower() in line.lower())
