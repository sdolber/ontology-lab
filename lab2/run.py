"""Runs the experiment.

python -m lab2.run pilot            12 pilot questions, sizes 10 and 500, 1 round: 96 conversations
python -m lab2.run estimate         what the full run should cost, from the pilot
python -m lab2.run freeze           record the commit the full run will use
python -m lab2.run full --cap 50    40 questions, all sizes, 3 rounds: 1,440 conversations. Resumable
python -m lab2.run report           write results/results.json and results/chart.png
"""

import argparse
import hashlib
import json
import random
import sqlite3
import subprocess
import sys
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from importlib.metadata import version
from math import log10

from . import agent, data, scoring
from .questions import PILOT, QUESTIONS, expected
from .setups import SETUPS
from .terms import SIZES

RESULTS = data.ROOT / "results"
PLANS = {"pilot": dict(questions=PILOT, sizes=(10, 500), rounds=1), "full": dict(questions=QUESTIONS, sizes=SIZES, rounds=3)}
PILOT_CAP = 15.0


class Stop(Exception):
    """A reason to stop that the person should read."""


class CapReached(Exception):
    pass


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- What exactly was run --------------------------------------------------------------------

def fingerprint():
    """A hash of every file in lab2 except the results and the generated database."""
    out = {}
    for p in sorted(data.ROOT.rglob("*")):
        name = p.relative_to(data.ROOT).as_posix()
        if p.is_file() and not name.startswith("results/") and "__pycache__" not in name and p.suffix not in (".db", ".tmp", ".pyc"):
            out[name] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    return out


def settings(model):
    return dict(model=model, effort=agent.EFFORT, max_steps=agent.MAX_STEPS, max_tokens=agent.MAX_TOKENS, prices=agent.PRICES[model],
                versions={**{p: version(p) for p in ("anthropic", "rdflib", "sqlglot")}, "sqlite": sqlite3.sqlite_version})


def git(*args):
    r = subprocess.run(["git", *args], cwd=data.ROOT, capture_output=True, text=True)
    if r.returncode:
        raise Stop(f"git {args[0]} failed: {r.stderr.strip()}")
    return r.stdout.strip()


# --- The log: one line per conversation ------------------------------------------------------

class Log:
    """Appends each conversation as it finishes, so a stopped run can pick up where it left off."""

    def __init__(self, path):
        self.path, self.lock, self.rows, self.meta = path, threading.Lock(), [], None
        if path.exists():
            raw = path.read_text(encoding="utf-8")
            lines = raw.splitlines()
            for n, line in enumerate(lines):
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    if n == len(lines) - 1:  # cut off mid-write: drop it, and that conversation runs again
                        path.write_text("".join(x + "\n" for x in lines[:-1]), encoding="utf-8")
                        break
                    raise Stop(f"{path} is damaged at line {n + 1}")
                if "meta" in row:
                    self.meta = row["meta"]
                else:
                    self.rows.append(row)

        self.count = len(self.finished())  # kept up to date, so progress lines don't recount

    def _write(self, row):
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")

    def start(self, meta):
        self.path.parent.mkdir(exist_ok=True)
        self.meta = meta
        self._write({"meta": meta})

    def add(self, row):
        with self.lock:
            self.rows.append(row)
            self.count += row["outcome"] in scoring.OUTCOMES
            self._write(row)

    def finished(self):
        """The conversations that count. Errors and stopped ones stay in the log but run again."""
        return {key(r): r for r in self.rows if r["outcome"] in scoring.OUTCOMES}

    def spent(self):
        return sum(r.get("cost_usd", 0) for r in self.rows)


def key(r):
    return r["setup"], r["size"], r["question"], r["round"]


def plan(name):
    p = PLANS[name]
    jobs = [(s, n, q, r) for r in range(1, p["rounds"] + 1) for n in p["sizes"] for q in p["questions"] for s in SETUPS]
    random.Random(7).shuffle(jobs)  # so time of day doesn't favor one setup
    return jobs


def is_complete(name, log):
    return {(s, n, q["id"], r) for s, n, q, r in plan(name)} <= set(log.finished())


# --- Spending --------------------------------------------------------------------------------

class Budget:
    """Sets aside the most each request could cost before sending it, so the total stays under the cap."""

    def __init__(self, cap, spent, model):
        self.cap, self.spent, self.held, self.rates = cap, spent, 0.0, agent.PRICES[model]
        self.model, self.lock = model, threading.Lock()

    def most(self, characters):
        # Two characters per token is more tokens than real text has
        return (characters / 2 * self.rates["cache_write"] + agent.MAX_TOKENS * self.rates["output"]) / 1e6

    def meter(self):
        """A spend function for one conversation, and a function that says what it has cost so far."""
        total = [0.0]

        def spend(characters):
            hold = self.most(characters)
            with self.lock:
                if self.spent + self.held + hold > self.cap:
                    raise CapReached
                self.held += hold

            def settle(usage, unknown=False):
                used = agent.cost(usage, self.model) if usage else hold if unknown else 0.0
                with self.lock:
                    self.held -= hold
                    self.spent += used
                total[0] += used
            return settle
        return spend, lambda: total[0]


# --- Running ---------------------------------------------------------------------------------

def run(name, client, cap, model=None, workers=4, out=print, log=None):
    model = model or agent.MODEL
    if model not in agent.PRICES:
        raise Stop(f"No prices for {model}. Add them to PRICES in lab2/agent.py so the cap can work.")
    data.ensure()
    log = log or Log(RESULTS / f"{name}.jsonl")
    meta = dict(settings=settings(model), files=fingerprint(), started=now())
    if log.meta is None:
        log.start(meta)
    elif any(log.meta[k] != meta[k] for k in ("settings", "files")):
        changed = [f for f in {**log.meta["files"], **meta["files"]} if log.meta["files"].get(f) != meta["files"].get(f)]
        raise Stop(f"This {name} run started with different code or settings, so it can't be continued. "
                   f"Changed: {', '.join(sorted(changed)) or 'the settings'}.\n"
                   + ("Use `pilot --restart` to start the pilot again." if name == "pilot" else "Go back to the frozen commit to finish it."))
    answers = {q["id"]: expected(q) for q in PLANS[name]["questions"]}
    done = log.finished()
    jobs = [j for j in plan(name) if (j[0], j[1], j[2]["id"], j[3]) not in done]
    total, budget = len(plan(name)), Budget(cap, log.spent(), model)
    out(f"{total - len(jobs)} of {total} conversations done, ${budget.spent:.2f} spent, cap ${cap:.2f}")
    halt, state = threading.Event(), dict(errors=0, why=None)

    def one(job):
        if halt.is_set():
            return
        setup, size, q, r = job
        row = dict(setup=setup, size=size, question=q["id"], kind=q["kind"], round=r, at=now())
        spend, so_far = budget.meter()
        try:
            result = agent.ask(client, setup, size, q["text"], model, spend)
            outcome, note = scoring.score(q, answers[q["id"]], result["submitted"])
            row.update(result, outcome=outcome, note=note)
            state["errors"] = 0
        except CapReached:
            row.update(outcome="stopped", cost_usd=round(so_far(), 6))
            state["why"] = state["why"] or "cap"
            halt.set()
        except Exception as e:  # reported and run again next time, never scored
            row.update(outcome="error", error=f"{type(e).__name__}: {e}"[:300], cost_usd=round(so_far(), 6))
            state["errors"] += 1
            if state["errors"] >= 5:
                state["why"] = state["why"] or f"5 errors in a row, the last one: {row['error']}"
                halt.set()
        log.add(row)
        out(f"[{log.count:>4}/{total}] ${budget.spent:7.2f}  setup {setup}  {size:>3} terms  {q['id']:<4} {row['outcome']}")
        return row

    if jobs:
        first = one(jobs[0])  # a bad key shows up here, before the rest
        if first["outcome"] == "error":
            raise Stop(f"The first conversation failed: {first['error']}")
        with ThreadPoolExecutor(workers) as pool:
            try:
                list(pool.map(one, jobs[1:]))
            except KeyboardInterrupt:
                halt.set()
                out("Stopping. Conversations in progress will finish first.")
                state["why"] = "you stopped it"
    if state["why"] == "cap":
        out(f"\nStopped so spending stays under the ${cap:.2f} cap. Run the same command with a higher cap to continue.")
    elif state["why"]:
        out(f"\nStopped: {state['why']}. Run the same command to continue.")
    elif not is_complete(name, log):
        out("\nSome conversations hit errors. Run the same command to try those again.")
    return log


def estimate(log):
    """The full run's cost, from what each setup cost in the pilot at sizes 10 and 500."""
    costs = defaultdict(list)
    for r in log.finished().values():
        costs[r["setup"], r["size"]].append(r["cost_usd"])
    mean = {k: sum(v) / len(v) for k, v in costs.items()}
    share = (log10(100) - log10(10)) / (log10(500) - log10(10))
    each = len(QUESTIONS) * PLANS["full"]["rounds"]
    rows = {}
    for s in SETUPS:
        small, large = mean[s, 10], mean[s, 500]
        rows[s] = {10: small * each, 100: (small + share * (large - small)) * each, 500: large * each}
    total = sum(sum(r.values()) for r in rows.values())
    return dict(by_setup=rows, total=total, suggested_cap=max(5.0, round(total * 1.4 + 2)))


def show_estimate(log, out=print):
    e = estimate(log)
    out("\nEstimated cost of the full run (1,440 conversations):")
    out(f"{'':<30}" + "".join(f"{f'{n} terms':>12}" for n in SIZES))
    for s, r in e["by_setup"].items():
        out(f"{s}. {SETUPS[s]['name']:<27}" + "".join(f"{f'${r[n]:.2f}':>12}" for n in SIZES))
    out(f"\nTotal: about ${e['total']:.2f}. The 100-term figures are interpolated, because the pilot doesn't cover that size.")
    out(f"With only 12 pilot questions this is rough. A cap of ${e['suggested_cap']:.0f} leaves some room.")
    return e


def freeze():
    pilot = Log(RESULTS / "pilot.jsonl")
    if not is_complete("pilot", pilot):
        raise Stop("The pilot hasn't finished, so there's nothing to freeze yet.")
    if Log(RESULTS / "full.jsonl").rows:
        raise Stop("The full run has already started. Its frozen commit can't change.")
    dirty = git("status", "--porcelain", "--", ".", ":!results")
    if dirty:
        raise Stop(f"Commit these changes first:\n{dirty}")
    files = fingerprint()
    record = dict(commit=git("rev-parse", "HEAD"), frozen_at=now(), files=files, settings=settings(agent.MODEL),
                  changed_since_pilot=sorted(f for f in {**files, **pilot.meta["files"]} if files.get(f) != pilot.meta["files"].get(f)))
    (RESULTS / "freeze.json").write_text(json.dumps(record, indent=1))
    return record


def check_frozen():
    path = RESULTS / "freeze.json"
    if not path.exists():
        raise Stop("Nothing is frozen yet. Run `python -m lab2.run freeze` first.")
    record, files = json.loads(path.read_text()), fingerprint()
    changed = sorted(f for f in {**files, **record["files"]} if files.get(f) != record["files"].get(f))
    if changed:
        raise Stop(f"These files changed after the freeze: {', '.join(changed)}.\nGo back to commit {record['commit'][:10]}, "
                   "or freeze again if the full run hasn't started.")
    if record["settings"] != settings(agent.MODEL):
        raise Stop("The model, settings or package versions differ from the ones that were frozen.")
    return record


def outcomes(log, out=print):
    out(f"\n{'':<30}{'terms':>6}{'right':>7}{'wrong':>7}{'held back':>11}{'no answer':>11}{'steps':>7}{'seconds':>9}{'cost':>9}")
    groups = defaultdict(list)
    for r in log.finished().values():
        groups[r["setup"], r["size"]].append(r)
    for (s, n), rows in sorted(groups.items()):
        c = {o: sum(r["outcome"] == o for r in rows) for o in scoring.OUTCOMES}
        out(f"{s}. {SETUPS[s]['name']:<27}{n:>6}{c['right']:>7}{c['wrong']:>7}{c['held_back']:>11}{c['no_answer']:>11}"
            f"{sum(r['steps'] for r in rows) / len(rows):>7.1f}{sum(r['seconds'] for r in rows) / len(rows):>9.0f}"
            f"{'$' + format(sum(r['cost_usd'] for r in rows), '.2f'):>9}")


def client():
    import anthropic
    return anthropic.Anthropic(max_retries=5, timeout=300)


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m lab2.run", description="How big does the vocabulary have to be?")
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("pilot", help="96 conversations, then a cost estimate")
    c.add_argument("--cap", type=float, default=PILOT_CAP, help=f"most to spend, in dollars (default {PILOT_CAP:.0f})")
    c.add_argument("--restart", action="store_true", help="set the old pilot log aside and start again")
    sub.add_parser("estimate", help="what the full run should cost")
    sub.add_parser("freeze", help="record the commit the full run will use")
    c = sub.add_parser("full", help="1,440 conversations, resumable")
    c.add_argument("--cap", type=float, required=True, help="most to spend on the whole full run, in dollars, counting earlier sessions")
    sub.add_parser("report", help="write the results file and the chart")
    args = p.parse_args(argv)
    try:
        if getattr(args, "cap", 1) <= 0:
            raise Stop("The cap must be more than zero.")
        if args.command == "pilot":
            path = RESULTS / "pilot.jsonl"
            if args.restart and path.exists():
                if (RESULTS / "full.jsonl").exists():
                    raise Stop("The full run has started, so the pilot can't be run again.")
                path.rename(RESULTS / f"pilot-{datetime.now():%Y%m%d-%H%M%S}.jsonl")
            log = run("pilot", client(), args.cap)
            outcomes(log)
            if is_complete("pilot", log):
                show_estimate(log)
                print("\nThe pilot is done. Nothing more will run until you freeze and start the full run.")
        elif args.command == "estimate":
            log = Log(RESULTS / "pilot.jsonl")
            if not is_complete("pilot", log):
                raise Stop("The pilot hasn't finished, so there's nothing to estimate from.")
            show_estimate(log)
        elif args.command == "freeze":
            r = freeze()
            print(f"Frozen at commit {r['commit']}.")
            print("Changed since the pilot: " + (", ".join(r["changed_since_pilot"]) or "nothing") + ".")
        elif args.command == "full":
            check_frozen()
            outcomes(run("full", client(), args.cap))
        elif args.command == "report":
            from . import report
            report.write()
    except Stop as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
