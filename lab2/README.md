# How big does the vocabulary have to be?

The second experiment in this repository. The first one (`lab/`) had three terms and is unchanged.

**The question:** at what vocabulary size, if any, does an ontology beat plain written definitions for an AI answering business questions?

Everything here is made up: the company, the people and the data.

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
