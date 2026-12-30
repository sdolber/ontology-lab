"""The four setups. Same model, same instructions, same step limit. Only the definitions and the tools differ."""

from functools import lru_cache

from .checker import Checker
from .data import SCHEMA
from .library import Library
from .render import text, turtle
from .terms import vocabulary

SETUPS = {
    1: dict(name="Text", family="text", blurb="Every definition pasted in."),
    2: dict(name="Text + search", family="text", blurb="The same definitions, behind a search tool."),
    3: dict(name="Ontology + lookup", family="ontology", blurb="Tools to find a term and follow its links."),
    4: dict(name="Ontology + lookup + checker", family="ontology", blurb="The same, and code checks each query against the ontology."),
}

INSTRUCTIONS = """You answer business questions about Fernhollow Supply, a made-up company, using its SQLite database.

Today is 2026-12-01. The data runs through 2026-11-30. Dates are stored as text, like 2026-11-30. Quarters are calendar quarters.

The company has written definitions for its business terms. They are either below or available through your tools. Follow them exactly.

How the definitions work: a definition that is a kind of another follows all of the other's rules, except where it states an exception. A definition that uses another follows that one's rules for the part it takes from it. This carries on down the chain.

Use run_sql to look things up. It is read-only and returns at most 50 rows.

When you are done, call submit_answer once. Give money in US dollars to the nearest dollar, and percentages to one decimal place. Write plain numbers, not shortened ones like 1.2M."""


def _string(description):
    return {"type": "string", "description": description}


def _tool(name, description, **props):
    return {"name": name, "description": description,
            "input_schema": {"type": "object", "properties": props, "required": list(props)}}


SQL = _string("One SELECT query.")
RUN_SQL = _tool("run_sql", "Run one read-only SELECT query against the company's SQLite database.", sql=SQL)
RUN_CHECKED_SQL = _tool(
    "run_sql",
    "Run one read-only SELECT query against the company's SQLite database. The query is also checked against the ontology's rules, "
    "and any violation is explained above the results.",
    sql=SQL,
    terms={"type": "array", "items": {"type": "string"},
           "description": "The ids of the ontology terms this query computes, such as ex:some_term. Leave empty if it only explores the data."})

SUBMIT = {
    "name": "submit_answer",
    "description": "Submit the final response. Call this exactly once.",
    "input_schema": {
        "type": "object",
        "properties": {
            "status": {"type": "string", "enum": ["answered", "cannot_answer"]},
            "values": {
                "type": "array",
                "description": "What answers the question. Leave out working and supporting figures. Empty if it can't be answered.",
                "items": {"type": "object",
                          "properties": {"label": _string("What this value is."), "value": _string("Just the value.")},
                          "required": ["label", "value"]},
            },
            "explanation": _string("One or two plain sentences for the person asking."),
        },
        "required": ["status", "values", "explanation"],
    },
}

SEARCH = _tool("search_definitions", "Search the company's definitions. Returns the 8 best matches in full.",
               query=_string("A term or a few words."))
FIND = _tool("find_term", "Search the company's ontology for a term. Returns the ids and names of the 8 best matches.",
             query=_string("A term or a few words."))
READ = _tool("read_terms", "Read up to 8 ontology terms in full, with the links in and out of them.",
             ids={"type": "array", "items": {"type": "string"}, "description": "Term ids, such as ex:some_term."})
FOLLOW = _tool("follow_link", "Follow one relation from a term and return the terms at the other end.",
               term=_string("A term id, such as ex:some_term."),
               relation=_string("A relation such as kindOf, uses or hasMeaning. Put 'inverse ' in front to go the other way."))

TOOLS = {
    1: [RUN_SQL, SUBMIT],
    2: [SEARCH, RUN_SQL, SUBMIT],
    3: [FIND, READ, FOLLOW, RUN_SQL, SUBMIT],
    4: [FIND, READ, FOLLOW, RUN_CHECKED_SQL, SUBMIT],
}


@lru_cache(None)
def library(size):
    return Library(vocabulary(size))


@lru_cache(None)
def checker(size):
    return Checker(turtle(vocabulary(size)))


@lru_cache(None)
def system_prompt(setup, size):
    parts = [INSTRUCTIONS, f"<schema>\n{SCHEMA.read_text().strip()}\n</schema>"]
    if setup == 1:
        parts.append(f"<definitions>\n{text(vocabulary(size))}\n</definitions>")
    elif setup not in SETUPS:
        raise KeyError(setup)
    return "\n\n".join(parts)
