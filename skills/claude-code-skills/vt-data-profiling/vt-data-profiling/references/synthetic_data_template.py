"""
Template: generate a synthetic stand-in dataset from already-computed,
already-vetted aggregates (column_classification.json + profile_stats.json) —
never from the real rows directly. This is the step §10 of SKILL.md points to.

Requires: pip install faker scipy

Column families, handled differently (see SKILL.md §10.3):

1. PII-classified columns (name_hint/value_hint set in the classification
   report) -> generated fresh with Faker, matched to the classified type.
   These share no values with the real data at all.

2. Independent numeric/categorical columns -> resampled from the aggregate
   marginal distribution (percentile bins / frequency tables, small-cell
   suppression already applied).

3. Columns known to co-vary -> sampled JOINTLY from an aggregate correlation
   matrix (numeric-numeric, via a Gaussian copula) or an aggregate
   contingency table (categorical-categorical / numeric-categorical), not
   independently. Skipping this step is the most common way a synthetic
   dataset ends up "realistic per-column, useless in combination" — see
   SKILL.md §10.1.

4. Date columns -> generated with ordering constraints (start <= end)
   enforced at generation time.

5. ID columns -> always regenerated fresh, never carried over from real IDs.

Adapt CLASSIFICATION_PATH, STATS_PATH, N_ROWS, JOINT_GROUPS, DATE_ORDER_PAIRS,
ID_COLUMNS, and the per-column generators below to the actual dataset. Set
LOCALE for Faker to something Vermont-appropriate if generating
addresses/names for VT-flavored synthetic data (Faker's en_US locale is
generic US, not VT-specific place names — swap in a real list of VT
towns/zips from public sources if town-level realism matters).

`profile_stats.json` is expected to contain, in addition to the usual
profiling numbers:
  - "numeric_percentiles": {col: {p05, p25, median, p75, p95}, ...}
  - "category_frequencies": {col: {category: share, ...}, ...}
  - "numeric_correlation_matrix": {"columns": [...], "matrix": [[...]]}
    (Pearson or Spearman correlation among JOINT_GROUPS' numeric columns,
    computed once during profiling -- an aggregate, never raw rows.)
  - "joint_frequencies": {"group_name": {"columns": [...], "combos": [
        {"values": [...], "share": 0.031}, ...]}}
    (contingency table for a JOINT_GROUPS categorical group, small-cell
    suppressed the same way any other aggregate is.)
  - "date_ranges": {col: {"min": "...", "max": "..."}} (omit or widen if the
    exact range would be identifying -- see SKILL.md Flow B rules)
"""
import json

import numpy as np
import pandas as pd
from faker import Faker
from scipy.stats import norm

CLASSIFICATION_PATH = "column_classification.json"
STATS_PATH = "profile_stats.json"
N_ROWS = 1000  # ask the user for this -- don't default silently (SKILL.md §12); this is a placeholder only
LOCALE = "en_US"

# Column groups known to co-vary -- fill in per dataset. Each entry names a
# key into stats["numeric_correlation_matrix"] or stats["joint_frequencies"].
NUMERIC_CORRELATED_GROUPS = []   # e.g. ["age", "income"]
CATEGORICAL_JOINT_GROUPS = []    # e.g. ["town", "zip"]

# (start_col, end_col) pairs that must satisfy start <= end in the output.
DATE_ORDER_PAIRS = []            # e.g. [("start_date", "end_date")]

# Columns to regenerate as fresh synthetic IDs rather than resample/copy.
ID_COLUMNS = []                  # e.g. ["record_id"]

fake = Faker(LOCALE)

PII_GENERATORS = {
    "name": fake.name,
    "email": fake.email,
    "phone": fake.phone_number,
    "ssn": fake.ssn,
    "dob": lambda: fake.date_of_birth().isoformat(),
    "address": fake.address,
    "zip": fake.postcode,
    "city_town": fake.city,
    "county": lambda: fake.city() + " County",
    "state": fake.state_abbr,
    "credit_card": fake.credit_card_number,
}


def generate_pii_column(pii_type: str, n: int) -> list:
    generator = PII_GENERATORS.get(pii_type)
    if generator is None:
        raise ValueError(
            f"No Faker generator mapped for classified type '{pii_type}' — "
            "add one to PII_GENERATORS before generating this column."
        )
    return [generator() for _ in range(n)]


def resample_from_percentiles(percentiles: dict, n: int) -> np.ndarray:
    """Resample numeric values from a percentile dict by linear
    interpolation between known points -- an approximation, not a true fit,
    but it never touches real per-row values, only the already-vetted
    aggregate. Also used as the marginal transform inside the copula below.
    """
    known_pcts = [5, 25, 50, 75, 95]
    known_vals = [
        percentiles["p05"], percentiles["p25"], percentiles["median"],
        percentiles["p75"], percentiles["p95"],
    ]
    draws = np.random.uniform(5, 95, size=n)
    return np.interp(draws, known_pcts, known_vals)


def sample_correlated_numeric(cols: list, corr_matrix: list, percentiles_by_col: dict, n: int) -> pd.DataFrame:
    """Gaussian-copula sampling: draw correlated standard-normal variates
    from `corr_matrix` (a vetted aggregate, e.g. Pearson/Spearman correlation
    computed once during profiling), convert to uniform ranks via the normal
    CDF, then map each column's ranks through ITS OWN percentile table so
    every marginal still matches §10.3 while the pair/group correlation is
    preserved -- neither step reads a real row.
    """
    mean = np.zeros(len(cols))
    z = np.random.multivariate_normal(mean, np.array(corr_matrix), size=n)
    u = norm.cdf(z)  # uniform(0,1) ranks per column, correlated across columns

    out = {}
    for i, col in enumerate(cols):
        pcts = percentiles_by_col[col]
        known_pcts = [5, 25, 50, 75, 95]
        known_vals = [pcts["p05"], pcts["p25"], pcts["median"], pcts["p75"], pcts["p95"]]
        # map each column's correlated uniform rank (scaled to 5-95) through
        # its own percentile curve
        out[col] = np.interp(u[:, i] * 90 + 5, known_pcts, known_vals)
    return pd.DataFrame(out)


def resample_from_frequency_table(freq_table: dict, n: int) -> list:
    """freq_table: {category: share, ...} -- already small-cell suppressed /
    "other"-folded during profiling. Samples categories proportionally.
    """
    categories = list(freq_table.keys())
    weights = np.array(list(freq_table.values()), dtype=float)
    weights = weights / weights.sum()
    return list(np.random.choice(categories, size=n, p=weights))


def sample_joint_categorical(joint_group: dict, n: int) -> pd.DataFrame:
    """joint_group: {"columns": [...], "combos": [{"values": [...], "share": ..}]}
    -- an aggregate contingency table, small-cell suppressed the same way any
    other aggregate is. Samples whole combinations at once so co-occurring
    categoricals (e.g. town + zip) stay mutually consistent, instead of being
    drawn independently and mismatched.
    """
    cols = joint_group["columns"]
    combos = joint_group["combos"]
    shares = np.array([c["share"] for c in combos], dtype=float)
    shares = shares / shares.sum()
    idx = np.random.choice(len(combos), size=n, p=shares)
    rows = [combos[i]["values"] for i in idx]
    return pd.DataFrame(rows, columns=cols)


def enforce_date_order(df: pd.DataFrame, start_col: str, end_col: str) -> None:
    """Swap any (start, end) pair that came out reversed, in place, instead
    of dropping rows -- dropping would silently shrink the dataset and skew
    whatever distribution produced these columns.
    """
    start = pd.to_datetime(df[start_col])
    end = pd.to_datetime(df[end_col])
    reversed_mask = start > end
    df.loc[reversed_mask, [start_col, end_col]] = df.loc[reversed_mask, [end_col, start_col]].values


def generate_ids(n: int, style: str = "sequential", prefix: str = "SYN") -> list:
    if style == "sequential":
        return [f"{prefix}-{i:06d}" for i in range(1, n + 1)]
    if style == "uuid":
        import uuid
        return [str(uuid.uuid4()) for _ in range(n)]
    raise ValueError(f"Unknown id style: {style}")


def build_synthetic_dataframe(classification: dict, stats: dict, n_rows: int = N_ROWS) -> pd.DataFrame:
    handled = set()
    columns = {}

    # 1. Joint categorical groups first, so those columns are excluded below.
    for group_name in CATEGORICAL_JOINT_GROUPS:
        joint = stats["joint_frequencies"][group_name]
        joint_df = sample_joint_categorical(joint, n_rows)
        for col in joint["columns"]:
            columns[col] = joint_df[col].tolist()
            handled.add(col)

    # 2. Correlated numeric groups next.
    for group_name in NUMERIC_CORRELATED_GROUPS:
        corr_info = stats["numeric_correlation_matrix"][group_name]
        cols = corr_info["columns"]
        corr_df = sample_correlated_numeric(
            cols, corr_info["matrix"], stats["numeric_percentiles"], n_rows
        )
        for col in cols:
            columns[col] = corr_df[col].tolist()
            handled.add(col)

    # 3. Everything else: PII, independent numeric/categorical, IDs.
    for col, meta in classification.items():
        if col in handled:
            continue
        if col in ID_COLUMNS:
            columns[col] = generate_ids(n_rows)
            continue
        pii_type = meta.get("name_hint") or meta.get("value_hint")
        if pii_type and pii_type in PII_GENERATORS:
            columns[col] = generate_pii_column(pii_type, n_rows)
        elif col in stats.get("numeric_percentiles", {}):
            columns[col] = resample_from_percentiles(stats["numeric_percentiles"][col], n_rows)
        elif col in stats.get("category_frequencies", {}):
            columns[col] = resample_from_frequency_table(stats["category_frequencies"][col], n_rows)
        else:
            # No safe generator available for this column yet -- flag it
            # rather than silently emitting nulls or fabricated-looking data.
            columns[col] = [None] * n_rows
            print(f"WARNING: no generator for column '{col}' -- filled with nulls, needs a rule")

    df = pd.DataFrame(columns)

    for start_col, end_col in DATE_ORDER_PAIRS:
        enforce_date_order(df, start_col, end_col)

    return df


if __name__ == "__main__":
    with open(CLASSIFICATION_PATH) as f:
        classification = json.load(f)
    with open(STATS_PATH) as f:
        stats = json.load(f)

    synthetic = build_synthetic_dataframe(classification, stats)
    synthetic.to_csv("synthetic_dataset.csv", index=False)
    print(f"Wrote {len(synthetic)} synthetic rows to synthetic_dataset.csv")
    print("Next: run synthetic_validation.py before treating this as a deliverable.")
