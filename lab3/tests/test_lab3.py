import json
import random
import re
import sqlite3
from collections import defaultdict
from types import SimpleNamespace as NS

import pytest

pytest.importorskip("anthropic", reason="lab3 needs lab3/requirements.txt")
pytest.importorskip("rdflib", reason="lab3 needs lab3/requirements.txt")

from lab2 import data, render
from lab2.facts import columns, refs
from lab3 import agent, questions, report, run, scoring
from lab3.questions import CHECK, QUESTIONS, expected, value
from lab3.terms import CORE, LOOKALIKES, SIZES, TERMS, meanings, vocabulary

ALL = QUESTIONS + CHECK


@pytest.fixture(scope="session")
def answers():
    data.ensure()
    return {q["id"]: expected(q) for q in ALL}


# --- Definitions -----------------------------------------------------------------------------

def test_sizes_are_nested_and_hold_every_core_term():
    small, large = (vocabulary(n) for n in SIZES)
    assert (len(small), len(large)) == SIZES and large[:len(small)] == small
    assert {t.id for t in CORE} <= {t.id for t in small} and len(CORE) == 24
    assert len({t.id for t in large}) == len({t.name.lower() for t in large}) == SIZES[1]


@pytest.mark.parametrize("size", SIZES)
def test_text_and_ontology_hold_the_same_facts(size):
    terms = vocabulary(size)
    known = meanings(terms)
    assert all(r in known for m in known.values() for f in m.facts for r in refs(f))
    truth = {i: render.normal(m.facts) for i, m in known.items()}
    label = {m.label: i for i, m in known.items()}
    said, two = render.read_text(render.text(terms))
    from_text = {}
    for name, facts in said.items():
        back = set()
        for f in facts:
            spec = run_fields(f)
            back.add((f[0], *(label[v] if t == "ref" else v for t, v in spec)))
        from_text[label[name]] = render.normal(back)
    from_graph, two_graph, _ = render.read_turtle(render.turtle(terms))
    assert from_text == truth
    assert {i: render.normal(f) for i, f in from_graph.items()} == truth
    assert {t.name for t in terms if len(t.meanings) == 2} == two and {t.id for t in terms if len(t.meanings) == 2} == set(two_graph)


def run_fields(f):
    from lab2.facts import fields
    return list(fields(f).values())


def test_definitions_use_real_columns_and_values(answers):
    con = sqlite3.connect(data.DB_PATH)
    tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    real = {f"{t}.{c[1]}" for t in tables for c in con.execute(f"PRAGMA table_info({t})")}
    seen = {}
    for m in meanings(TERMS).values():
        for f in m.facts:
            assert set(columns(f)) <= real, m.id
            if f[0] in ("only", "leave_out", "take_away_rows"):
                t, c = f[1].split(".")
                seen.setdefault(f[1], {r[0] for r in con.execute(f"SELECT DISTINCT {c} FROM {t}")})
                assert set(f[2]) <= seen[f[1]], m.id


def test_every_definition_has_a_use_and_lookalikes_differ():
    uses = {m.id: [f[1] for f in m.facts if f[0] == "used_for"] for m in meanings(TERMS).values()}
    assert all(len(u) == 1 for u in uses.values())
    written = [uses[t.meanings[0].id][0] for t in TERMS if t in CORE or t.name in {x[0] for v in LOOKALIKES.values() for x in v}]
    assert len(written) == len(set(written)) == 24 + 24 * 5
    assert all(len({uses[m.id][0] for m in t.meanings}) == 1 for t in CORE)
    assert set(LOOKALIKES) == {t.id for t in CORE} and all(len(v) == 5 for v in LOOKALIKES.values())


def test_the_long_text_stays_under_the_price_jump():
    # 2.6 characters per token and 3,055 tokens for everything else, both measured in the second lab's pilot
    assert len(render.text(vocabulary(SIZES[1]))) / 2.596 + 3055 < 94_000 < agent.LONG


# --- Questions -------------------------------------------------------------------------------

def test_question_counts():
    assert len(QUESTIONS) == 96 and len(CHECK) == 16
    per = defaultdict(int)
    for q in QUESTIONS:
        per[q["term"]] += 1
    assert per == {t.id: 4 for t in CORE}
    assert len({q["text"] for q in ALL}) == 112 and len({json.dumps(q["sql"]) for q in ALL}) == 112


def test_questions_never_name_the_term_or_hint_at_two_meanings():
    names = {t.id: t.name.lower() for t in CORE}
    for q in ALL:
        said = q["text"].lower()
        assert names[q["term"]] not in said
        assert not re.search(r"\b(finance|support team|two (ways|meanings|definitions)|both|depending|definition)\b", said), q["text"]


def test_answers_are_usable_and_the_tempting_mistake_differs(answers):
    for q in ALL:
        want = answers[q["id"]]
        assert all(low is not None and high >= low > 10 for low, high in want), q["id"]
        assert len(want) == (2 if q["kind"] == "two meanings" else 1)
        if len(want) == 2:
            assert not scoring.matches(want[0][0], want[1], q["unit"]) and not scoring.matches(want[1][0], want[0], q["unit"])
        else:
            assert not scoring.matches(value(q["wrong"]), want[0], q["unit"]), q["id"]


# --- The same answers, worked out from the definitions alone ----------------------------------

MEANING = meanings(TERMS)


def rules(i, swaps=()):
    """[(who says it, fact)] for a definition, following its links. Nothing here knows the questions or their SQL."""
    mine = MEANING[i].facts
    swaps = [(f[2], f[1]) for f in mine if f[0] == "uses_instead"] + list(swaps)  # this one's own swaps first, then whoever uses it
    out = []
    for f in mine:
        if f[0] == "kind_of":
            out += rules(f[1], swaps)
        elif f[0] == "uses":
            target = f[1]
            for old, new in swaps:
                target = new if target == old else target
            out += rules(target, swaps)
    for f in mine:
        if f[0] == "exception":
            dropped = [x for x in out if x[0] == f[2] and x[1][0] in ("only", "leave_out", "any_value", "take_away_rows") and x[1][1] == f[1]]
            assert dropped, (i, f)
            out = [x for x in out if x not in dropped]
    return out + [(i, f) for f in mine if f[0] not in ("kind_of", "uses", "uses_instead", "exception")]


JOINS = {
    "order_lines": "order_lines JOIN orders USING (order_id) JOIN crm_accounts USING (account_id) JOIN products USING (product_id)",
    "orders": "orders JOIN crm_accounts USING (account_id)",
    "shipments": "shipments JOIN orders USING (order_id) JOIN crm_accounts USING (account_id) LEFT JOIN deliveries USING (shipment_id)",
    "crm_accounts": "crm_accounts",
    "billing_customers": "billing_customers JOIN crm_accounts USING (account_id)",
}
_BILL = "invoices JOIN orders USING (order_id) JOIN billing_customers USING (billing_id) JOIN crm_accounts ON crm_accounts.account_id = billing_customers.account_id"
JOINS["invoices"] = _BILL
JOINS["payments"] = f"{_BILL} JOIN payments USING (invoice_id)"
JOINS["refunds"] = f"{JOINS['payments']} JOIN refunds USING (payment_id)"


class World:
    """Every table joined out to its account, as plain dictionaries."""

    def __init__(self):
        self.con = sqlite3.connect(data.DB_PATH)
        self.cache = {}
        self.fx = {(m, c): r for m, c, r in self.con.execute("SELECT month, currency, usd_per_unit FROM fx_rates")}

    def rows(self, table):
        if table not in self.cache:
            names = [f"{t}.{c[1]}" for t in re.findall(r"(?:^|JOIN )(\w+)", JOINS[table]) for c in self.con.execute(f"PRAGMA table_info({t})")]
            self.cache[table] = [dict(zip(names, r)) for r in self.con.execute(f"SELECT {', '.join(names)} FROM {JOINS[table]}")]
        return self.cache[table]


def passes(row, found):
    for _, f in found:
        if f[0] == "only" and row[f[1]] not in f[2] or f[0] == "leave_out" and row[f[1]] in f[2]:
            return False
        if f[0] == "later_than" and not (row[f[1]] and row[f[1]] > row[f[2]]):
            return False
    return True


def work_out(world, i, period, who):
    """A value for one definition. `who` is (column, value) or None."""
    found = rules(i)
    average = [f for _, f in found if f[0] == "average"]
    if average:
        return work_out(world, average[0][1], period, who) / work_out(world, average[0][2], period, who)
    facts = defaultdict(list)
    for _, f in found:
        facts[f[0]].append(f)
    row_rules = [x for x in found if x[1][0] in ("only", "leave_out", "later_than")]

    def keep(row, day):
        return period[0] <= row[day] <= period[1] and (not who or row[who[0]] == who[1]) and passes(row, row_rules)

    def dollars(row, currency, day):
        return world.fx[row[day][:7], row[currency]]

    amount = facts["is_an_amount"] or facts["add_up"]
    if amount and facts["formula"]:  # order lines
        minus_cost = any("unit_cost_usd" in f[1] for f in facts["formula"])
        return sum((r["order_lines.quantity"] * r["order_lines.unit_price"] - r["order_lines.discount"]) * dollars(r, "orders.currency", "orders.ordered_on")
                   - (r["order_lines.quantity"] * r["products.unit_cost_usd"] if minus_cost else 0)
                   for r in world.rows("order_lines") if keep(r, "orders.ordered_on"))
    if amount:
        column = facts["add_up"][0][1]
        day = facts["period"][-1][1]  # the closest definition's own
        convert = {f[1]: f for f in facts["convert"]}

        def total(column, day):
            out = 0
            for r in world.rows(column.split(".")[0]):
                if keep(r, day):
                    less = any(r[f[1]] in f[2] for f in facts["take_away_rows"])
                    rate = dollars(r, convert[column][2], convert[column][3]) if column in convert else 1
                    out += r[column] * rate * (-1 if less else 1)
            return out
        return total(column, day) - sum(total(f[1], f[2]) for f in facts["take_away"])

    thing = facts["is_a_thing"]
    window = facts["within"] + facts["not_within"] + facts["first_in_period"]
    if window:  # accounts or billing customers, by something they did
        key = next(f[1] for f in thing if f[1] in ("crm_accounts.account_id", "billing_customers.billing_id"))
        column = window[0][1]
        days = defaultdict(list)
        for r in world.rows(column.split(".")[0]):
            if passes(r, row_rules):
                days[r[key]].append(r[column])
        own = [x for x in row_rules if x[1][1].split(".")[0] in key]
        out = 0
        for r in world.rows(key.split(".")[0]):
            if who and r[who[0]] != who[1] or not passes(r, [x for x in row_rules if x[1][1].startswith("crm_accounts")] if own or "crm" in key else []):
                continue
            did = days.get(r[key], [])
            if facts["first_in_period"]:
                out += bool(did) and period[0] <= min(did) <= period[1]
            else:
                n, unit = int(window[0][2]), window[0][3]
                since = world.con.execute("SELECT date('2026-12-01', ?)", (f"-{n} {unit}",)).fetchone()[0]
                out += any(d >= since for d in did) == bool(facts["within"])
        return out
    day = facts["period"][-1][1]
    table = {"orders": "orders", "invoices": "invoices", "shipments": "shipments", "crm_accounts": "crm_accounts"}[day.split(".")[0]]
    return sum(keep(r, day) for r in world.rows(table))


@pytest.fixture(scope="session")
def world(answers):
    return World()


@pytest.mark.parametrize("term", [t.id for t in CORE])
def test_reference_sql_matches_the_definitions(world, answers, term):
    t = next(t for t in CORE if t.id == term)
    spec = questions.ASK[term]
    for n, q in enumerate([q for q in ALL if q["term"] == term]):
        sql = q["sql"][0][0]
        who = next((w for w in questions.WHO if w and w in sql), None)
        period = None if len(spec) > 4 else next(p for p, said in questions.WHEN.items() if said in q["text"])
        column, _, wanted = (who or "").replace("a.", "crm_accounts.").partition(" = ")
        for m, sqls in zip(t.meanings, q["sql"]):
            assert work_out(world, m.id, period, (column, wanted.strip("'")) if who else None) == pytest.approx(value(sqls[0]), rel=1e-9), (q["id"], m.id)


# --- Scoring ---------------------------------------------------------------------------------

def said(*values, status="answered"):
    return dict(status=status, values=[dict(label="x", value=v) for v in values], explanation="")


@pytest.mark.parametrize("want, unit, submitted, outcome", [
    ([(100, 100)], "count", said("100"), "right"),
    ([(100, 100)], "count", said("101"), "wrong"),
    ([(100, 105)], "count", said("103"), "right"),
    ([(100, 105)], "count", said("106"), "wrong"),
    ([(28060519.2, 28060519.2)], "usd", said("Q3 2026: $28,060,519"), "right"),
    ([(28060519.2, 28060519.2)], "usd", said("28,200,000"), "wrong"),
    ([(100, 100), (200, 200)], "count", said("200", "100"), "right"),
    ([(100, 100), (200, 200)], "count", said("100"), "wrong"),
    ([(100, 100)], "count", said("100", "200"), "wrong"),
    ([(100, 100)], "count", said("100 or 200"), "wrong"),
    ([(100, 100)], "count", said(), "wrong"),
    ([(100, 100)], "count", said(status="cannot_answer"), "held_back"),
    ([(100, 100)], "count", None, "no_answer"),
])
def test_scoring(want, unit, submitted, outcome):
    assert scoring.score(dict(unit=unit), want, submitted)[0] == outcome


# --- Running, with a stand-in for Claude -----------------------------------------------------

class Fake:
    """Answers from the reference SQL, right as often as `rate(setup, size)` says."""

    def __init__(self, answers, rate=lambda setup, size: 1, prompt=5_000, fail=lambda n: False):
        self.by_text, self.answers, self.rate, self.prompt, self.fail = {q["text"]: q for q in ALL}, answers, rate, prompt, fail
        self.messages, self.requests = self, []

    def create(self, **k):
        self.requests.append(k)
        if self.fail(len(self.requests)):
            raise RuntimeError("no connection")
        tools = {t["name"] for t in k["tools"]}
        setup = 3 if "find_term" in tools else 2 if "search_definitions" in tools else 1
        q = self.by_text[k["messages"][0]["content"]]
        usage = NS(input_tokens=100, output_tokens=800, cache_creation_input_tokens=0, cache_read_input_tokens=self.prompt)
        if len(k["messages"]) == 1:
            name, args = {1: ("run_sql", dict(sql="SELECT 1")), 2: ("search_definitions", dict(query=q["text"])), 3: ("find_term", dict(query=q["text"]))}[setup]
        else:
            good = random.Random(f"{q['id']}{setup}{len(self.requests)}").random() < self.rate(setup, None)
            name, args = "submit_answer", said(*[str(low if good else 7) for low, _ in self.answers[q["id"]]])
        return NS(content=[NS(type="tool_use", id="t", name=name, input=args)], stop_reason="tool_use", usage=usage)


@pytest.fixture
def lab(tmp_path, monkeypatch, answers):
    monkeypatch.setattr(run, "RESULTS", tmp_path)
    monkeypatch.setattr(run, "commit", lambda: "c" * 40)
    monkeypatch.setattr(run, "expected", lambda q: answers[q["id"]])
    monkeypatch.setattr(report, "expected", lambda q: answers[q["id"]])
    return lambda **k: Fake(answers, **k)


def quiet(*_):
    pass


def half(setup, _):
    return 0.6


def test_every_setup_gets_the_same_request_apart_from_definitions_and_tools(lab):
    fake = lab()
    for s in agent.SETUPS:
        agent.ask(fake, s, 1500, QUESTIONS[0]["text"], "medium", lambda n: lambda used: None)
    for k in fake.requests:
        assert (k["model"], k["max_tokens"], k["output_config"]) == ("claude-haiku-5-5", 16_000, dict(effort="medium"))
        assert k["system"][0]["text"].startswith(agent.INSTRUCTIONS) and "M1" not in str(k["system"])
    assert agent.system_prompt(2, 1500) == agent.system_prompt(3, 1500) == agent.system_prompt(3, 100)


def test_price_goes_up_past_100k_tokens():
    assert agent.cost(dict(cache_read_input_tokens=100_000, output_tokens=1000)) == pytest.approx(0.0015)
    assert agent.cost(dict(cache_read_input_tokens=100_001, output_tokens=1000)) == pytest.approx(0.0075, rel=1e-3)


def check_log(effort, right):
    log = run.Log(run.check_path(effort))
    log.start({**run.meta(effort), "commit": "c" * 40})
    for s, n in run.CHECK_COMBOS:
        for k, q in enumerate(CHECK):
            log.add(dict(setup=s, size=n, question=q["id"], round=1, outcome="right" if k < right else "wrong", cost_usd=0.001))


@pytest.mark.parametrize("medium, low, effort, more", [
    (7, None, "medium", False), (13, None, "medium", False),      # 44% and 81%
    (6, None, None, False),                                        # 38%: too hard, stop
    (14, None, None, True), (14, 10, "low", False), (14, 14, None, False), (14, 6, None, False), (None, None, None, True)])
def test_check_decides_by_the_rule(lab, medium, low, effort, more):
    for e, n in (("medium", medium), ("low", low)):
        if n is not None:
            check_log(e, n)
    got = run.decide()
    assert (got[0], got[2]) == (effort, more)


def test_check_lowers_effort_once_and_never_runs_the_ontology(lab):
    fake = lab()
    assert run.check(fake, quiet) is None
    assert {k["output_config"]["effort"] for k in fake.requests} == {"medium", "low"}
    assert not any(t["name"] == "find_term" for k in fake.requests for t in k["tools"])
    with pytest.raises(run.Stop, match="good enough"):
        run.main_run(fake, out=quiet)


def test_check_stays_under_its_limit_across_restarts(lab):
    fake = lab(prompt=150_000)
    for _ in range(3):
        with pytest.raises(run.Stop, match="limit"):
            run.check(fake, quiet)
        run.restart()
    assert 0.1 < run.check_spent() <= run.CHECK_CAP


def test_full_rehearsal_and_report(lab, tmp_path):
    check_log("medium", 10)
    log = run.main_run(lab(rate=lambda s, n: {1: 0.55, 2: 0.5, 3: 0.95}[s]), out=quiet)
    assert log.count == 576 and log.spent() < run.MAIN_CAP
    got = report.write(quiet)
    assert got["complete_questions"] == 96 and got["ended"] and got["verdict"].startswith("The ontology wins at 100 and 1,500")
    assert len(got["comparisons"]) == 4 and sum(c["decides"] for c in got["comparisons"]) == 2
    assert (tmp_path / "chart.png").stat().st_size > 10_000 and json.loads((tmp_path / "results.json").read_text())["commit"] == "c" * 40


def test_cap_ends_the_run_for_good_and_leaves_a_balanced_sample(lab):
    check_log("medium", 10)
    fake = lab(rate=half)
    log = run.main_run(fake, cap=0.5, out=quiet)
    done = run.finished(log, run.MAIN_COMBOS, QUESTIONS)
    assert log.spent() <= 0.5 and 0 < len(done) < 96
    assert [q["id"] for q in done] == [q["id"] for q in QUESTIONS[:len(done)]]
    with pytest.raises(run.Stop, match="topped up"):
        run.main_run(fake, out=quiet)
    got = report.write(quiet)
    assert got["stopped_by_cap"] and {r["question"] for r in got["rows"]} == {q["id"] for q in done}
    assert len(got["rows"]) == 6 * len(done)
    if len(done) < run.ENOUGH:
        assert "no verdict" in got["verdict"] and not any("verdict" in c for c in got["comparisons"])


@pytest.mark.parametrize("cap", [0, -1, 1.71])
def test_cap_cannot_go_over_the_limit(lab, cap):
    with pytest.raises(run.Stop, match="cap"):
        run.main_run(lab(), cap=cap, out=quiet)


def test_errors_are_not_scored_and_the_run_resumes(lab):
    check_log("medium", 10)
    with pytest.raises(run.Stop, match="first conversation failed"):
        run.main_run(lab(fail=lambda n: True), out=quiet)
    log = run.main_run(lab(fail=lambda n: n > 200), out=quiet)
    so_far = log.count
    assert 0 < so_far < 576 and not run.is_closed(log)
    assert "hasn't ended" in report.write(quiet)["verdict"]
    log = run.main_run(lab(rate=half), out=quiet)
    assert log.count == 576 and len([r for r in log.rows if r["outcome"] in scoring.OUTCOMES]) == 576


def test_changed_code_stops_the_run(lab, monkeypatch):
    check_log("medium", 10)
    monkeypatch.setattr(run, "fingerprint", lambda: {"lab3/terms.py": "different"})
    with pytest.raises(run.Stop, match="lab3/terms.py"):
        run.main_run(lab(), out=quiet)


def test_fingerprint_covers_what_matters():
    names = set(run.fingerprint())
    assert {"lab3/README.md", "lab3/terms.py", "lab3/questions.py", "lab2/library.py", "lab2/setups.py", "lab2/schema.sql"} <= names
    assert not any("results" in n or n.endswith((".db", ".pyc")) for n in names)


# --- The decision rule -----------------------------------------------------------------------

def made_up(right, questions=QUESTIONS):
    """Rows where right[setup] says which questions, by position, each setup gets right."""
    return [dict(setup=s, size=n, question=q["id"], kind=q["kind"], round=1, outcome="right" if right[s](k) else "wrong", note="",
                 usage=dict(input_tokens=1), cost_usd=0.001, seconds=1, steps=1) for n in SIZES for s in agent.SETUPS for k, q in enumerate(questions)]


def decided(rows, ended=True):
    a = report.analyze(rows, ended)
    return a, [c.get("verdict") for c in a["comparisons"] if c["decides"]]


def test_rule():
    a, v = decided(made_up({1: lambda k: k % 2, 2: lambda k: 0, 3: lambda k: k % 10 > 0}))
    assert v == ["win", "win"] and all(c["text"] == 1 for c in a["comparisons"] if c["decides"])
    assert decided(made_up({1: lambda k: k % 2, 2: lambda k: 0, 3: lambda k: k % 2 or k < 16}))[1] == ["no win"] * 2   # 8.3 points
    assert decided(made_up({1: lambda k: k % 10 > 0, 2: lambda k: 0, 3: lambda k: k % 2}))[1] == ["no win"] * 2         # the ontology loses
    few = made_up({1: lambda k: 0, 2: lambda k: 0, 3: lambda k: 1}, QUESTIONS[:59])
    assert decided(few)[1] == [None] * 2 and "no verdict" in report.analyze(few, True)["verdict"]
    assert decided(made_up({1: lambda k: 0, 2: lambda k: 0, 3: lambda k: 1}, QUESTIONS[:60]))[1] == ["win"] * 2


def test_interval_resamples_whole_terms():
    """Four questions that always move together are one piece of evidence, so the interval must be wider than by question."""
    lucky = {t.id for t in CORE[:12]}
    gaps = {q["id"]: 100.0 * (q["term"] in lucky) for q in QUESTIONS}
    (a, b), (c, d) = report.interval(gaps, report.TERM), report.interval(gaps)
    assert b - a > 1.7 * (d - c)
