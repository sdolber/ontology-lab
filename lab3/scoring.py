"""Scores one submitted answer, by code. The outcomes mean the same as in the second lab.

right      every expected value is there, and nothing else. For a term with two meanings, that means both
wrong      gave an answer that isn't right, including only one of two meanings
held_back  said it couldn't answer, though every question can be
no_answer  ran out of steps, or never submitted anything
"""

from lab2.scoring import _NUMBER, _PERIOD, OUTCOMES

__all__ = ["OUTCOMES", "matches", "score"]


def matches(value, target, unit):
    """`target` is (lowest, highest). Counts must be exact; money may be off by 0.1%, for rounding."""
    found = _NUMBER.findall(_PERIOD.sub(" ", str(value or "")))
    if len(found) != 1:  # one value per entry, so a list of guesses doesn't count
        return False
    low, high = target
    slack = 0.5 if unit == "count" else max(1.0, abs(high) * 0.001)
    return low - slack <= float(found[0].replace(",", "")) <= high + slack


def score(question, expected, submitted):
    """(outcome, note). The note says how a wrong answer went wrong."""
    if submitted is None:
        return "no_answer", ""
    if submitted.get("status") == "cannot_answer":
        return "held_back", ""
    values = submitted.get("values")
    values = [v.get("value") if isinstance(v, dict) else v for v in values] if isinstance(values, list) else []
    hit = [any(matches(v, e, question["unit"]) for v in values) for e in expected]
    stray = [v for v in values if not any(matches(v, e, question["unit"]) for e in expected)]
    if all(hit) and not stray:
        return "right", ""
    if len(expected) == 2 and sum(hit) == 1 and not stray:
        return "wrong", "one meaning only"
    if all(hit):
        return "wrong", "right value among others"
    return "wrong", "wrong value" if values else "no value given"
