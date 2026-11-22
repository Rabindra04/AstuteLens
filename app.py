import hashlib
import html
import streamlit as st
from pathlib import Path
from charts import generate_chart_spec, render_chart
from data import add_dataset, read_dataset, remove_dataset
from insights import explain_sql, generate_insights
from logo import logo_compact, logo_full
from schema import build_examples
from sql_engine import run_query
from ui import queue_question, show_loading

st.set_page_config(
    page_title="AstuteLens | AI Data Analyst",
    page_icon="A",
    layout="wide"
)

# STYLING  (the stylesheet lives in styles.css)

STYLES = (Path(__file__).parent / "styles.css").read_text(encoding="utf-8")
st.markdown("\n<style>\n" + STYLES + "</style>\n", unsafe_allow_html=True)
defaults = {
    "messages": [],
    "conn": None,
    "dataset_error": None,
    "pending_question": None,
    "username": None,

    # Every loaded dataset: label -> {table, df, schema_text, signature}.
    # All of them live in one database and are queried together.

    "datasets": {}
}
for key, value in defaults.items():
    if key not in st.session_state:
        st.session_state[key] = value
if not st.session_state.username:
    _, centre, _ = st.columns([1, 1.6, 1])
    with centre:
        st.markdown(
            '<div class="gate-brand">' + logo_full("al-gate") + '</div>'
            '<div class="gate-title">What should I call you?</div>'
            '<div class="gate-sub">Enter your name to open your workspace.</div>',
            unsafe_allow_html=True
        )
        with st.form("name_form", border=False):
            entered = st.text_input(
                "Your name",
                placeholder="Your name",
                max_chars=30,
                label_visibility="collapsed"
            )
            submitted = st.form_submit_button("Continue")
        if submitted:
            cleaned = " ".join(entered.split())
            if cleaned:
                st.session_state.username = cleaned
                st.rerun()
            st.caption("Please type a name to continue.")
    st.stop()
with st.sidebar:
    st.markdown(
        '<div class="brand">' + logo_compact("al-side") + '</div>',
        unsafe_allow_html=True
    )
    st.markdown(
        '<div class="side-label">Dataset</div>',
        unsafe_allow_html=True
    )
    # The upload box decides what is loaded. Clicking the x next to a
    # file removes it from the box, and the code below then removes it
    # from the system too. Files that stay in the box are never touched.
    uploaded_files = st.file_uploader(
        "Upload CSV or Excel files",
        type=["csv", "xlsx", "xls"],
        accept_multiple_files=True,
        label_visibility="collapsed",
        key="dataset_uploader"
    )
    in_box = set()
    box_files = []
    for uploaded_file in uploaded_files or []:
        file_bytes = uploaded_file.getvalue()
        signature = hashlib.sha256(
            file_bytes
        ).hexdigest()
        in_box.add(signature)
        box_files.append(
            (uploaded_file.name, file_bytes, signature)
        )
    changed = False

    # 1. Remove datasets whose file is no longer in the box.
    for label, entry in list(st.session_state.datasets.items()):
        if entry["signature"] not in in_box:
            remove_dataset(label)
            changed = True

    # 2. Load files that are in the box but not loaded yet.
    for name, file_bytes, signature in box_files:
        known = {
            entry["signature"]
            for entry in st.session_state.datasets.values()
        }
        if signature in known:
            continue
        try:
            new_df = read_dataset(
                file_bytes,
                name
            )
            add_dataset(
                new_df,
                name,
                signature
            )
            changed = True
        except Exception as e:
            st.error(f"{name}: {e}")
    if changed:
        st.rerun()
    datasets = st.session_state.datasets
    if datasets:
        st.markdown(
            '<div class="side-label" style="margin-top:14px;">'
            f'Loaded datasets ({len(datasets)})</div>',
            unsafe_allow_html=True
        )
        for label, entry in list(datasets.items()):
            with st.expander(label):
                st.caption(
                    f"Table name: {entry['table']}  \n"
                    f"{len(entry['df']):,} rows · "
                    f"{len(entry['df'].columns)} columns"
                )
                for column in entry["df"].columns:
                    st.write(f"• {column}")
        if len(datasets) > 1:
            st.caption(
                "All datasets are searched together, so you can ask "
                "questions that combine them."
            )
    else:
        st.info(
            "Upload a CSV or Excel file to get started."
        )
    st.divider()

    # Example questions are written from the loaded files, so they
    # always match the data.
    examples = build_examples(st.session_state.datasets)
    if examples:
        st.markdown(
            '<div class="side-label">Try asking</div>',
            unsafe_allow_html=True
        )
        for i, example in enumerate(examples):
            st.button(
                example,
                key=f"side_example_{i}",
                use_container_width=True,
                on_click=queue_question,
                args=(example,)
            )
        st.divider()
    if st.button(
        "Clear conversation",
        use_container_width=True
    ):
        # Clear in place so the active dataset's saved chat is emptied.
        st.session_state.messages.clear()
        st.rerun()
st.markdown(
    '<div class="eyebrow">Local AI data analyst</div>',
    unsafe_allow_html=True
)
st.markdown(
    '<div class="hero">Ask your data a question.</div>',
    unsafe_allow_html=True
)
st.write("")
if not st.session_state.datasets:
    if st.session_state.dataset_error:
        st.error(st.session_state.dataset_error)
    st.info(
        "Upload one or more CSV or Excel files from the sidebar "
        "to get started."
    )
    st.stop()
loaded = st.session_state.datasets
names = ", ".join(f"<b>{label}</b>" for label in loaded)
st.markdown(
    f'<div class="dataset-chip">Working with {names}</div>',
    unsafe_allow_html=True
)
# One row of three boxes per dataset: name, rows, columns.
for label, entry in loaded.items():
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Dataset", label)
    with col2:
        st.metric("Rows", f"{len(entry['df']):,}")
    with col3:
        st.metric("Columns", len(entry["df"].columns))
st.write("")
question = st.chat_input(
    "Ask something about your dataset..."
)

# An example button click arrives as a pending question.
if not question and st.session_state.pending_question:
    question = st.session_state.pending_question
st.session_state.pending_question = None
if question:
    st.session_state.messages.append({
        "role": "user",
        "content": question
    })
    loader = st.empty()
    try:
        show_loading(loader, "Understanding your question...")
        sql, result, standalone, carried = run_query(question)
        show_loading(loader, "Reading the results...")
        explanation = explain_sql(sql)
        insights = generate_insights(
            standalone,
            result
        )
        chart_spec = generate_chart_spec(result)
        loader.empty()
        st.session_state.messages.append({
            "role": "assistant",
            "sql": sql,
            "standalone": standalone,
            "carried": carried,
            "result": result,
            "explanation": explanation,
            "insights": insights,
            "chart": chart_spec,
            "error": None
        })
    except Exception as e:
        loader.empty()
        st.session_state.messages.append({
            "role": "assistant",
            "sql": None,
            "standalone": None,
            "carried": None,
            "result": None,
            "explanation": None,
            "insights": None,
            "chart": None,
            "error": str(e)
        })
if not st.session_state.messages:
    safe_name = html.escape(st.session_state.username)
    st.markdown(
        f'<div class="welcome-title">Hi <span class="name">{safe_name}</span>, '
        'I’ve read your data. What are you hoping to find out today?</div>',
        unsafe_allow_html=True
    )
for index, message in enumerate(st.session_state.messages):
    if message["role"] == "user":
        with st.chat_message("user"):
            st.write(message["content"])
    else:
        with st.chat_message("assistant"):
            if message["error"]:
                st.error(
                    "I couldn't complete that analysis."
                )
                st.caption(message["error"])
                continue
            result = message["result"]
            sql = message["sql"]
            st.write(
                f"I found **{len(result):,} records** "
                "matching your question."
            )

            # Show how a follow-up was understood.
            asked = st.session_state.messages[index - 1]["content"]
            if (
                message.get("standalone")
                and message["standalone"].strip().lower()
                != asked.strip().lower()
            ):
                st.caption(f"Understood as: {message['standalone']}")
            if message.get("carried"):
                st.caption(
                    f"Kept your earlier filter: {message['carried']}"
                )

            # Results table
            st.markdown("#### Results")
            if result.empty:
                st.info("No matching records found.")
            else:
                st.dataframe(
                    result,
                    use_container_width=True,
                    hide_index=True,
                    height=350
                )
                csv_data = result.to_csv(
                    index=False
                ).encode("utf-8")
                st.download_button(
                    "Download CSV",
                    data=csv_data,
                    file_name="astutelens_results.csv",
                    mime="text/csv",
                    key=f"csv_{index}"
                )
                
            # Automatic visualization
            if message["chart"] and not result.empty:
                st.markdown("#### Visualisation")
                render_chart(
                    result,
                    message["chart"],
                    key=f"chart_{index}"
                )

            # AI insights
            with st.expander(
                "What does this data tell us?",
                expanded=True
            ):
                st.write(message["insights"])

            # SQL explanation
            with st.expander("Understand the SQL query"):
                st.write(message["explanation"])
                st.code(
                    sql,
                    language="sql"
                )