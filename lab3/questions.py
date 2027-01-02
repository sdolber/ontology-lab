"""The 96 questions, and 16 separate ones for the difficulty check.

A question never names its term. It describes what the number is for, in other words than the definition uses.
Expected answers come from the reference SQL below. `wrong` is a tempting misreading, such as missing an
exception; the tests check it gives a different answer. Nothing Claude sees imports this file.
"""

import random

from lab2 import data
from lab2.questions import (ALL_TYPES, GOODS, H1, NOT_CARDS, PROFIT, Q1, Q2, Q3, SALES, VALID, WHOLESALE, active_finance, active_sales, billed,
                            lines, new_finance, new_sales, orders, ratio, revenue_finance, revenue_sales)

AUTUMN = ("2026-09-01", "2026-11-30")
WHEN = {Q1: "the first quarter of 2026", Q2: "the second quarter of 2026", Q3: "the third quarter of 2026",
        H1: "the first half of 2026", AUTUMN: "September through November 2026"}
WHO = {"": "", "a.region = 'West'": ", counting only accounts in the West region", "a.region = 'South'": ", counting only accounts in the South region",
       "a.region = 'East'": ", counting only accounts in the East region", "a.region = 'North'": ", counting only accounts in the North region",
       "a.segment = 'enterprise'": ", counting only enterprise accounts", "a.segment = 'mid-market'": ", counting only mid-market accounts",
       "a.segment = 'small business'": ", counting only small-business accounts"}
W, S, E, N, ENT, MID, SMALL = list(WHO)[1:]

PARTNER = "a.account_type = 'partner' AND o.status NOT IN ('draft', 'cancelled') AND o.channel = 'wholesale'"
COMMITTED = "a.account_type IN ('customer', 'partner') AND o.status <> 'draft' AND o.channel = 'wholesale'"
LOST = "a.account_type = 'customer' AND o.status = 'cancelled'"
ORDER_OF_INVOICE = "JOIN orders o ON o.order_id = i.order_id"
LATE = "EXISTS (SELECT 1 FROM deliveries d WHERE d.shipment_id = s.shipment_id AND d.delivered_on > s.promised_on)"


def and_(*parts):
    return " AND ".join(p for p in parts if p)


def paid(what, period, *extra):
    return (f"SELECT {what} FROM payments y JOIN invoices i ON i.invoice_id = y.invoice_id JOIN orders o ON o.order_id = i.order_id "
            f"JOIN billing_customers b ON b.billing_id = i.billing_id JOIN crm_accounts a ON a.account_id = b.account_id "
            f"JOIN fx_rates f ON f.currency = i.currency AND f.month = substr(y.paid_on, 1, 7) "
            f"WHERE {and_(f'y.paid_on BETWEEN {period[0]!r} AND {period[1]!r}', *extra)}")


RECEIPTS = "SUM(y.amount * f.usd_per_unit)"


def refunds(period, *extra):
    return (f"SELECT SUM(r.amount * f.usd_per_unit) FROM refunds r JOIN payments y ON y.payment_id = r.payment_id "
            f"JOIN invoices i ON i.invoice_id = y.invoice_id JOIN billing_customers b ON b.billing_id = i.billing_id "
            f"JOIN crm_accounts a ON a.account_id = b.account_id "
            f"JOIN fx_rates f ON f.currency = i.currency AND f.month = substr(r.refunded_on, 1, 7) "
            f"WHERE {and_(f'r.refunded_on BETWEEN {period[0]!r} AND {period[1]!r}', *extra)}")


def shipped(what, period, *extra):
    return (f"SELECT {what} FROM shipments s JOIN orders o ON o.order_id = s.order_id JOIN crm_accounts a ON a.account_id = o.account_id "
            f"WHERE {and_(f's.shipped_on BETWEEN {period[0]!r} AND {period[1]!r}', *extra)}")


def buyers(scope, since, who="", have="EXISTS"):
    """Accounts with, or without, an order in a window. Any `a.` rules apply to the account."""
    account = and_(*[p for p in scope.split(" AND ") if p.startswith("a.")], who)
    order = and_(*[p for p in scope.split(" AND ") if p.startswith("o.")])
    return (f"SELECT COUNT(*) FROM crm_accounts a WHERE {account} AND {have} (SELECT 1 FROM orders o WHERE o.account_id = a.account_id "
            f"AND {order} AND o.ordered_on >= {since})")


def non_payers(since, who=""):
    return (f"SELECT COUNT(*) FROM billing_customers b JOIN crm_accounts a ON a.account_id = b.account_id WHERE NOT EXISTS "
            f"(SELECT 1 FROM invoices i JOIN payments y ON y.invoice_id = i.invoice_id WHERE i.billing_id = b.billing_id AND y.paid_on >= {since})"
            + (f" AND {who}" if who else ""))


DIRECT = VALID + " AND o.channel IN ('web', 'phone')"
STAFF = "a.account_type = 'internal' AND o.status NOT IN ('draft', 'cancelled')"
LAST_90, LAST_180, LAST_YEAR = "date('2026-12-01', '-90 days')", "date('2026-12-01', '-180 days')", "date('2026-12-01', '-12 months')"
STANDARD = ("SUM(i.amount * f.usd_per_unit)", "i.kind = 'standard'")

# Each core term: unit, two ways to ask, the right SQL, a tempting wrong one. `p` is the period and `x` the filter
ASK = {
    "trade_commitment": ("count", [
        "Operations is working out how many people the trade desk needs. How many orders go into that count for {when}{who}?",
        "How many orders should I use when I plan trade desk headcount for {when}{who}?"],
        lambda p, x: orders("COUNT(*)", p, COMMITTED, x), lambda p, x: orders("COUNT(*)", p, WHOLESALE, x)),
    "trade_commitment_value": ("usd", [
        "What amount should I hold up against the trade desk's sales goals for {when}{who}?",
        "We're reviewing whether the trade desk hit its sales target. What figure counts for {when}{who}?"],
        lambda p, x: lines(SALES, p, COMMITTED, NOT_CARDS, x), lambda p, x: lines(SALES, p, WHOLESALE, NOT_CARDS, x)),
    "reseller_rush_order": ("count", [
        "I'm putting together the shift rota for Saturdays and Sundays. How many orders does it go by for {when}{who}?",
        "How many orders do we base weekend shifts on, for {when}{who}?"],
        lambda p, x: orders("COUNT(*)", p, and_(COMMITTED, "a.account_type = 'partner'", "o.priority = 'rush'"), x),
        lambda p, x: orders("COUNT(*)", p, and_(PARTNER, "o.priority = 'rush'"), x)),
    "reseller_take": ("usd", [
        "Resellers get money back from us once a year. What amount is that rebate worked out from, for {when}{who}?",
        "What's the base figure for the annual rebate we give resellers, for {when}{who}?"],
        lambda p, x: lines(PROFIT, p, PARTNER, NOT_CARDS, x), lambda p, x: lines(PROFIT, p, PARTNER, GOODS, x)),
    "direct_margin": ("usd", [
        "The people who sell by web and phone get a bonus. What amount is it based on for {when}{who}?",
        "What figure sets the bonus for the web and phone team, for {when}{who}?"],
        lambda p, x: lines(PROFIT, p, DIRECT, GOODS, x), lambda p, x: lines(PROFIT, p, DIRECT, NOT_CARDS, x)),
    "completed_sales": ("usd", [
        "The bank wants its usual quarterly statement from us. What amount do we report for {when}{who}?",
        "What amount goes on the statement we send the bank each quarter, for {when}{who}?"],
        lambda p, x: lines(SALES, p, "a.account_type = 'customer' AND o.status = 'delivered'", NOT_CARDS, x),
        lambda p, x: lines(SALES, p, "a.account_type = 'customer' AND o.status = 'delivered'", GOODS, x)),
    "house_account_usage": ("usd", [
        "How much should be charged to the budget for staff perks for {when}{who}?",
        "HR pays for staff perks out of its own budget. What's the charge for {when}{who}?"],
        lambda p, x: lines(SALES, p, STAFF, GOODS, x), lambda p, x: lines(SALES, p, STAFF, NOT_CARDS, x)),
    "lost_order_value": ("usd", [
        "We look at cancellations every month. What amount would that review show for {when}{who}?",
        "What's the total for the regular monthly look at cancellations, for {when}{who}?"],
        lambda p, x: lines(SALES, p, LOST, NOT_CARDS, x), lambda p, x: lines(SALES, p, LOST + " AND o.channel = 'wholesale'", NOT_CARDS, x)),
    "steady_buyer": ("count", [
        "We're about to invite people to join the loyalty program. How many accounts get an invitation as of today{who}?",
        "How many accounts qualify right now for an invite to our loyalty program{who}?"],
        lambda p, x: buyers(DIRECT, p, x), lambda p, x: buyers(VALID, p, x), LAST_90),
    "trade_regular": ("count", [
        "Some accounts get a rep of their own. How many qualify for a dedicated one today{who}?",
        "How many accounts should be given their own dedicated rep, going by today's data{who}?"],
        lambda p, x: buyers(WHOLESALE, p, x), lambda p, x: buyers(VALID + " AND o.channel = 'wholesale'", p, x), LAST_90),
    "trade_billings": ("usd", [
        "We insure our trade credit, and the insurer sets a premium. What amount is it based on for {when}{who}?",
        "What amount do we declare for the trade credit insurance premium, for {when}{who}?"],
        lambda p, x: billed(p, and_("o.channel = 'wholesale'", x), join=ORDER_OF_INVOICE), lambda p, x: billed(p, x)),
    "reseller_gross_billings": ("usd", [
        "I'm checking whether resellers are within their credit limits. What total do I use for {when}{who}?",
        "What amount do we compare with resellers' credit limits when we check them, for {when}{who}?"],
        lambda p, x: billed(p, and_("o.channel = 'wholesale' AND a.account_type = 'partner'", x), *STANDARD, join=ORDER_OF_INVOICE),
        lambda p, x: billed(p, and_("a.account_type = 'partner'", x), *STANDARD)),
    "credit_issued": ("usd", [
        "The auditors are testing how accurate our billing is. What total do they look at for {when}{who}?",
        "What amount goes into the audit of billing accuracy for {when}{who}?"],
        lambda p, x: billed(p, x, "SUM(i.amount * f.usd_per_unit)", "i.kind = 'credit_note'"), lambda p, x: billed(p, x)),
    "overdue_receipts": ("usd", [
        "How did the collections team do on its scorecard for {when}{who}? I need the dollar amount.",
        "What dollar amount goes on the scorecard for the collections team, for {when}{who}?"],
        lambda p, x: paid(RECEIPTS, p, "y.paid_on > i.due_on", x), lambda p, x: paid(RECEIPTS, p, x)),
    "electronic_trade_receipts": ("usd", [
        "I want to verify what the payment processor is charging us. What volume should its fee be based on for {when}{who}?",
        "What amount do we use to check the fee from our payment processor, for {when}{who}?"],
        lambda p, x: paid(RECEIPTS, p, "o.channel = 'wholesale' AND y.method <> 'check'", x), lambda p, x: paid(RECEIPTS, p, "y.method <> 'check'", x)),
    "service_failure_refunds": ("usd", [
        "The quality report says what poor service costs us. What's the amount for {when}{who}?",
        "How much did poor service cost us for {when}{who}, going by the quality report?"],
        lambda p, x: refunds(p, "r.reason <> 'goodwill'", x), lambda p, x: refunds(p, x)),
    "rush_delivery_spend": ("usd", [
        "We're deciding what to charge for express delivery. What cost is that price based on, for {when}{who}?",
        "What spend do we look at when we set the express delivery price, for {when}{who}?"],
        lambda p, x: shipped("SUM(s.cost_usd)", p, VALID, "o.priority = 'rush'", x), lambda p, x: shipped("SUM(s.cost_usd)", p, ALL_TYPES, "o.priority = 'rush'", x)),
    "trade_delivery_spend": ("usd", [
        "We're about to renegotiate the freight contract for trade. What spend do we bring to the talks for {when}{who}?",
        "What spend figure do we take into the talks on the trade freight contract, for {when}{who}?"],
        lambda p, x: shipped("SUM(s.cost_usd)", p, WHOLESALE, x), lambda p, x: shipped("SUM(s.cost_usd)", p, VALID, "o.channel = 'wholesale'", x)),
    "active_customer": ("count", [
        "I'm updating the fact sheet about the company. How many customers should it say we have today{who}?",
        "What customer number belongs on our company fact sheet as of today{who}?"],
        (lambda p, x: active_sales(extra=x).replace(LAST_YEAR, p[0]), lambda p, x: active_finance(extra=x).replace(LAST_90, p[1])), None, (LAST_YEAR, LAST_90)),
    "revenue": ("usd", [
        "What income should the board pack show for {when}{who}?",
        "I'm preparing the board pack. What's the income figure for {when}{who}?"],
        (revenue_sales, revenue_finance), None),
    "new_customer": ("count", [
        "The annual plan sets a target for growth. How many count toward it for {when}{who}?",
        "How are we doing against the growth target in this year's plan? Give me the number for {when}{who}."],
        (new_sales, new_finance), None),
    "lapsed_customer": ("count", [
        "Marketing is about to run the win-back campaign. How many go on its mailing list as of today{who}?",
        "How many should we mail for the win-back campaign, going by today's data{who}?"],
        (lambda p, x: buyers(VALID, p[0], x, "NOT EXISTS"), lambda p, x: non_payers(p[1], x)), None, (LAST_YEAR, LAST_180)),
    "average_deal_size": ("usd", [
        "The sales forecast relies on an average. What is it for {when}{who}?",
        "What average should I put into the sales forecast, based on {when}{who}?"],
        (lambda p, x: ratio(lines(SALES, p, extra=x), orders("COUNT(*)", p, extra=x)), lambda p, x: ratio(billed(p, x), billed(p, x, "COUNT(*)"))), None),
    "late_delivery": ("count", [
        "We're meeting the carriers about their service levels. How many do we raise with them for {when}{who}?",
        "How many go into the service-level review we hold with the carriers, for {when}{who}?"],
        (lambda p, x: shipped("COUNT(*)", p, VALID, LATE, x), lambda p, x: shipped("COUNT(*)", p, VALID, LATE, "o.priority = 'rush'", x)), None),
}

# (period, filter) for the four main questions and the check question. Window terms only vary by filter
DATED = [[(Q3, ""), (Q2, W), (AUTUMN, ENT), (H1, S), (Q1, E)], [(H1, ""), (Q3, E), (Q1, MID), (AUTUMN, N), (Q2, S)],
         [(AUTUMN, ""), (Q1, S), (Q2, SMALL), (Q3, N), (H1, W)], [(Q2, ""), (AUTUMN, E), (H1, MID), (Q3, W), (Q1, N)]]
ROLLING = [(None, ""), (None, W), (None, MID), (None, S), (None, E)]
SKIP_CHECK = {"trade_commitment_value", "reseller_rush_order", "lost_order_value", "credit_issued", "service_failure_refunds", "trade_delivery_spend",
              "new_customer", "average_deal_size"}


def _shift(since, days):
    """A window's start, moved a day. "In the last 90 days" can fairly be read a day either way, and all three are accepted."""
    move = lambda s: s[:-1] + f", '{days:+d} days')"  # noqa: E731
    return tuple(map(move, since)) if isinstance(since, tuple) else move(since)


def _build():
    main, check = [], []
    for n, (term, spec) in enumerate(ASK.items()):
        unit, wordings, right, wrong = spec[:4]
        window = spec[4] if len(spec) > 4 else None
        right = right if isinstance(right, tuple) else (right,)
        for k, (period, who) in enumerate(ROLLING if window else DATED[n % len(DATED)]):
            if k == 4 and term in SKIP_CHECK:
                continue
            text = wordings[k % 2].format(when=WHEN.get(period), who=WHO[who])
            starts = [window, _shift(window, 1), _shift(window, -1)] if window else [period]
            (check if k == 4 else main).append(dict(
                id=f"C{len(check) + 1}" if k == 4 else f"M{len(main) + 1}", term=term, unit=unit, text=text,
                kind="two meanings" if len(right) == 2 else "one meaning",
                sql=[[r(s, who) for s in starts] for r in right], wrong=wrong(starts[0], who) if wrong else None))
    random.Random(11).shuffle(main)  # the order they run in, so a run stopped by the cap is still a fair sample
    return main, check


QUESTIONS, CHECK = _build()


def value(sql):
    return data.query(sql)[1][0][0]


def expected(question):
    """For each meaning, the (lowest, highest) acceptable value. They only differ for rolling windows."""
    out = []
    for readings in question["sql"]:
        values = [value(s) for s in readings]
        out.append((min(values), max(values)))
    return out
