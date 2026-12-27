"""
Column-type / PII classification for vt-data-profiling.

Design constraint: this module is used in BOTH the sensitive and
non-sensitive flow, and defaults to never surfacing matched raw values —
only match rates, dtypes, and classifications. That way a classification
report is safe to paste anywhere, regardless of which flow produced it.

Usage:
    import pandas as pd
    from pii_detection import classify_columns

    df = pd.read_csv("data.csv", encoding="utf-8-sig")
    report = classify_columns(df)
    print(json.dumps(report, indent=2))

`report` is a dict keyed by column name; nothing in it is a value drawn
directly from the data (no examples, no matched substrings). If you need a
couple of example matches to sanity-check a regex during development, use
`preview_matches()` directly and interactively — never call it from a
sensitive-flow script, and never let its output land in a saved file.

KNOWN LIMITATIONS (read before trusting a "clean" classification result):

1. Value-pattern matching only runs on string/object columns and only
   catches STRUCTURED shapes (email, phone, SSN, an address that starts
   with a house number, etc.). It cannot catch PII embedded inside
   unstructured free text -- a "notes" or "comments" column that happens to
   mention someone's name, address, or diagnosis in a sentence will not
   match any of these patterns and will not be flagged, because there is no
   regex shape to match against. `looks_like_freetext()` flags columns that
   are LIKELY to be narrative text (long, multi-word, high variability) so
   you know where this blind spot applies -- it is a risk flag, not a
   PII-clearance check. Treat any column flagged `is_freetext` as PII-risk
   by default in Flow B (no aggregate derived from its *content*, only
   structural stats like length/null-rate) unless the user confirms
   otherwise, since its safety can't be verified mechanically.
2. This module classifies PII risk PER COLUMN. It does not assess
   quasi-identifier / linkage risk across columns (e.g. age + zip + gender
   jointly re-identifying someone even though none of the three is PII on
   its own). See `quasi_identifier_risk.py` for that check -- run it
   separately whenever a small-cell or correlation release (§12.2) combines
   several of these lower-risk columns together.
3. Numeric-value heuristics (age/year/currency/lat-lon-by-range) are weak
   signals based on plausible ranges, not proof -- a column of integers
   0-120 named "score" will trip the age-like heuristic. Use `name_hint`
   agreement to raise confidence, and don't auto-suppress a numeric column
   purely because it triggered one of these hints without also checking
   `name_hint`.
"""
import re

import pandas as pd

from audit_log import log_release

# --- Column-name heuristics (fast path) -------------------------------------------------

NAME_HINTS = {
    "name": ["name", "fname", "lname", "firstname", "lastname", "full_name"],
    "email": ["email", "e_mail", "e-mail"],
    "phone": ["phone", "tel", "telephone", "mobile", "cell"],
    "ssn": ["ssn", "social_security", "national_id", "ein", "tin"],
    "dob": ["dob", "birth_date", "birthdate", "date_of_birth"],
    "age": ["age", "age_years"],
    "address": ["address", "addr", "street", "st_name", "mailing"],
    "zip": ["zip", "zipcode", "postal"],
    "city_town": ["city", "town", "municipality"],
    "county": ["county"],
    "state": ["state", "province"],
    "lat": ["lat", "latitude"],
    "lon": ["lon", "lng", "long", "longitude"],
    "id": ["id", "guid", "uuid", "identifier", "objectid"],
    "medical": ["diagnos", "icd", "medical", "health", "patient"],
    "financial": ["income", "salary", "account_no", "acct", "iban", "routing"],
    "credit_card": ["card_no", "cc_number", "creditcard"],
    "vehicle": ["vin", "plate", "license_plate"],
    "ip_address": ["ip_addr", "ipaddress", "ip_address"],
    "url": ["url", "website", "link"],
    "freetext": ["notes", "comment", "comments", "description", "narrative", "remarks"],
}


def name_hint(column_name: str) -> str | None:
    lowered = column_name.lower()
    for hint_type, keywords in NAME_HINTS.items():
        if any(kw in lowered for kw in keywords):
            return hint_type
    return None


# --- Value-pattern heuristics (regex, applied inside the script only) ------------------

PATTERNS = {
    "email": re.compile(r"^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$"),
    "phone_us": re.compile(r"^\+?1?[\s.-]?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}$"),
    "ssn": re.compile(r"^\d{3}-?\d{2}-?\d{4}$"),
    "zip_us": re.compile(r"^\d{5}(-\d{4})?$"),
    "date_iso": re.compile(r"^\d{4}-\d{2}-\d{2}$"),
    "date_us": re.compile(r"^\d{1,2}/\d{1,2}/\d{2,4}$"),
    "street_address": re.compile(
        r"^\d+\s+\w+.*\b(st|street|ave|avenue|rd|road|dr|drive|ln|lane|way|ct|court|blvd|hwy|route|rt)\b",
        re.IGNORECASE,
    ),
    "credit_card": re.compile(r"^\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}$"),
    "ipv4": re.compile(r"^(\d{1,3}\.){3}\d{1,3}$"),
    "mac_address": re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$"),
    "url": re.compile(r"^https?://\S+$"),
    # VIN: 17 chars, excludes I/O/Q to avoid confusion with 1/0.
    "vin": re.compile(r"^[A-HJ-NPR-Z0-9]{17}$"),
    # Weak heuristic: two or three title-case tokens, letters only — catches
    # "Jane Doe" style full names. High false-positive rate on other
    # free-text fields; treat as a low-confidence signal, not proof.
    "person_name_like": re.compile(r"^[A-Z][a-z]+(\s[A-Z][a-z]+){1,2}$"),
}


def _match_rate(series: pd.Series, pattern: re.Pattern, sample_size: int = 500) -> float:
    """Return the fraction of non-null values matching `pattern`.

    Samples up to `sample_size` non-null values for speed on large columns.
    Never returns or logs the values themselves.
    """
    non_null = series.dropna().astype(str)
    if len(non_null) == 0:
        return 0.0
    sample = non_null.sample(min(sample_size, len(non_null)), random_state=0)
    matches = sample.str.match(pattern)
    return float(matches.mean())


def looks_like_freetext(series: pd.Series, min_avg_words: float = 6.0) -> bool:
    """Flag a string column as likely narrative/free-text (a risk flag, not
    a PII match -- see limitation #1 in the module docstring). Based on
    average word count and length variability, never on content.
    """
    non_null = series.dropna().astype(str)
    if len(non_null) == 0:
        return False
    sample = non_null.sample(min(500, len(non_null)), random_state=0)
    avg_words = sample.str.split().str.len().mean()
    return bool(avg_words >= min_avg_words)


def classify_numeric_column(series: pd.Series) -> str | None:
    """Weak plausible-range heuristics for numeric columns (limitation #3).
    Returns a hint string or None -- never a value, only a classification.
    """
    non_null = series.dropna()
    if len(non_null) == 0:
        return None
    is_int_like = (non_null == non_null.round()).mean() > 0.99
    lo, hi = non_null.min(), non_null.max()

    if is_int_like and 0 <= lo and hi <= 120:
        return "age_like"
    if is_int_like and 1850 <= lo and hi <= 2100:
        return "year_like"
    if is_int_like and 10000 <= lo and hi <= 99999:
        return "zip_like"
    if -90 <= lo and hi <= 90 and not is_int_like:
        return "latitude_like"
    if -180 <= lo and hi <= 180 and not is_int_like and (lo < -90 or hi > 90):
        return "longitude_like"
    if not is_int_like and lo >= 0 and (non_null.round(2) == non_null).mean() > 0.9:
        return "currency_like"
    return None


def classify_columns(df: pd.DataFrame, match_threshold: float = 0.6) -> dict:
    """Classify each column's likely PII type without exposing raw values.

    Returns a JSON-serializable dict:
        {
          "col_name": {
            "dtype": "...",
            "n_unique": int,
            "null_pct": float,
            "name_hint": "email" | None,
            "value_hint": "email" | None,
            "value_match_rate": float,
            "numeric_hint": "age_like" | None,
            "is_freetext": bool,
            "likely_pii": bool,
          },
          ...
        }
    """
    report = {}
    for col in df.columns:
        series = df[col]
        hint = name_hint(col)

        best_pattern_type = None
        best_rate = 0.0
        is_freetext = False
        numeric_hint = None

        if series.dtype == object or pd.api.types.is_string_dtype(series):
            for pattern_type, pattern in PATTERNS.items():
                rate = _match_rate(series, pattern)
                if rate > best_rate:
                    best_rate = rate
                    best_pattern_type = pattern_type
            is_freetext = looks_like_freetext(series)
        elif pd.api.types.is_numeric_dtype(series):
            numeric_hint = classify_numeric_column(series)

        value_hint = best_pattern_type if best_rate >= match_threshold else None

        report[col] = {
            "dtype": str(series.dtype),
            "n_unique": int(series.nunique(dropna=True)),
            "null_pct": round(float(series.isna().mean()) * 100, 2),
            "name_hint": hint,
            "value_hint": value_hint,
            "value_match_rate": round(best_rate, 3),
            "numeric_hint": numeric_hint,
            "is_freetext": is_freetext,
            "likely_pii": bool(hint or value_hint or is_freetext),
        }

    log_release(
        artifact="column_classification.json",
        description="per-column dtype/cardinality/null%/PII-hint/match-rate/freetext-flag (no matched values)",
        slice="all columns",
        n_columns=len(report),
    )
    return report


def preview_matches(df: pd.DataFrame, column: str, pattern_type: str, n: int = 5):
    """DEV-ONLY helper to sanity-check a regex against a couple of real
    examples while building this module. Do NOT call this from a
    sensitive-flow profiling script, and do NOT let its output land in a
    saved file or model-visible output — it exists for a human running the
    script interactively, not for the model to read back.
    """
    pattern = PATTERNS[pattern_type]
    series = df[column].dropna().astype(str)
    matches = series[series.str.match(pattern)]
    return matches.head(n).tolist()
