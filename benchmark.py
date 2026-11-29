import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

import pandas as pd
import streamlit as st


class SessionState(dict):
    """Stands in for st.session_state, which only works inside `streamlit run`."""

    __getattr__ = dict.get

    def __setattr__(self, key, value):
        self[key] = value


st.session_state = SessionState(
    messages=[], conn=None, dataset_error=None,
    pending_question=None, username="benchmark", datasets={}
)

import llm  # noqa: E402  (must come after the session state is replaced)
from data import add_dataset, read_dataset  # noqa: E402
from sql_engine import run_query  # noqa: E402


# ------------------------------------------------------------------
# Questions. {t} is replaced by the table name of the loaded file.
# Each entry: (category, question, gold SQL)
# ------------------------------------------------------------------

AMAZON_QUESTIONS = [
    ("count", "How many products are in the file?",
     "SELECT COUNT(*) FROM {t}"),
    ("count", "How many unique products are there?",
     "SELECT COUNT(DISTINCT product_id) FROM {t}"),
    ("filter", "How many products have a rating above 4.5?",
     "SELECT COUNT(*) FROM {t} WHERE rating > 4.5"),
    ("filter", "How many products have a rating of exactly 5?",
     "SELECT COUNT(*) FROM {t} WHERE rating = 5"),
    ("filter", "How many products have a discount of more than 50%?",
     "SELECT COUNT(*) FROM {t} WHERE discount_percentage > 50"),
    ("filter", "How many products have more than 10000 ratings?",
     "SELECT COUNT(*) FROM {t} WHERE rating_count > 10000"),
    ("filter", "How many products have a discounted price below 500?",
     "SELECT COUNT(*) FROM {t} WHERE discounted_price < 500"),
    ("filter", "How many products have an actual price above 10000?",
     "SELECT COUNT(*) FROM {t} WHERE actual_price > 10000"),
    ("filter", "How many products have a rating above 4.5 and more than 20000 ratings?",
     "SELECT COUNT(*) FROM {t} WHERE rating > 4.5 AND rating_count > 20000"),
    ("text", "How many products have USB in the product name?",
     "SELECT COUNT(*) FROM {t} WHERE product_name LIKE '%USB%'"),
    ("text", "How many products are in the Electronics category?",
     "SELECT COUNT(*) FROM {t} WHERE category LIKE '%Electronics%'"),
    ("text", "How many products are in the Computers&Accessories category?",
     "SELECT COUNT(*) FROM {t} WHERE category LIKE '%Computers&Accessories%'"),
    ("aggregate", "What is the average rating of all products?",
     "SELECT AVG(rating) FROM {t}"),
    ("aggregate", "What is the average discounted price?",
     "SELECT AVG(discounted_price) FROM {t}"),
    ("aggregate", "What is the average actual price?",
     "SELECT AVG(actual_price) FROM {t}"),
    ("aggregate", "What is the highest actual price?",
     "SELECT MAX(actual_price) FROM {t}"),
    ("aggregate", "What is the lowest discounted price?",
     "SELECT MIN(discounted_price) FROM {t}"),
    ("aggregate", "What is the maximum discount percentage?",
     "SELECT MAX(discount_percentage) FROM {t}"),
    ("aggregate", "What is the total number of ratings across all products?",
     "SELECT SUM(rating_count) FROM {t}"),
    ("aggregate", "What is the average rating of products with a discount above 50%?",
     "SELECT AVG(rating) FROM {t} WHERE discount_percentage > 50"),
    ("top-n", "Show the 5 products with the highest actual price.",
     "SELECT product_name FROM {t} ORDER BY actual_price DESC LIMIT 5"),
    ("top-n", "Show the top 5 products by number of ratings.",
     "SELECT product_name FROM {t} /*set*/ ORDER BY rating_count DESC LIMIT 5"),
    ("top-n", "Which product has the highest actual price?",
     "SELECT product_name FROM {t} ORDER BY actual_price DESC LIMIT 1"),
    ("top-n", "What are the 10 lowest discounted prices?",
     "SELECT discounted_price FROM {t} ORDER BY discounted_price ASC LIMIT 10"),
    ("derived", "What is the average amount saved per product (actual price minus discounted price)?",
     "SELECT AVG(actual_price - discounted_price) FROM {t}"),
    ("derived", "How many products have a saving of more than 1000 rupees (actual price minus discounted price)?",
     "SELECT COUNT(*) FROM {t} WHERE actual_price - discounted_price > 1000"),
    ("distinct", "Which different rating values exist?",
     "SELECT DISTINCT rating FROM {t}"),
]

# (first question, follow-up, gold SQL for the follow-up)
AMAZON_FOLLOWUPS = [
    ("Show products with a rating above 4.5",
     "How many of them have more than 10000 ratings?",
     "SELECT COUNT(*) FROM {t} WHERE rating > 4.5 AND rating_count > 10000"),
    ("Show products with a discount above 70%",
     "Now sort them by rating and show the top 5",
     "SELECT rating FROM {t} WHERE discount_percentage > 70 ORDER BY rating DESC LIMIT 5"),
    ("Show products with Cable in the product name",
     "What is the average rating of those?",
     "SELECT AVG(rating) FROM {t} WHERE product_name LIKE '%Cable%'"),
]

AMAZON_COLUMNS = {
    "product_id", "product_name", "category", "discounted_price",
    "actual_price", "discount_percentage", "rating", "rating_count"
}


MOVIE_QUESTIONS = [
    ("count", "How many movies are in the file?",
     "SELECT COUNT(*) FROM {t}"),
    ("count", "How many movies were released in 2010?",
     "SELECT COUNT(*) FROM {t} WHERE year = 2010"),
    ("count", "How many different lead studios are there?",
     "SELECT COUNT(DISTINCT leadstudio) FROM {t}"),
    ("filter", "How many movies have a Rotten Tomatoes score above 80?",
     "SELECT COUNT(*) FROM {t} WHERE rottentomatoes > 80"),
    ("filter", "How many movies have an audience score above 90?",
     "SELECT COUNT(*) FROM {t} WHERE audiencescore > 90"),
    ("filter", "How many movies have a budget above 100?",
     "SELECT COUNT(*) FROM {t} WHERE budget > 100"),
    ("filter", "How many Action movies are there?",
     "SELECT COUNT(*) FROM {t} WHERE genre LIKE '%Action%'"),
    ("filter", "How many movies were made by Disney?",
     "SELECT COUNT(*) FROM {t} WHERE leadstudio = 'Disney'"),
    ("filter", "How many movies were released after 2010?",
     "SELECT COUNT(*) FROM {t} WHERE year > 2010"),
    ("filter", "How many Comedy movies have a Rotten Tomatoes score above 70?",
     "SELECT COUNT(*) FROM {t} WHERE genre LIKE '%Comedy%' AND rottentomatoes > 70"),
    ("filter", "How many Action movies have a worldwide gross above 500?",
     "SELECT COUNT(*) FROM {t} WHERE genre LIKE '%Action%' AND worldgross > 500"),
    ("aggregate", "What is the average Rotten Tomatoes score?",
     "SELECT AVG(rottentomatoes) FROM {t}"),
    ("aggregate", "What is the average audience score?",
     "SELECT AVG(audiencescore) FROM {t}"),
    ("aggregate", "What is the highest worldwide gross?",
     "SELECT MAX(worldgross) FROM {t}"),
    ("aggregate", "What is the lowest budget?",
     "SELECT MIN(budget) FROM {t}"),
    ("aggregate", "What is the total worldwide gross of all movies?",
     "SELECT SUM(worldgross) FROM {t}"),
    ("aggregate", "What is the average budget of Action movies?",
     "SELECT AVG(budget) FROM {t} WHERE genre LIKE '%Action%'"),
    ("top-n", "Show the 5 movies with the highest worldwide gross.",
     "SELECT movie FROM {t} ORDER BY worldgross DESC LIMIT 5"),
    ("top-n", "Which movie has the highest profitability?",
     "SELECT movie FROM {t} ORDER BY profitability DESC LIMIT 1"),
    ("top-n", "What are the 5 highest audience scores?",
     "SELECT audiencescore FROM {t} ORDER BY audiencescore DESC LIMIT 5"),
    ("group", "What is the average Rotten Tomatoes score for each genre?",
     "SELECT genre, AVG(rottentomatoes) FROM {t} GROUP BY genre"),
    ("group", "How many movies are there in each genre?",
     "SELECT genre, COUNT(*) FROM {t} GROUP BY genre"),
    ("group", "Which lead studio has the most movies?",
     "SELECT leadstudio FROM {t} GROUP BY leadstudio ORDER BY COUNT(*) DESC LIMIT 1"),
    ("derived", "How many movies made a profit (worldwide gross greater than budget)?",
     "SELECT COUNT(*) FROM {t} WHERE worldgross > budget"),
    ("derived", "What is the average of worldwide gross minus budget?",
     "SELECT AVG(worldgross - budget) FROM {t}"),
    ("distinct", "Which genres are in the file?",
     "SELECT DISTINCT genre FROM {t}"),
]

MOVIE_FOLLOWUPS = [
    ("Show all Action movies",
     "How many of them have a Rotten Tomatoes score above 80?",
     "SELECT COUNT(*) FROM {t} WHERE genre LIKE '%Action%' AND rottentomatoes > 80"),
    ("Show movies released in 2012",
     "Now sort them by worldwide gross and show the top 3",
     "SELECT worldgross FROM {t} WHERE year = 2012 ORDER BY worldgross DESC LIMIT 3"),
    ("Show Comedy movies",
     "What is the average audience score of those?",
     "SELECT AVG(audiencescore) FROM {t} WHERE genre LIKE '%Comedy%'"),
]

MOVIE_COLUMNS = {
    "movie", "leadstudio", "rottentomatoes", "audiencescore", "genre",
    "worldgross", "budget", "profitability", "year"
}


def auto_questions(df, table):
    """A few questions that can be written for any file from its own columns."""

    questions = [(
        "auto-count", "How many rows are in the file?",
        f"SELECT COUNT(*) FROM {table}"
    )]

    numeric = [
        c for c in df.columns
        if pd.api.types.is_numeric_dtype(df[c]) and df[c].nunique() > 10
    ]
    text = [
        c for c in df.columns
        if not pd.api.types.is_numeric_dtype(df[c])
        and 2 <= df[c].nunique() <= 30
        and df[c].astype(str).str.len().max() <= 40
        and not df[c].astype(str).str.contains(",", regex=False).any()
    ]

    if text:
        c = text[0]
        questions.append((
            "auto-distinct", f"Which different values does {c} have?",
            f"SELECT DISTINCT {c} FROM {table}"
        ))

    if numeric:
        n = numeric[0]
        median = float(df[n].median())
        questions += [
            ("auto-aggregate", f"What is the average {n}?",
             f"SELECT AVG({n}) FROM {table}"),
            ("auto-aggregate", f"What is the maximum {n}?",
             f"SELECT MAX({n}) FROM {table}"),
            ("auto-filter", f"How many rows have {n} greater than {median:g}?",
             f"SELECT COUNT(*) FROM {table} WHERE {n} > {median:g}"),
            ("auto-top-n", f"What are the 5 highest values of {n}?",
             f"SELECT {n} FROM {table} ORDER BY {n} DESC LIMIT 5"),
        ]

    if text and numeric:
        questions.append((
            "auto-group", f"What is the average {numeric[0]} for each {text[0]}?",
            f"SELECT {text[0]}, AVG({numeric[0]}) FROM {table} "
            f"GROUP BY {text[0]}"
        ))

    return questions


# ------------------------------------------------------------------
# Comparing results
# ------------------------------------------------------------------

def norm(value):
    if value is None or (isinstance(value, float) and value != value):
        return "none"
    try:
        return str(round(float(value), 2))
    except (TypeError, ValueError):
        return str(value).strip().lower()


def columns_of(df):
    return [[norm(v) for v in df.iloc[:, i]] for i in range(df.shape[1])]


def results_match(gold_df, predicted_df, ordered):
    if len(gold_df) != len(predicted_df):
        return False

    predicted = columns_of(predicted_df)

    for gold_col in columns_of(gold_df):

        if ordered:
            ok = any(gold_col == p for p in predicted)
        else:
            ok = any(sorted(gold_col) == sorted(p) for p in predicted)

        if not ok:
            return False

    return True


# ------------------------------------------------------------------
# Running
# ------------------------------------------------------------------

def ask(question, history=None):
    """Run one question the way the app does; return (sql, result, error)."""

    messages = list(history or [])
    messages.append({"role": "user", "content": question})
    st.session_state.messages = messages

    try:
        sql, result, _, _ = run_query(question)
        return sql, result, None
    except Exception as error:
        return None, None, str(error).splitlines()[0][:200]


def gold_result(sql):
    return pd.read_sql_query(sql, st.session_state.conn)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="+", help="CSV or Excel files to test on")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--out", default="benchmark_results")
    args = parser.parse_args()

    if args.model:
        llm.MODEL = args.model

    rows = []
    remaining = args.limit
    number = 0

    print(f"\nModel: {llm.MODEL}\n")

    for path in args.files:

        # Each file gets its own fresh database, so "the file" is unambiguous.
        st.session_state.conn = None
        st.session_state.datasets = {}

        path = Path(path)
        df = read_dataset(path.read_bytes(), path.name)
        label = add_dataset(df, path.name, f"bench-{path.name}")
        table = st.session_state.datasets[label]["table"]

        cases = []  # (category, question, gold_sql, first_question or None)

        for columns, questions, followups in (
            (AMAZON_COLUMNS, AMAZON_QUESTIONS, AMAZON_FOLLOWUPS),
            (MOVIE_COLUMNS, MOVIE_QUESTIONS, MOVIE_FOLLOWUPS),
        ):
            if columns <= set(df.columns):
                for category, q, gold in questions:
                    cases.append((category, q, gold.format(t=table), None))
                for first, q, gold in followups:
                    cases.append(("follow-up", q, gold.format(t=table), first))

        for category, q, gold in auto_questions(df, table):
            cases.append((category, q, gold, None))

        if remaining is not None:
            cases = cases[:remaining]
            remaining -= len(cases)

        for category, question, gold_sql, first in cases:

            number += 1
            started = time.time()
            history = None

            if first:
                first_sql, first_result, _ = ask(first)
                history = [
                    {"role": "user", "content": first},
                    {"role": "assistant", "sql": first_sql, "standalone": first,
                     "result": first_result},
                ] if first_sql else None

            sql, result, error = ask(question, history)
            seconds = time.time() - started

            correct = False

            if result is not None:
                ordered = "ORDER BY" in gold_sql.upper() and "/*set*/" not in gold_sql
                correct = results_match(gold_result(gold_sql), result, ordered)

            status = "PASS" if correct else ("ERROR" if error else "FAIL")
            print(f"{number:>3}. [{status}] {path.name}: {question}  ({seconds:.1f}s)")

            rows.append({
                "file": path.name, "category": category, "question": question,
                "follow_up_of": first, "status": status, "seconds": round(seconds, 1),
                "model_sql": sql, "gold_sql": gold_sql, "error": error,
            })

        if remaining is not None and remaining <= 0:
            break

    # ---------------- summary ----------------
    total = len(rows)
    passed = sum(r["status"] == "PASS" for r in rows)
    ran = sum(r["error"] is None for r in rows)
    average = sum(r["seconds"] for r in rows) / max(total, 1)

    by_category = defaultdict(lambda: [0, 0])
    for r in rows:
        by_category[r["category"]][1] += 1
        by_category[r["category"]][0] += r["status"] == "PASS"

    lines = [
        f"Model: {llm.MODEL}",
        f"Questions: {total}",
        f"Correct answers: {passed}/{total} ({100 * passed / max(total, 1):.0f}%)",
        f"Queries that ran without error: {ran}/{total} ({100 * ran / max(total, 1):.0f}%)",
        f"Average time per question: {average:.1f}s",
        "",
        "By category:",
    ]
    for category, (ok, n) in sorted(by_category.items()):
        lines.append(f"  {category:<16} {ok}/{n}")

    failures = [r for r in rows if r["status"] != "PASS"]
    if failures:
        lines += ["", "Not correct:"]
        for r in failures:
            lines += [
                f"  - {r['question']}",
                f"      model: {r['model_sql'] or r['error']}",
                f"      gold:  {r['gold_sql']}",
            ]

    summary = "\n".join(lines)
    print("\n" + "=" * 60 + "\n" + summary)

    Path(args.out + ".json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    Path(args.out + ".txt").write_text(summary, encoding="utf-8")
    print(f"\nSaved {args.out}.json and {args.out}.txt")


if __name__ == "__main__":
    sys.exit(main())