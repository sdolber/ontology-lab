"""The tools for finding definitions: search for the text setups, find and follow for the ontology ones.

Both use the same search index, so an ontology setup can't win just by having better search.
"""

import re
import sqlite3
import threading

from .render import labels_for, meaning_turtle, term_text, term_turtle

TOP = 8


class Library:
    def __init__(self, terms):
        self.terms = {t.id: t for t in terms}
        self.meanings = {m.id: m for t in terms for m in t.meanings}
        self.labels = labels_for(terms)
        self.text = {t.id: term_text(t, self.labels) for t in terms}
        self.incoming = {}
        for m in self.meanings.values():
            for relation, target in self.links(m):
                self.incoming.setdefault(target, []).append((relation, m.id))
        self.lock = threading.Lock()
        self.con = sqlite3.connect(":memory:", check_same_thread=False)
        self.con.execute("CREATE VIRTUAL TABLE t USING fts5(id UNINDEXED, name, body, tokenize='porter unicode61')")
        # What gets indexed is the plain text, in every setup
        self.con.executemany("INSERT INTO t VALUES (?,?,?)", [(i, self.terms[i].name, b) for i, b in self.text.items()])

    @staticmethod
    def links(meaning):
        """(relation, target id) for every link from this definition to another."""
        from .facts import fields
        from .render import _camel
        for f in meaning.facts:
            for name, (t, v) in fields(f).items():
                if t == "ref":
                    yield ({"parent": "kindOf", "part": "uses"}.get(name, _camel(name)) if f[0] != "share"
                           else {"part": "shareOf", "whole": "shareWhole"}[name]), v

    def _search(self, query):
        words = re.findall(r"\w+", str(query).lower())
        if not words:
            return []
        match = " OR ".join(f'"{w}"' for w in words)
        with self.lock:
            rows = self.con.execute("SELECT id FROM t WHERE t MATCH ? ORDER BY bm25(t, 0, 12.0, 1.0), rowid LIMIT 60", (match,)).fetchall()
        ids = [r[0] for r in rows]
        # A name that appears word for word in the query goes first, longest name first
        said = " ".join(words)
        exact = [i for i, t in self.terms.items() if re.search(rf"\b{re.escape(' '.join(re.findall(chr(92) + 'w+', t.name.lower())))}(s|es)?\b", said)]
        exact.sort(key=lambda i: -len(self.terms[i].name))
        return list(dict.fromkeys(exact + ids))[:TOP]

    # Setup 2
    def search_definitions(self, query):
        ids = self._search(query)
        return "\n\n".join(self.text[i] for i in ids) or "Nothing found."

    # Setups 3 and 4
    def find_term(self, query):
        lines = []
        for i in self._search(query):
            t = self.terms[i]
            if len(t.meanings) == 1:
                lines.append(f'ex:{i} "{t.name}"')
            else:
                lines.append(f'ex:{i} "{t.name}" hasMeaning ' + " , ".join(f"ex:{m.id}" for m in t.meanings))
        return "\n".join(lines) or "Nothing found."

    def _describe(self, i):
        body = term_turtle(self.terms[i]) if i in self.terms else meaning_turtle(self.meanings[i])
        back = [f"ex:{src} ex:{rel} ex:{i} ." for rel, src in self.incoming.get(i, [])]
        if len(back) > 12:
            back = back[:12] + [f"# and {len(back) - 12} more; use follow_link to see them"]
        return body + ("\n# Linked from:\n" + "\n".join(back) if back else "")

    def _known(self, i):
        i = str(i).strip().removeprefix("ex:")
        return i if i in self.terms or i in self.meanings else None

    def read_terms(self, ids):
        out = []
        for raw in list(ids)[:TOP]:
            i = self._known(raw)
            out.append(self._describe(i) if i else f"# No term with the id {raw}")
        return "\n\n".join(out) or "Nothing found."

    def follow_link(self, term, relation):
        """The definitions at the other end of a relation, one step away."""
        i = self._known(term)
        if not i:
            return f"# No term with the id {term}"
        backwards = str(relation).startswith("inverse ")
        name = str(relation).removeprefix("inverse ").removeprefix("ex:")
        if backwards:
            found = [src for rel, src in self.incoming.get(i, []) if rel == name]
            # Going backwards can reach dozens, so list them instead of printing each one
            return "\n".join(f'ex:{x} "{self.labels[x]}"' for x in dict.fromkeys(found)) or "Nothing found."
        starts = [self.meanings[i]] if i in self.meanings else self.terms[i].meanings
        if name == "hasMeaning":
            found = [m.id for m in starts] if i not in self.meanings else []
        else:
            found = [target for m in starts for rel, target in self.links(m) if rel == name]
        return "\n\n".join(self._describe(x) for x in dict.fromkeys(found)) or "Nothing found."
