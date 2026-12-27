"""The four setups. Everything is identical except the context block."""

from .data import ROOT

CONTEXT = ROOT / "context"

INSTRUCTIONS = """You answer business questions about Fernhollow Supply, a made-up company, using its SQLite database.

Today is 2026-12-01. Dates are stored as text, like 2026-11-30. Quarters are calendar quarters.

Use the run_sql tool to look things up. It is read-only and returns at most 50 rows.

When you are done, call submit_answer once:
- kind "answer": the question has one valid answer and the data supports it.
- kind "clarify": the question has more than one valid meaning at this company. Give each meaning and its value.
- kind "cannot_answer": the information needed is not available.

Do not guess. Base everything on the database and the context below."""


def _documents():
    files = sorted((CONTEXT / "documents").glob("*.md"))
    return "\n\n".join(f'<document name="{f.name}">\n{f.read_text().strip()}\n</document>' for f in files)


def _read(name):
    return (CONTEXT / name).read_text().strip()


SETUPS = {
    "A": dict(name="Schema only", blurb="Table and column names, nothing else."),
    "B": dict(name="Schema + documents", blurb="Eight company documents. The definitions are in there, along with an outdated memo and some noise."),
    "C": dict(name="Schema + definitions", blurb="The same definitions, written as one plain page."),
    "D": dict(name="Schema + ontology", blurb="The same definitions again, written as an ontology."),
}


def system_prompt(key):
    parts = [INSTRUCTIONS, f"<schema>\n{_read('schema.sql')}\n</schema>"]
    if key == "B":
        parts.append(f"<company_documents>\n{_documents()}\n</company_documents>")
    elif key == "C":
        parts.append(f"<definitions>\n{_read('definitions.md')}\n</definitions>")
    elif key == "D":
        parts.append(f"<ontology>\n{_read('ontology.ttl')}\n</ontology>")
    elif key != "A":
        raise KeyError(key)
    return "\n\n".join(parts)
