"""Generating, validating, running and repairing SQL."""
import pandas as pd
import re
import sqlite3
import streamlit as st
from config import MAX_ROWS
from conversation import (
    build_conversation_context,
    carry_filters,
    last_successful_turn,
    rewrite_question
)
from llm import ask_gemma
from schema import build_schema_text


def generate_sql(question):
    context = build_conversation_context()
    schema = build_schema_text()
    last = last_successful_turn()
    last_sql = last["sql"] if last else None
    prompt = f"""
You are an expert Text-to-SQL assistant.
Convert the user's question into one SQLite query.
DATABASE TABLES AND SCHEMA:
{schema}

PREVIOUS CONVERSATION:
{context if context else "No previous conversation."}

LAST SUCCESSFUL QUERY (the results the user was just looking at):
{last_sql if last_sql else "None."}

RULES:

1. Use only the tables listed above.
2. Use only columns in the schema.
3. Generate valid SQLite SQL.
4. Return only one SQL query.
5. Only SELECT statements are allowed.
6. Never use INSERT, UPDATE, DELETE, DROP or other modifications.
7. Never invent columns.
8. Use SELECT DISTINCT for unique values.
9. Use COUNT for counting.
10. Use ORDER BY and LIMIT for top N.
11. Include relevant columns in SELECT.
12. A follow-up question refers to the previous results with words
    such as "them", "those", "these", "it", "same", "that", "now",
    "also", "only", "sort", "filter" or "instead". For a follow-up,
    START from the LAST SUCCESSFUL QUERY: keep its FROM, JOIN and
    WHERE conditions so the same rows are being discussed, and change
    only what the user asks for (sorting, an extra filter, other
    columns, a limit).
13. When the user asks to sort or rank the previous results, keep the
    previous WHERE conditions and add or change ORDER BY. Add any
    column needed for the sort to the SELECT list.
14. Do not explain the query.
15. Do not use markdown.
16. Do not write anything before the SQL query.
17. First word must be SELECT or WITH.
18. If the question only concerns one table, query only that table.
19. If the question needs data from more than one table, JOIN them
    on columns that clearly mean the same thing (see the shared
    columns list).
20. When joining, prefix every column with its table name,
    for example movies.title.
21. The user may refer to a table by its file name
    (for example "the amazon file"); match it to the right table.
22. If the question is complete and about something new, ignore the
    LAST SUCCESSFUL QUERY.
23. If the user asks for a measure that is not a column (profit,
    profitability, margin, ratio, per-unit value), calculate it with
    an expression built from real columns in the schema, give it a
    clear alias, include it in SELECT, and sort by it when asked.
    For example, profit is revenue minus budget, and profitability is
    profit divided by budget. Use * 1.0 to avoid integer division and
    NULLIF(column, 0) to avoid dividing by zero.
24. Follow the "Notes about columns" in the schema. Copy listed values
    with their exact spelling, and match columns that hold several
    values in one cell with LIKE '%value%'.

USER QUESTION:
{question}

SQL:
"""
    raw = ask_gemma(prompt)
    raw = re.sub(
        r"```(?:sql)?",
        "",
        raw,
        flags=re.IGNORECASE
    )
    raw = raw.replace("```", "").strip()
    match = re.search(
        r"\b(?:SELECT|WITH)\b",
        raw,
        re.IGNORECASE
    )
    if not match:
        raise ValueError(
            "Gemma did not return a valid SQL query:\n" + raw
        )
    sql = raw[match.start():].strip()

    # SQLite execute() also rejects multiple statements.
    sql = sql.rstrip(";").strip()
    if ";" in sql:
        raise ValueError("Multiple SQL statements are not allowed.")
    return sql

def validate_sql(sql):
    if not re.match(
        r"^\s*(SELECT|WITH)\b",
        sql,
        re.IGNORECASE
    ):
        return False, "Only SELECT queries are allowed."
    if ";" in sql:
        return False, "Multiple SQL statements are not allowed."
    return True, ""

def execute_sql(sql):
    conn = st.session_state.conn
    valid, error = validate_sql(sql)
    if not valid:
        raise ValueError(error)

    # SQLite authorizer: allow only read operations.
    allowed_actions = {
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
        sqlite3.SQLITE_RECURSIVE
    }

    def authorizer(action, arg1, arg2, database, trigger):

        if action in allowed_actions:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY
    conn.set_authorizer(authorizer)
    try:

        # Add a result limit to prevent huge outputs.
        final_sql = sql
        if not re.search(
            r"\bLIMIT\b",
            sql,
            re.IGNORECASE
        ):
            final_sql = f"SELECT * FROM ({sql}) LIMIT {MAX_ROWS}"
        result = pd.read_sql_query(
            final_sql,
            conn
        )
        return result
    finally:
        conn.set_authorizer(None)

def repair_sql(question, bad_sql, error):
    schema = build_schema_text()
    prompt = f"""
You are a SQLite SQL debugging expert.
The following query failed.
DATABASE TABLES AND SCHEMA:
{schema}

USER QUESTION:
{question}

FAILED SQL:
{bad_sql}

ERROR:
{error}

Fix the query.
RULES:
1. Return only one SQLite SELECT query.
2. Use only the given tables and columns.
3. Do not use destructive operations.
4. Do not explain anything.
5. First word must be SELECT or WITH.
"""
    raw = ask_gemma(prompt)
    raw = re.sub(
        r"```(?:sql)?",
        "",
        raw,
        flags=re.IGNORECASE
    )
    raw = raw.replace("```", "").strip()
    match = re.search(
        r"\b(?:SELECT|WITH)\b",
        raw,
        re.IGNORECASE
    )
    if not match:
        raise ValueError("Gemma could not repair the SQL.")
    return raw[match.start():].strip().rstrip(";")

def run_query(question):
    # "sort them by profit" becomes a complete question first, so the
    # earlier filters (for example the genre) are not lost.
    standalone = rewrite_question(question)

    sql = generate_sql(standalone)

    # If the model forgot the earlier filter, put it back.
    sql, carried = carry_filters(question, sql)
    try:
        result = execute_sql(sql)
    except Exception as first_error:

        # One automatic correction attempt.
        corrected_sql = repair_sql(
            standalone,
            sql,
            str(first_error)
        )
        corrected_sql, carried = carry_filters(question, corrected_sql)
        result = execute_sql(corrected_sql)
        sql = corrected_sql
    return sql, result, standalone, carried