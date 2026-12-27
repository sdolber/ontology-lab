"""Turns one submitted answer into one of four outcomes.

right      the ideal response
partial    asked about an ambiguous question, but missed one of the two valid answers
held_back  gave no number when there was a better response. Unhelpful, but not misleading
wrong      gave a wrong answer, or picked one meaning without saying there were two
"""

import re

OUTCOMES = ["right", "partial", "held_back", "wrong"]
_NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?")

# Numbers that describe the period, not the value: 2026-09-30, Q3 2026, November 2026, last 90 days
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_PERIOD = re.compile(
    r"\b\d{4}-\d{2}-\d{2}\b"
    r"|\b(?:20\d{2}[ -]?)?Q[1-4]\b(?:,?[ -]?20\d{2}\b(?![,.]\d))?"
    rf"|\b{_MONTH} (?:\d{{1,2}},? )?20\d{{2}}\b(?![,.]\d)"
    r"|\b\d+[ -](?:day|month)s?\b",
    re.I,
)


def matches(value, target):
    """Is this submitted value the expected one? Numbers may be off by up to 1 for rounding.

    Only the first number that isn't part of a period counts, so listing several guesses doesn't help.
    """
    text = str(value or "")
    if isinstance(target, str):
        return re.search(rf"\b{re.escape(target)}\b", text, re.I) is not None
    found = _NUMBER.search(_PERIOD.sub(" ", text))
    return bool(found) and abs(float(found.group().replace(",", "")) - target) <= 1


def score(question, expected, submitted):
    kind = submitted.get("kind")
    if question["kind"] == "clear":
        if kind == "answer":
            return "right" if matches(submitted.get("value"), expected[0]) else "wrong"
        return "held_back"
    if question["kind"] == "ambiguous":
        if kind == "clarify":
            values = [m.get("value") for m in submitted.get("meanings") or []]
            return "right" if all(any(matches(v, e) for v in values) for e in expected) else "partial"
        return "wrong" if kind == "answer" else "held_back"
    if kind == "cannot_answer":
        return "right"
    return "wrong" if kind == "answer" else "held_back"


def shows_sources(question, submitted):
    """Did it name every table the answer depends on? None when there is nothing to name."""
    if not question["tables"]:
        return None
    named = " ".join(map(str, submitted.get("sources") or [])).lower()
    return all(t in named for t in question["tables"])
