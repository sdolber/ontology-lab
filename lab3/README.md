# What if the right definition is hard to find?

The third experiment in this repository. In the second one (`lab2/`), Claude Sonnet answered every pilot question correctly in every setup, so the test couldn't tell them apart. This one is harder, uses a smaller model, and is built to cost less than $2.

**The question:** when the right definition is hard to find and follow, does an ontology beat plain text?

Everything here is made up: the company, the people and the data.

## The decision rule

Written before any run, and not to be changed after one.

> At a given size, the ontology **wins** only if both of these are true:
>
> 1. It gets at least **10 percentage points** more right answers than the better text setup at that size.
> 2. The **95% interval** of that difference **excludes zero**.

How the numbers are worked out:

- **Better text setup:** whichever text setup got more right answers at that size. Ties go to the one with fewer confident wrong answers, then to setup 1.
- **Compared question by question, resampled by core term.** Four questions share each core term, so they aren't independent. 10,000 resamples of whole terms, fixed seed, percentile interval.
- **Two comparisons, one per size.** There is no correction for that.
- **Only complete questions count:** ones that finished in all six combinations of setup and size.
- **Fewer than 60 complete questions means no verdict.**
- **Anything else is "no win"**, including a large difference with a wide interval.

## The difficulty check

Also fixed before any run. It uses 16 separate questions, 1,500 terms and **the two text setups only**, so it can't be tuned in the ontology's favor.

- If the better text setup gets 40% to 85% right, the main run goes ahead.
- If it gets more than 85%, Claude's effort setting drops from medium to low and the check runs once more.
- If it's still outside the range, the experiment stops. Above 85%, that means plain text was good enough. Below 40%, the test is too hard to be useful.

Its answers never count toward the verdict.

## The spending limits

- Difficulty check: at most **$0.25**.
- Main run: at most **$1.70**. It can be set lower, not higher.
- Questions run in a fixed random order, and each finishes in all six combinations before the next starts. If the limit stops the run early, what's left is a smaller but balanced sample, and that sample is the result. It isn't topped up later.

## What's being compared

| | Setup | What Claude gets |
|---|---|---|
| 1 | Text | Every definition pasted in |
| 2 | Text + search | The same definitions, behind a search tool |
| 3 | Ontology + lookup | Tools to find a term and follow its links |

Each runs at 100 and 1,500 terms. The small set sits inside the large one. The model is Claude Haiku 5.5, with the same instructions, effort and 20-step limit for every setup.

There are 24 core terms with four questions each: 18 have one meaning, and 6 mean different things to two teams. Questions never use a term's name. They describe what the number is for, in other words than the definition uses. Each core term also has five lookalikes with a similar name or use and a different rule.

## Running it

From the repository's top folder:

```bash
pip install -r lab3/requirements.txt
```

```bash
export ANTHROPIC_API_KEY=your-key
```

```bash
python -m lab3.run check
```

If the check says the main run can go ahead:

```bash
python -m lab3.run main
```

```bash
python -m lab3.run report
```

Both runs pick up where they left off after an interruption. The logs in `lab3/results/` are meant to be committed.

The code must be committed before either run starts, and the main run refuses to start or continue if anything in `lab3/` or the lab2 code it uses has changed since the check. The results record the commit. To fix a bug found by the check, commit the fix and use `check --restart`. What earlier checks cost still counts toward the $0.25.

## How it's kept fair

- The text and the ontology are generated from one source, and the tests read both back to prove they hold the same facts.
- Setups 2 and 3 use the same search index.
- The reference answers come from SQL. The tests work out every one again from the definitions alone, in plain Python.
- Nothing tells Claude that a question may have two meanings. The definitions do say when two teams differ, in both formats.
- "In the last 90 days" can be read a day either way, so any of those counts is accepted.

## Limits

- **Only large differences will show.** The interval is likely to be 12 to 15 points either way, so a real 10-point win would probably be missed.
- **Several things changed at once since lab2:** the model, the wording, the size and the lookalikes. A win wouldn't say which one caused it.
- **It's about a small model.** It wouldn't overturn lab2's pilot, where Claude Sonnet got everything right.
- **Most of the 1,500 terms are filler** that follows patterns. The 120 lookalikes are the hard part.
- **The spending limits rely on the prices in `agent.py`** and on what the API reports. Retries inside the Anthropic library aren't counted, so set a limit on the account too.
