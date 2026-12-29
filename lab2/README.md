# How big does the vocabulary have to be?

The second experiment in this repository. The first one (`lab/`) had three terms and is unchanged.

**The question:** at what vocabulary size, if any, does an ontology beat plain written definitions for an AI answering business questions?

Everything here is made up: the company, the people and the data.

## The setups

| Setup | What Claude gets, besides the database schema |
| --- | --- |
| 1. Text | Every definition pasted in |
| 2. Text + search | The same definitions, behind a search tool |
| 3. Ontology + lookup | Tools to find a term and follow its links |
| 4. Ontology + lookup + checker | The same, and code checks each query against the ontology's rules and explains any violation |

Each is tested with 10, 100 and 500 terms. Smaller sets sit inside larger ones. The 40 questions need only the first 10 terms, so extra terms never change what's being asked. They only make the right term harder to find.

## The decision rule

Written before any run, and not to be changed after one.

> At a given size, an ontology setup **wins** only if both of these are true:
>
> 1. It gets at least **10 percentage points** more right answers than the better text setup at that size.
> 2. The **95% interval** of that difference **excludes zero**.

How the numbers are worked out:

- **Better text setup:** whichever of setups 1 and 2 got more right answers at that size. Ties go to the one with fewer confident wrong answers, then to setup 1.
- **Compared question by question.** Each question's score is its share of right answers over the three rounds. The difference is taken within each question, then averaged.
- **Resampled by question, not by conversation.** Rounds of the same question aren't independent. 10,000 resamples, fixed seed, percentile interval.
- **Setups 3 and 4 are judged separately** at each of the three sizes. That makes six comparisons, so one could pass by luck. There is no correction for this; read a single isolated win with care.
- **Setup 4 has something no text setup has: a checker.** If only setup 4 wins, the credit goes to the ontology and checker together, not to the ontology.
- **Anything else is "no win"**, including a large difference with a wide interval.
- **No verdict from an incomplete run.** Every planned conversation has to finish first.

The pilot is for finding bugs and estimating cost. Its answers never count toward the verdict.

## Run it

You need Python 3.11 or later and a Claude API key. From the repository's top folder:

```
python -m venv .venv
source .venv/bin/activate
pip install -r lab2/requirements.txt
pytest lab2/tests

export ANTHROPIC_API_KEY=your-key
python -m lab2.run pilot
```

The pilot is 96 conversations: 12 separate questions, sizes 10 and 500, one round. It stops at $15 unless you give another `--cap`. At the end it estimates the full cost and stops.

Then, in order:

1. Fix bugs only. Don't change questions, definitions or instructions because of how the pilot scored.
2. Commit, then run `python -m lab2.run freeze`. This records the commit's hash. The full run refuses to start or resume if any file in `lab2/` differs from it, this README included.
3. Run `python -m lab2.run full --cap 50`, with your own number. The cap is required and covers the whole full run, earlier sessions included. If it stops for any reason, run the same command to continue.
4. Run `python -m lab2.run report`. It writes `results/results.json` and `results/chart.png`, and prints every comparison, including the ones the ontology loses.

The cap uses the prices in `agent.py`. Check them against [Claude's pricing page](https://claude.com/pricing) first. A request that is retried behind the scenes may be billed without the lab seeing it, so **set a spending limit on the API account too**. That is the real protection.

## How it's kept fair

- **One source.** `terms.py` generates both the text and the ontology. Tests read both back and check that they hold the same facts at every size.
- **Same search.** Ontology lookup and text search share one search engine.
- **Inherited rules aren't spelled out in either format.** Both say "X is a kind of Y", and Claude has to follow the link. The instructions explain this the same way to every setup.
- **Same model, effort, instructions and step limit.** There is no fallback to another model.
- **No hints.** Nothing in the instructions or tools says that a question may have two meanings. The definitions do say when two teams define a term differently, in both formats.
- **The checker is blind.** It sees the query, the terms Claude says it's using, and the ontology. A test checks that it never imports the questions. It reports violations but doesn't block a query, and it misses some mistakes.

## How answers are scored

By code, against reference SQL.

- **Right:** the expected value and nothing else. For a term with two meanings, both values.
- **Wrong:** any other answer, including one of two meanings. This is the main measure: a wrong answer given with confidence.
- **Held back:** said it couldn't answer. Every question can be answered.
- **No answer:** ran out of steps, or stopped without submitting. It counts as not right, but not as wrong.

API errors aren't scored. Those conversations run again.

## What this test can't tell you

- **Small wins won't show.** With 40 questions, the interval could be around 12 points either way, so a real 10-point advantage will often come out as "no win".
- **The questions overlap.** 40 questions share 10 core terms, so the interval may look more certain than it is. The report also gives one resampled by term. It doesn't decide the verdict.
- **500 terms still fit in one prompt.** The pasted-in text is about 60,000 characters at that size. This can't say what happens when definitions no longer fit.
- **The extra terms follow patterns.** Many come from applying everyday qualifiers, such as "web" or "enterprise", across the same set of measures. A real glossary is messier.
- **It's one made-up company and one model.** I wrote the questions and the ontology, so the test may favor my own idea.
