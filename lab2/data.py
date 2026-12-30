"""Builds the second lab's database. Same seed, same data, every time.

Orders come in at a steady, slowly growing rate, and orders keep "arriving" in the
generator past the lab's last day before being cut off. So the last month looks
like the months before it, unlike the November dip in the first lab.
"""

import random
import sqlite3
import zlib
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "company.db"
SCHEMA = ROOT / "schema.sql"

TODAY = date(2026, 12, 1)
LAST_DAY = date(2026, 11, 30)  # the data covers every day up to here
OPENED = date(2023, 6, 1)  # the company's first day of trading

N_ACCOUNTS = 7_000
WORDS_A = ["Oak", "River", "Summit", "Harbor", "Cedar", "Maple", "Stone", "Bright", "Lake", "Prairie"]
WORDS_B = ["Traders", "Foods", "Works", "Clinic", "Market", "Studio", "Farms", "Repair", "Books", "Kitchen"]
GOODS = {"packaging": (4, 30), "shelving": (40, 260), "safety": (12, 110), "cleaning": (5, 45)}


def _between(rng, start, end):
    return start + timedelta(days=rng.randint(0, max(0, (end - start).days)))


def _days(rng, low, high):
    return timedelta(days=rng.randint(low, high))


def _products(rng):
    rows, prices = [], {}
    for category, (low, high) in GOODS.items():
        for n in range(1, 16):
            pid = len(rows) + 1
            price = round(rng.uniform(low, high), 2)
            prices[pid] = price
            rows.append((pid, f"{category.title()} item {n}", category, round(price * rng.uniform(0.45, 0.8), 2)))
    rows.append((61, "Freight charge", "service", 0.0))
    rows.append((62, "Gift card", "service", 0.0))
    return rows, prices


def _rates(rng):
    rows, level = [], {"EUR": 1.09, "GBP": 1.27}
    y, m = 2023, 6
    while (y, m) <= (2026, 12):
        rows.append((f"{y}-{m:02d}", "USD", 1.0))
        for cur in level:
            level[cur] = round(level[cur] * rng.uniform(0.985, 1.016), 4)
            rows.append((f"{y}-{m:02d}", cur, level[cur]))
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return rows


def _order_dates(rng, created, lapses, monthly_rate):
    """A steady trickle of orders. No account's latest order sits near the 12-month cutoff."""
    dates, day = [], created + _days(rng, 0, 40)
    while day <= lapses:
        dates.append(day)
        day += timedelta(days=max(1, round(rng.expovariate(monthly_rate / 30))))
    return dates


def _generate(rng):
    accounts, billing, orders, lines, shipments = [], [], [], [], []
    returns, invoices, payments, refunds, tickets = [], [], [], [], []
    products, prices = _products(rng)
    goods = list(prices)
    end = TODAY + timedelta(days=60)  # generate past the end, then cut off

    for a in range(1, N_ACCOUNTS + 1):
        kind = rng.choices(["customer", "partner", "internal", "test"], [84, 9, 3, 4])[0]
        region = rng.choices(["North", "South", "East", "West"], [21, 24, 23, 32])[0]
        segment = rng.choices(["small business", "mid-market", "enterprise"], [62, 28, 10])[0]
        created = _between(rng, OPENED, end)
        lapses = end if rng.random() < 0.55 else min(end, created + _days(rng, 30, 900))
        currency = rng.choices(["USD", "EUR", "GBP"], {"North": [80, 10, 10], "South": [92, 4, 4],
                                                        "East": [40, 38, 22], "West": [85, 8, 7]}[region])[0]
        bills = []
        for _ in range(rng.choices([1, 2, 3], [78, 17, 5])[0]):
            billing.append([len(billing) + 1, a, f"{rng.choice(WORDS_A)} {rng.choice(WORDS_B)} LLC {len(billing) + 1}", created])
            bills.append(len(billing))
        rate = {"small business": 0.35, "mid-market": 0.7, "enterprise": 1.3}[segment] * rng.uniform(0.4, 1.8)
        dates = _order_dates(rng, created, lapses, rate)
        # No order from an account on its own right around the cutoff for "last 12 months"
        near = [d for d in dates if d <= date(2025, 12, 5)]
        if near and near[-1] >= date(2025, 11, 26) and not any(d > date(2025, 12, 5) for d in dates):
            dates = [d for d in dates if d < date(2025, 11, 26)]

        channels = [48, 20, 14, 18] if kind == "customer" else [15, 10, 65, 10]
        last_order = created
        for day in dates:
            channel = rng.choices(["web", "phone", "wholesale", "marketplace"], channels)[0]
            priority = rng.choices(["standard", "rush"], [85, 15])[0]
            dropped = rng.choices(["", "cancelled", "draft"], [89, 7, 4])[0]
            oid = len(orders) + 1
            last_order = day if day <= LAST_DAY else last_order
            big = 6 if channel == "wholesale" else 1
            total, delivered = 0.0, None

            for _ in range(rng.choices([1, 2, 3, 4], [35, 30, 22, 13])[0]):
                pid = rng.choice(goods)
                qty = rng.randint(1, 14) * big
                price = round(prices[pid] * rng.uniform(0.95, 1.05), 2)
                discount = round(qty * price * rng.choice([0.05, 0.1, 0.15]), 2) if rng.random() < 0.3 else 0.0
                lines.append([oid, pid, "goods", qty, price, discount, day])
                total += qty * price - discount
                if not dropped and rng.random() < 0.06:
                    returns.append([len(lines), day + _days(rng, 10, 40), rng.randint(1, qty),
                                    rng.choices(["damaged", "wrong item", "changed mind", "faulty"], [3, 2, 4, 2])[0]])
            if rng.random() < 0.10:
                lines.append([oid, rng.choice(goods), "sample", 1, 0.0, 0.0, day])
            if rng.random() < 0.60:
                freight = round(rng.uniform(12, 60) * big, 2)
                lines.append([oid, 61, "shipping", 1, freight, 0.0, day])
                total += freight
            if channel != "wholesale" and rng.random() < 0.06 or channel == "wholesale" and rng.random() < 0.12:
                card = rng.choice([50.0, 100.0, 250.0, 500.0])
                lines.append([oid, 62, "gift_card", 1, card, 0.0, day])
                total += card

            if not dropped:
                for _ in range(rng.choices([1, 2, 3], [66, 26, 8])[0]):
                    shipped = day + _days(rng, 0, 2 if priority == "rush" else 5)
                    promised = shipped + timedelta(days=3 if priority == "rush" else 6)
                    arrived = shipped + _days(rng, 1, 8)
                    delivered = max(delivered or arrived, arrived)
                    shipments.append([oid, rng.choices(["Dallas", "Reno", "Newark"], [45, 30, 25])[0],
                                      rng.choice(["Bluebird", "Northline", "Swiftway"]),
                                      shipped, promised, round(rng.uniform(8, 45) * (1 + big / 3), 2), arrived])
            status = dropped or ("delivered" if delivered <= LAST_DAY else "open")
            orders.append([oid, a, day, channel, priority, status, currency])

            bill = rng.choice(bills)
            if dropped != "draft" and rng.random() < 0.08:
                issued = day + _days(rng, 0, 2)
                invoices.append([bill, oid, "proforma", issued, issued + timedelta(days=30), round(total, 2), currency])
            if dropped:
                continue
            issued = day + _days(rng, 0, 3)
            invoices.append([bill, oid, "standard", issued, issued + timedelta(days=30), round(total, 2), currency])
            inv = len(invoices)
            if rng.random() < 0.06:
                credited = issued + _days(rng, 5, 40)
                invoices.append([bill, oid, "credit_note", credited, credited, round(total * rng.uniform(0.1, 0.8), 2), currency])
            if rng.random() < 0.95:
                parts = rng.choices([1, 2, 3], [72, 20, 8])[0]
                paid = issued + _days(rng, 3, 40)
                for p in range(parts):
                    amount = round(total / parts, 2)
                    payments.append([inv, paid, amount, rng.choices(["card", "bank transfer", "check", "direct debit"], [5, 3, 1, 2])[0], bill])
                    if rng.random() < 0.05:
                        for _ in range(rng.choices([1, 2], [75, 25])[0]):
                            refunds.append([len(payments), paid + _days(rng, 2, 25), round(amount * rng.uniform(0.1, 0.45), 2),
                                            rng.choice(["damaged", "late delivery", "duplicate charge", "goodwill"])])
                    paid += _days(rng, 10, 25)

        day = created + _days(rng, 5, 120)
        while day <= lapses:
            topic = rng.choices(["billing", "delivery", "product", "login"], [3, 4, 3, 2])[0]
            is_open = day > date(2026, 11, 10) and rng.random() < 0.4 or rng.random() < 0.02
            tickets.append([a, day, rng.choices(["high", "normal", "low"], [1, 5, 3])[0], topic, "open" if is_open else "closed"])
            day += _days(rng, 10, 380)

        login = min(LAST_DAY, last_order + _days(rng, 0, 45))
        accounts.append([a, f"{rng.choice(WORDS_A)} {rng.choice(WORDS_B)} {a}", kind, region, segment,
                         int(rng.random() < 0.9), created, max(created, login)])

    # Same idea for "paid in the last 90 days": nobody's latest payment sits near the cutoff.
    latest = {}
    for n, p in enumerate(payments):
        if p[1] <= LAST_DAY and (p[4] not in latest or p[1] > payments[latest[p[4]]][1]):
            latest[p[4]] = n
    for n in latest.values():
        if date(2026, 8, 28) <= payments[n][1] <= date(2026, 9, 7):
            payments[n][1] += timedelta(days=12)
            for r in refunds:
                if r[0] == n + 1:
                    r[1] += timedelta(days=12)
    return dict(accounts=accounts, billing=billing, products=products, orders=orders, lines=lines, shipments=shipments,
                returns=returns, invoices=invoices, payments=payments, refunds=refunds, tickets=tickets, rates=_rates(rng))


def _cut(raw):
    """Drop everything after the last day, and give what's left clean ids in date order."""
    def keep(rows, day, needs=()):
        """Rows dated in range whose parents survived, sorted by date. Returns rows and an old-to-new id map."""
        kept = [(i, r) for i, r in enumerate(rows, 1) if r[day] <= LAST_DAY and all(r[c] in m for c, m in needs)]
        kept.sort(key=lambda x: (x[1][day], x[0]))
        for _, r in kept:
            for c, m in needs:
                r[c] = m[r[c]]
        return [r for _, r in kept], {old: new for new, (old, _) in enumerate(kept, 1)}

    t = dict(raw)
    # Accounts and billing customers carry their own id in column 0
    t["accounts"], acc = keep(raw["accounts"], 6)
    for n, r in enumerate(t["accounts"], 1):
        r[0] = n
    t["billing"], bil = keep(raw["billing"], 3, [(1, acc)])
    for n, r in enumerate(t["billing"], 1):
        r[0] = n
    t["orders"], orr = keep(raw["orders"], 2, [(1, acc)])
    for n, r in enumerate(t["orders"], 1):
        r[0] = n
    t["lines"], lin = keep(raw["lines"], 6, [(0, orr)])
    t["shipments"], _ = keep(raw["shipments"], 3, [(0, orr)])
    t["returns"], _ = keep(raw["returns"], 1, [(0, lin)])
    t["invoices"], inv = keep(raw["invoices"], 3, [(0, bil), (1, orr)])
    t["payments"], pay = keep(raw["payments"], 1, [(0, inv)])
    t["refunds"], _ = keep(raw["refunds"], 1, [(0, pay)])
    t["tickets"], _ = keep(raw["tickets"], 1, [(0, acc)])
    return t


def _version():
    """Changes whenever this file or the schema does, so an out-of-date database gets rebuilt."""
    return zlib.crc32(Path(__file__).read_bytes() + SCHEMA.read_bytes()) & 0x7FFFFFFF


def build(path=DB_PATH):
    """Create the database file, replacing any old one."""
    path = Path(path)
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    t = _cut(_generate(random.Random(20261201)))

    def text(v):
        return v.isoformat() if isinstance(v, date) else v

    def numbered(rows, width):
        return [(n, *map(text, r[:width])) for n, r in enumerate(rows, 1)]

    con = sqlite3.connect(tmp)
    con.executescript(SCHEMA.read_text())
    for table, rows in {
        "crm_accounts": [tuple(map(text, r)) for r in t["accounts"]],
        "billing_customers": [tuple(r[:3]) for r in t["billing"]],
        "products": t["products"],
        "orders": [tuple(map(text, r)) for r in t["orders"]],
        "order_lines": numbered(t["lines"], 6),
        "shipments": numbered(t["shipments"], 6),
        "deliveries": [(n, text(r[6])) for n, r in enumerate(t["shipments"], 1) if r[6] <= LAST_DAY],
        "returns": numbered(t["returns"], 4),
        "invoices": numbered(t["invoices"], 7),
        "payments": numbered(t["payments"], 4),
        "refunds": numbered(t["refunds"], 4),
        "tickets": numbered(t["tickets"], 5),
        "fx_rates": [r for r in t["rates"] if r[0] <= "2026-11"],
    }.items():
        con.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * len(rows[0]))})", rows)
    for table, col in [("billing_customers", "account_id"), ("orders", "account_id"), ("order_lines", "order_id"),
                       ("shipments", "order_id"), ("returns", "line_id"), ("invoices", "billing_id"), ("invoices", "order_id"),
                       ("payments", "invoice_id"), ("refunds", "payment_id"), ("tickets", "account_id"),
                       ("orders", "ordered_on"), ("invoices", "issued_on"), ("payments", "paid_on"), ("refunds", "refunded_on"),
                       ("shipments", "shipped_on"), ("tickets", "opened_on")]:
        con.execute(f"CREATE INDEX ix_{table}_{col} ON {table}({col})")
    con.execute("ANALYZE")
    con.execute(f"PRAGMA user_version = {_version()}")
    con.commit()
    con.close()
    tmp.replace(path)
    return path


def ensure(path=DB_PATH):
    path = Path(path)
    if path.exists():
        con = sqlite3.connect(path)
        current = con.execute("PRAGMA user_version").fetchone()[0] == _version()
        con.close()
        if current:
            return path
    return build(path)


ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}


def query(sql, path=DB_PATH, max_rows=50, max_steps=400_000_000):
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
