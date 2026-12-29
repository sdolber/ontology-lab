"""Writes the definitions as plain text and as an ontology, and reads both back.

Both come from the same facts in terms.py. The reading-back exists so the tests can
prove that neither format says something the other doesn't.
"""

import re

from rdflib import RDF, RDFS, Graph, Literal, Namespace

from .facts import KINDS, fields
from .terms import meanings

EX = Namespace("https://sourcetoanswer.com/ns/lab2#")
TWO = "{} each use their own meaning. There is no company default."


def _values(v):
    return v[0] if len(v) == 1 else ", ".join(v[:-1]) + " or " + v[-1]


# --- Plain text ----------------------------------------------------------------------------

def sentence(f, labels):
    show = {n: labels[v] if t == "ref" else _values(v) if t == "vals" else v for n, (t, v) in fields(f).items()}
    return KINDS[f[0]][0].format(**show)


def term_text(term, labels):
    parts = [f"## {term.name}"]
    if len(term.meanings) == 2:
        teams = [m.label.split("(")[1].rstrip(")") for m in term.meanings]
        parts.append(TWO.format(" and ".join(teams)))
    for m in term.meanings:
        if len(term.meanings) == 2:
            parts.append(f"### {m.label}")
        parts.append("\n".join(f"- {sentence(f, labels)}" for f in m.facts))
    return "\n\n".join(parts)


def labels_for(terms):
    return {i: m.label for i, m in meanings(terms).items()}


def text(terms):
    labels = labels_for(terms)
    return "\n\n".join(term_text(t, labels) for t in terms)


def _patterns():
    out = []
    for kind, (template, spec) in KINDS.items():
        pattern = re.escape(template)
        for name in spec:
            pattern = pattern.replace(re.escape("{" + name + "}"), f"(?P<{name}>.+?)", 1)
        out.append((kind, spec, re.compile(pattern)))
    return out


def read_text(document):
    """Plain text back into {label: set of facts}, plus the names that have two meanings."""
    out, two, name, current, patterns = {}, set(), None, None, _patterns()
    for line in document.splitlines():
        if line.startswith("### "):
            current = out.setdefault(line[4:], set())
        elif line.startswith("## "):
            name = line[3:]
            current = None
        elif line.endswith("There is no company default."):
            two.add(name)
        elif line.startswith("- "):
            if current is None:
                current = out.setdefault(name, set())
            hits = [(k, s, m) for k, s, p in patterns if (m := p.fullmatch(line[2:]))]
            if len(hits) != 1:
                raise ValueError(f"{len(hits)} readings of: {line}")
            kind, spec, m = hits[0]
            current.add((kind, *(tuple(re.split(r", | or ", m[n])) if t == "vals" else m[n] for n, t in spec.items())))
        elif line.strip():
            raise ValueError(f"unexpected line: {line}")
    return out, two


# --- Ontology ------------------------------------------------------------------------------

LINKS = {"kind_of": "kindOf", "uses": "uses"}  # single-link facts become a direct relation


def _camel(name):
    head, *rest = name.split("_")
    return head + "".join(w.title() for w in rest)


def _class(kind):
    return "".join(w.title() for w in kind.split("_"))


def _quote(v):
    return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'


def meaning_turtle(m):
    lines = [f"ex:{m.id} a ex:Definition ;", f"    rdfs:label {_quote(m.label)} ;"]
    for f in m.facts:
        spec = fields(f)
        if f[0] in LINKS:
            lines.append(f"    ex:{LINKS[f[0]]} ex:{f[1]} ;")
            continue
        parts = [f"a ex:{_class(f[0])}"]
        for name, (t, v) in spec.items():
            obj = f"ex:{v}" if t == "ref" else " , ".join(map(_quote, v)) if t == "vals" else _quote(v)
            parts.append(f"ex:{_camel(name)} {obj}")
        lines.append(f"    ex:rule [ {' ; '.join(parts)} ] ;")
    lines[-1] = lines[-1][:-1] + "."
    return "\n".join(lines)


def term_turtle(term):
    """A name people use. It has its own node only when it has two meanings."""
    if len(term.meanings) == 1:
        return meaning_turtle(term.meanings[0])
    has = " , ".join(f"ex:{m.id}" for m in term.meanings)
    node = (f"ex:{term.id} a ex:Term ;\n    rdfs:label {_quote(term.name)} ;\n"
            f"    ex:hasMeaning {has} ;\n    ex:companyDefault \"none\" .")
    return "\n\n".join([node, *(meaning_turtle(m) for m in term.meanings)])


PREFIXES = f"@prefix ex: <{EX}> .\n@prefix rdfs: <{RDFS}> .\n"


def turtle(terms):
    return PREFIXES + "\n" + "\n\n".join(term_turtle(t) for t in terms) + "\n"


def read_turtle(document):
    """The ontology back into {id: set of facts}, plus the ids that have two meanings.

    The checker works from this, so it only ever knows what the ontology says.
    """
    g = Graph().parse(data=document, format="turtle")
    by_class = {_class(k): k for k in KINDS}

    def local(node):
        return str(node).removeprefix(str(EX))

    def plain(node):
        return str(node) if isinstance(node, Literal) else local(node)

    out, names = {}, {}
    for d in g.subjects(RDF.type, EX.Definition):
        facts = out.setdefault(local(d), set())
        names[local(d)] = str(g.value(d, RDFS.label))
        for kind, link in LINKS.items():
            facts.update((kind, local(o)) for o in g.objects(d, EX[link]))
        for r in g.objects(d, EX.rule):
            kind = by_class[local(g.value(r, RDF.type))]
            row = [kind]
            for name, t in KINDS[kind][1].items():
                found = [plain(o) for o in g.objects(r, EX[_camel(name)])]
                row.append(tuple(sorted(found)) if t == "vals" else found[0])
            facts.add(tuple(row))
    two = {}
    for t in g.subjects(RDF.type, EX.Term):
        assert str(g.value(t, EX.companyDefault)) == "none"
        two[local(t)] = sorted(local(o) for o in g.objects(t, EX.hasMeaning))
        names[local(t)] = str(g.value(t, RDFS.label))
    return out, two, names


def normal(facts):
    """Facts as a set, with value lists in a fixed order, for comparing the two formats."""
    return {tuple(tuple(sorted(x)) if isinstance(x, tuple) else x for x in f) for f in facts}
