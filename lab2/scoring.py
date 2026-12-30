"""Scores one submitted answer, by code.

right      every expected value is there, and nothing else. For a term with two meanings, that means both values
wrong      gave an answer that isn't right, including only one of two meanings. This is the main measure
held_back  said it couldn't answer. Every question here can be answered, so this is unhelpful but not misleading
no_answer  ran out of steps, or never submitted anything
"""

import re

OUTCOMES = ["right", "wrong", "held_back", "no_answer"]
_NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
_PERIOD = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\bQ[1-4](?:[ ,-]+20\d{2})?\b|\bH[12](?:[ ,-]+20\d{2})?\b|\b\d+[ -](?:day|month)s?\b", re.I)


def matches(value, target, unit):
    """Counts must be exact. Money may be off by 0.1% and percentages by 0.15 points, for rounding."""
    found = _NUMBER.findall(_PERIOD.sub(" ", str(value or "")))
    if len(found) != 1:  # one value per entry, so a list of guesses doesn't count
        return False
    gap = abs(float(found[0].replace(",", "")) - target)
    allowed = {"count": 0.5, "usd": max(1.0, abs(target) * 0.001), "percent": 0.15}[unit]
    return gap <= allowed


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
