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
