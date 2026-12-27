"""
Validate a synthetic dataset against the real one before treating it as a
deliverable (SKILL.md §10.4). This script MAY read the real data internally
-- that's unavoidable for a real privacy check -- but it must only print/save
aggregate verdicts (deltas, counts, pass/fail), never a real row, a real
value, or which real record a synthetic one was compared against. Treat its
own output the same way any other Flow-B aggregate is treated.

Requires: pip install scikit-learn scipy

Two independent checks, both must pass:

1. Utility -- does the synthetic data preserve what it was supposed to?
   Compares marginal stats and (if configured) the correlation/contingency
   structure from synthetic_data_template.py, reports deltas.

2. Privacy/leakage -- could a synthetic record be mistaken for, or used to
   re-derive, a real one? Checks for exact duplicates and near-duplicates
   (nearest-neighbor distance) between the two datasets.

Run this after every generator change, not just once -- closing a utility
gap by copying more real structure into the generator tends to reopen a
privacy gap, and vice versa.
"""
import numpy as np
import pandas as pd
from scipy.stats import ks_2samp
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import OrdinalEncoder, StandardScaler

from audit_log import log_release

REAL_PATH = "real_dataset.csv"        # never printed from, only read into memory
SYNTHETIC_PATH = "synthetic_dataset.csv"
NUMERIC_COLS = []       # columns to utility/privacy-check as numeric
CATEGORICAL_COLS = []   # columns to utility/privacy-check as categorical
NEAR_DUPLICATE_THRESHOLD = 0.05  # normalized-distance flag threshold; tune per dataset


def utility_report(real: pd.DataFrame, synth: pd.DataFrame) -> dict:
    report = {"numeric": {}, "categorical": {}}

    for col in NUMERIC_COLS:
        real_vals = real[col].dropna()
        synth_vals = synth[col].dropna()
        stat, p_value = ks_2samp(real_vals, synth_vals)
        report["numeric"][col] = {
            "real_mean": round(float(real_vals.mean()), 4),
            "synth_mean": round(float(synth_vals.mean()), 4),
            "real_median": round(float(real_vals.median()), 4),
            "synth_median": round(float(synth_vals.median()), 4),
            "ks_statistic": round(float(stat), 4),  # 0 = identical distributions, 1 = fully divergent
            "ks_p_value": round(float(p_value), 4),
        }

    for col in CATEGORICAL_COLS:
        real_freq = real[col].value_counts(normalize=True)
        synth_freq = synth[col].value_counts(normalize=True)
        all_categories = set(real_freq.index) | set(synth_freq.index)
        max_share_delta = max(
            abs(real_freq.get(cat, 0.0) - synth_freq.get(cat, 0.0)) for cat in all_categories
        )
        report["categorical"][col] = {
            "n_categories_real": int(real_freq.shape[0]),
            "n_categories_synth": int(synth_freq.shape[0]),
            "max_category_share_delta": round(float(max_share_delta), 4),
        }

    return report


def _encode_for_distance(real: pd.DataFrame, synth: pd.DataFrame) -> tuple:
    real_enc = real[NUMERIC_COLS + CATEGORICAL_COLS].copy()
    synth_enc = synth[NUMERIC_COLS + CATEGORICAL_COLS].copy()

    if CATEGORICAL_COLS:
        encoder = OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)
        combined_cat = pd.concat([real_enc[CATEGORICAL_COLS], synth_enc[CATEGORICAL_COLS]], axis=0)
        encoder.fit(combined_cat)
        real_enc[CATEGORICAL_COLS] = encoder.transform(real_enc[CATEGORICAL_COLS])
        synth_enc[CATEGORICAL_COLS] = encoder.transform(synth_enc[CATEGORICAL_COLS])

    scaler = StandardScaler()
    combined = pd.concat([real_enc, synth_enc], axis=0)
    scaler.fit(combined)
    return scaler.transform(real_enc), scaler.transform(synth_enc)


def privacy_report(real: pd.DataFrame, synth: pd.DataFrame) -> dict:
    real_key = real[NUMERIC_COLS + CATEGORICAL_COLS].astype(str).agg("|".join, axis=1)
    synth_key = synth[NUMERIC_COLS + CATEGORICAL_COLS].astype(str).agg("|".join, axis=1)
    exact_duplicates = int(synth_key.isin(set(real_key)).sum())

    real_vec, synth_vec = _encode_for_distance(real, synth)
    nn = NearestNeighbors(n_neighbors=1).fit(real_vec)
    distances, _ = nn.kneighbors(synth_vec)  # indices intentionally discarded -- never report which real row matched
    distances = distances.ravel()

    near_duplicate_count = int((distances < NEAR_DUPLICATE_THRESHOLD).sum())

    return {
        "exact_duplicate_rows": exact_duplicates,
        "near_duplicate_threshold": NEAR_DUPLICATE_THRESHOLD,
        "near_duplicate_count": near_duplicate_count,
        "near_duplicate_share": round(near_duplicate_count / len(synth), 4),
        "min_distance_observed": round(float(distances.min()), 4),
        "median_distance_observed": round(float(np.median(distances)), 4),
    }


if __name__ == "__main__":
    real = pd.read_csv(REAL_PATH, encoding="utf-8-sig")
    synth = pd.read_csv(SYNTHETIC_PATH)

    utility = utility_report(real, synth)
    privacy = privacy_report(real, synth)

    log_release(
        artifact="synthetic_validation output",
        description="utility deltas (KS stat/means/medians) and privacy report "
                     "(duplicate/near-duplicate counts, distance summary only)",
        slice=f"columns: {', '.join(NUMERIC_COLS + CATEGORICAL_COLS)}",
    )

    print("=== Utility report (want small deltas / KS stat close to 0) ===")
    print(utility)
    print("\n=== Privacy report (want 0 exact duplicates, 0 near-duplicates) ===")
    print(privacy)

    if privacy["exact_duplicate_rows"] > 0 or privacy["near_duplicate_count"] > 0:
        print(
            "\nFAIL: synthetic data contains rows too close to real records. "
            "Regenerate with more noise/less real structure before handoff."
        )
    else:
        print("\nPASS: no exact or near duplicates detected.")
