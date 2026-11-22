"""Follow-up questions: rewriting them and carrying earlier filters forward."""

import re
import streamlit as st
from llm import ask_gemma
from sql_helpers import add_where, get_where, has_compound, squash, tables_of

def previous_messages():
    """Messages before the current question.
    The current question is appended to the chat before the AI runs,
    so it is always the last item and must not count as history.
    """
    return st.session_state.messages[:-1]

def last_successful_turn():
    """The most recent answered question, with the SQL that answered it."""
    messages = previous_messages()
    for i in range(len(messages) - 1, -1, -1):
        message = messages[i]
        if message["role"] == "assistant" and message.get("sql"):

            # Prefer the fully written-out question, because a short
            # follow-up such as "sort them" means nothing on its own.
            question = message.get("standalone") or ""
            if (
                not question
                and i > 0
                and messages[i - 1]["role"] == "user"
            ):
                question = messages[i - 1]["content"]
            return {
                "question": question,
                "sql": message["sql"]
            }
    return None

def rewrite_question(question):
    """Turn a follow-up such as "sort them by rating" into a complete
    question that carries the earlier filters with it."""
    last = last_successful_turn()
    if not last:
        return question
    prompt = f"""
You rewrite follow-up questions so they can be understood on their own.
PREVIOUS QUESTION:
{last["question"]}
PREVIOUS SQL:
{last["sql"]}
NEW QUESTION:
{question}

TASK:
If the NEW QUESTION refers to the previous results (for example with
"them", "those", "these", "it", "same", "that", or because it only
asks to sort, filter, limit or add something), rewrite it as one
complete question that keeps the filters of the previous question.

If the NEW QUESTION is already complete and asks about something
new, return it exactly as written.

Return only the question. No explanation. No quotes.

EXAMPLE:
Previous question: Show movies released in 2015
New question: sort them by rating
Rewritten: Show movies released in 2015 sorted by rating
"""
    try:
        rewritten = ask_gemma(prompt)
    except Exception:
        return question
    rewritten = re.sub(
        r"^\s*(rewritten( question)?|question)\s*:\s*",
        "",
        rewritten.strip(),
        flags=re.IGNORECASE
    )
    lines = [
        line.strip().strip('"').strip()
        for line in rewritten.splitlines()
        if line.strip()
    ]

    # If the answer looks wrong, fall back to what the user typed.
    if not lines or len(lines[0]) > 300:
        return question
    return lines[0]

FOLLOWUP_WORDS = re.compile(
    r"\b(them|those|these|same|above|previous|of them|among them)\b",
    re.IGNORECASE
)
FOLLOWUP_STARTS = re.compile(
    r"^\s*(now|then|also|and|only|sort|order|rank|filter|limit|"
    r"which of)\b",
    re.IGNORECASE
)
def is_followup(question):
    """True when the question talks about the previous results."""
    if re.search(r"\binstead\b", question, re.IGNORECASE):
        return False
    return bool(
        FOLLOWUP_WORDS.search(question)
        or FOLLOWUP_STARTS.search(question)
    )
def carry_filters(question, sql):
    """Return (sql, carried). If this is a follow-up and the new SQL
    dropped the earlier WHERE condition, put it back and report it."""
    last = last_successful_turn()
    if not last or not is_followup(question):
        return sql, None
    old_sql = last["sql"]

    # Keep it safe: skip WITH queries and UNION-style queries.
    for query in (old_sql, sql):
        if query.lstrip().upper().startswith("WITH"):
            return sql, None
        if has_compound(query):
            return sql, None
    old_where = get_where(old_sql)
    if not old_where:
        return sql, None
    
    # Only when the new query reads the same table(s).
    if not tables_of(old_sql) <= tables_of(sql):
        return sql, None

    # The model already kept the filter.
    if squash(old_where) in squash(sql):
        return sql, None
    return add_where(sql, old_where), old_where
def build_conversation_context():
    history = []
    for message in previous_messages()[-8:]:
        if message["role"] == "user":
            history.append(
                f"User: {message['content']}"
            )
        else:
            if message.get("sql"):
                history.append(
                    f"Previous SQL: {message['sql']}"
                )
            if message.get("result") is not None:
                result = message["result"]
                history.append(
                    f"Previous result columns: "
                    f"{list(result.columns)}"
                )
                history.append(
                    f"Previous result sample: "
                    f"{result.head(3).to_dict(orient='records')}"
                )
    return "\n".join(history)