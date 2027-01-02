"""One question, one setup, one conversation with Claude.

The instructions, tools and search are the second lab's, so only the model and the vocabulary differ.
"""

import sqlite3
import time
from functools import lru_cache

from lab2 import data
from lab2.library import Library
from lab2.render import text
from lab2.setups import INSTRUCTIONS, TOOLS

from .terms import vocabulary

SETUPS = {
    1: dict(name="Text", family="text"),
    2: dict(name="Text + search", family="text"),
    3: dict(name="Ontology + lookup", family="ontology"),
}

MODEL = "claude-haiku-5-5"
EFFORTS = ("medium", "low")  # the second only if the difficulty check says the first is too easy
MAX_STEPS = 20  # replies from Claude, the same for every setup
MAX_TOKENS = 16_000  # per reply

# US dollars per million tokens, checked December 2026. Claude Haiku 5.5 costs five times as much when a prompt is over 100,000 tokens.
# Check https://claude.com/pricing before a run, and update these if they have changed.
LONG = 100_000
PRICES = {"short": dict(input=0.10, output=0.50, cache_write=0.125, cache_read=0.01),
          "long": dict(input=0.50, output=2.50, cache_write=0.625, cache_read=0.05)}
USAGE = {"input_tokens": "input", "output_tokens": "output", "cache_creation_input_tokens": "cache_write", "cache_read_input_tokens": "cache_read"}


def cost(usage):
    """What one request cost. Not for totals over several requests, because the price depends on each prompt's length."""
    prompt = sum(usage.get(f, 0) for f in USAGE if f != "output_tokens")
    rates = PRICES["long" if prompt > LONG else "short"]
    return sum(usage.get(f, 0) * rates[r] for f, r in USAGE.items()) / 1e6


@lru_cache(None)
def library(size):
    return Library(vocabulary(size))


@lru_cache(None)
def system_prompt(setup, size):
    parts = [INSTRUCTIONS, f"<schema>\n{data.SCHEMA.read_text().strip()}\n</schema>"]
    if setup == 1:
        parts.append(f"<definitions>\n{text(vocabulary(size))}\n</definitions>")
    return "\n\n".join(parts)


def run_tool(setup, size, name, args):
    """(text, failed) for one tool call."""
    if name not in {t["name"] for t in TOOLS[setup]}:
        return f"There is no tool called {name}.", True
    try:
        if name == "run_sql":
            columns, rows, more = data.query(args["sql"])
            lines = [" | ".join(columns)] + [" | ".join("NULL" if v is None else str(v) for v in r) for r in rows]
            return "\n".join(lines + ["(more rows not shown)"] * more), False
        if name == "read_terms":
            return library(size).read_terms(args["ids"] if isinstance(args["ids"], list) else [args["ids"]]), False
        return getattr(library(size), name)(**args), False
    except (sqlite3.Error, sqlite3.Warning) as e:
        return f"Error: {e}", True
    except (KeyError, TypeError, AttributeError) as e:
        return f"Error: bad input for {name}: {e}", True


def ask(client, setup, size, question, effort, spend):
    """Runs one conversation. `spend(characters)` is called before each request and may stop the run;
    it returns a function to call with the cost afterwards.
    """
    system = [{"type": "text", "text": system_prompt(setup, size), "cache_control": {"type": "ephemeral"}}]
    messages = [{"role": "user", "content": question}]
    out = dict(submitted=None, steps=0, calls=[], usage={f: 0 for f in USAGE}, longest_prompt=0, stopped="step limit", seconds=0.0, cost_usd=0.0)
    started, nudged = time.monotonic(), False

    for _ in range(MAX_STEPS):
        settle = spend(len(str(system)) + len(str(messages)) + len(str(TOOLS[setup])))
        try:
            reply = client.messages.create(model=MODEL, max_tokens=MAX_TOKENS, system=system, tools=TOOLS[setup], messages=messages,
                                           output_config={"effort": effort}, cache_control={"type": "ephemeral"})
        except BaseException as e:
            # A request that got no reply at all may still be billed, so count the most it could cost
            settle(None if getattr(e, "status_code", None) is None else 0.0)
            raise
        usage = {f: getattr(reply.usage, f, 0) or 0 for f in USAGE}
        settle(cost(usage))
        out["cost_usd"] += cost(usage)
        out["longest_prompt"] = max(out["longest_prompt"], sum(usage.values()) - usage["output_tokens"])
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
            result, failed = run_tool(setup, size, call.name, dict(call.input))
            out["calls"].append({"tool": call.name, "input": dict(call.input), "failed": failed})
            results.append({"type": "tool_result", "tool_use_id": call.id, "content": result, "is_error": failed})
        messages.append({"role": "user", "content": results})

    out["seconds"] = round(time.monotonic() - started, 1)
    out["cost_usd"] = round(out["cost_usd"], 6)
    return out
