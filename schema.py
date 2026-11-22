"""Describes the loaded tables to the model (columns, sample values, example questions)."""
import pandas as pd
import re
import streamlit as st
def short_value(value, limit=40):
    text = str(value)
    return text if len(text) <= limit else text[:limit] + "..."

def column_hints(df, max_listed=15):
    """Short notes about text columns, written from the data itself.

    The AI only sees column names and one example row, so it has to
    guess exact spellings and whether a cell holds one value or several.
    These notes tell it, for each dataset, without anything hard-coded.
    """
    hints = []

    def quote(value):
        return "'" + value.replace("'", "''") + "'"
    for col in df.columns:
        series = df[col]
        if not (
            series.dtype == object
            or pd.api.types.is_string_dtype(series)
        ):
            continue
        values = series.dropna().astype(str).str.strip()
        values = values[values != ""]
        if values.empty:
            continue

        # ---- Several values inside one cell, e.g. "Comedy, Drama" ----
        sample = values.head(20000)
        multi = None
        for sep in [",", "|", ";"]:
            if sample.str.contains(sep, regex=False).mean() < 0.1:
                continue
            pieces = sample.str.split(sep).explode().str.strip()
            pieces = pieces[pieces != ""]
            if (
                1 < pieces.nunique() <= 40
                and pieces.nunique() < sample.nunique()
            ):
                multi = (sep, pieces)
                break
        if multi:
            sep, pieces = multi
            line = (
                f"- {col}: one cell can hold several values separated "
                f"by '{sep}'. Match with LIKE '%value%', never with =."
            )
            top = pieces.value_counts().index.tolist()
            if len(top) <= 25 and pieces.str.len().max() <= 40:
                line += (
                    " Values: "
                    + ", ".join(quote(v) for v in top)
                    + "."
                )
            hints.append(line)
            continue

        # ---- Few different values: list the exact spellings ----
        if (
            values.nunique() <= max_listed
            and values.str.len().max() <= 40
        ):
            listed = values.value_counts().index.tolist()
            hints.append(
                f"- {col}: one of "
                + ", ".join(quote(v) for v in listed)
                + "."
            )
    return hints

EXAMPLE_LIMIT = 6
MEASURE_WORDS = (
    "revenue", "sales", "profit", "price", "budget", "gross",
    "amount", "cost", "rating", "score", "quantity", "salary", "income"
)

CATEGORY_WORDS = (
    "genre", "category", "type", "region", "segment", "country",
    "state", "brand", "department", "status", "city"
)

# Columns that are labels or codes, not something to average or group by.
SKIP_COLUMN = re.compile(
    r"(^|_)(id|index|code|zip|phone|year|date|number|no)($|_)"
)

def plain(name):
    return name.replace("_", " ")

def pick_column(candidates, words):
    """First candidate that mentions a preferred word, else the first."""
    for word in words:
        for col in candidates:
            if word in col:
                return col
    return candidates[0] if candidates else None

def measure_columns(df):
    """Number columns that are worth averaging or ranking."""
    found = []
    for col in df.columns:
        series = df[col]
        if SKIP_COLUMN.search(col):
            continue
        if (
            pd.api.types.is_bool_dtype(series)
            or not pd.api.types.is_numeric_dtype(series)
        ):
            continue
        if series.nunique() <= 10:
            continue

        # A whole-number counter (1, 2, 3, ...) is an ID. Money columns
        # can also be all different, so only skip near-consecutive ones.
        if (
            pd.api.types.is_integer_dtype(series)
            and series.is_unique
            and series.max() - series.min() + 1 <= len(series) * 1.5
        ):
            continue
        found.append(col)
    return found

def category_columns(df):
    """Text columns with a small set of single values, good to group by."""
    found = []
    for col in df.columns:
        series = df[col]
        if SKIP_COLUMN.search(col):
            continue
        if not (
            series.dtype == object
            or pd.api.types.is_string_dtype(series)
        ):
            continue
        values = series.dropna().astype(str).str.strip()
        values = values[values != ""]
        if values.empty or not (2 <= values.nunique() <= 25):
            continue
        if values.str.len().mean() > 30:
            continue

        # Skip columns holding several values per cell, like "A, B".
        sample = values.head(5000)
        if any(
            sample.str.contains(sep, regex=False).mean() >= 0.1
            for sep in [",", "|", ";"]
        ):
            continue
        found.append(col)
    return found

def file_examples(df, label):
    """Up to four sensible questions for one file, best first."""
    measures = measure_columns(df)
    categories = category_columns(df)
    measure = pick_column(measures, MEASURE_WORDS)
    category = pick_column(categories, CATEGORY_WORDS)
    examples = []
    if measure and category:
        examples.append(
            f"Average {plain(measure)} by {plain(category)} in {label}"
        )
    if measures:
        ranked = pick_column(
            [m for m in measures if m != measure] or measures,
            MEASURE_WORDS
        )
        examples.append(
            f"Show the top 10 rows in {label} by {plain(ranked)}"
        )
    if category:
        examples.append(
            f"Which {plain(category)} values are in {label}?"
        )
    examples.append(f"How many rows are in {label}?")
    return examples

def build_examples(datasets):
    """Mix the files' questions so each loaded file gets a turn."""
    lists = [entry.get("examples") or [] for entry in datasets.values()]
    chosen = []
    for position in range(max([len(item) for item in lists], default=0)):
        for item in lists:
            if position < len(item) and len(chosen) < EXAMPLE_LIMIT:
                chosen.append(item[position])
    return chosen

def build_schema_text():
    """Describe every loaded table so the AI can query them together."""
    datasets = st.session_state.datasets
    parts = []
    for label, entry in datasets.items():
        df = entry["df"]
        sample = {
            col: short_value(df[col].iloc[0])
            for col in list(df.columns)[:12]
        }
        hints = entry.get("hints") or []
        notes = (
            "Notes about columns:\n" + "\n".join(hints) + "\n"
            if hints else ""
        )
        parts.append(
            f'TABLE "{entry["table"]}" '
            f'(from file {label}, {len(df):,} rows)\n'
            f'{entry["schema_text"]}\n'
            f'{notes}'
            f'Example row: {sample}'
        )

    # Columns that appear in more than one table are likely join keys.
    seen = {}
    for entry in datasets.values():
        for col in entry["df"].columns:
            seen.setdefault(col, []).append(entry["table"])
    shared = [
        f'- "{col}" appears in: {", ".join(tables)}'
        for col, tables in seen.items()
        if len(tables) > 1
    ]
    text = "\n\n".join(parts)
    if shared:
        text += "\n\nCOLUMNS SHARED BETWEEN TABLES (possible join keys):\n"
        text += "\n".join(shared)
    return text