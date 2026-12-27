"""
Template: generate a synthetic two-table relational dataset (one parent
table, one child table in a 1:many relationship) implementing SKILL.md
§13.2-13.4. Extend the pattern for more tables / many-to-many join tables
per §13.3's note.

Key design point (§13.2): there is deliberately NO real-ID-to-synthetic-ID
crosswalk anywhere in this script. Each synthetic parent gets a fresh ID and
an independently-sampled child count drawn from the aggregate fan-out
distribution -- never a specific real parent's actual child count. This
avoids ever needing to build (and protect) a mapping back to real records.

Requires the same aggregates as synthetic_data_template.py, per table, plus:
  - stats["fanout_percentiles"]: {p05, p25, median, p75, p95} of
    children-per-parent, computed once during profiling (§13.1).
  - stats["conditional_frequencies"][child_col]: {parent_attr_value: {
        child_category: share, ...}, ...} for any child column whose
    distribution depends on a parent attribute (§13.4). Small-cell
    suppressed the same as any other aggregate.

Uses build_synthetic_dataframe() from synthetic_data_template.py for the
column-level generation within each table; this module only adds the
relational scaffolding around it.
"""
import numpy as np
import pandas as pd

from synthetic_data_template import (
    build_synthetic_dataframe,
    generate_ids,
    resample_from_frequency_table,
)

N_PARENTS = 500  # ask the user -- see SKILL.md §12 on row-count sizing
PARENT_ID_COL = "case_id"
CHILD_FK_COL = "case_id"
CONDITIONED_CHILD_COLS = []  # e.g. ["event_severity"] -- see §13.4


def sample_fanout_counts(fanout_percentiles: dict, n: int) -> np.ndarray:
    """Draw a child-count per parent from the aggregate fan-out
    distribution (§13.1/13.2), rounded to whole children. No individual
    real parent's actual count is ever looked up or reused.
    """
    known_pcts = [5, 25, 50, 75, 95]
    known_vals = [
        fanout_percentiles["p05"], fanout_percentiles["p25"],
        fanout_percentiles["median"], fanout_percentiles["p75"],
        fanout_percentiles["p95"],
    ]
    draws = np.random.uniform(5, 95, size=n)
    counts = np.interp(draws, known_pcts, known_vals)
    return np.clip(np.round(counts), 0, None).astype(int)


def sample_conditional_child_column(
    parent_attr_values: pd.Series, conditional_freqs: dict
) -> list:
    """For each child row (aligned to its parent's attribute value),
    sample from that parent-attribute-value's own conditional frequency
    table (§13.4) instead of the child column's overall marginal -- this is
    what preserves e.g. "higher-severity case types produce
    higher-severity events" instead of shuffling severities randomly across
    every child regardless of parent.
    """
    out = []
    for parent_value in parent_attr_values:
        freq_table = conditional_freqs.get(parent_value, conditional_freqs.get("_default"))
        if freq_table is None:
            raise ValueError(
                f"No conditional frequency table for parent attribute value "
                f"'{parent_value}' -- add one, or an '_default' fallback, "
                "before generating this column."
            )
        out.extend(resample_from_frequency_table(freq_table, 1))
    return out


def build_relational_synthetic(
    parent_classification: dict,
    parent_stats: dict,
    child_classification: dict,
    child_stats: dict,
    n_parents: int = N_PARENTS,
) -> tuple:
    # 1. Parent table first, with fresh synthetic IDs (§13.2, §13.3).
    parent_df = build_synthetic_dataframe(parent_classification, parent_stats, n_parents)
    parent_df[PARENT_ID_COL] = generate_ids(n_parents, prefix="PARENT")

    # 2. Independent fan-out draw per synthetic parent -- no real linkage.
    child_counts = sample_fanout_counts(parent_stats["fanout_percentiles"], n_parents)
    total_children = int(child_counts.sum())

    # 3. Build the child table's non-relational columns at full size first...
    child_df = build_synthetic_dataframe(child_classification, child_stats, total_children)

    # 4. ...then attach each child row to its synthetic parent (§13.3).
    parent_fk_values = np.repeat(parent_df[PARENT_ID_COL].values, child_counts)
    child_df[CHILD_FK_COL] = parent_fk_values

    # 5. Cross-table conditional columns (§13.4): overwrite the
    #    independently-sampled version with one conditioned on each child's
    #    now-known parent attribute.
    parent_attr_by_fk = parent_df.set_index(PARENT_ID_COL)
    for child_col in CONDITIONED_CHILD_COLS:
        parent_attr_col = child_stats["conditional_frequencies"][child_col]["_parent_attr_col"]
        parent_attr_values = parent_attr_by_fk.loc[parent_fk_values, parent_attr_col].reset_index(drop=True)
        child_df[child_col] = sample_conditional_child_column(
            parent_attr_values, child_stats["conditional_frequencies"][child_col]
        )

    return parent_df, child_df


if __name__ == "__main__":
    import json

    with open("parent_column_classification.json") as f:
        parent_classification = json.load(f)
    with open("parent_profile_stats.json") as f:
        parent_stats = json.load(f)
    with open("child_column_classification.json") as f:
        child_classification = json.load(f)
    with open("child_profile_stats.json") as f:
        child_stats = json.load(f)

    parent_df, child_df = build_relational_synthetic(
        parent_classification, parent_stats, child_classification, child_stats
    )
    parent_df.to_csv("synthetic_parent.csv", index=False)
    child_df.to_csv("synthetic_child.csv", index=False)
    print(f"Wrote {len(parent_df)} parent rows, {len(child_df)} child rows.")
    print("Next: extend synthetic_validation.py to a joined parent+child view before handoff (SKILL.md §13.5).")
