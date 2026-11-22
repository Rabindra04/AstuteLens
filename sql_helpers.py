"""Small, pure helpers for reading and editing SQL text."""
import re
CLAUSE_PATTERN = re.compile(
    r"\b(WHERE|GROUP\s+BY|HAVING|ORDER\s+BY|LIMIT|"
    r"UNION|INTERSECT|EXCEPT)\b",
    re.IGNORECASE
)
def mask_nested(sql):
    """Blank out quoted text and anything inside brackets, so clause
    keywords are only found at the top level of the query."""
    out = []
    depth = 0
    quote = None
    for ch in sql:
        if quote:
            out.append(" ")
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
            out.append(" ")
        elif ch == "(":
            depth += 1
            out.append(" ")
        elif ch == ")":
            depth = max(depth - 1, 0)
            out.append(" ")
        else:
            out.append(" " if depth else ch)
    return "".join(out)

def clause_marks(sql):
    """Top-level clause keywords as (start, end, NAME) tuples."""
    marks = []
    for m in CLAUSE_PATTERN.finditer(mask_nested(sql)):
        name = re.sub(r"\s+", " ", m.group(1).upper())
        marks.append((m.start(1), m.end(1), name))
    return marks

def has_compound(sql):
    return any(
        name in ("UNION", "INTERSECT", "EXCEPT")
        for _, _, name in clause_marks(sql)
    )

def get_where(sql):
    """The text of the top-level WHERE condition, or None."""
    marks = clause_marks(sql)
    for i, (start, end, name) in enumerate(marks):
        if name == "WHERE":
            stop = marks[i + 1][0] if i + 1 < len(marks) else len(sql)
            return sql[end:stop].strip()
    return None

def add_where(sql, condition):
    """Add a condition to a query, combining it with any existing one."""
    marks = clause_marks(sql)
    for i, (start, end, name) in enumerate(marks):
        if name == "WHERE":
            stop = marks[i + 1][0] if i + 1 < len(marks) else len(sql)
            existing = sql[end:stop].strip()
            return (
                f"{sql[:end]} ({condition}) AND ({existing}) "
                f"{sql[stop:]}"
            ).strip()
    point = marks[0][0] if marks else len(sql)
    return (
        f"{sql[:point].rstrip()} WHERE ({condition}) {sql[point:]}"
    ).strip()

def tables_of(sql):
    return {
        name.lower()
        for name in re.findall(
            r'\b(?:FROM|JOIN)\s+"?([A-Za-z_][A-Za-z0-9_]*)"?',
            sql,
            re.IGNORECASE
        )
    }

def squash(text):
    """Compare conditions ignoring spaces, quotes and letter case."""

    return re.sub(r"[\s\"'`]+", "", text.lower())