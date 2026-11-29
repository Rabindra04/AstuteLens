<p align="center">
  <img src="assets/astutelens-logo-animated.svg" alt="AstuteLens" width="480">
</p>

AstuteLens is a small app I built to ask questions about CSV and Excel files in Natural Language. You type something like **"which category has the highest average rating?"** and it writes the SQL,runs it and shows a table,a chart and a short explanation.

It runs on my own machine using a local model (`gemma3:4b` through Ollama), so the data never leaves the laptop and there's no API key.

## What it can do
- Answer questions about a CSV or Excel file and show the SQL it used
- Load several files at once and answer questions across them (joins)
- Handle follow-ups like "now sort them by profit" without losing the earlier filter
- Pick a chart that suits the result (bar, line, pie, scatter, histogram, box) and let you switch it
- Explain the query in plain language
- Download the result as CSV

## Running it
You need Python 3.10+ and [Ollama](https://ollama.com/download).

```bash
git clone https://github.com/Rabindra04/AstuteLens.git
cd AstuteLens

ollama pull gemma3:4b

python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

python -m streamlit run app.py
```

(On macOS or Linux, activate with `source .venv/bin/activate`.)

Then open http://localhost:8501, enter your name and upload a file from the sidebar. The first answer is slow because the model has to load. After that it's faster. If you want a different model, change `MODEL` in `config.py`.

## How it works
Your question goes to the model along with a description of the tables. The model writes a SQL query which is checked and run. If it fails, the error is sent back to the model for one more try. The result then gets a chart and an explanation.

Two things I cared about:

- **It can't change your data.** Only a single `SELECT` is allowed, and the database connection is read-only while the query runs.
- **Follow-up questions work.** A short question like "only the top 5" is turned into a full question first and earlier filters are added back if the model forgets them.

Charts are chosen by simple rules based on the columns in the result, so they don't need another call to the model. You can also switch the chart type from the buttons above the chart (for example bar to box plot) and pick the one you like.

## Things to know
A 4B model is quick and private, but it sometimes writes wrong SQL on harder questions,so check the query it shows. Data is kept in memory only for the session and it's meant for files that fit comfortably in memory.

I tested it mainly on a movies dataset and an Amazon India products dataset. Real-world files are messy, so it handles things like non-UTF-8 files and prices written as `₹1,299`.

## Code layout

```
app.py            the app: page, sidebar, chat
config.py         model name, row limit, colours
styles.css        the theme
data.py           reads files, cleans columns, builds the tables
schema.py         describes the tables to the model
conversation.py   follow-up questions
sql_engine.py     generate, check, run and repair SQL
sql_helpers.py    small SQL text helpers
charts.py         picks and draws charts
insights.py       explanations
llm.py            talks to Ollama
logo.py, ui.py    logo and small UI helpers
```
---

Built by Rabindra Mohan Sahoo · [GitHub](https://github.com/Rabindra04)

## Accuracy

I wrote a benchmark (`benchmark.py`) with 71 questions on two datasets, each checked against a known-correct SQL query. With `gemma3:4b`, 62 of 71 answers (87%) gave the correct result, and every query ran without error. The misses are mostly questions like "highest value" or "how many different…", where the model picks the wrong SQL pattern.