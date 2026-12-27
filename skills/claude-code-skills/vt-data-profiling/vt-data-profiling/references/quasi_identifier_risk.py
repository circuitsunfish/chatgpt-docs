"""
Quasi-identifier linkage risk check for vt-data-profiling (SKILL.md §9).

pii_detection.py classifies PII risk per column. It cannot catch the
separate risk that several columns, NONE individually PII, jointly narrow
records down to a small or unique group -- the classic case being
age + zip + gender, each harmless alone, together often unique per person.

This script computes k-anonymity-style equivalence class sizes for a
user-specified combination of quasi-identifier columns: it groups the real
data by that combination and reports only the DISTRIBUTION of resulting
group sizes (min, how many groups fall below the suppression threshold k,
what share of rows that represents) -- never the groups' actual values or
which specific value-combination is small. That distribution is exactly the
kind of vetted aggregate the rest of Flow B works with, and it's what should
gate whether a correlation matrix or contingency table (§12.2) involving
these columns is safe to release at all.

Run this BEFORE releasing any joint statistic (correlation matrix,
contingency table, cross-tab) that combines candidate quasi-identifiers --
not as an afterthought once the release has already happened.
"""
import pandas as pd

from audit_log import log_release

# Candidate quasi-identifier column groups to check. Populate per dataset --
# think about what an attacker might already know about a person (rough age,
# home town, employer, gender) and check exactly those combinations.
QUASI_IDENTIFIER_GROUPS = []  # e.g. [["age_band", "town", "gender"]]

SMALL_CELL_THRESHOLD = 11  # match the k used elsewhere in Flow B; ask the user if stricter


def equivalence_class_report(df: pd.DataFrame, columns: list, k: int = SMALL_CELL_THRESHOLD) -> dict:
    """Group by `columns` and report only the size DISTRIBUTION of the
    resulting groups -- never which combination of values produced which
    group, and never a group's members.
    """
    group_sizes = df.groupby(columns, dropna=False).size()

    below_k = group_sizes[group_sizes < k]
    at_or_above_k = group_sizes[group_sizes >= k]

    report = {
        "columns": columns,
        "k_threshold": k,
        "n_rows": int(len(df)),
        "n_distinct_groups": int(len(group_sizes)),
        "min_group_size": int(group_sizes.min()) if len(group_sizes) else None,
        "median_group_size": float(group_sizes.median()) if len(group_sizes) else None,
        "n_groups_below_k": int(len(below_k)),
        "n_rows_in_groups_below_k": int(below_k.sum()),
        "pct_rows_in_groups_below_k": round(100 * below_k.sum() / len(df), 2) if len(df) else 0.0,
        "n_groups_unique_singletons": int((group_sizes == 1).sum()),
    }

    log_release(
        artifact="quasi_identifier_risk report",
        description="equivalence-class size distribution (no group values, no members)",
        slice=f"columns: {', '.join(columns)}",
        n=report["n_rows"],
    )
    return report


def assess_all_groups(df: pd.DataFrame, groups: list = None, k: int = SMALL_CELL_THRESHOLD) -> list:
    groups = groups if groups is not None else QUASI_IDENTIFIER_GROUPS
    if not groups:
        raise ValueError(
            "No quasi-identifier column groups configured -- populate "
            "QUASI_IDENTIFIER_GROUPS with the column combinations you're "
            "about to release a joint statistic about, per SKILL.md §9."
        )
    return [equivalence_class_report(df, cols, k) for cols in groups]


if __name__ == "__main__":
    import json

    df = pd.read_csv("real_dataset.csv", encoding="utf-8-sig")
    results = assess_all_groups(df)

    print(json.dumps(results, indent=2))
    for r in results:
        if r["n_rows_in_groups_below_k"] > 0:
            print(
                f"\nFLAG: {r['pct_rows_in_groups_below_k']}% of rows sit in groups "
                f"smaller than k={r['k_threshold']} for columns {r['columns']}. "
                "Coarsen one or more of these columns (wider age bands, town -> "
                "county, drop a column) before releasing any joint statistic "
                "involving this combination, or ask the user before proceeding."
            )
