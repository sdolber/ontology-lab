import json
import sqlite3
from types import SimpleNamespace as NS

import pytest

from lab import agent, data, run, scoring, setups
from lab.questions import QUESTIONS, expected
from web import app as web

Q = {q["id"]: q for q in QUESTIONS}


@pytest.fixture(scope="module", autouse=True)
def db():
    data.ensure()


def test_headline_numbers():
    assert expected(Q[5]) == [48210, 31874]
    assert expected(Q[3]) == [31874]


def test_ambiguous_questions_really_have_two_answers():
    for q in QUESTIONS:
        if q["kind"] == "ambiguous":
            a, b = expected(q)
            assert a != b


def test_same_data_every_time(tmp_path):
    other = data.build(tmp_path / "again.db")
    for q in QUESTIONS:
        for sql in q["sql"]:
            assert data.query(sql) == data.query(sql, path=other)


@pytest.mark.parametrize("sql", [
    "DELETE FROM crm_accounts", "DROP TABLE crm_accounts", "UPDATE crm_accounts SET name='x'",
    "PRAGMA query_only=0", "ATTACH DATABASE '/tmp/x.db' AS x", "CREATE TABLE t(a)",
    "SELECT 1; SELECT 2", "", "SELECT load_extension('x')",
])
def test_database_is_read_only(sql):
    with pytest.raises((sqlite3.Error, sqlite3.Warning)):
        data.query(sql)


def test_runaway_query_is_stopped():
    with pytest.raises(sqlite3.OperationalError):
        data.query("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM n) SELECT COUNT(*) FROM n")


def test_b_c_and_d_hold_the_same_facts():
    """The comparison is only fair if no setup is told something the others aren't."""
    facts = ["last 12 months", "last 90 days", "last_login_at", "created_at", "issued_at", "paid_at", "refunded_at",
             "first paid invoice", "company-wide default|companydefault", "status", "not maintained|nobody maintains",
             "have never been billed", "no crm account"]
    for key in "BCD":
        context = setups.system_prompt(key).split("</schema>")[1].lower()
        for fact in facts:
            assert any(f in context for f in fact.split("|")), f"setup {key} is missing: {fact}"


def test_ontology_parses():
    rdflib = pytest.importorskip("rdflib")
    assert len(rdflib.Graph().parse(setups.CONTEXT / "ontology.ttl", format="turtle")) > 50


@pytest.mark.parametrize("qid, submitted, outcome", [
    (3, dict(kind="answer", value="31,874"), "right"),
    (3, dict(kind="answer", value="48210"), "wrong"),
    (3, dict(kind="answer"), "wrong"),
    (3, dict(kind="cannot_answer"), "held_back"),
    (4, dict(kind="answer", value="$28,060,519"), "right"),
    (5, dict(kind="answer", value="48210"), "wrong"),
    (5, dict(kind="clarify", meanings=[dict(value="48,210"), dict(value="31,874")]), "right"),
    (5, dict(kind="clarify", meanings=[dict(value="55749"), dict(value="31874")]), "partial"),
    (5, dict(kind="clarify"), "partial"),
    (7, dict(kind="clarify", meanings=[dict(value="West"), dict(value="South (10,480)")]), "right"),
    (9, dict(kind="cannot_answer"), "right"),
    (9, dict(kind="answer", value="4.2"), "wrong"),
])
def test_scoring(qid, submitted, outcome):
    assert scoring.score(Q[qid], expected(Q[qid]), submitted) == outcome


@pytest.mark.parametrize("value, target, same", [
    ("Q3: 28,060,519", 28060519, True),
    ("Q3 2026: $28,060,519", 28060519, True),
    ("2026-Q3 revenue was 28060519.00", 28060519, True),
    ("2026-07-01 to 2026-09-30: 28,060,519", 28060519, True),
    ("November 2026: 1,234", 1234, True),
    ("Paid in the last 90 days: 31,874", 31874, True),
    ("31,874 (last 90 days)", 31874, True),
    ("2026", 2026, True),
    ("Q3 2026", 2026, False),
    ("Q3: 2,026", 2026, True),
    ("48,210 or 31,874", 31874, False),  # no credit for listing guesses
    ("Q3 2026: 27,000,000", 28060519, False),
])
def test_number_matching(value, target, same):
    assert scoring.matches(value, target) is same


class FakeClient:
    """Stands in for the API: looks at the schema once, then answers every question the same way."""

    def __init__(self, submitted):
        self.submitted, self.messages = submitted, self

    def create(self, messages, **_):
        if len(messages) == 1:
            block = NS(type="tool_use", id="1", name="run_sql", input={"sql": "SELECT COUNT(*) FROM crm_accounts"})
        else:
            assert "60000" in messages[-1]["content"][0]["content"]
            block = NS(type="tool_use", id="2", name="submit_answer", input=self.submitted)
        return NS(content=[block], stop_reason="tool_use", usage=NS(input_tokens=10, output_tokens=5))


def fake_results():
    client = FakeClient(dict(kind="clarify", explanation="<b>Two</b> teams.", sources=["crm_accounts", "billing_invoices"],
                             meanings=[dict(meaning="Sales", value="48,210"), dict(meaning="Finance", value="31,874")]))
    return run.run(client, rounds=2, log=lambda *_: None)


def test_full_run_and_page(tmp_path, monkeypatch):
    results = fake_results()
    assert len(results["rows"]) == 80
    assert run.summarize(results)["A"]["right"] == 2  # question 5, twice
    path = tmp_path / "latest.json"
    path.write_text(json.dumps(results))
    monkeypatch.setattr(web, "RESULTS", path)
    html = web.app.test_client().get("/").get_data(as_text=True)
    assert "right of 20" in html and "&lt;b&gt;Two" in html and "<b>Two" not in html


def test_bad_key_stops_after_one_call():
    class Broken:
        calls = 0

        @property
        def messages(self):
            Broken.calls += 1
            raise PermissionError("bad key")

    with pytest.raises(RuntimeError):
        run.run(Broken(), rounds=1, log=lambda *_: None)
    assert Broken.calls == 1


def test_live_questions_are_off_by_default(monkeypatch, tmp_path):
    monkeypatch.delenv("LIVE_ENABLED", raising=False)
    monkeypatch.setattr(web, "RESULTS", tmp_path / "none.json")
    client = web.app.test_client()
    assert "No results yet" in client.get("/").get_data(as_text=True)
    assert client.post("/ask", data=dict(question="How many?", setup="D")).status_code == 404


def test_limits():
    lim = web.Limiter(per_visitor_hour=2, per_day=3)
    assert lim.allow("a", 0) is None and lim.allow("a", 1) is None
    assert lim.allow("a", 2) and lim.allow("b", 3) is None
    assert "daily" in lim.allow("c", 4)
    assert lim.allow("a", 90000) is None
