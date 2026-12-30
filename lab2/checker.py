"""Checks a query against the ontology's rules and explains any violation. Setup 4 only.

It sees three things: the SQL, the ids of the terms Claude says the query is about, and the
ontology. It never sees the question or the expected answer, and nothing here imports them.
It doesn't block a query. The results come back with the violations listed above them.
"""

import sqlite3
from collections import defaultdict
from pathlib import Path

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import traverse_scope

from .facts import columns
from .render import read_turtle

SCHEMA_SQL = (Path(__file__).resolve().parent / "schema.sql").read_text()


def _schema():
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA_SQL)
    tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    return {t: {r[1]: r[2] or "TEXT" for r in con.execute(f"PRAGMA table_info({t})")} for t in tables}


def _domains():
    """The allowed values of each column, from the CHECK rules in the schema every setup can see."""
    out = {}
    for create in sqlglot.parse(SCHEMA_SQL, read="sqlite"):
        if not create:
            continue
        table = create.this.this.name
        for col in create.find_all(exp.ColumnDef):
            check = col.find(exp.In)
            if check:
                out[f"{table}.{col.name}"] = {str(v.this) for v in check.expressions}
    return out


SCHEMA, DOMAINS = _schema(), _domains()


class Query:
    """What a SQL statement does, as far as the rules care."""

    def __init__(self, sql):
        trees = [t for t in sqlglot.parse(sql, read="sqlite") if t]
        if len(trees) != 1:
            raise ValueError("expected one statement")
        tree = qualify(trees[0], schema=SCHEMA, dialect="sqlite", validate_qualify_columns=False, quote_identifiers=False)
        self.columns, self.compared, self.sets = set(), set(), defaultdict(list)
        self.tables, self.aggregates, self.literals = set(), [], {str(x.this) for x in tree.find_all(exp.Literal)}
        for scope in traverse_scope(tree):
            self._scope(scope)

    def _scope(self, scope):
        aliases = {name: src.name for name, src in scope.sources.items() if isinstance(src, exp.Table)}
        self.tables |= set(aliases.values())

        def full(col):
            table = aliases.get(col.table)
            return f"{table}.{col.name}" if table else None

        # `scope.columns` also lists outer columns used by inner queries; both belong to a base table or are skipped
        for col in scope.columns:
            name = full(col) or self._outer(scope, col)
            if not name:
                continue
            self.columns.add(name)
            node = col
            while node.parent and not isinstance(node, (exp.Predicate, exp.Select)):
                node = node.parent
            if isinstance(node, exp.Predicate):
                self.compared.add(name)
                allowed = self._allowed(node, col, name)
                if allowed is not None:
                    self.sets[name].append(allowed)

        joined = {aliases[n] for n in scope.selected_sources if n in aliases}
        for agg in scope.find_all(exp.Sum, exp.Avg, exp.Count):
            if agg.find_ancestor(exp.Select) is not scope.expression:
                continue
            used = {n.split(".")[0] for c in agg.find_all(exp.Column) if (n := full(c))}
            foreign = any(c.table and c.table not in aliases for c in agg.find_all(exp.Column))
            self.aggregates.append(dict(
                kind=type(agg).__name__, sql=agg.sql("sqlite"), tables=used, joined=joined, foreign=foreign,
                columns={n for c in agg.find_all(exp.Column) if (n := full(c))},
                star=isinstance(agg.this, exp.Star), distinct=agg.find(exp.Distinct) is not None))

    @staticmethod
    def _outer(scope, col):
        parent = scope.parent
        while parent:
            src = parent.sources.get(col.table)
            if isinstance(src, exp.Table):
                return f"{src.name}.{col.name}"
            parent = parent.parent
        return None

    @staticmethod
    def _allowed(node, col, name):
        """The values a simple condition lets through, or None if it isn't a simple condition on values."""
        domain = DOMAINS.get(name)
        if not domain:
            return None
        if isinstance(node, (exp.EQ, exp.NEQ)):
            other = node.expression if node.this is col else node.this
            if not isinstance(other, exp.Literal):
                return None
            hit = {str(other.this)}
            keep = isinstance(node, exp.EQ)
        elif isinstance(node, exp.In) and node.this is col and node.expressions:
            if not all(isinstance(e, exp.Literal) for e in node.expressions):
                return None
            hit, keep = {str(e.this) for e in node.expressions}, True
        else:
            return None
        parent = node.parent
        while isinstance(parent, (exp.Paren, exp.Not)):
            if isinstance(parent, exp.Not):
                keep = not keep
            parent = parent.parent
        return frozenset(domain & hit if keep else domain - hit)


class Checker:
    def __init__(self, turtle):
        self.facts, self.terms, self.names = read_turtle(turtle)
        self.many = defaultdict(set)
        self.money = {}
        for facts in self.facts.values():
            for f in facts:
                if f[0] == "repeated_by":
                    self.many[f[1]].add(f[2])
                if f[0] == "convert":
                    self.money[f[1]] = f[2]
        changed = True
        while changed:  # if A repeats across B, and B across C, then A repeats across C
            before = {k: set(v) for k, v in self.many.items()}
            for a in list(self.many):
                for b in list(self.many[a]):
                    self.many[a] |= self.many.get(b, set())
            changed = before != self.many

    def rules(self, i, swap=None, seen=()):
        """Every rule that applies to a definition: its own, plus what it inherits, minus its exceptions."""
        if i in seen:
            return []
        swap = dict(swap or {})
        own = self.facts[i]
        for f in own:
            if f[0] == "uses_instead":
                swap.setdefault(f[2], f[1])
        out = []
        for f in own:
            if f[0] in ("kind_of", "uses"):
                target = f[1] if f[0] == "kind_of" else swap.get(f[1], f[1])
                out += self.rules(target, swap, (*seen, i))
            elif f[0] in ("share", "average"):
                for part in f[1:]:
                    out += self.rules(part, None, (*seen, i))
        waived = {f[1] for f in own if f[0] == "exception"}
        if waived:
            out = [(who, f) for who, f in out if f[0] not in ("only", "leave_out", "take_away_rows") or f[1] not in waived]
        # "Any value" only describes the definition that says it, so it isn't passed on past a narrower rule
        mine = [(i, f) for f in own if f[0] not in ("kind_of", "uses", "uses_instead", "exception", "owner")]
        return list(dict.fromkeys(out + mine))

    def check(self, sql, ids):
        """A list of plain-English violations. Empty when nothing is wrong."""
        try:
            q = Query(sql)
        except Exception:
            return ["This query could not be read by the checker, so it was not checked."]
        found, known = [], []
        for raw in ids or []:
            i = str(raw).strip().removeprefix("ex:")
            if i in self.terms:
                options = " , ".join(f"ex:{m}" for m in self.terms[i])
                found.append(f"ex:{i} hasMeaning {options}. Name the meaning or meanings this query computes, not the term.")
            elif i in self.facts:
                known.append(i)
            else:
                found.append(f"ex:{i} is not in the ontology.")
        if not ids:
            found.append("No terms were named, so only the general rules were checked.")
        for i in known:
            found += self._term(q, i)
        found += self._general(q, known)
        return list(dict.fromkeys(found))

    def _term(self, q, i):
        out, rules = [], self.rules(i)
        # Several "only"/"leave out" rules on one column combine into one set of allowed values
        allowed, source = {}, {}
        for who, f in rules:
            if f[0] in ("only", "leave_out") and f[1] in DOMAINS:
                values = set(f[2]) if f[0] == "only" else DOMAINS[f[1]] - set(f[2])
                allowed[f[1]] = allowed.get(f[1], DOMAINS[f[1]]) & values
                source.setdefault(f[1], []).append(who)
        label = self.names[i]
        for col, want in allowed.items():
            via = [self.names[w] for w in dict.fromkeys(source[col]) if w != i]
            why = f"{label} only covers rows where {col} is {self._list(want)}" + (f" (rule from {', '.join(via)})" if via else "")
            got = q.sets.get(col, [])
            if want == DOMAINS[col] or frozenset(want) in got or self._together(got) == want:
                continue
            if got:
                out.append(f"{why}. The query limits {col} to {self._list(max(got, key=len))}.")
            elif col in q.columns and col not in q.compared:
                continue  # listed or grouped by, so the reader can see the split
            else:
                out.append(f"{why}. The query has no such condition.")
        for who, f in rules:
            missing = [c for c in columns(f) if c not in q.columns]
            if f[0] in ("period", "first_in_period", "within", "not_within") and missing:
                days = {x[1] for w, x in rules if x[0] in ("period", "first_in_period", "within", "not_within")}
                if f[0] == "period" and days & q.columns and len(days) > 1:
                    continue
                if f[0] == "period" and not self._dated(q):
                    continue
                out.append(f"{label} is dated by {f[1]}, which the query doesn't use.")
            elif f[0] in ("add_up", "take_away", "at_least", "below", "later_than") and missing:
                verb = {"add_up": "adds up", "take_away": "takes away"}.get(f[0], "has a rule on")
                out.append(f"{label} {verb} {' and '.join(missing)}, which the query doesn't use.")
            elif f[0] == "take_away_rows" and not set(f[2]) <= q.literals:
                out.append(f"{label} takes away rows where {f[1]} is {self._list(f[2])}. The query doesn't handle them separately.")
            elif f[0] == "do_not_use" and f[1] in q.columns:
                out.append(f"Do not use {f[1]} for {label}: {f[2]}.")
            elif f[0] == "formula":
                need = [c for c in f[1].split("`")[1::2] if c not in q.columns]
                if need:
                    out.append(f"{label} is worked out as {f[1].replace('`', '')}. The query doesn't use {', '.join(need)}.")
        return out

    @staticmethod
    def _dated(q):
        return any(c.endswith("_on") for c in q.compared)

    @staticmethod
    def _together(sets):
        both = None
        for s in sets:
            both = s if both is None else both & s
        return both

    @staticmethod
    def _list(values):
        v = sorted(values)
        return " or ".join(v) if v else "nothing"

    def _general(self, q, known):
        """Rules that hold for any query: don't mix currencies, and don't count a row twice."""
        out = []
        for a in q.aggregates:
            if a["kind"] in ("Sum", "Avg"):
                for col in sorted(a["columns"] & set(self.money)):
                    cur = self.money[col]
                    if "fx_rates.usd_per_unit" in q.columns:
                        continue
                    single = next((s for s in q.sets.get(cur, []) if len(s) == 1), None)
                    if single is None:
                        out.append(f"{a['sql']} adds up {col}, which holds several currencies (see {cur}). Convert with fx_rates first.")
                    elif single != {"USD"}:
                        out.append(f"{a['sql']} adds up {col} in {self._list(single)}, not US dollars. Convert with fx_rates first.")
            if a["distinct"] or a["foreign"]:
                continue
            if a["star"] or a["kind"] == "Count":
                keys = {f[1].split(".")[0] for i in known for _, f in self.rules(i) if f[0] == "is_a_thing"}
                grains = (a["tables"] or keys) & a["joined"]
            else:
                grains = a["tables"] - {"fx_rates", "products"} & a["joined"]
            if not grains:
                continue
            # The aggregate runs at the level of its most detailed table
            base = next((g for g in sorted(grains) if not any(o in self.many.get(g, ()) for o in grains if o != g)), sorted(grains)[0])
            for j in sorted(a["joined"] - {base}):
                if j in self.many.get(base, ()):
                    out.append(f"{a['sql']} works on {base}, but the query joins {j}. One row of {base} can match several rows of {j}, "
                               f"so rows of {base} are counted more than once.")
                elif any(j in self.many[p] and base in self.many[p] for p in a["joined"] - {base, j} if p in self.many) \
                        and base not in self.many.get(j, ()):
                    out.append(f"{a['sql']} works on {base}, but the query also joins {j}. Both can have several rows for the same parent, "
                               f"so rows of {base} are counted more than once.")
        return out
