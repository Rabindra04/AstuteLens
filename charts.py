"""Picking a sensible chart for a result and drawing it."""

import pandas as pd
import plotly.express as px
import re
import streamlit as st
import uuid
import warnings
from config import CHART_COLORS, INK, LINE, MUTED, SURFACE
CHART_LABELS = {
    "bar": "Bar",
    "hbar": "Horizontal bar",
    "line": "Line",
    "scatter": "Scatter",
    "pie": "Pie",
    "histogram": "Histogram",
    "box": "Box"
}

# Every chart type draws in the app's own colours.
px.defaults.color_discrete_sequence = CHART_COLORS
px.defaults.template = "plotly_white"

MAX_CHART_COLUMNS = 8      # wider results are record lists, not charts
MAX_CATEGORIES = 25        # most bars or slices drawn at once
MAX_PIE_SLICES = 12
MAX_GROUPS = 8             # most colours for a "split by" column

YEAR_NAME = re.compile(r"(^|_)(year|yr)($|_)")
ID_NAME = re.compile(r"(^|_)(id|index|code|zip|phone)($|_)")
DATE_NAME = re.compile(r"(date|time|month|week|day)")

def nice(name):
    """release_year -> Release year"""
    text = str(name).replace("_", " ").strip()
    return text[:1].upper() + text[1:]

def is_year_like(name, series):
    if not YEAR_NAME.search(str(name).lower()):
        return False
    values = series.dropna()
    return (
        pd.api.types.is_numeric_dtype(series)
        and not values.empty
        and bool(values.between(1800, 2200).all())
    )

def profile_result(result):
    """Sort the columns into numbers, text, dates and years."""
    numeric, cats, dates, years = [], [], [], []
    for col in result.columns:
        series = result[col]
        name = str(col).lower()
        if pd.api.types.is_bool_dtype(series):
            cats.append(col)
        elif pd.api.types.is_datetime64_any_dtype(series):
            dates.append(col)
        elif pd.api.types.is_numeric_dtype(series):
            if is_year_like(col, series):
                dates.append(col)
                years.append(col)
            elif not ID_NAME.search(name):
                numeric.append(col)
        else:
            if DATE_NAME.search(name):
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    parsed = pd.to_datetime(series, errors="coerce")
                if parsed.notna().mean() >= 0.8:
                    dates.append(col)
                    continue
            cats.append(col)
    return numeric, cats, dates, years

def generate_chart_spec(result):
    """Decide which chart types fit this result, and which to show first."""
    rows = len(result)
    if rows < 2 or len(result.columns) > MAX_CHART_COLUMNS:
        return None
    numeric, cats, dates, years = profile_result(result)
    if not numeric:
        return None
    label_col = cats[0] if cats else (dates[0] if dates else None)

    # A second text column can colour the bars or lines (a "split by").
    pool = cats if dates else cats[1:]
    group = None
    for col in pool:
        if 2 <= result[col].nunique() <= MAX_GROUPS:
            group = col
            break
    options = []
    if label_col:
        options.append("bar")

    # Sideways bars and pies only make sense for text categories.
    if cats:
        options.append("hbar")
        if rows <= MAX_PIE_SLICES:
            options.append("pie")

    # A line needs one point per date (per colour). Repeated dates, as in
    # a plain list of records, would just zigzag.
    if dates and not result.duplicated(
        subset=[dates[0]] + ([group] if group else [])
    ).any():
        options.append("line")
    if len(numeric) >= 2:
        options.append("scatter")
    if rows >= 5:
        options += ["histogram", "box"]

    # The first chart shown.
    if "line" in options:
        default = "line"
    elif cats:
        longest = result[cats[0]].astype(str).str.len().max()
        default = "hbar" if (longest > 14 or rows > 8) else "bar"
    elif len(numeric) >= 2:
        default = "scatter"
    else:
        default = "histogram"
    if default not in options:
        default = options[0] if options else None
    if default is None:
        return None
    return {
        "id": uuid.uuid4().hex[:8],
        "default": default,
        "options": options,
        "numeric": numeric,
        "cats": cats,
        "dates": dates,
        "years": years,
        "group": group
    }

def render_chart(result, spec, key):
    if not spec:
        return
    options = spec["options"]
    numeric = spec["numeric"]
    cats = spec["cats"]
    dates = spec["dates"]
    years = spec["years"]

    # ---- Controls: chart type, and which number to plot ----
    if len(numeric) > 1:
        type_area, value_area = st.columns([3, 1.4])
    else:
        type_area, value_area = st.container(), None
    with type_area:
        chart_type = st.radio(
            "Chart type",
            options,
            index=options.index(spec["default"]),
            format_func=lambda t: CHART_LABELS[t],
            horizontal=True,
            label_visibility="collapsed",
            key=f"{key}_{spec['id']}_type"
        )
    value = numeric[0]
    if value_area is not None:
        with value_area:
            value = st.selectbox(
                "Measure",
                numeric,
                format_func=nice,
                label_visibility="collapsed",
                key=f"{key}_{spec['id']}_value"
            )

    # ---- Prepare the data ----
    df = result.copy()
    for col in dates:
        if col in years or pd.api.types.is_datetime64_any_dtype(df[col]):
            continue
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            df[col] = pd.to_datetime(df[col], errors="coerce")
    labels = {col: nice(col) for col in df.columns}
    label_col = cats[0] if cats else (dates[0] if dates else None)
    group = spec.get("group")
    v = nice(value)
    note = None
    plot_df = df
    if chart_type in ("bar", "hbar", "pie"):
        plot_df = df.dropna(subset=[label_col, value])
        if len(plot_df) > MAX_CATEGORIES:
            note = (
                f"Showing the first {MAX_CATEGORIES} of "
                f"{len(plot_df)} rows."
            )
            plot_df = plot_df.head(MAX_CATEGORIES)
    if chart_type == "pie" and (plot_df[value] < 0).any():
        st.caption(
            "Pie charts need values of zero or more, "
            "so a bar chart is shown instead."
        )
        chart_type = "bar"

    # ---- Draw ----
    if chart_type == "bar":
        fig = px.bar(
            plot_df,
            x=label_col,
            y=value,
            color=group if group and group != label_col else None,
            barmode="group",
            labels=labels,
            title=f"{v} by {nice(label_col).lower()}"
        )
    elif chart_type == "hbar":
        fig = px.bar(
            plot_df,
            x=value,
            y=label_col,
            orientation="h",
            color=group if group and group != label_col else None,
            barmode="group",
            labels=labels,
            title=f"{v} by {nice(label_col).lower()}"
        )

        # First row on top, so "top 10" reads from the top down.
        fig.update_yaxes(autorange="reversed")
    elif chart_type == "line":
        x_line = dates[0]
        line_df = df.dropna(subset=[x_line, value]).sort_values(x_line)
        fig = px.line(
            line_df,
            x=x_line,
            y=value,
            color=group if group and group != x_line else None,
            markers=True,
            labels=labels,
            title=f"{v} over {nice(x_line).lower()}"
        )
        if x_line in years:
            fig.update_xaxes(tickformat="d")
    elif chart_type == "scatter":
        x_scatter = next(c for c in numeric if c != value)
        fig = px.scatter(
            df.dropna(subset=[x_scatter, value]),
            x=x_scatter,
            y=value,
            hover_name=label_col if label_col in df.columns else None,
            labels=labels,
            title=f"{v} against {nice(x_scatter).lower()}"
        )
    elif chart_type == "pie":
        fig = px.pie(
            plot_df,
            names=label_col,
            values=value,
            hole=0.4,
            labels=labels,
            title=f"{v} share by {nice(label_col).lower()}"
        )
    elif chart_type == "histogram":
        values = df.dropna(subset=[value])
        fig = px.histogram(
            values,
            x=value,
            nbins=min(30, max(5, len(values) // 2)),
            labels=labels,
            title=f"Distribution of {v.lower()}"
        )
        fig.update_layout(bargap=0.05)
    elif chart_type == "box":
        split = (
            cats[0]
            if cats and df[cats[0]].nunique() <= 12
            else None
        )
        fig = px.box(
            df.dropna(subset=[value]),
            x=split,
            y=value,
            labels=labels,
            title=(
                f"{v} by {nice(split).lower()}"
                if split else f"Spread of {v.lower()}"
            )
        )
    else:
        return
    fig.update_layout(
        template="plotly_white",
        colorway=CHART_COLORS,
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        font=dict(
            family="Inter, -apple-system, Segoe UI, sans-serif",
            color=INK,
            size=13
        ),
        title=dict(font=dict(size=16, color=INK)),
        margin=dict(l=20, r=20, t=60, b=20)
    )
    fig.update_xaxes(
        gridcolor=LINE,
        linecolor=LINE,
        tickfont=dict(color=MUTED),
        title_font=dict(color=MUTED)
    )
    fig.update_yaxes(
        gridcolor=LINE,
        linecolor=LINE,
        tickfont=dict(color=MUTED),
        title_font=dict(color=MUTED)
    )

    # theme=None keeps the app's own colours instead of Streamlit's.
    st.plotly_chart(
        fig,
        use_container_width=True,
        theme=None,
        key=f"{key}_{spec['id']}_plot"
    )
    if note:
        st.caption(note)