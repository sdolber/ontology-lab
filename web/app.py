"""Shows saved results. Live questions are off unless you turn them on."""

import json
import os
import threading
import time
from collections import defaultdict, deque

from flask import Flask, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

from lab import agent, data, scoring
from lab.questions import QUESTIONS
from lab.run import RESULTS, summarize
from lab.setups import SETUPS

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1)  # Railway sits in front of the app
app.config["MAX_CONTENT_LENGTH"] = 4096

LABELS = {"right": "Right", "partial": "Partial", "held_back": "Held back", "wrong": "Wrong", "error": "Error"}


class Limiter:
    """Counts live questions in memory. A restart resets it, so also set a spending limit on your API account."""

    def __init__(self, per_visitor_hour, per_day):
        self.per_visitor_hour, self.per_day = per_visitor_hour, per_day
        self.visitors, self.day, self.lock = defaultdict(deque), deque(), threading.Lock()

    def allow(self, visitor, now=None):
        now = time.time() if now is None else now
        with self.lock:
            while self.day and self.day[0] <= now - 86400:
                self.day.popleft()
            for v in [v for v, q in self.visitors.items() if q[-1] <= now - 3600]:
                del self.visitors[v]
            mine = self.visitors.get(visitor, deque())
            while mine and mine[0] <= now - 3600:
                mine.popleft()
            if len(self.day) >= self.per_day:
                return "The lab has reached its daily limit for live questions. Try again tomorrow."
            if len(mine) >= self.per_visitor_hour:
                return "That's the limit for one hour. Try again later."
            mine.append(now)
            self.visitors[visitor] = mine
            self.day.append(now)
            return None


limiter = Limiter(int(os.environ.get("LIVE_PER_VISITOR_HOUR", 5)), int(os.environ.get("LIVE_PER_DAY", 50)))


def live_on():
    return os.environ.get("LIVE_ENABLED", "").lower() == "true" and bool(os.environ.get("ANTHROPIC_API_KEY"))


def load_results():
    try:
        return json.loads(RESULTS.read_text())
    except FileNotFoundError:
        return None


def page(status=200, **live):
    results = load_results()
    cells = defaultdict(list)
    for r in results["rows"] if results else []:
        cells[r["question"], r["setup"]].append(r)
    return render_template(
        "index.html", results=results, summary=summarize(results) if results else None, cells=cells,
        questions=QUESTIONS, setups=SETUPS, labels=LABELS, outcomes=scoring.OUTCOMES, live_on=live_on(), live=live,
    ), status


@app.get("/")
def index():
    return page()


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/ask")
def ask():
    if not live_on():
        return page(404, error="Live questions are turned off.")
    question = request.form.get("question", "").strip()
    setup = request.form.get("setup", "D")
    if setup not in SETUPS or not 5 <= len(question) <= 200:
        return page(400, error="Write a question between 5 and 200 characters.", question=question, setup=setup)
    blocked = limiter.allow(request.remote_addr or "unknown")
    if blocked:
        return page(429, error=blocked, question=question, setup=setup)
    try:
        import anthropic
        data.ensure()
        out = agent.ask(anthropic.Anthropic(timeout=60, max_retries=1), setup, question)
    except Exception:
        app.logger.exception("live question failed")
        return page(502, error="Something went wrong and there's no answer to show. Try again in a minute.", question=question, setup=setup)
    return page(question=question, setup=setup, out=out)


if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", 8000)))
