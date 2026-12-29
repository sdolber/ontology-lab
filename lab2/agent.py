"""One question, one setup, one conversation with Claude."""

import os
import sqlite3
import time

from . import data, setups

MODEL = os.environ.get("LAB2_MODEL", "claude-sonnet-5-6")
EFFORT = "medium"
MAX_STEPS = 20  # replies from Claude, the same for every setup
MAX_TOKENS = 16_000  # per reply

# US dollars per million tokens, standard rates checked December 2026.
# Check https://claude.com/pricing before a run, and update these if they have changed.
PRICES = {"claude-sonnet-5-6": dict(input=2.00, output=10.00, cache_write=2.50, cache_read=0.10)}
USAGE = {"input_tokens": "input", "output_tokens": "output", "cache_creation_input_tokens": "cache_write", "cache_read_input_tokens": "cache_read"}


def cost(usage, model):
    return sum(usage.get(field, 0) * PRICES[model][rate] for field, rate in USAGE.items()) / 1e6


def _table(sql):
    try:
        columns, rows, more = data.query(sql)
    except (sqlite3.Error, sqlite3.Warning) as e:
        return f"Error: {e}", True
    lines = [" | ".join(columns)] + [" | ".join("NULL" if v is None else str(v) for v in r) for r in rows]
    if more:
        lines.append("(more rows not shown)")
    return "\n".join(lines), False


def run_tool(setup, size, name, args):
    """(text, failed, violations) for one tool call."""
    allowed = {t["name"] for t in setups.TOOLS[setup]}
    lib = setups.library(size)
    try:
        if name not in allowed:
            return f"There is no tool called {name}.", True, []
        if name == "run_sql":
            sql = args["sql"]
            out, failed = _table(sql)
            if setup != 4 or failed:
                return out, failed, []
            found = setups.checker(size).check(sql, args.get("terms") or [])
            top = "Ontology check: " + ("no violations found." if not found else "\n".join(["possible violations.", *(f"- {v}" for v in found)]))
            return f"{top}\n\nResults:\n{out}", False, found
        if name == "read_terms":
            return lib.read_terms(args["ids"] if isinstance(args["ids"], list) else [args["ids"]]), False, []
        return getattr(lib, name)(**args), False, []
    except (KeyError, TypeError, AttributeError) as e:
        return f"Error: bad input for {name}: {e}", True, []


def ask(client, setup, size, question, model=None, spend=None):
    """Runs one conversation. `spend(request_size)` is called before each request and may stop the run;
    it returns a function to call with the usage afterwards.

    There is deliberately no fallback to another model: every setup must be tested on the same one.
    """
    model = model or MODEL
    system = [{"type": "text", "text": setups.system_prompt(setup, size), "cache_control": {"type": "ephemeral"}}]
    messages = [{"role": "user", "content": question}]
    out = dict(submitted=None, steps=0, calls=[], usage={f: 0 for f in USAGE}, stopped="step limit", seconds=0.0)
    started, nudged = time.monotonic(), False

    for _ in range(MAX_STEPS):
        settle = spend(len(str(system)) + len(str(messages)) + len(str(setups.TOOLS[setup]))) if spend else None
        try:
            reply = client.messages.create(
                model=model, max_tokens=MAX_TOKENS, system=system, tools=setups.TOOLS[setup], messages=messages,
                output_config={"effort": EFFORT}, cache_control={"type": "ephemeral"})
        except BaseException as e:
            if settle:  # a request that got no reply at all may still be billed, so count the most it could cost
                settle(None, unknown=getattr(e, "status_code", None) is None)
            raise
        usage = {f: getattr(reply.usage, f, 0) or 0 for f in USAGE}
        if settle:
            settle(usage)
        out["steps"] += 1
        for f, n in usage.items():
            out["usage"][f] += n
        messages.append({"role": "assistant", "content": reply.content})

        calls = [b for b in reply.content if b.type == "tool_use"] if reply.stop_reason == "tool_use" else []
        final = next((c for c in calls if c.name == "submit_answer"), None)
        if final:
            out.update(submitted=dict(final.input), stopped="submitted")
            break
        if not calls:
            if nudged or reply.stop_reason != "end_turn":
                out["stopped"] = reply.stop_reason
                break
            nudged = True
            messages.append({"role": "user", "content": "Please finish by calling submit_answer."})
            continue

        results = []
        for call in calls:
            text, failed, violations = run_tool(setup, size, call.name, dict(call.input))
            out["calls"].append({"tool": call.name, "input": dict(call.input), "failed": failed, "violations": violations})
            results.append({"type": "tool_result", "tool_use_id": call.id, "content": text, "is_error": failed})
        messages.append({"role": "user", "content": results})

    out["seconds"] = round(time.monotonic() - started, 1)
    out["cost_usd"] = round(cost(out["usage"], model), 6)
    return out
