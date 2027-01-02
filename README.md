# Which customer do you mean?

A lab for [Source to Answer](https://sourcetoanswer.com). It asks Claude the same 10 questions about a made-up company, four ways, to see whether an ontology helps or whether writing the definitions down is enough.

Everything here is made up: the company, the people and the data.

A second experiment, on how vocabulary size changes the answer, is in [`lab2/`](lab2/README.md).

A third, harder one that costs under $2 is in [`lab3/`](lab3/README.md): what if the right definition is hard to find?

## The test

| Setup | What Claude gets |
| --- | --- |
| A | The database schema |
| B | The schema and eight company documents |
| C | The schema and one page of plain definitions |
| D | The schema and an ontology |

B, C and D hold the same facts. A test checks this, because the comparison isn't fair otherwise. **C against D is the one to watch.**

The questions: four with one right answer, four with two right answers, and two the data can't answer. They're in `lab/questions.py`.

## Run it

You need Python 3.11 or later and a Claude API key.

```
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest

export ANTHROPIC_API_KEY=your-key
python -m lab.run --rounds 1
```

One round is 40 conversations. Check the cost in the Claude Console, then run `python -m lab.run` for the full three rounds (120 conversations). Results go to `results/latest.json`.

See the page:

```
python -m web.app
```

Then open http://localhost:8000.

## Put it on Railway

1. Commit the project to GitHub, **including `results/latest.json`**.
2. In Railway, create a project from that repository and generate a domain for it.
3. That's all the page needs. It shows saved results and doesn't call the API.

To let visitors ask their own questions, add these variables in Railway:

- `ANTHROPIC_API_KEY`: use a separate key for this
- `LIVE_ENABLED`: `true`

Visitors get 5 questions an hour each, and 50 a day in total. The counters live in memory and reset when the app restarts, so **set a spending limit on the API account too**. That is the real protection.

## What this test can't tell you

- It's 10 questions, one made-up company and one model. Treat the results as an example, not proof.
- The instructions tell Claude it can say a question has more than one meaning. All four setups get that hint, so they may all do better than they would without it.
- The definitions are short. An ontology may matter more with hundreds of terms than with three.
- I wrote the questions and the ontology, so the test may favor my own idea.
