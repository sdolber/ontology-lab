import ast
import json
import re
import sqlite3
from types import SimpleNamespace as NS

import pytest

pytest.importorskip("sqlglot", reason="lab2 needs lab2/requirements.txt")
pytest.importorskip("rdflib", reason="lab2 needs lab2/requirements.txt")

from lab2 import agent, data, render, report, run, scoring, setups
from lab2.facts import KINDS, columns, fields, refs
from lab2.questions import PILOT, QUESTIONS, expected
from lab2.terms import CORE, SIZES, TERMS, meanings, vocabulary

ALL = QUESTIONS + PILOT
Q = {q["id"]: q for q in ALL}


@pytest.fixture(scope="module")
def answers():
    data.ensure()
    return {q["id"]: expected(q) for q in ALL}


# --- Data ------------------------------------------------------------------------------------

def test_same_data_every_time(tmp_path, answers):
    other = data.build(tmp_path / "again.db")
    for q in ALL:
        assert [data.query(s, path=other)[1][0][0] for s in q["sql"]] == answers[q["id"]]


@pytest.mark.parametrize("table, day", [
    ("orders", "ordered_on"), ("invoices", "issued_on"), ("payments", "paid_on"), ("refunds", "refunded_on"), ("shipments", "shipped_on"),
    ("deliveries", "delivered_on"), ("returns", "returned_on"), ("tickets", "opened_on"), ("crm_accounts", "created_on")])
def test_no_month_drops_off(answers, table, day):
    """The first lab's invoices fell by two thirds in the last month."""
    months = [r[1] for r in data.query(f"SELECT substr({day},1,7), COUNT(*) FROM {table} WHERE {day} >= '2026-01-01' GROUP BY 1")[1]]
    assert len(months) == 11
    assert all(b > 0.75 * a for a, b in zip(months, months[1:]))
    assert months[-1] > 0.85 * sum(months[-4:-1]) / 3


def test_nothing_is_blank_and_nothing_is_orphaned(answers):
    con = sqlite3.connect(f"file:{data.DB_PATH}?mode=ro", uri=True)
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    for (table,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        for col in con.execute(f"PRAGMA table_info({table})").fetchall():
            assert con.execute(f"SELECT COUNT(*) FROM {table} WHERE {col[1]} IS NULL OR {col[1]} = ''").fetchone()[0] == 0, (table, col[1])
    con.close()


def test_cutoff_days_dont_matter(answers):
    """'In the last 90 days' gives the same count whether or not the first day is included."""
    for qid in ("T1", "T2", "T3", "P7"):
        for sql, right in zip(Q[qid]["sql"], answers[qid]):
            assert data.query(re.sub(r">= (date\()", r"> \1", sql))[1][0][0] == right


@pytest.mark.parametrize("sql", ["DELETE FROM orders", "DROP TABLE orders", "PRAGMA user_version", "SELECT 1; SELECT 2", "", "ATTACH 'x' AS x"])
def test_database_is_read_only(answers, sql):
    with pytest.raises((sqlite3.Error, sqlite3.Warning)):
        data.query(sql)


# --- Fairness: both formats hold the same facts ------------------------------------------------

@pytest.mark.parametrize("size", SIZES)
def test_text_and_ontology_hold_the_same_facts(size):
    terms = vocabulary(size)
    source = {i: render.normal(m.facts) for i, m in meanings(terms).items()}
    ids = {label: i for i, label in render.labels_for(terms).items()}
    text, two_text = render.read_text(render.text(terms))
    text = {ids[label]: render.normal({(f[0], *(ids[v] if t == "ref" else v for v, t in zip(f[1:], KINDS[f[0]][1].values()))) for f in facts})
            for label, facts in text.items()}
    onto, two_onto, names = render.read_turtle(render.turtle(terms))
    assert text == source == onto
    assert {names[i] for i in two_onto} == two_text == {t.name for t in terms if len(t.meanings) == 2}


@pytest.mark.parametrize("size", SIZES)
def test_tools_return_what_the_full_text_says(size):
    """Every definition can be reached through each setup's tools, unchanged."""
    lib = setups.library(size)
    whole = render.text(vocabulary(size))
    for t in vocabulary(size):
        assert lib.search_definitions(t.name).startswith(lib.text[t.id]) and lib.text[t.id] in whole
        assert lib.find_term(t.name).startswith(f"ex:{t.id} ")
        assert render.term_turtle(t) in lib.read_terms([t.id])


def test_sizes_are_nested_and_self_contained():
    assert [len(vocabulary(n)) for n in SIZES] == [10, 100, 500]
    assert len({t.name.lower() for t in TERMS}) == 500
    for size in SIZES:
        known = meanings(vocabulary(size))
        assert vocabulary(size) == TERMS[:size]
        assert all(r in known for m in known.values() for f in m.facts for r in refs(f))


def test_every_term_uses_real_columns_and_values(answers):
    con = sqlite3.connect(":memory:")
    con.executescript(data.SCHEMA.read_text())
    real = {f"{t}.{c[1]}" for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            for c in con.execute(f"PRAGMA table_info({t})")}
    used = {}
    for m in meanings(TERMS).values():
        for f in m.facts:
            assert set(columns(f)) <= real, m.label
            for expr in (v for t, v in fields(f).values() if t == "txt"):
                assert set(re.findall(r"`(\w+\.\w+)`", expr)) <= real
            if f[0] in ("only", "leave_out", "take_away_rows"):
                used.setdefault(f[1], set()).update(f[2])
    for col, values in used.items():
        table, name = col.split(".")
        assert values <= {r[0] for r in data.query(f"SELECT DISTINCT {name} FROM {table}")[1]}, col


def test_no_two_terms_are_the_same_thing():
    """Extra terms differ in substance, not only in name."""
    seen = {}
    for m in meanings(TERMS).values():
        body = frozenset(f for f in render.normal(m.facts) if f[0] != "owner")
        assert body not in seen, (m.label, seen.get(body))
        seen[body] = m.label


def test_nobody_is_told_that_questions_can_have_two_meanings():
    said = setups.INSTRUCTIONS + json.dumps(setups.TOOLS)
    for hint in ("ambig", "more than one", "two mean", "several mean", "each meaning", "valid meaning", "clarif", "both"):
        assert hint not in said.lower()


def test_setups_differ_only_in_definitions_and_tools():
    base = setups.system_prompt(2, 10)
    for s in setups.SETUPS:
        for size in SIZES:
            assert setups.system_prompt(s, size).startswith(base)
            assert (setups.system_prompt(s, size) == base) == (s != 1)
        assert setups.SUBMIT in setups.TOOLS[s]


# --- Questions ---------------------------------------------------------------------------------

def test_the_question_set():
    kinds = [q["kind"] for q in QUESTIONS]
    assert {k: kinds.count(k) for k in kinds} == {"depends": 10, "inherits": 10, "two meanings": 10, "trap": 10}
    assert len(PILOT) == 12 and len({q["text"] for q in ALL}) == len({q["id"] for q in ALL}) == 52
    for q in ALL:
        assert len(q["sql"]) == (2 if q["kind"] == "two meanings" else 1)


def test_questions_only_need_the_core_terms():
    core = set(meanings(CORE))
    assert all(set(q["terms"]) <= core for q in ALL)


def test_no_extra_term_is_named_in_a_question():
    """So a bigger vocabulary never changes what a question asks for."""
    core = {t.name.lower() for t in CORE}
    for q in ALL:
        text = q["text"].lower()
        for t in TERMS:
            if t.name.lower() not in core:
                assert not re.search(rf"\b{re.escape(t.name.lower())}s?\b", text), (q["id"], t.name)


def test_tempting_mistakes_score_as_wrong(answers):
    for q in ALL:
        wrong = data.query(q["wrong"])[1][0][0]
        submitted = dict(status="answered", values=[dict(label="x", value=str(wrong))])
        assert scoring.score(q, answers[q["id"]], submitted)[0] == "wrong", q["id"]
        right = dict(status="answered", values=[dict(label="x", value=f"{v:,.1f}") for v in answers[q["id"]]])
        assert scoring.score(q, answers[q["id"]], right)[0] == "right", q["id"]


def test_reference_answers_a_second_way(answers):
    """Works out the core numbers in plain Python, row by row, instead of in SQL."""
    con = sqlite3.connect(f"file:{data.DB_PATH}?mode=ro", uri=True)

    def table(name):
        cur = con.execute(f"SELECT * FROM {name}")
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur]
    acc = {a["account_id"]: a for a in table("crm_accounts")}
    order = {o["order_id"]: o for o in table("orders")}
    cost = {p["product_id"]: p["unit_cost_usd"] for p in table("products")}
    rate = {(r["currency"], r["month"]): r["usd_per_unit"] for r in table("fx_rates")}
    inv = {i["invoice_id"]: i for i in table("invoices")}
    pay = {p["payment_id"]: p for p in table("payments")}
    q3 = lambda day: "2026-07-01" <= day <= "2026-09-30"
    kind = lambda o: acc[o["account_id"]]["account_type"]
    live = {i for i, o in order.items() if o["status"] not in ("draft", "cancelled")}
    valid = {i for i in live if kind(order[i]) == "customer"}
    whole = {i for i in live if kind(order[i]) in ("customer", "partner") and order[i]["channel"] == "wholesale"}
    net = profit = wsales = 0
    for l in table("order_lines"):
        o = order[l["order_id"]]
        if not q3(o["ordered_on"]):
            continue
        usd = (l["quantity"] * l["unit_price"] - l["discount"]) * rate[o["currency"], o["ordered_on"][:7]]
        if l["order_id"] in valid and l["line_type"] in ("goods", "sample"):
            net += usd
            profit += usd - l["quantity"] * cost[l["product_id"]]
        if l["order_id"] in whole and l["line_type"] != "gift_card":
            wsales += usd
    near = lambda a, b: a == pytest.approx(b, rel=1e-9)
    assert near(net, answers["D1"][0]) and near(profit, answers["D2"][0]) and near(wsales, answers["I2"][0])
    assert sum(q3(order[i]["ordered_on"]) for i in whole) == answers["I1"][0]
    billed = sales = 0
    for i in inv.values():
        if q3(i["issued_on"]) and i["kind"] != "proforma":
            usd = i["amount"] * rate[i["currency"], i["issued_on"][:7]]
            billed += -usd if i["kind"] == "credit_note" else usd
            sales += usd if i["kind"] == "standard" else 0
    cash = sum(p["amount"] * rate[inv[p["invoice_id"]]["currency"], p["paid_on"][:7]] for p in pay.values() if q3(p["paid_on"]))
    cash -= sum(r["amount"] * rate[inv[pay[r["payment_id"]]["invoice_id"]]["currency"], r["refunded_on"][:7]]
                for r in table("refunds") if q3(r["refunded_on"]))
    assert near(billed, answers["X1"][0]) and near(sales, answers["T4"][0]) and near(cash, answers["T4"][1])
    assert len({order[i]["account_id"] for i in valid if order[i]["ordered_on"] >= "2025-12-01"}) == answers["T1"][0]
    assert len({inv[p["invoice_id"]]["billing_id"] for p in pay.values() if p["paid_on"] >= "2026-09-02"}) == answers["T1"][1]
    first = {}
    for p in pay.values():
        b = inv[p["invoice_id"]]["billing_id"]
        first[b] = min(first.get(b, "9"), p["paid_on"])
    assert [sum(a["account_type"] == "customer" and q3(a["created_on"]) for a in acc.values()), sum(map(q3, first.values()))] == answers["T8"]
    con.close()


# --- Checker -------------------------------------------------------------------------------------

@pytest.mark.parametrize("size", SIZES)
def test_checker_accepts_the_reference_queries(size):
    for q in ALL:
        for n, sql in enumerate(q["sql"]):
            terms = [q["terms"][n]] if q["kind"] == "two meanings" else q["terms"]
            assert setups.checker(size).check(sql, terms) == [], q["id"]


def test_checker_catches_most_tempting_mistakes():
    """It isn't perfect. These two get past it, which is fine: it reads queries, not minds."""
    missed = {q["id"] for q in ALL if q["kind"] != "two meanings" and not setups.checker(500).check(q["wrong"], q["terms"])}
    assert missed == {"D6", "X7"}


def test_checker_general_rules_and_bad_input():
    c = setups.checker(10)
    assert "currencies" in " ".join(c.check("SELECT SUM(amount) FROM invoices", []))
    assert "is_active" in " ".join(c.check("SELECT COUNT(*) FROM crm_accounts WHERE account_type='customer' AND is_active=1", ["ex:customer_account"]))
    assert "not in the ontology" in " ".join(c.check("SELECT 1", ["ex:nonsense"]))
    assert "could not be read" in " ".join(c.check("SELECT FROM WHERE (", []))
    assert "hasMeaning" in " ".join(c.check("SELECT 1", ["ex:active_customer"]))


def _imports(name, seen):
    tree = ast.parse((data.ROOT / f"{name}.py").read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level:
            for m in [node.module] if node.module else [a.name for a in node.names]:
                if m not in seen:
                    seen.add(m)
                    _imports(m, seen)
    return seen


def test_checker_and_tools_never_see_questions():
    for name in ("checker", "library", "setups", "agent"):
        assert not {"questions", "scoring"} & _imports(name, set()), name
    source = (data.ROOT / "checker.py").read_text()
    assert not [q["id"] for q in ALL if q["text"] in source]
    assert "terms" not in _imports("checker", set()) - _imports("render", set())


# --- Scoring -------------------------------------------------------------------------------------

@pytest.mark.parametrize("qid, status, values, outcome", [
    ("T1", "answered", ["4,316", "4018"], "right"),
    ("T1", "answered", ["4316"], "wrong"),
    ("T1", "answered", ["4316", "4018", "5000"], "wrong"),
    ("T1", "answered", ["4316 or 4018"], "wrong"),
    ("I1", "answered", ["1,311 orders"], "right"),
    ("I1", "answered", ["1312"], "wrong"),
    ("I1", "answered", ["1311", "898"], "wrong"),
    ("I1", "answered", [], "wrong"),
    ("I1", "cannot_answer", [], "held_back"),
    ("D4", "answered", ["35.4%"], "right"),
    ("D4", "answered", ["0.354"], "wrong"),
    ("X1", "answered", ["Q3 2026: $16,422,277"], "right"),
])
def test_scoring(answers, qid, status, values, outcome):
    submitted = dict(status=status, values=[dict(label="x", value=v) for v in values])
    assert scoring.score(Q[qid], answers[qid], submitted)[0] == outcome


def test_no_submission_is_not_a_wrong_answer(answers):
    assert scoring.score(Q["I1"], answers["I1"], None)[0] == "no_answer"


# --- Running, with a stand-in for Claude -----------------------------------------------------------

class Fake:
    """Answers right for some setups and wrong for others. Never touches the network."""

    def __init__(self, answers, right=lambda setup, size, qid: True, fail_after=None, loop=False):
        self.by_text = {q["text"]: (q, answers[q["id"]]) for q in ALL}
        self.right, self.fail_after, self.loop, self.calls, self.requests, self.messages = right, fail_after, loop, 0, [], self

    def create(self, **kw):
        self.calls += 1
        self.requests.append(kw)
        if self.fail_after is not None and self.calls > self.fail_after:
            raise ConnectionError("gone")
        usage = NS(input_tokens=100, output_tokens=1000, cache_creation_input_tokens=2000, cache_read_input_tokens=5000)
        if self.loop:
            block = NS(type="tool_use", id="1", name="run_sql", input={"sql": "SELECT 1", "terms": []})
        else:
            q, right = self.by_text[kw["messages"][0]["content"]]
            names = [t["name"] for t in kw["tools"]]
            setup = 1 if "<definitions>" in kw["system"][0]["text"] else 2 if "search_definitions" in names else \
                4 if "terms" in next(t for t in kw["tools"] if t["name"] == "run_sql")["input_schema"]["properties"] else 3
            good = self.right(setup, None, q["id"])
            block = NS(type="tool_use", id="1", name="submit_answer", input=dict(
                status="answered", explanation="", values=[dict(label="v", value=str(v if good else v * 3)) for v in right]))
        return NS(content=[block], stop_reason="tool_use", usage=usage)


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "RESULTS", tmp_path)
    return tmp_path


def quiet(*_):
    pass


def test_run_sizes():
    assert len(run.plan("pilot")) == 96 and len(run.plan("full")) == 1440
    assert len({(s, n, q["id"], r) for s, n, q, r in run.plan("full")}) == 1440


def test_full_run_stops_at_the_cap_and_resumes(folder, answers):
    fake = Fake(answers, right=lambda s, n, q: s != 2 or q.startswith("D"))
    log = run.run("full", fake, cap=5.0, out=quiet)
    done = len(log.finished())
    assert 0 < done < 1440 and log.spent() <= 5.0
    with (folder / "full.jsonl").open("a") as f:
        f.write('{"setup": 1, "si')  # the machine died mid-write
    log = run.run("full", fake, cap=1000, out=quiet)
    assert run.is_complete("full", log) and len(log.finished()) == 1440
    assert log.spent() == pytest.approx(1440 * 0.0157, rel=0.01)
    calls = fake.calls
    run.run("full", fake, cap=1000, out=quiet)
    assert fake.calls == calls  # nothing left to do

    a = report.analyze(list(log.finished().values()), True)
    assert {(c["size"], c["ontology"], c["text"]) for c in a["comparisons"]} == {(n, o, t) for n in SIZES for o in (3, 4) for t in (1, 2)}
    assert all(c["verdict"] == "no win" and c["text"] == 1 for c in a["comparisons"] if c["decides"])
    assert all(c["right_difference"] == 75 for c in a["comparisons"] if c["text"] == 2)
    (folder / "freeze.json").write_text(json.dumps(dict(commit="abc1234567", files={}, settings=run.settings(agent.MODEL))))
    result = report.write(out=quiet)
    assert result["complete"] and result["frozen_commit"] == "abc1234567" and len(result["rows"]) == 1440
    assert (folder / "chart.png").stat().st_size > 10_000


def test_errors_are_not_scored_and_are_tried_again(folder, answers):
    log = run.run("pilot", Fake(answers, fail_after=20), cap=100, out=quiet)
    assert any(r["outcome"] == "error" for r in log.rows) and not run.is_complete("pilot", log)
    log = run.run("pilot", Fake(answers), cap=100, out=quiet)
    assert run.is_complete("pilot", log) and len(log.finished()) == 96
    e = run.estimate(log)
    assert e["total"] == pytest.approx(1440 * 0.0157, rel=0.01)


def test_changed_code_cant_continue_a_run(folder, answers, monkeypatch):
    run.run("pilot", Fake(answers), cap=100, out=quiet)
    monkeypatch.setattr(agent, "EFFORT", "high")
    with pytest.raises(run.Stop, match="can't be continued"):
        run.run("pilot", Fake(answers), cap=100, out=quiet)


def test_full_run_needs_a_cap_and_a_freeze(folder, capsys):
    with pytest.raises(SystemExit):
        run.main(["full"])
    assert "--cap" in capsys.readouterr().err
    with pytest.raises(SystemExit, match="frozen"):
        run.main(["full", "--cap", "10"])
    (folder / "freeze.json").write_text(json.dumps(dict(commit="abc1234567", files={"terms.py": "old"}, settings={})))
    with pytest.raises(run.Stop, match="changed after the freeze"):
        run.check_frozen()


def test_every_setup_gets_the_same_step_limit_and_settings(answers):
    asked = []
    for s in setups.SETUPS:
        fake = Fake(answers, loop=True)
        out = agent.ask(fake, s, 10, Q["D1"]["text"])
        assert out["steps"] == fake.calls == agent.MAX_STEPS and out["submitted"] is None
        asked.append({k: v for k, v in fake.requests[0].items() if k not in ("system", "tools", "messages")})
    assert all(a == asked[0] for a in asked)


def test_every_tool_works_and_bad_input_is_survived():
    for s, tools in setups.TOOLS.items():
        sample = dict(sql="SELECT COUNT(*) FROM orders", terms=["ex:valid_order"], query="valid order", ids=["ex:valid_order"],
                      term="ex:wholesale_order", relation="kindOf")
        for t in tools[:-1]:
            args = {k: sample[k] for k in t["input_schema"]["properties"]}
            text, failed, _ = agent.run_tool(s, 10, t["name"], args)
            assert text and not failed and "Nothing found" not in text, t["name"]
            assert agent.run_tool(s, 10, t["name"], {})[1]
    assert agent.run_tool(1, 10, "find_term", {"query": "x"})[1]
    assert "violations" in agent.run_tool(4, 10, "run_sql", dict(sql=sample["sql"], terms=sample["terms"]))[0]


# --- The decision rule -------------------------------------------------------------------------------

def _rows(right):
    """right(setup, question number) -> how many of 3 rounds are right"""
    return [dict(setup=s, size=n, question=q["id"], kind=q["kind"], round=r, outcome="right" if r <= right(s, i) else "wrong", note="",
                 usage={}, cost_usd=0, seconds=0, steps=1)
            for s in setups.SETUPS for n in SIZES for i, q in enumerate(QUESTIONS) for r in (1, 2, 3)]


def test_the_rule_needs_both_the_margin_and_the_interval():
    # 20 points ahead on eight questions, never behind: a win
    c = report.compare(_rows(lambda s, i: 3 if s == 3 or i >= 8 else 0), 10, 3, 1)
    assert c["right_difference"] == 20 and c["right_interval"][0] > 0 and report.wins(c)
    # 5 points ahead and never behind: too small
    c = report.compare(_rows(lambda s, i: 3 if s == 3 or i >= 2 else 0), 10, 3, 1)
    assert c["right_difference"] == 5 and not report.wins(c)
    # 10 points ahead, but by winning 12 questions and losing 8: too uncertain
    c = report.compare(_rows(lambda s, i: 3 if (i < 12 if s == 3 else 12 <= i < 20) else 0), 10, 3, 1)
    assert c["right_difference"] == 10 and c["right_interval"][0] < 0 and not report.wins(c)


def test_more_rounds_dont_make_the_interval_narrower():
    rows = _rows(lambda s, i: 3 if s == 3 or i >= 8 else 0)
    one = [r for r in rows if r["round"] == 1]
    assert report.compare(rows, 10, 3, 1)["right_interval"] == report.compare(one, 10, 3, 1)["right_interval"]


def test_no_verdict_from_an_incomplete_run():
    a = report.analyze(_rows(lambda s, i: 3), False)
    assert a["comparisons"] == [] and "no verdict" in report.verdict(a)
