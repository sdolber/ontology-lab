"""Runs the whole test and saves results/latest.json.

python -m lab.run              3 rounds, 120 conversations
python -m lab.run --rounds 1   1 round, 40 conversations
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from . import agent, data, scoring
from .questions import QUESTIONS, expected
from .setups import SETUPS

RESULTS = data.ROOT / "results" / "latest.json"


def run(client, rounds=3, model=None, workers=4, log=print):
    data.ensure()
    answers = {q["id"]: expected(q) for q in QUESTIONS}
    jobs = [(s, q, r) for r in range(1, rounds + 1) for q in QUESTIONS for s in SETUPS]

    def one(job):
        setup, q, round_no = job
        row = {"setup": setup, "question": q["id"], "round": round_no}
        try:
            out = agent.ask(client, setup, q["text"], model)
            row.update(out, outcome=scoring.score(q, answers[q["id"]], out["submitted"]),
                       shows_sources=scoring.shows_sources(q, out["submitted"]))
        except Exception as e:  # keep the other conversations; errors are reported, not scored
            row.update(outcome="error", error=f"{type(e).__name__}: {e}"[:300])
        log(f"round {round_no}  setup {setup}  question {q['id']:>2}  {row['outcome']}")
        return row

    first = one(jobs[0])  # a bad key or model name shows up here, before 119 more calls
    if first["outcome"] == "error" and not first["error"].startswith("NoAnswer"):
        raise RuntimeError(first["error"])
    with ThreadPoolExecutor(workers) as pool:
        rows = [first, *pool.map(one, jobs[1:])]

    return {
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": model or agent.MODEL,
        "rounds": rounds,
        "expected": {str(k): v for k, v in answers.items()},
        "rows": rows,
    }


def summarize(results):
    out = {}
    for s in SETUPS:
        rows = [r for r in results["rows"] if r["setup"] == s]
        counts = {o: sum(r["outcome"] == o for r in rows) for o in scoring.OUTCOMES + ["error"]}
        sourced = [r["shows_sources"] for r in rows if r.get("shows_sources") is not None]
        tokens = sum(sum(r.get("usage", {}).values()) for r in rows)
        out[s] = {**counts, "scored": len(rows) - counts["error"], "sourced": sum(sourced), "sourceable": len(sourced), "tokens": tokens}
    return out


def main():
    p = argparse.ArgumentParser(description="Run the four-way test")
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--model", default=None)
    args = p.parse_args()
    if args.rounds < 1:
        p.error("--rounds must be at least 1")

    import anthropic
    client = anthropic.Anthropic(max_retries=5)
    try:
        results = run(client, args.rounds, args.model)
    except RuntimeError as e:
        sys.exit(f"Stopped after the first call: {e}")

    RESULTS.parent.mkdir(exist_ok=True)
    RESULTS.write_text(json.dumps(results, indent=1, ensure_ascii=False))
    print(f"\nSaved {RESULTS}\n")
    print(f"{'setup':<24}{'right':>7}{'partial':>9}{'held back':>11}{'wrong':>7}{'errors':>8}{'tokens':>11}")
    for s, c in summarize(results).items():
        print(f"{s + '  ' + SETUPS[s]['name']:<24}{c['right']:>7}{c['partial']:>9}{c['held_back']:>11}{c['wrong']:>7}{c['error']:>8}{c['tokens']:>11,}")


if __name__ == "__main__":
    main()
