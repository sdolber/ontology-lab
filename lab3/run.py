"""Runs the experiment.

python -m lab3.run check     the difficulty check: 32 conversations, or 64 if it has to lower the effort. At most $0.25
python -m lab3.run main      up to 576 conversations. At most $1.70, or less with --cap
python -m lab3.run report    write results/results.json and results/chart.png
"""

import argparse
import hashlib
import sqlite3
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from pathlib import Path

from lab2 import data
from lab2.run import CapReached, Log, Stop, now

from . import agent, scoring
from .agent import SETUPS
from .questions import CHECK, QUESTIONS, expected
from .terms import SIZES

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
CHECK_CAP, MAIN_CAP = 0.25, 1.70
LOW, HIGH = 40.0, 85.0
ENOUGH = 60  # complete questions needed for a verdict
CHECK_COMBOS = [(s, SIZES[-1]) for s, v in SETUPS.items() if v["family"] == "text"]
MAIN_COMBOS = [(s, n) for n in SIZES for s in SETUPS]


def check_path(effort):
    return RESULTS / f"check-{effort}.jsonl"


# --- What exactly was run --------------------------------------------------------------------

def files():
    """Every file the results depend on: this lab's, and the second lab's code and schema."""
    mine = [p for p in ROOT.rglob("*") if p.is_file() and "__pycache__" not in p.parts and RESULTS not in p.parents]
    return sorted(mine + list(data.ROOT.glob("*.py")) + [data.SCHEMA])


def fingerprint():
    return {p.relative_to(ROOT.parent).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()[:16] for p in files()}


def commit():
    """The commit this code is in. Refuses if any of it isn't committed."""
    def git(*args):
        r = subprocess.run(["git", *args], cwd=ROOT.parent, capture_output=True, text=True)
        if r.returncode:
            raise Stop(f"git {args[0]} failed: {r.stderr.strip()}")
        return r.stdout.strip()
    dirty = git("status", "--porcelain", "--", *(p.relative_to(ROOT.parent).as_posix() for p in files()))
    if dirty:
        raise Stop(f"Commit these changes first, so the results can name the code that made them:\n{dirty}")
    return git("rev-parse", "HEAD")


def meta(effort):
    return dict(settings=dict(model=agent.MODEL, effort=effort, max_steps=agent.MAX_STEPS, max_tokens=agent.MAX_TOKENS, prices=agent.PRICES,
                              versions={"anthropic": version("anthropic"), "sqlite": sqlite3.sqlite_version}), files=fingerprint())


def same_code(log, effort, what):
    fresh = meta(effort)
    changed = sorted(f for f in {**log.meta["files"], **fresh["files"]} if log.meta["files"].get(f) != fresh["files"].get(f))
    if changed or log.meta["settings"] != fresh["settings"]:
        raise Stop(f"{what} ran with different code or settings. Changed: {', '.join(changed) or 'the settings'}.\n"
                   f"Go back to commit {log.meta['commit'][:10]}, or run `check --restart` if the main run hasn't started.")


# --- Spending --------------------------------------------------------------------------------

class Budget:
    """Sets aside the most each request should cost before sending it, so the total stays under the cap."""

    def __init__(self, cap, spent):
        self.cap, self.spent, self.held, self.lock = cap, spent, 0.0, threading.Lock()

    @staticmethod
    def most(characters):
        # The second lab's pilot measured 2.6 characters per token. 2.4 leaves some room
        return agent.cost({"cache_creation_input_tokens": characters / 2.4, "output_tokens": agent.MAX_TOKENS})

    def meter(self):
        """A spend function for one conversation, and a function that says what it has cost so far."""
        total = [0.0]

        def spend(characters):
            hold = self.most(characters)
            with self.lock:
                if self.spent + self.held + hold > self.cap:
                    raise CapReached
                self.held += hold

            def settle(used):
                used = hold if used is None else used
                with self.lock:
                    self.held -= hold
                    self.spent += used
                    total[0] += used
            return settle
        return spend, lambda: total[0]


# --- Running ---------------------------------------------------------------------------------

def finished(log, combos, questions):
    """The questions that finished in every combination."""
    done = set(log.finished())
    return [q for q in questions if all((s, n, q["id"], 1) in done for s, n in combos)]


def run(log, client, questions, combos, effort, budget, out=print):
    """One question at a time, in every combination at once. Returns why it stopped, or None if it finished."""
    data.ensure()
    state = dict(errors=0, why=None)
    total = len(questions) * len(combos)

    def one(job):
        (setup, size), q, answer = job
        row = dict(setup=setup, size=size, question=q["id"], term=q["term"], kind=q["kind"], round=1, at=now())
        spend, so_far = budget.meter()
        try:
            result = agent.ask(client, setup, size, q["text"], effort, spend)
            outcome, note = scoring.score(q, answer, result["submitted"])
            row.update(result, outcome=outcome, note=note)
            state["errors"] = 0
        except CapReached:
            row.update(outcome="stopped", cost_usd=round(so_far(), 6))
            state["why"] = "cap"
        except Exception as e:  # reported and run again next time, never scored
            row.update(outcome="error", error=f"{type(e).__name__}: {e}"[:300], cost_usd=round(so_far(), 6))
            state["errors"] += 1
            if state["errors"] >= 5:
                state["why"] = state["why"] or f"5 errors in a row, the last one: {row['error']}"
        log.add(row)
        out(f"[{log.count:>3}/{total}] ${budget.spent:.3f}  setup {setup}  {size:>4} terms  {q['id']:<4}{row['outcome']}")
        return row

    with ThreadPoolExecutor(len(combos)) as pool:
        for q in questions:
            done = log.finished()
            left = [c for c in combos if (*c, q["id"], 1) not in done]
            if not left:
                continue
            answer = expected(q)
            jobs = [(c, q, answer) for c in left]
            if not log.rows:  # a bad key shows up here, before the rest
                first = one(jobs.pop(0))
                if first["outcome"] == "error":
                    raise Stop(f"The first conversation failed: {first['error']}")
            list(pool.map(one, jobs))
            if state["why"]:
                return state["why"]
    return None if len(finished(log, combos, questions)) == len(questions) else "some conversations hit errors"


def check_spent():
    """Everything spent on checking, earlier attempts included."""
    return sum(Log(p).spent() for p in RESULTS.glob("check-*.jsonl"))


def check_rates(log):
    """Percent right for each text setup, or None if the check isn't finished."""
    if len(finished(log, CHECK_COMBOS, CHECK)) < len(CHECK):
        return None
    rows = log.finished().values()
    return {s: 100 * sum(r["outcome"] == "right" for r in rows if r["setup"] == s) / len(CHECK) for s, _ in CHECK_COMBOS}


def decide():
    """(effort to use, or None; what to tell the person; whether the next effort still has to be checked)"""
    for n, effort in enumerate(agent.EFFORTS):
        rates = check_rates(Log(check_path(effort)))
        if rates is None:
            return None, f"The check at {effort} effort hasn't finished.", True
        best = max(rates.values())
        seen = f"At {effort} effort, the better text setup got {best:.0f}% right."
        if LOW <= best <= HIGH:
            return effort, f"{seen} That's in range ({LOW:.0f}% to {HIGH:.0f}%), so the main run can go ahead.", False
        if best < LOW:
            return None, f"{seen} That's too hard to be a useful test, so the experiment stops here.", False
        if n == len(agent.EFFORTS) - 1:
            return None, f"{seen} Plain text was good enough, so the experiment stops here.", False


def check(client, out=print):
    at = commit()
    for effort in agent.EFFORTS:
        log = Log(check_path(effort))
        if log.meta is None:
            log.start({**meta(effort), "commit": at, "started": now()})
        same_code(log, effort, "This check")
        budget = Budget(CHECK_CAP, check_spent())
        why = run(log, client, CHECK, CHECK_COMBOS, effort, budget, out)
        if why:
            raise Stop(f"\nThe check stopped: {f'it reached its ${CHECK_CAP:.2f} limit' if why == 'cap' else why}."
                       + ("" if why == "cap" else " Run the same command to continue."))
        out("\n" + "\n".join(f"{SETUPS[s]['name']:<15}{r:.0f}% right" for s, r in check_rates(log).items()))
        longest = max(r["longest_prompt"] for r in log.finished().values())
        out(f"Longest prompt: {longest:,} tokens." + (" That's past 100,000, where the price goes up fivefold." if longest > agent.LONG else ""))
        chosen, message, more = decide()
        if not more:
            break
        out(f"At {effort} effort the questions were too easy, so checking again at lower effort.\n")
    out(f"\n{message}\nSpent on checking: ${check_spent():.2f}")
    return chosen


def restart():
    if (RESULTS / "main.jsonl").exists():
        raise Stop("The main run has started, so the check can't be run again.")
    for effort in agent.EFFORTS:
        if check_path(effort).exists():
            n = 1
            while (RESULTS / f"check-{effort}-old{n}.jsonl").exists():
                n += 1
            check_path(effort).rename(RESULTS / f"check-{effort}-old{n}.jsonl")


def is_closed(log):
    return any(r["outcome"] == "closed" for r in log.rows)


def main_run(client, cap=MAIN_CAP, out=print):
    if not 0 < cap <= MAIN_CAP:
        raise Stop(f"The cap must be more than zero and at most ${MAIN_CAP:.2f}.")
    effort, message, _ = decide()
    if not effort:
        raise Stop(f"{message} The main run needs a check that lands in range.")
    at = commit()
    same_code(Log(check_path(effort)), effort, "The check")
    log = Log(RESULTS / "main.jsonl")
    if is_closed(log):
        raise Stop("This run already ended at its spending cap, and it can't be topped up. Run `report` to see the results.")
    if log.meta is None:
        log.start({**meta(effort), "commit": at, "started": now()})
    same_code(log, effort, "This main run")
    budget = Budget(cap, log.spent())
    out(f"{log.count} of {len(QUESTIONS) * len(MAIN_COMBOS)} conversations done, ${budget.spent:.2f} spent, cap ${cap:.2f}, {effort} effort")
    why = run(log, client, QUESTIONS, MAIN_COMBOS, effort, budget, out)
    done = len(finished(log, MAIN_COMBOS, QUESTIONS))
    if why == "cap":
        log.add(dict(outcome="closed", at=now(), cap=cap))
        out(f"\nReached the ${cap:.2f} cap with {done} of {len(QUESTIONS)} questions complete. That sample is the result."
            + ("" if done >= ENOUGH else f" It's under {ENOUGH}, so there will be no verdict."))
    elif why:
        out(f"\nStopped: {why}. Run the same command to continue.")
    else:
        out(f"\nAll {done} questions are complete.")
    out(f"Spent: ${budget.spent:.2f}. Next: python -m lab3.run report")
    return log


def client():
    import anthropic
    return anthropic.Anthropic(max_retries=5, timeout=300)


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m lab3.run", description="What if the right definition is hard to find?")
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check", help=f"is the test hard enough? At most ${CHECK_CAP:.2f}")
    c.add_argument("--restart", action="store_true", help="set earlier checks aside and start again. What they cost still counts toward the limit")
    c = sub.add_parser("main", help=f"the experiment. At most ${MAIN_CAP:.2f}")
    c.add_argument("--cap", type=float, default=MAIN_CAP, help=f"most to spend, in dollars, up to {MAIN_CAP:.2f}")
    sub.add_parser("report", help="write the results file and the chart")
    args = p.parse_args(argv)
    try:
        if args.command == "check":
            if args.restart:
                restart()
            check(client())
        elif args.command == "main":
            main_run(client(), args.cap)
        else:
            from . import report
            report.write()
    except Stop as e:
        sys.exit(str(e))
    except KeyboardInterrupt:
        sys.exit("\nStopped. Run the same command to continue.")


if __name__ == "__main__":
    main()
