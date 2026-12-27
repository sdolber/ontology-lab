"""One question, one setup, one conversation with Claude."""

import os
import sqlite3

from . import data, setups

MODEL = os.environ.get("MODEL", "claude-sonnet-5-6")
MAX_TURNS = 12

TOOLS = [
    {
        "name": "run_sql",
        "description": "Run one read-only SELECT query against the company's SQLite database.",
        "input_schema": {"type": "object", "properties": {"sql": {"type": "string"}}, "required": ["sql"]},
    },
    {
        "name": "submit_answer",
        "description": "Submit the final response. Call this exactly once.",
        "input_schema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["answer", "clarify", "cannot_answer"]},
                "value": {"type": "string", "description": "For kind answer: just the value, such as 1234 or North."},
                "meanings": {
                    "type": "array",
                    "description": "For kind clarify: each valid meaning and its value.",
                    "items": {
                        "type": "object",
                        "properties": {"meaning": {"type": "string"}, "value": {"type": "string"}},
                        "required": ["meaning", "value"],
                    },
                },
                "explanation": {"type": "string", "description": "One or two plain sentences for the person asking."},
                "sources": {"type": "array", "items": {"type": "string"},
                            "description": "Every table and definition the response depends on."},
            },
            "required": ["kind", "explanation", "sources"],
        },
    },
]


class NoAnswer(Exception):
    """Claude finished without submitting anything."""


def _run_sql(sql):
    try:
        columns, rows, more = data.query(sql)
    except (sqlite3.Error, sqlite3.Warning) as e:
        return f"Error: {e}", True
    lines = [" | ".join(columns)] + [" | ".join("NULL" if v is None else str(v) for v in r) for r in rows]
    if more:
        lines.append("(more rows not shown)")
    return "\n".join(lines), False


def ask(client, setup, question, model=None):
    system = [{"type": "text", "text": setups.system_prompt(setup), "cache_control": {"type": "ephemeral"}}]
    messages = [{"role": "user", "content": question}]
    queries, usage, nudged = [], {}, False

    for _ in range(MAX_TURNS):
        reply = client.messages.create(model=model or MODEL, max_tokens=4000, system=system, tools=TOOLS, messages=messages)
        for field in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
            usage[field] = usage.get(field, 0) + (getattr(reply.usage, field, 0) or 0)
        messages.append({"role": "assistant", "content": reply.content})

        calls = [b for b in reply.content if b.type == "tool_use"]
        final = next((c for c in calls if c.name == "submit_answer"), None)
        if final:
            return {"submitted": dict(final.input), "queries": queries, "usage": usage}
        if not calls:
            if nudged or reply.stop_reason != "end_turn":
                break
            nudged = True
            messages.append({"role": "user", "content": "Please finish by calling submit_answer."})
            continue

        results = []
        for call in calls:
            sql = str(call.input.get("sql", ""))
            text, failed = _run_sql(sql)
            queries.append({"sql": sql, "failed": failed})
            results.append({"type": "tool_result", "tool_use_id": call.id, "content": text, "is_error": failed})
        messages.append({"role": "user", "content": results})
    raise NoAnswer("Claude did not submit an answer")
