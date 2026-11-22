"""AI explanations of the SQL and short insights on a result."""
from llm import ask_gemma
def explain_sql(sql):
    prompt = f"""
Explain this SQLite query in simple English.
SQL:
{sql}
Explain:
1. Which table it uses.
2. Which columns it selects.
3. What conditions it applies.
4. How it sorts or groups results.

Use short, beginner-friendly language.
Do not invent anything.
"""
    return ask_gemma(prompt)

def generate_insights(question, result):

    sample = result.head(30).to_dict(
        orient="records"
    )
    prompt = f"""
You are a data analyst.
USER QUESTION:
{question}

RESULT COLUMNS:
{list(result.columns)}

NUMBER OF RESULT ROWS:
{len(result)}

RESULT SAMPLE:
{sample}

Explain the result in simple English.
Include:
- What the result tells us.
- Important patterns or trends, if visible.
- Interesting observations, if supported by the data.

Never invent statistics.
Never claim a trend unless the provided data supports it.
If there is not enough information, say so.
Keep your answer concise.
"""
    return ask_gemma(prompt)