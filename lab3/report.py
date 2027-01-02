"""Applies the decision rule in the README, and writes the results file and the chart."""

import json
from statistics import mean, median

from lab2.report import RESAMPLES, SEED, interval

from . import run, scoring
from .agent import SETUPS
from .questions import CHECK, QUESTIONS, expected
from .terms import SIZES

MARGIN = 10.0
TEXT = [s for s, v in SETUPS.items() if v["family"] == "text"]
ONTOLOGY = 3
TERM = {q["id"]: q["term"] for q in QUESTIONS}


def percent(rows, setup, size, outcome):
    """{question: 100 if it had this outcome, else 0}"""
    return {r["question"]: 100.0 * (r["outcome"] == outcome) for r in rows if (r["setup"], r["size"]) == (setup, size)}


def better_text(rows, size):
    return min(TEXT, key=lambda s: (-mean(percent(rows, s, size, "right").values()), mean(percent(rows, s, size, "wrong").values()), s))


def compare(rows, size, text):
    out = dict(size=size, text=text, decides=text == better_text(rows, size))
    for outcome in ("right", "wrong"):
        a, b = percent(rows, ONTOLOGY, size, outcome), percent(rows, text, size, outcome)
        gaps = {q: a[q] - b[q] for q in a}
        out[f"{outcome}_difference"], out[f"{outcome}_interval"] = round(mean(gaps.values()), 2), interval(gaps, TERM)
    return out


def wins(c):
    return c["right_difference"] >= MARGIN and c["right_interval"][0] > 0


def summary(rows):
    out = []
    for size in SIZES:
        for s in SETUPS:
            mine = [r for r in rows if (r["setup"], r["size"]) == (s, size)]
            if mine:
                out.append(dict(
                    setup=s, name=SETUPS[s]["name"], size=size, conversations=len(mine),
                    percent={o: round(100 * mean(r["outcome"] == o for r in mine), 1) for o in scoring.OUTCOMES},
                    right_by_kind={k: round(100 * mean(r["outcome"] == "right" for r in mine if r["kind"] == k), 1) for k in sorted({r["kind"] for r in mine})},
                    wrong_because={n: sum(r["note"] == n for r in mine) for n in sorted({r["note"] for r in mine if r["note"]})},
                    tokens=round(mean(sum(r["usage"].values()) for r in mine)), cost_usd=round(mean(r["cost_usd"] for r in mine), 5),
                    seconds=round(median(r["seconds"] for r in mine), 1), steps=round(mean(r["steps"] for r in mine), 1)))
    return out


def analyze(rows, ended):
    """Every comparison, wins and losses alike. `rows` are only the complete questions."""
    questions = len({r["question"] for r in rows})
    comparisons = [compare(rows, n, t) for n in SIZES for t in TEXT] if rows else []
    final = ended and questions >= run.ENOUGH
    for c in comparisons:
        if c["decides"] and final:
            c["verdict"] = "win" if wins(c) else "no win"
    if not ended:
        verdict = "The run hasn't ended, so there is no verdict."
    elif not final:
        verdict = f"Only {questions} questions are complete. The rule needs {run.ENOUGH}, so there is no verdict."
    else:
        at = [f"{c['size']:,}" for c in comparisons if c.get("verdict") == "win"]
        verdict = f"The ontology wins at {' and '.join(at)} terms." if at else "The ontology doesn't win at either size."
    return dict(complete_questions=questions, summary=summary(rows), comparisons=comparisons, verdict=verdict)


def chart(table, path, note):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ink, soft, line = "#191919", "#666666", "#e4e4e4"
    color = {1: "#257de0", 2: "#1baf7a", 3: "#f47230"}
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 5.4), facecolor="white")
    for ax, outcome, title in zip(axes, ("right", "wrong"), ("Right answers", "Wrong answers given with confidence")):
        for s in SETUPS:
            at = [n + (s - 2) * 0.27 for n in range(len(SIZES))]
            ys = [next(r["percent"][outcome] for r in table if (r["setup"], r["size"]) == (s, n)) for n in SIZES]
            ax.bar(at, ys, 0.25, color=color[s], label=SETUPS[s]["name"], zorder=3)
            for x, y in zip(at, ys):
                ax.annotate(f"{y:.0f}%", (x, y), (0, 4), textcoords="offset points", ha="center", color=ink, fontsize=10)
        ax.set_title(title, loc="left", color=ink, fontsize=13, fontweight="bold", pad=14)
        ax.set_xticks(range(len(SIZES)), [f"{n:,} terms" for n in SIZES])
        ax.set_ylim(0, 105)
        ax.set_yticks(range(0, 101, 25), [f"{y}%" for y in range(0, 101, 25)])
        ax.tick_params(length=0, colors=soft, labelsize=10)
        ax.grid(axis="y", color=line, lw=1)
        ax.set_axisbelow(True)
        for side in ax.spines.values():
            side.set_visible(False)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper left", bbox_to_anchor=(0.045, 0.99), ncols=3, frameon=False, fontsize=10.5, labelcolor=ink)
    fig.text(0.055, 0.03, note, color=soft, fontsize=9.5)
    fig.subplots_adjust(left=0.055, right=0.985, wspace=0.14, top=0.82, bottom=0.14)
    fig.savefig(path, dpi=200, facecolor="white")
    plt.close(fig)


def show(analysis, out=print):
    out(f"\n{'':<22}{'terms':>6}{'right':>8}{'wrong':>8}{'held back':>11}{'no answer':>11}{'tokens':>10}{'cost':>10}{'seconds':>9}")
    for r in analysis["summary"]:
        p = r["percent"]
        out(f"{r['setup']}. {r['name']:<19}{r['size']:>6}{p['right']:>7.1f}%{p['wrong']:>7.1f}%{p['held_back']:>10.1f}%{p['no_answer']:>10.1f}%"
            f"{r['tokens']:>10,}{'$' + format(r['cost_usd'], '.5f'):>10}{r['seconds']:>9.0f}")
    out("\nOntology minus text, in points (95% interval, resampled by core term). * marks the better text setup, which decides.")
    for c in analysis["comparisons"]:
        def points(k):
            lo, hi = c[f"{k}_interval"]
            return f"{k} {c[f'{k}_difference']:+.1f} ({lo:+.1f} to {hi:+.1f})"
        out(f"{c['size']:>5} terms  vs {SETUPS[c['text']]['name']:<14}{'*' if c['decides'] else ' '} {points('right'):<34}{points('wrong'):<34}{c.get('verdict', '')}")


def write(out=print):
    from lab2 import data
    data.ensure()
    log = run.Log(run.RESULTS / "main.jsonl")
    done = {q["id"] for q in run.finished(log, run.MAIN_COMBOS, QUESTIONS)}
    rows = sorted((r for r in log.finished().values() if r["question"] in done), key=lambda r: (r["size"], r["setup"], r["question"]))
    if not rows:
        raise run.Stop("The main run has no complete questions yet.")
    ended = run.is_closed(log) or len(done) == len(QUESTIONS)
    analysis = analyze(rows, ended)
    checks = []
    for p in sorted(run.RESULTS.glob("check-*.jsonl")):
        c = run.Log(p)
        checks.append(dict(file=p.name, effort=c.meta["settings"]["effort"], commit=c.meta["commit"], percent_right=run.check_rates(c), rows=c.rows))

    def listed(questions):
        return [dict(id=q["id"], term=q["term"], kind=q["kind"], text=q["text"], expected=expected(q)) for q in questions]
    result = dict(
        question="When the right definition is hard to find and follow, does an ontology beat plain text?",
        commit=log.meta["commit"], settings=log.meta["settings"], ended=ended, stopped_by_cap=run.is_closed(log),
        rule=dict(margin_points=MARGIN, interval="95%, percentile, resampled by core term", resamples=RESAMPLES, seed=SEED, questions_needed=run.ENOUGH),
        spent_usd=dict(check=round(run.check_spent(), 4), main=round(log.spent(), 4)),
        not_scored={o: sum(r["outcome"] == o for r in log.rows) for o in ("error", "stopped")},
        incomplete_questions_left_out=sorted({r["question"] for r in log.finished().values()} - done),
        **analysis, questions=listed(QUESTIONS), rows=rows, check=dict(note="Only sets the difficulty. Not part of the verdict.", questions=listed(CHECK), runs=checks))
    (run.RESULTS / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    chart(analysis["summary"], run.RESULTS / "chart.png",
          f"{len(done)} questions, one round{'' if ended else ', RUN NOT FINISHED'}. {log.meta['settings']['model']}, {log.meta['settings']['effort']} effort. "
          "The rest held back or gave no answer.")
    show(analysis, out)
    out(f"\n{analysis['verdict']}\nSpent ${run.check_spent():.2f} on the check and ${log.spent():.2f} on the main run. Saved results.json and chart.png in lab3/results.")
    return result
