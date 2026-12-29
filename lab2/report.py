"""Applies the decision rule in the README, and writes the results file and the chart."""

import json
import random
from collections import defaultdict
from statistics import mean, median

from . import run, scoring
from .questions import PILOT, QUESTIONS, expected
from .setups import SETUPS
from .terms import SIZES

MARGIN = 10.0
RESAMPLES = 10_000
SEED = 20261201
TEXT = [s for s, v in SETUPS.items() if v["family"] == "text"]
ONTOLOGY = [s for s, v in SETUPS.items() if v["family"] == "ontology"]


def by_question(rows, setup, size, outcome):
    """{question: percent of its rounds with this outcome}"""
    out = defaultdict(list)
    for r in rows:
        if r["setup"] == setup and r["size"] == size:
            out[r["question"]].append(100.0 * (r["outcome"] == outcome))
    return {q: mean(v) for q, v in out.items()}


def interval(diffs, groups=None):
    """95% interval for the mean difference, resampling whole questions, or whole groups of them."""
    rng = random.Random(SEED)
    blocks = defaultdict(list)
    for q, d in diffs.items():
        blocks[groups[q] if groups else q].append(d)
    blocks = [(sum(b), len(b)) for b in blocks.values()]
    means = []
    for _ in range(RESAMPLES):
        pick = rng.choices(blocks, k=len(blocks))
        means.append(sum(t for t, _ in pick) / sum(n for _, n in pick))
    means.sort()
    return [round(means[int(RESAMPLES * 0.025)], 2), round(means[int(RESAMPLES * 0.975) - 1], 2)]


def topics():
    """The core term each question is about. Used for the second, stricter interval."""
    return {q["id"]: q["terms"][0].removesuffix("_sales").removesuffix("_finance") if q["terms"][0].startswith(("active", "revenue", "new"))
            else q["terms"][0] for q in QUESTIONS}


def compare(rows, size, onto, text):
    right = {s: by_question(rows, s, size, "right") for s in (onto, text)}
    wrong = {s: by_question(rows, s, size, "wrong") for s in (onto, text)}
    diffs = {q: right[onto][q] - right[text][q] for q in right[onto]}
    bad = {q: wrong[onto][q] - wrong[text][q] for q in wrong[onto]}
    return dict(size=size, ontology=onto, text=text,
                right_difference=round(mean(diffs.values()), 2), right_interval=interval(diffs),
                right_interval_by_term=interval(diffs, topics()),
                wrong_difference=round(mean(bad.values()), 2), wrong_interval=interval(bad))


def better_text(rows, size):
    def rank(s):
        return -round(mean(by_question(rows, s, size, "right").values()), 9), round(mean(by_question(rows, s, size, "wrong").values()), 9), s
    return min(TEXT, key=rank)


def wins(c):
    low, high = c["right_interval"]
    return c["right_difference"] >= MARGIN and (low > 0 or high < 0)


def summary(rows):
    out = []
    for size in SIZES:
        for s in SETUPS:
            mine = [r for r in rows if r["setup"] == s and r["size"] == size]
            if not mine:
                continue
            kinds = sorted({r["kind"] for r in mine})
            out.append(dict(
                setup=s, name=SETUPS[s]["name"], size=size, conversations=len(mine),
                percent={o: round(100 * mean(r["outcome"] == o for r in mine), 1) for o in scoring.OUTCOMES},
                right_by_kind={k: round(100 * mean(r["outcome"] == "right" for r in mine if r["kind"] == k), 1) for k in kinds},
                wrong_because={n: sum(r["note"] == n for r in mine) for n in sorted({r["note"] for r in mine if r["note"]})},
                tokens=round(mean(sum(r["usage"].values()) for r in mine)),
                cost_usd=round(mean(r["cost_usd"] for r in mine), 4),
                seconds=round(median(r["seconds"] for r in mine), 1),
                steps=round(mean(r["steps"] for r in mine), 1)))
    return out


def analyze(rows, complete):
    """Every comparison, wins and losses alike. No verdicts unless the run is complete."""
    comparisons = []
    if complete:
        for size in SIZES:
            best = better_text(rows, size)
            for o in ONTOLOGY:
                for t in TEXT:
                    c = compare(rows, size, o, t)
                    c["decides"] = t == best
                    if c["decides"]:
                        c["verdict"] = "win" if wins(c) else "no win"
                    comparisons.append(c)
    return dict(summary=summary(rows), comparisons=comparisons)


def verdict(analysis):
    decided = [c for c in analysis["comparisons"] if c["decides"]]
    if not decided:
        return "The full run isn't complete, so there is no verdict."
    lines = []
    for s in ONTOLOGY:
        at = [c["size"] for c in decided if c["ontology"] == s and c["verdict"] == "win"]
        lines.append(f"{SETUPS[s]['name']}: " + (f"wins at {', '.join(map(str, at))} terms." if at else "doesn't win at any size tested."))
    return " ".join(lines)


def chart(rows, path, note):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ink, soft, line = "#191919", "#666666", "#e4e4e4"
    color = {"text": "#257de0", "ontology": "#f47230"}
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.6), sharey=True, facecolor="white")
    for ax, outcome, title in zip(axes, ("right", "wrong"), ("Right answers", "Wrong answers given with confidence")):
        ends = []
        for s, info in SETUPS.items():
            ys = [mean(r["outcome"] == outcome for r in rows if r["setup"] == s and r["size"] == n) * 100 for n in SIZES]
            second = s in (2, 4)  # the same family's second setup: dashed, hollow
            c = color[info["family"]]
            ax.plot(range(len(SIZES)), ys, color=c, lw=2, ls=(0, (4, 2.5)) if second else "-", marker="o", ms=8,
                    mfc="white" if second else c, mec=c, mew=2, clip_on=False, zorder=3)
            ends.append([ys[-1], f"{info['name']}  {ys[-1]:.0f}%"])
        ends.sort(key=lambda e: e[0])
        spots = [e[0] for e in ends]
        for i in range(1, len(spots)):  # keep the end labels from overlapping
            spots[i] = max(spots[i], spots[i - 1] + 6)
        over = max(0, spots[-1] - 100)
        spots = [p - over for p in spots]
        for i in range(len(spots) - 2, -1, -1):
            spots[i] = min(spots[i], spots[i + 1] - 6)
        for (y, label), spot in zip(ends, spots):
            ax.annotate(label, (len(SIZES) - 1, y), (len(SIZES) - 1 + 0.12, spot), textcoords="data", va="center", color=ink, fontsize=10,
                        annotation_clip=False)
        ax.set_title(title, loc="left", color=ink, fontsize=13, fontweight="bold", pad=12)
        ax.set_xticks(range(len(SIZES)), [f"{n} terms" for n in SIZES])
        ax.set_xlim(-0.15, len(SIZES) - 1 + 0.05)
        ax.set_ylim(0, 100)
        ax.set_yticks(range(0, 101, 25), [f"{y}%" for y in range(0, 101, 25)])
        ax.tick_params(length=0, colors=soft, labelsize=10, labelleft=True)
        ax.grid(axis="y", color=line, lw=1)
        ax.set_axisbelow(True)
        for side in ax.spines.values():
            side.set_visible(False)
    fig.text(0.05, 0.03, note, color=soft, fontsize=9.5)
    fig.subplots_adjust(left=0.05, right=0.8, wspace=0.78, top=0.88, bottom=0.15)
    fig.savefig(path, dpi=200, facecolor="white")
    plt.close(fig)


def show(analysis, out=print):
    out(f"\n{'':<30}{'terms':>6}{'right':>8}{'wrong':>8}{'held back':>11}{'no answer':>11}{'tokens':>10}{'cost':>9}{'seconds':>9}")
    for r in analysis["summary"]:
        p = r["percent"]
        out(f"{r['setup']}. {r['name']:<27}{r['size']:>6}{p['right']:>7.1f}%{p['wrong']:>7.1f}%{p['held_back']:>10.1f}%{p['no_answer']:>10.1f}%"
            f"{r['tokens']:>10,}{'$' + format(r['cost_usd'], '.4f'):>9}{r['seconds']:>9.0f}")
    if analysis["comparisons"]:
        out("\nRight answers, ontology minus text, in points (95% interval). * marks the better text setup, which decides.")
    for c in analysis["comparisons"]:
        lo, hi = c["right_interval"]
        a, b = c["right_interval_by_term"]
        out(f"{c['size']:>4} terms  {SETUPS[c['ontology']]['name']:<27} vs {SETUPS[c['text']]['name']:<14}{'*' if c['decides'] else ' '}"
            f"{c['right_difference']:>+7.1f}  ({lo:+.1f} to {hi:+.1f})  by term ({a:+.1f} to {b:+.1f})  {c.get('verdict', '')}")


def write(out=print):
    full, pilot = run.Log(run.RESULTS / "full.jsonl"), run.Log(run.RESULTS / "pilot.jsonl")
    rows = sorted(full.finished().values(), key=lambda r: (r["size"], r["setup"], r["question"], r["round"]))
    if not rows:
        raise run.Stop("The full run has no results yet.")
    complete = run.is_complete("full", full)
    frozen = json.loads((run.RESULTS / "freeze.json").read_text())
    analysis = analyze(rows, complete)
    analysis["verdict"] = verdict(analysis)
    result = dict(
        question="At what vocabulary size, if any, does an ontology beat plain written definitions for an AI answering business questions?",
        frozen_commit=frozen["commit"], complete=complete, freeze={k: v for k, v in frozen.items() if k != "files"},
        rule=dict(margin_points=MARGIN, interval="95%, percentile, resampled by question", resamples=RESAMPLES, seed=SEED),
        spent_usd=dict(pilot=round(pilot.spent(), 4), full=round(full.spent(), 4)),
        attempts_not_scored={o: sum(r["outcome"] == o for r in full.rows) for o in ("error", "stopped")},
        **analysis,
        questions=[dict(id=q["id"], kind=q["kind"], text=q["text"], expected=expected(q)) for q in QUESTIONS],
        rows=rows,
        pilot=dict(note="For bugs and cost only. Not part of the verdict.",
                   questions=[dict(id=q["id"], kind=q["kind"], text=q["text"], expected=expected(q)) for q in PILOT],
                   rows=sorted(pilot.finished().values(), key=lambda r: (r["size"], r["setup"], r["question"]))))
    (run.RESULTS / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    note = (f"40 questions, {'3 rounds' if complete else 'INCOMPLETE RUN'}, {len(rows):,} conversations, {frozen['settings']['model']}. "
            "The rest held back or gave no answer.")
    chart(rows, run.RESULTS / "chart.png", note)
    show(analysis, out)
    out(f"\n{analysis['verdict']}\nFrozen commit {frozen['commit'][:10]}. Saved results.json and chart.png in lab2/results.")
    return result
