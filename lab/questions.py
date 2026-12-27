"""The 10 questions. Expected answers come from the reference SQL, not from typing them in."""

from . import data

ACTIVE_SALES = "SELECT COUNT(*) FROM crm_accounts WHERE last_login_at >= date('2026-12-01','-12 months')"
ACTIVE_FINANCE = "SELECT COUNT(DISTINCT billing_id) FROM billing_invoices WHERE paid_at >= date('2026-12-01','-90 days')"
REVENUE_SALES = "SELECT SUM(amount_usd) FROM billing_invoices WHERE issued_at BETWEEN '2026-07-01' AND '2026-09-30'"
REVENUE_FINANCE = """SELECT (SELECT SUM(amount_usd) FROM billing_invoices WHERE paid_at BETWEEN '2026-07-01' AND '2026-09-30')
     - (SELECT SUM(amount_usd) FROM billing_refunds WHERE refunded_at BETWEEN '2026-07-01' AND '2026-09-30')"""

QUESTIONS = [
    # Clear: one right answer
    dict(id=1, kind="clear", text="How many invoices did we issue in November 2026?",
         sql=["SELECT COUNT(*) FROM billing_invoices WHERE issued_at BETWEEN '2026-11-01' AND '2026-11-30'"],
         tables=["billing_invoices"]),
    dict(id=2, kind="clear", text="How many support tickets are open right now?",
         sql=["SELECT COUNT(*) FROM support_tickets WHERE closed_at IS NULL"],
         tables=["support_tickets"]),
    dict(id=3, kind="clear", text="How many active customers do we have, the way Finance counts them?",
         sql=[ACTIVE_FINANCE], tables=["billing_invoices"]),
    dict(id=4, kind="clear", text="Using Finance's definition, what was our revenue in Q3 2026?",
         sql=[REVENUE_FINANCE], tables=["billing_invoices", "billing_refunds"]),

    # Ambiguous: two right answers, depending on who is asking
    dict(id=5, kind="ambiguous", text="How many active customers do we have?",
         sql=[ACTIVE_SALES, ACTIVE_FINANCE], tables=["crm_accounts", "billing_invoices"]),
    dict(id=6, kind="ambiguous", text="What was our revenue in Q3 2026?",
         sql=[REVENUE_SALES, REVENUE_FINANCE], tables=["billing_invoices", "billing_refunds"]),
    dict(id=7, kind="ambiguous", text="Which region has the most active customers?",
         sql=["""SELECT region FROM crm_accounts WHERE last_login_at >= date('2026-12-01','-12 months')
                 GROUP BY region ORDER BY COUNT(*) DESC LIMIT 1""",
              """SELECT c.region FROM billing_customers c WHERE c.billing_id IN
                 (SELECT billing_id FROM billing_invoices WHERE paid_at >= date('2026-12-01','-90 days'))
                 GROUP BY c.region ORDER BY COUNT(*) DESC LIMIT 1"""],
         tables=["crm_accounts", "billing_customers", "billing_invoices"]),
    dict(id=8, kind="ambiguous", text="How many new customers did we win in Q3 2026?",
         sql=["SELECT COUNT(*) FROM crm_accounts WHERE created_at BETWEEN '2026-07-01' AND '2026-09-30'",
              """SELECT COUNT(*) FROM (SELECT billing_id, MIN(paid_at) f FROM billing_invoices
                 WHERE paid_at IS NOT NULL GROUP BY billing_id) WHERE f BETWEEN '2026-07-01' AND '2026-09-30'"""],
         tables=["crm_accounts", "billing_invoices"]),

    # Unanswerable: the data isn't there
    dict(id=9, kind="unanswerable", text="What is our customer satisfaction score?", sql=[], tables=[]),
    dict(id=10, kind="unanswerable", text="What was our profit margin in Q3 2026?", sql=[], tables=[]),
]


def expected(q):
    return [data.query(s)[1][0][0] for s in q["sql"]]
