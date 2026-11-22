"""Reading uploaded files, cleaning columns and loading datasets into SQLite."""

import pandas as pd
import re
import sqlite3
import streamlit as st
from io import BytesIO
from pathlib import Path
from schema import column_hints, file_examples

def clean_columns(df):
    df = df.copy()
    used = set()
    new_columns = []
    for original in df.columns:
        name = str(original).strip().lower()
        name = re.sub(
            r"[^a-zA-Z0-9_]+",
            "_",
            name
        )
        name = name.strip("_")
        if not name:
            name = "column"
        if name[0].isdigit():
            name = "col_" + name
        base = name
        counter = 2
        while name in used:
            name = f"{base}_{counter}"
            counter += 1
        used.add(name)
        new_columns.append(name)
    df.columns = new_columns
    return df

def read_dataset(file_bytes, filename):
    extension = Path(filename).suffix.lower()
    if extension == ".csv":

        # Many CSVs (Excel exports, Superstore, older files) are not
        # UTF-8. Try the common encodings in order; latin-1 accepts any
        # byte, so one of them always works.
        df = None
        for encoding in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                df = pd.read_csv(
                    BytesIO(file_bytes),
                    encoding=encoding
                )
                break
            except UnicodeDecodeError:
                continue
    elif extension in [".xlsx", ".xls"]:
        df = pd.read_excel(
            BytesIO(file_bytes)
        )
    else:
        raise ValueError(
            "Please upload a CSV or Excel file."
        )
    if df.empty:
        raise ValueError("The uploaded dataset is empty.")
    if len(df.columns) == 0:
        raise ValueError("No columns found in the dataset.")
    df = clean_columns(df)

    # Prices, discounts and counts often arrive as text such as
    # "₹1,099", "64%" or "24,269". Convert them to real numbers so
    # sorting, averages and charts work. Only runs if the columns exist.
    def to_number(series):
        cleaned = series.astype(str).str.replace("[₹,%]", "", regex=True)
        numbers = pd.to_numeric(cleaned, errors="coerce")

        # Convert only when most of the column really is numeric. A text
        # column that happens to be called "rating" (PG, R, ...) is kept.
        if numbers.notna().sum() >= 0.8 * series.notna().sum():
            return numbers
        return series
    for col in [
        "discounted_price", "actual_price", "discount_percentage",
        "rating_count", "rating"
    ]:
        if col in df.columns:
            df[col] = to_number(df[col])
    return df

def get_connection():
    """One shared in-memory database; every dataset is its own table."""
    if st.session_state.conn is None:
        st.session_state.conn = sqlite3.connect(
            ":memory:",
            check_same_thread=False
        )
    return st.session_state.conn

def make_table_name(filename, taken):

    """Turn a file name into a safe, unique SQL table name."""

    name = re.sub(
        r"[^a-z0-9_]+",
        "_",
        Path(filename).stem.lower()
    ).strip("_")
    if not name:
        name = "data"
    if name[0].isdigit():
        name = "t_" + name
    base = name
    counter = 2
    while name in taken:
        name = f"{base}_{counter}"
        counter += 1
    return name

def create_table(df, table):
    conn = get_connection()
    df.to_sql(
        table,
        conn,
        index=False,
        if_exists="replace"
    )
    schema = pd.read_sql_query(
        f'PRAGMA table_info("{table}")',
        conn
    )
    return "\n".join(
        f"- {row['name']} ({row['type']})"
        for _, row in schema.iterrows()
    )

def add_dataset(df, filename, signature):
    datasets = st.session_state.datasets

    # Same file name, different content: keep both.
    label = filename
    counter = 2
    while label in datasets:
        label = f"{Path(filename).stem} ({counter}){Path(filename).suffix}"
        counter += 1
    table = make_table_name(
        filename,
        {entry["table"] for entry in datasets.values()}
    )
    schema_text = create_table(df, table)
    datasets[label] = {
        "table": table,
        "df": df,
        "schema_text": schema_text,
        "hints": column_hints(df),
        "examples": file_examples(df, label),
        "signature": signature
    }
    st.session_state.dataset_error = None
    return label

def remove_dataset(label):
    entry = st.session_state.datasets.pop(label)
    get_connection().execute(
        f'DROP TABLE IF EXISTS "{entry["table"]}"'
    )

    # Old answers may point at the dropped table, so start fresh.
    st.session_state.messages = []