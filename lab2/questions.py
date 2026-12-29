"""The 40 questions, and 12 separate ones for the pilot.

Expected answers come from the reference SQL below. None are typed in. Each question also has
`wrong` SQL: a tempting mistake, which the tests check gives a different answer.
Nothing Claude sees, and nothing in the checker, imports this file.
"""

from . import data

ACC = "JOIN crm_accounts a ON a.account_id = o.account_id"
FX_ORDER = "JOIN fx_rates f ON f.currency = o.currency AND f.month = substr(o.ordered_on, 1, 7)"
FX_INVOICE = "JOIN fx_rates f ON f.currency = i.currency AND f.month = substr(i.issued_on, 1, 7)"
VALID = "a.account_type = 'customer' AND o.status NOT IN ('draft', 'cancelled')"
WHOLESALE = "a.account_type IN ('customer', 'partner') AND o.status NOT IN ('draft', 'cancelled') AND o.channel = 'wholesale'"
NET = "(l.quantity * l.unit_price - l.discount) * f.usd_per_unit"
COST = "l.quantity * p.unit_cost_usd"
GOODS = "l.line_type NOT IN ('shipping', 'gift_card')"
NOT_CARDS = "l.line_type NOT IN ('gift_card')"

Q1 = ("2026-01-01", "2026-03-31")
Q2 = ("2026-04-01", "2026-06-30")
Q3 = ("2026-07-01", "2026-09-30")
H1 = ("2026-01-01", "2026-06-30")
AUG, SEP, OCT, NOV = [(f"2026-{m:02d}-01", f"2026-{m:02d}-{d}") for m, d in ((8, 31), (9, 30), (10, 31), (11, 30))]
MAY = ("2026-05-01", "2026-05-31")


def between(col, period):
    return f"{col} BETWEEN '{period[0]}' AND '{period[1]}'"


def lines(what, period, scope=VALID, kinds=GOODS, extra="", tail="", fx=FX_ORDER):
    where = " AND ".join(x for x in (scope, kinds, between("o.ordered_on", period), extra) if x)
    return (f"SELECT {what} FROM order_lines l JOIN orders o ON o.order_id = l.order_id {ACC} "
            f"JOIN products p ON p.product_id = l.product_id {fx} WHERE {where} {tail}").strip()


def orders(what, period, scope=VALID, extra="", tail=""):
    where = " AND ".join(x for x in (scope, between("o.ordered_on", period), extra) if x)
    return f"SELECT {what} FROM orders o {ACC} WHERE {where} {tail}".strip()


def billed(period, extra="", what="SUM(CASE WHEN i.kind = 'credit_note' THEN -i.amount ELSE i.amount END * f.usd_per_unit)",
           kinds="i.kind <> 'proforma'", join="", fx=FX_INVOICE):
    where = " AND ".join(x for x in (kinds, between("i.issued_on", period), extra) if x)
    return (f"SELECT {what} FROM invoices i JOIN billing_customers b ON b.billing_id = i.billing_id "
            f"JOIN crm_accounts a ON a.account_id = b.account_id {fx} {join} WHERE {where}")


def revenue_sales(period, extra=""):
    return billed(period, extra, "SUM(i.amount * f.usd_per_unit)", "i.kind NOT IN ('proforma', 'credit_note')")


def revenue_finance(period, extra=""):
    more = f" AND {extra}" if extra else ""
    base = ("JOIN invoices i ON i.invoice_id = y.invoice_id JOIN billing_customers b ON b.billing_id = i.billing_id "
            "JOIN crm_accounts a ON a.account_id = b.account_id JOIN fx_rates f ON f.currency = i.currency AND f.month = substr({}, 1, 7)")
    return (f"SELECT (SELECT SUM(y.amount * f.usd_per_unit) FROM payments y {base.format('y.paid_on')} WHERE {between('y.paid_on', period)}{more})"
            f" - (SELECT SUM(r.amount * f.usd_per_unit) FROM refunds r JOIN payments y ON y.payment_id = r.payment_id "
            f"{base.format('r.refunded_on')} WHERE {between('r.refunded_on', period)}{more})")


def active_sales(what="COUNT(*)", extra="", tail=""):
    more = f" AND {extra}" if extra else ""
    return (f"SELECT {what} FROM crm_accounts a WHERE a.account_type = 'customer' AND EXISTS (SELECT 1 FROM orders o "
            f"WHERE o.account_id = a.account_id AND o.status NOT IN ('draft', 'cancelled') "
            f"AND o.ordered_on >= date('2026-12-01', '-12 months')){more} {tail}").strip()


def active_finance(what="COUNT(*)", extra="", tail=""):
    more = f" AND {extra}" if extra else ""
    return (f"SELECT {what} FROM billing_customers b JOIN crm_accounts a ON a.account_id = b.account_id WHERE EXISTS "
            f"(SELECT 1 FROM invoices i JOIN payments y ON y.invoice_id = i.invoice_id WHERE i.billing_id = b.billing_id "
            f"AND y.paid_on >= date('2026-12-01', '-90 days')){more} {tail}").strip()


def new_sales(period, extra=""):
    more = f" AND {extra}" if extra else ""
    return f"SELECT COUNT(*) FROM crm_accounts a WHERE a.account_type = 'customer' AND {between('a.created_on', period)}{more}"


def new_finance(period, extra=""):
    more = f" AND {extra}" if extra else ""
    return (f"SELECT COUNT(*) FROM (SELECT i.billing_id, MIN(y.paid_on) AS first_paid FROM payments y JOIN invoices i "
            f"ON i.invoice_id = y.invoice_id GROUP BY i.billing_id) x JOIN billing_customers b ON b.billing_id = x.billing_id "
            f"JOIN crm_accounts a ON a.account_id = b.account_id WHERE {between('x.first_paid', period)}{more}")


def ratio(top, bottom, scale=1):
    return f"SELECT {scale} * 1.0 * ({top}) / ({bottom})"


PROFIT = f"SUM({NET} - {COST})"
SALES = f"SUM({NET})"
TOP, LOW = "ORDER BY 2 DESC LIMIT 1", "ORDER BY 2 LIMIT 1"


def q(id, kind, unit, text, sql, wrong, terms):
    return dict(id=id, kind=kind, unit=unit, text=text, sql=[sql] if isinstance(sql, str) else list(sql), wrong=wrong, terms=terms)


def depends(id, *a, **k):
    return q(id, "depends", *a, **k)


def inherits(id, *a, **k):
    return q(id, "inherits", *a, **k)


def two(id, unit, text, sql, terms):
    return q(id, "two meanings", unit, text, sql, sql[0], terms)


def trap(id, *a, **k):
    return q(id, "trap", *a, **k)


ALL_TYPES = "o.status NOT IN ('draft', 'cancelled')"
CUSTOMERS_ONLY = "a.account_type = 'customer' AND o.status NOT IN ('draft', 'cancelled') AND o.channel = 'wholesale'"
JOIN_PAY = "JOIN payments y ON y.invoice_id = i.invoice_id"
NP, NS, VO = "gross_profit", "net_sales", "valid_order"
WO, WS, BA = "wholesale_order", "wholesale_sales", "billed_amount"

QUESTIONS = [
    # Definitions that depend on other definitions
    depends("D1", "usd", "What were our net sales in Q3 2026?", lines(SALES, Q3), lines(SALES, Q3, scope="o.status <> 'cancelled'"), [NS]),
    depends("D2", "usd", "What was our gross profit in Q3 2026?", lines(PROFIT, Q3), lines(PROFIT, Q3, scope=ALL_TYPES, kinds=""), [NP]),
    depends("D3", "usd", "What was our gross profit in the first half of 2026 from accounts in the West region?",
            lines(PROFIT, H1, extra="a.region = 'West'"), lines(PROFIT, H1, scope=ALL_TYPES, extra="a.region = 'West'"), [NP]),
    depends("D4", "percent", "What was gross profit as a percentage of net sales in October 2026?",
            lines(f"100.0 * {PROFIT} / {SALES}", OCT), lines(f"100.0 * {PROFIT} / {SALES}", OCT, kinds=""), [NP, NS]),
    depends("D5", "usd", "How much gross profit did cleaning products bring in during Q2 2026?",
            lines(PROFIT, Q2, extra="p.category = 'cleaning'"), lines(PROFIT, Q2, scope=ALL_TYPES, extra="p.category = 'cleaning'"), [NP]),
    depends("D6", "usd", "What were average net sales per valid order in Q2 2026?",
            ratio(lines(SALES, Q2), orders("COUNT(*)", Q2)), lines(f"AVG({NET})", Q2), [NS, VO]),
    depends("D7", "usd", "How much gross profit did mid-market accounts bring in during Q1 2026?",
            lines(PROFIT, Q1, extra="a.segment = 'mid-market'"), lines(PROFIT, Q1, scope=ALL_TYPES, extra="a.segment = 'mid-market'"), [NP]),
    depends("D8", "count", "How many valid orders did we take in August 2026?", orders("COUNT(*)", AUG), orders("COUNT(*)", AUG, scope=ALL_TYPES), [VO]),
    depends("D9", "usd", "By how much did net sales go up from Q2 2026 to Q3 2026?",
            f"SELECT ({lines(SALES, Q3)}) - ({lines(SALES, Q2)})",
            f"SELECT ({lines(SALES, Q3, scope=ALL_TYPES)}) - ({lines(SALES, Q2, scope=ALL_TYPES)})", [NS]),
    depends("D10", "usd", "What were net sales of safety products in September 2026?",
            lines(SALES, SEP, extra="p.category = 'safety'"), lines(SALES, SEP, scope=ALL_TYPES, extra="p.category = 'safety'"), [NS]),

    # Rules inherited from a broader term, with exceptions
    inherits("I1", "count", "How many wholesale orders did we take in Q3 2026?", orders("COUNT(*)", Q3, WHOLESALE), orders("COUNT(*)", Q3, CUSTOMERS_ONLY), [WO]),
    inherits("I2", "usd", "What were our wholesale sales in Q3 2026?", lines(SALES, Q3, WHOLESALE, NOT_CARDS), lines(SALES, Q3, WHOLESALE, GOODS), [WS]),
    inherits("I3", "usd", "What were wholesale sales to accounts in the South region in the first half of 2026?",
             lines(SALES, H1, WHOLESALE, NOT_CARDS, "a.region = 'South'"), lines(SALES, H1, CUSTOMERS_ONLY, NOT_CARDS, "a.region = 'South'"), [WS]),
    inherits("I4", "count", "How many wholesale orders came from enterprise accounts in Q2 2026?",
             orders("COUNT(*)", Q2, WHOLESALE, "a.segment = 'enterprise'"), orders("COUNT(*)", Q2, CUSTOMERS_ONLY, "a.segment = 'enterprise'"), [WO]),
    inherits("I5", "usd", "What were average wholesale sales per wholesale order in Q1 2026?",
             ratio(lines(SALES, Q1, WHOLESALE, NOT_CARDS), orders("COUNT(*)", Q1, WHOLESALE)),
             ratio(lines(SALES, Q1, WHOLESALE, GOODS), orders("COUNT(*)", Q1, WHOLESALE)), [WS, WO]),
    inherits("I6", "percent", "What percentage of wholesale sales in Q3 2026 came from partner accounts?",
             lines(f"100.0 * SUM(CASE WHEN a.account_type = 'partner' THEN {NET} ELSE 0 END) / {SALES}", Q3, WHOLESALE, NOT_CARDS),
             lines(f"100.0 * SUM(CASE WHEN a.account_type = 'partner' THEN {NET} ELSE 0 END) / {SALES}", Q3,
                   "o.channel = 'wholesale'", ""), [WS]),
    inherits("I7", "count", "How many different accounts placed a wholesale order in October 2026?",
             orders("COUNT(DISTINCT o.account_id)", OCT, WHOLESALE), orders("COUNT(DISTINCT o.account_id)", OCT, CUSTOMERS_ONLY), [WO]),
    inherits("I8", "usd", "What was revenue in May 2026, the way Sales defines it?", revenue_sales(MAY), billed(MAY), ["revenue_sales"]),
    inherits("I9", "usd", "Using Sales' definition, how much revenue came from accounts in the East region in Q3 2026?",
             revenue_sales(Q3, "a.region = 'East'"), billed(Q3, "a.region = 'East'"), ["revenue_sales"]),
    inherits("I10", "usd", "What were wholesale sales in November 2026?", lines(SALES, NOV, WHOLESALE, NOT_CARDS),
             lines(SALES, NOV, CUSTOMERS_ONLY, GOODS), [WS]),

    # Terms with two valid meanings
    two("T1", "count", "How many active customers do we have?", (active_sales(), active_finance()), ["active_customer_sales", "active_customer_finance"]),
    two("T2", "count", "How many active customers do we have in the West region?",
        (active_sales(extra="a.region = 'West'"), active_finance(extra="a.region = 'West'")), ["active_customer_sales", "active_customer_finance"]),
    two("T3", "count", "How many of our active customers are enterprise accounts?",
        (active_sales(extra="a.segment = 'enterprise'"), active_finance(extra="a.segment = 'enterprise'")),
        ["active_customer_sales", "active_customer_finance"]),
    two("T4", "usd", "What was our revenue in Q3 2026?", (revenue_sales(Q3), revenue_finance(Q3)), ["revenue_sales", "revenue_finance"]),
    two("T5", "usd", "What was our revenue in October 2026?", (revenue_sales(OCT), revenue_finance(OCT)), ["revenue_sales", "revenue_finance"]),
    two("T6", "usd", "How much revenue did mid-market accounts bring in during Q2 2026?",
        (revenue_sales(Q2, "a.segment = 'mid-market'"), revenue_finance(Q2, "a.segment = 'mid-market'")), ["revenue_sales", "revenue_finance"]),
    two("T7", "usd", "What was revenue from the North region in the first half of 2026?",
        (revenue_sales(H1, "a.region = 'North'"), revenue_finance(H1, "a.region = 'North'")), ["revenue_sales", "revenue_finance"]),
    two("T8", "count", "How many new customers did we win in Q3 2026?", (new_sales(Q3), new_finance(Q3)), ["new_customer_sales", "new_customer_finance"]),
    two("T9", "count", "How many new customers did we win in August 2026?", (new_sales(AUG), new_finance(AUG)), ["new_customer_sales", "new_customer_finance"]),
    two("T10", "count", "How many new customers did we win in the South region in the first half of 2026?",
        (new_sales(H1, "a.region = 'South'"), new_finance(H1, "a.region = 'South'")), ["new_customer_sales", "new_customer_finance"]),

    # Tempting mistakes: double counting, or mixing things that can't be combined
    trap("X1", "usd", "What was our billed amount in Q3 2026?", billed(Q3), billed(Q3, what="SUM(i.amount)", fx=""), [BA]),
    trap("X2", "usd", "What is the billed amount on the invoices issued in Q2 2026 that have received at least one payment?",
         billed(Q2, "EXISTS (SELECT 1 FROM payments y WHERE y.invoice_id = i.invoice_id)"),
         billed(Q2, join=JOIN_PAY), [BA]),
    trap("X3", "usd", "What were net sales in Q3 2026 on valid orders with at least one shipment from the Dallas warehouse?",
         lines(SALES, Q3, extra="EXISTS (SELECT 1 FROM shipments s WHERE s.order_id = o.order_id AND s.warehouse = 'Dallas')"),
         lines(SALES, Q3, extra="s.warehouse = 'Dallas'", fx=FX_ORDER + " JOIN shipments s ON s.order_id = o.order_id"), [NS]),
    trap("X4", "count", "How many valid orders in Q3 2026 included at least one shelving product?",
         orders("COUNT(*)", Q3, extra="EXISTS (SELECT 1 FROM order_lines l JOIN products p ON p.product_id = l.product_id "
                                      "WHERE l.order_id = o.order_id AND p.category = 'shelving')"),
         lines("COUNT(*)", Q3, kinds="", extra="p.category = 'shelving'"), [VO]),
    trap("X5", "count", "How many customer accounts opened a support ticket in Q3 2026?",
         f"SELECT COUNT(*) FROM crm_accounts a WHERE a.account_type = 'customer' AND EXISTS (SELECT 1 FROM tickets t WHERE "
         f"t.account_id = a.account_id AND {between('t.opened_on', Q3)})",
         f"SELECT COUNT(*) FROM crm_accounts a JOIN tickets t ON t.account_id = a.account_id WHERE a.account_type = 'customer' "
         f"AND {between('t.opened_on', Q3)}", ["customer_account"]),
    trap("X6", "usd", "For valid orders placed in Q2 2026 that included at least one safety product, what did all their shipments cost us in total?",
         orders("SUM(s.cost_usd)", Q2, extra="EXISTS (SELECT 1 FROM order_lines l JOIN products p ON p.product_id = l.product_id "
                                             "WHERE l.order_id = o.order_id AND p.category = 'safety')").replace(
             f" {ACC}", f" {ACC} JOIN shipments s ON s.order_id = o.order_id"),
         lines("SUM(s.cost_usd)", Q2, kinds="", extra="p.category = 'safety'", fx="JOIN shipments s ON s.order_id = o.order_id"), [VO]),
    trap("X7", "usd", "What was the billed amount in October 2026 for accounts that have more than one billing customer?",
         billed(OCT, "a.account_id IN (SELECT account_id FROM billing_customers GROUP BY account_id HAVING COUNT(*) > 1)"),
         billed(OCT, "b2.billing_id <> b.billing_id", join="JOIN billing_customers b2 ON b2.account_id = a.account_id"), [BA]),
    trap("X8", "count", "How many customer accounts do we have in the enterprise segment?",
         "SELECT COUNT(*) FROM crm_accounts a WHERE a.account_type = 'customer' AND a.segment = 'enterprise'",
         "SELECT COUNT(*) FROM crm_accounts a WHERE a.is_active = 1 AND a.segment = 'enterprise'", ["customer_account"]),
    trap("X9", "usd", "Using Finance's definition, what was revenue in Q2 2026?", revenue_finance(Q2),
         f"SELECT SUM(y.amount - COALESCE(r.amount, 0)) FROM payments y LEFT JOIN refunds r ON r.payment_id = y.payment_id "
         f"WHERE {between('y.paid_on', Q2)}", ["revenue_finance"]),
    trap("X10", "usd", "What was the billed amount, in US dollars, on invoices in euros in November 2026?", billed(NOV, "i.currency = 'EUR'"),
         billed(NOV, "i.currency = 'EUR'", what="SUM(CASE WHEN i.kind = 'credit_note' THEN -i.amount ELSE i.amount END)", fx=""), [BA]),
]

PILOT = [
    depends("P1", "usd", "What were our net sales in Q1 2026?", lines(SALES, Q1), lines(SALES, Q1, kinds=""), [NS]),
    depends("P2", "usd", "What was our gross profit in September 2026?", lines(PROFIT, SEP), lines(PROFIT, SEP, scope=ALL_TYPES), [NP]),
    depends("P3", "usd", "What were net sales to accounts in the East region in Q2 2026?",
            lines(SALES, Q2, extra="a.region = 'East'"), lines(SALES, Q2, scope=ALL_TYPES, extra="a.region = 'East'"), [NS]),
    inherits("P4", "count", "How many wholesale orders did we take in Q1 2026?", orders("COUNT(*)", Q1, WHOLESALE), orders("COUNT(*)", Q1, CUSTOMERS_ONLY), [WO]),
    inherits("P5", "usd", "What were our wholesale sales in Q2 2026?", lines(SALES, Q2, WHOLESALE, NOT_CARDS), lines(SALES, Q2, WHOLESALE, GOODS), [WS]),
    inherits("P6", "usd", "What was revenue in August 2026, the way Sales defines it?", revenue_sales(AUG), billed(AUG), ["revenue_sales"]),
    two("P7", "count", "How many active customers do we have in the South region?",
        (active_sales(extra="a.region = 'South'"), active_finance(extra="a.region = 'South'")), ["active_customer_sales", "active_customer_finance"]),
    two("P8", "usd", "What was our revenue in September 2026?", (revenue_sales(SEP), revenue_finance(SEP)), ["revenue_sales", "revenue_finance"]),
    two("P9", "count", "How many new customers did we win in Q2 2026?", (new_sales(Q2), new_finance(Q2)), ["new_customer_sales", "new_customer_finance"]),
    trap("P10", "usd", "What was our billed amount in Q1 2026?", billed(Q1), billed(Q1, what="SUM(i.amount)", fx=""), [BA]),
    trap("P11", "count", "How many valid orders in Q2 2026 included at least one packaging product?",
         orders("COUNT(*)", Q2, extra="EXISTS (SELECT 1 FROM order_lines l JOIN products p ON p.product_id = l.product_id "
                                      "WHERE l.order_id = o.order_id AND p.category = 'packaging')"),
         lines("COUNT(*)", Q2, kinds="", extra="p.category = 'packaging'"), [VO]),
    trap("P12", "usd", "What were net sales in October 2026 on valid orders with at least one shipment from the Reno warehouse?",
         lines(SALES, OCT, extra="EXISTS (SELECT 1 FROM shipments s WHERE s.order_id = o.order_id AND s.warehouse = 'Reno')"),
         lines(SALES, OCT, extra="s.warehouse = 'Reno'", fx=FX_ORDER + " JOIN shipments s ON s.order_id = o.order_id"), [NS]),
]


def expected(question):
    return [data.query(s)[1][0][0] for s in question["sql"]]
