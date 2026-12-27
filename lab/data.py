"""Builds the made-up company's database. Same seed, same data, every time."""

import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "company.db"
SCHEMA = ROOT / "context" / "schema.sql"

TODAY = date(2026, 12, 1)  # the lab's fixed "today"

N_ACCOUNTS = 60_000
N_ACTIVE_SALES = 48_210  # logged in during the last 12 months
N_BILLING = 40_000
N_BILLING_LINKED = 36_000
N_ACTIVE_FINANCE = 31_874  # paid an invoice in the last 90 days
N_TICKETS = 9_000

REGIONS = ["North", "South", "East", "West"]
WORDS_A = ["Oak", "River", "Summit", "Harbor", "Cedar", "Maple", "Stone", "Bright", "Lake", "Prairie"]
WORDS_B = ["Traders", "Foods", "Works", "Clinic", "Market", "Studio", "Farms", "Repair", "Books", "Kitchen"]


def _between(rng, start, end):
    return start + timedelta(days=rng.randint(0, (end - start).days))


def build(path=DB_PATH):
    """Create the database file, replacing any old one."""
    path = Path(path)
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    rng = random.Random(20261201)
    d = date

    # No rows sit near the 12-month or 90-day cutoffs, so an off-by-one-day
    # reading of "last 12 months" or "last 90 days" gives the same answer.
    accounts = []
    active_ids = set(rng.sample(range(1, N_ACCOUNTS + 1), N_ACTIVE_SALES))
    for i in range(1, N_ACCOUNTS + 1):
        name = f"{rng.choice(WORDS_A)} {rng.choice(WORDS_B)} {i}"
        if i in active_ids:
            created = _between(rng, d(2021, 1, 4), d(2026, 11, 20))
            login = _between(rng, max(created, d(2025, 12, 8)), d(2026, 11, 30))
            region = rng.choices(REGIONS, [22, 24, 23, 31])[0]
        else:
            created = _between(rng, d(2021, 1, 4), d(2025, 10, 30))
            login = None if rng.random() < 0.15 else _between(rng, created, d(2025, 11, 20))
            region = rng.choices(REGIONS, [25, 25, 25, 25])[0]
        status = "active" if rng.random() < 0.93 else "inactive"
        accounts.append((i, name, region, status, created.isoformat(), login and login.isoformat()))

    linked = rng.sample(range(1, N_ACCOUNTS + 1), N_BILLING_LINKED)
    links = linked + [None] * (N_BILLING - N_BILLING_LINKED)
    rng.shuffle(links)
    paying = set(rng.sample(range(1, N_BILLING + 1), N_ACTIVE_FINANCE))

    customers, invoices = [], []
    for b, acc in enumerate(links, 1):
        weights = [23, 33, 22, 22] if b in paying else [25, 20, 25, 30]
        region = rng.choices(REGIONS, weights)[0]
        legal = f"{accounts[acc - 1][1]} LLC" if acc else f"{rng.choice(WORDS_A)} Holdings {b}"
        customers.append((b, acc, legal, region))

        first = _between(rng, d(2024, 1, 10), d(2026, 8, 1))
        for _ in range(rng.randint(0 if b in paying else 1, 3)):
            issued = _between(rng, first, d(2026, 8, 2))
            paid = min(issued + timedelta(days=rng.randint(3, 40)), d(2026, 8, 27))
            invoices.append((b, issued, paid, rng.randint(80, 2400)))
        if b in paying:
            paid = _between(rng, d(2026, 9, 8), d(2026, 11, 28))
            invoices.append((b, paid - timedelta(days=rng.randint(3, 40)), paid, rng.randint(80, 2400)))
        if rng.random() < 0.18:
            invoices.append((b, _between(rng, d(2026, 6, 1), d(2026, 11, 29)), None, rng.randint(80, 2400)))

    invoices.sort(key=lambda r: (r[1], r[0]))
    invoice_rows, refunds = [], []
    for n, (b, issued, paid, amount) in enumerate(invoices, 1):
        invoice_rows.append((n, b, issued.isoformat(), paid and paid.isoformat(), amount))
        if paid and paid < d(2026, 11, 1) and rng.random() < 0.04:
            when = paid + timedelta(days=rng.randint(2, 28))
            refunds.append((len(refunds) + 1, n, when.isoformat(), rng.randint(20, amount)))

    tickets = []
    for t in range(1, N_TICKETS + 1):
        opened = _between(rng, d(2026, 1, 5), d(2026, 11, 30))
        is_open = rng.random() < (0.45 if opened > d(2026, 11, 1) else 0.02)
        closed = None if is_open else min(opened + timedelta(days=rng.randint(0, 20)), d(2026, 11, 30))
        tickets.append((t, rng.randint(1, N_ACCOUNTS), opened.isoformat(),
                        closed and closed.isoformat(), rng.choices(["high", "normal", "low"], [1, 5, 3])[0]))

    con = sqlite3.connect(tmp)
    con.executescript(SCHEMA.read_text())
    con.executemany("INSERT INTO crm_accounts VALUES (?,?,?,?,?,?)", accounts)
    con.executemany("INSERT INTO billing_customers VALUES (?,?,?,?)", customers)
    con.executemany("INSERT INTO billing_invoices VALUES (?,?,?,?,?)", invoice_rows)
    con.executemany("INSERT INTO billing_refunds VALUES (?,?,?,?)", refunds)
    con.executemany("INSERT INTO support_tickets VALUES (?,?,?,?,?)", tickets)
    con.execute("CREATE INDEX ix_inv_billing ON billing_invoices(billing_id)")
    con.execute("CREATE INDEX ix_ref_invoice ON billing_refunds(invoice_id)")
    con.commit()
    con.close()
    tmp.replace(path)
    return path


def ensure(path=DB_PATH):
    return Path(path) if Path(path).exists() else build(path)


ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}


def query(sql, path=DB_PATH, max_rows=50, max_steps=60_000_000):
    """Run one read-only query. Raises sqlite3.Error on anything else."""
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        con.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in ALLOWED else sqlite3.SQLITE_DENY)
        ticks = [0]

        def stop():
            ticks[0] += 100_000
            return ticks[0] > max_steps

        con.set_progress_handler(stop, 100_000)
        cur = con.execute(sql)
        if cur.description is None:
            raise sqlite3.DatabaseError("only SELECT queries are allowed")
        rows = cur.fetchmany(max_rows + 1)
        return [c[0] for c in cur.description], rows[:max_rows], len(rows) > max_rows
    finally:
        con.close()


if __name__ == "__main__":
    print(f"Built {build()}")
