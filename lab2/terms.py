"""The one source for every definition. The text and the ontology are both generated from here.

A term is a name people use. It has one meaning, or two when two teams mean different things.
TERMS is in order: the first 10 are the core, the first 100 are the middle set, all 500 the large one.
"""

import re
from dataclasses import dataclass

from .facts import fact as F

SIZES = (10, 100, 500)


@dataclass(frozen=True)
class Meaning:
    id: str
    label: str  # "Net sales", or "Revenue (Sales)" when the term has two meanings
    facts: tuple


@dataclass(frozen=True)
class Term:
    id: str
    name: str
    meanings: tuple


def slug(name):
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def one(name, *facts):
    return Term(slug(name), name, (Meaning(slug(name), name, tuple(facts)),))


def two(name, **teams):
    return Term(slug(name), name, tuple(
        Meaning(f"{slug(name)}_{team.lower()}", f"{name} ({team})", (F("owner", team), *facts)) for team, facts in teams.items()))


TYPE, STATUS, SEGMENT = "crm_accounts.account_type", "orders.status", "crm_accounts.segment"
CHANNEL, LINE, KIND = "orders.channel", "order_lines.line_type", "invoices.kind"
ORDERED, ISSUED, PAID = "orders.ordered_on", "invoices.issued_on", "payments.paid_on"

ORDER_MONEY = [F("convert", "order_lines.unit_price", "orders.currency", ORDERED)]
INVOICE_MONEY = F("convert", "invoices.amount", "invoices.currency", ISSUED)
PAID_MONEY = F("convert", "payments.amount", "invoices.currency", PAID)
REFUND_MONEY = F("convert", "refunds.amount", "invoices.currency", "refunds.refunded_on")

CORE = [
    one("Customer account",
        F("is_a_thing", "crm_accounts.account_id"),
        F("only", TYPE, ["customer"]),
        F("do_not_use", "crm_accounts.is_active", "it is set when the account is created and never updated"),
        F("repeated_by", "crm_accounts", "orders"),
        F("repeated_by", "crm_accounts", "billing_customers"),
        F("repeated_by", "crm_accounts", "tickets")),
    one("Valid order",
        F("is_a_thing", "orders.order_id"),
        F("uses", "customer_account"),
        F("leave_out", STATUS, ["draft", "cancelled"]),
        F("period", ORDERED),
        F("repeated_by", "orders", "order_lines"),
        F("repeated_by", "orders", "shipments"),
        F("repeated_by", "orders", "invoices")),
    one("Wholesale order",
        F("kind_of", "valid_order"),
        F("only", CHANNEL, ["wholesale"]),
        F("exception", TYPE, "customer_account"),
        F("only", TYPE, ["customer", "partner"])),
    one("Net sales",
        F("is_an_amount"),
        F("uses", "valid_order"),
        F("formula", "`order_lines.quantity` × `order_lines.unit_price` − `order_lines.discount`"),
        F("leave_out", LINE, ["shipping", "gift_card"]),
        *ORDER_MONEY,
        F("period", ORDERED),
        F("repeated_by", "order_lines", "returns")),
    one("Wholesale sales",
        F("kind_of", "net_sales"),
        F("uses_instead", "wholesale_order", "valid_order"),
        F("exception", LINE, "net_sales"),
        F("leave_out", LINE, ["gift_card"])),
    one("Gross profit",
        F("is_an_amount"),
        F("uses", "net_sales"),
        F("formula", "net sales − `order_lines.quantity` × `products.unit_cost_usd`, over the same order lines"),
        F("in_dollars", "products.unit_cost_usd")),
    one("Billed amount",
        F("is_an_amount"),
        F("add_up", "invoices.amount"),
        F("leave_out", KIND, ["proforma"]),
        F("take_away_rows", KIND, ["credit_note"]),
        F("any_value", TYPE),
        INVOICE_MONEY,
        F("period", ISSUED),
        F("repeated_by", "invoices", "payments")),
    two("Active customer",
        Sales=[F("kind_of", "customer_account"), F("uses", "valid_order"), F("within", ORDERED, 12, "months")],
        Finance=[F("is_a_thing", "billing_customers.billing_id"), F("any_value", TYPE), F("within", PAID, 90, "days"),
                 F("repeated_by", "billing_customers", "invoices"), F("repeated_by", "invoices", "payments")]),
    two("Revenue",
        Sales=[F("kind_of", "billed_amount"), F("exception", KIND, "billed_amount"),
               F("leave_out", KIND, ["proforma", "credit_note"])],
        Finance=[F("is_an_amount"), F("add_up", "payments.amount"), F("period", PAID),
                 F("take_away", "refunds.amount", "refunds.refunded_on"), F("any_value", TYPE),
                 PAID_MONEY, REFUND_MONEY, F("repeated_by", "payments", "refunds")]),
    two("New customer",
        Sales=[F("kind_of", "customer_account"), F("period", "crm_accounts.created_on")],
        Finance=[F("is_a_thing", "billing_customers.billing_id"), F("any_value", TYPE), F("first_in_period", PAID),
                 F("repeated_by", "billing_customers", "invoices"), F("repeated_by", "invoices", "payments")]),
]

# --- Base things the larger sets build on -------------------------------------------------

BASES = [
    one("Issued invoice", F("is_a_thing", "invoices.invoice_id"), F("leave_out", KIND, ["proforma"]), F("any_value", TYPE),
        F("period", ISSUED), F("repeated_by", "invoices", "payments")),
    one("Payment received", F("is_a_thing", "payments.payment_id"), F("any_value", TYPE), F("period", PAID),
        F("repeated_by", "payments", "refunds")),
    one("Receipts", F("is_an_amount"), F("uses", "payment_received"), F("add_up", "payments.amount"), PAID_MONEY),
    one("Refund made", F("is_a_thing", "refunds.refund_id"), F("any_value", TYPE), F("period", "refunds.refunded_on")),
    one("Refund total", F("is_an_amount"), F("uses", "refund_made"), F("add_up", "refunds.amount"), REFUND_MONEY),
    one("Return", F("is_a_thing", "returns.return_id"), F("uses", "valid_order"), F("period", "returns.returned_on")),
    one("Returned units", F("is_a_quantity"), F("uses", "return"), F("add_up", "returns.quantity")),
    one("Outbound shipment", F("is_a_thing", "shipments.shipment_id"), F("uses", "valid_order"), F("period", "shipments.shipped_on")),
    one("Shipping cost", F("is_an_amount"), F("uses", "outbound_shipment"), F("add_up", "shipments.cost_usd"),
        F("in_dollars", "shipments.cost_usd")),
    one("Logged ticket", F("is_a_thing", "tickets.ticket_id"), F("any_value", TYPE), F("period", "tickets.opened_on")),
]

# --- Hand-written neighbors: the ones most easily mistaken for a core term ------------------

LOGIN, CREATED = "crm_accounts.last_login_on", "crm_accounts.created_on"
BILLED_THING = [F("is_a_thing", "billing_customers.billing_id"), F("any_value", TYPE),
                F("repeated_by", "billing_customers", "invoices"), F("repeated_by", "invoices", "payments")]

NEIGHBORS = [
    one("Active account", F("kind_of", "customer_account"), F("within", LOGIN, 30, "days")),
    one("Engaged account", F("kind_of", "customer_account"), F("within", LOGIN, 90, "days")),
    one("Dormant account", F("kind_of", "customer_account"), F("not_within", LOGIN, 12, "months")),
    one("New account", F("is_a_thing", "crm_accounts.account_id"), F("leave_out", TYPE, ["test"]), F("period", CREATED)),
    one("Channel partner", F("is_a_thing", "crm_accounts.account_id"), F("only", TYPE, ["partner"])),
    one("Trading account", F("is_a_thing", "crm_accounts.account_id"), F("only", TYPE, ["customer", "partner"])),
    one("Current buyer", F("kind_of", "customer_account"), F("uses", "valid_order"), F("within", ORDERED, 6, "months")),
    one("Regular buyer", F("kind_of", "customer_account"), F("uses", "valid_order"), F("within", ORDERED, 90, "days")),
    two("Lapsed customer",
        Sales=[F("kind_of", "customer_account"), F("uses", "valid_order"), F("not_within", ORDERED, 12, "months")],
        Finance=[*BILLED_THING, F("not_within", PAID, 180, "days")]),
    two("At-risk customer",
        Sales=[F("kind_of", "customer_account"), F("not_within", LOGIN, 60, "days")],
        Finance=[*BILLED_THING, F("not_within", PAID, 60, "days")]),
    two("Core customer",
        Sales=[F("kind_of", "active_customer_sales"), F("within", LOGIN, 30, "days")],
        Finance=[F("kind_of", "active_customer_finance"), F("at_least", "payments.amount", 1000)]),
    one("Paying customer", *BILLED_THING, F("within", PAID, 12, "months")),
    one("Billed customer", *BILLED_THING, F("leave_out", KIND, ["proforma"]), F("within", ISSUED, 90, "days")),
    one("First-time buyer", F("kind_of", "customer_account"), F("uses", "valid_order"), F("first_in_period", ORDERED)),
    one("Gross sales", F("is_an_amount"), F("uses", "valid_order"),
        F("formula", "`order_lines.quantity` × `order_lines.unit_price`"), F("leave_out", LINE, ["gift_card"]), *ORDER_MONEY),
    one("Order intake", F("kind_of", "net_sales"), F("exception", STATUS, "valid_order"), F("leave_out", STATUS, ["draft"])),
    one("Cash revenue", F("kind_of", "receipts"), F("only", "payments.method", ["card", "direct debit"])),
    one("Expected billings", F("kind_of", "billed_amount"), F("exception", KIND, "billed_amount"), F("leave_out", KIND, ["credit_note"])),
    one("Net receipts", F("is_an_amount"), F("uses", "receipts"), F("uses", "refund_total"),
        F("formula", "receipts − refund total"), F("only", "refunds.reason", ["damaged", "late delivery", "duplicate charge"])),
    one("Gross margin", F("share", "gross_profit", "net_sales")),
    one("Contribution", F("is_an_amount"), F("uses", "gross_profit"), F("uses", "shipping_cost"),
        F("formula", "gross profit − shipping cost")),
    one("Discount given", F("is_an_amount"), F("uses", "valid_order"), F("add_up", "order_lines.discount"),
        F("convert", "order_lines.discount", "orders.currency", ORDERED)),
    one("Freight income", F("kind_of", "net_sales"), F("exception", LINE, "net_sales"), F("only", LINE, ["shipping"])),
    one("Gift card sales", F("kind_of", "net_sales"), F("exception", LINE, "net_sales"), F("only", LINE, ["gift_card"])),
    one("Units sold", F("is_a_quantity"), F("uses", "valid_order"), F("add_up", "order_lines.quantity"), F("only", LINE, ["goods"])),
    one("Fulfilled order", F("kind_of", "valid_order"), F("only", STATUS, ["delivered"])),
    one("Placed order", F("kind_of", "valid_order"), F("exception", STATUS, "valid_order"), F("leave_out", STATUS, ["draft"])),
    two("Average order value",
        Sales=[F("average", "net_sales", "valid_order")],
        Finance=[F("average", "billed_amount", "issued_invoice")]),
    two("Late shipment",
        Operations=[F("kind_of", "outbound_shipment"), F("later_than", "deliveries.delivered_on", "shipments.promised_on")],
        Support=[F("kind_of", "outbound_shipment"), F("later_than", "deliveries.delivered_on", "shipments.promised_on"),
                 F("only", "orders.priority", ["rush"])]),
    two("Customer issue",
        Support=[F("kind_of", "logged_ticket"), F("leave_out", "tickets.topic", ["login"])],
        Operations=[F("kind_of", "logged_ticket"), F("only", "tickets.topic", ["delivery", "product"])]),
]

# --- Families: one everyday qualifier applied across the measures a team would report ------

SEGMENTS = {"Enterprise": "enterprise", "Mid-market": "mid-market", "Small-business": "small business"}


def order_family(q, *facts, account_types=None, have=()):
    """'Web' gives web order, web sales, web gross profit, and so on."""
    low = q[0].lower() + q[1:]
    s = slug(q)
    relax = [F("exception", TYPE, "customer_account"), F("only", TYPE, account_types)] if account_types else []
    out = [
        one(f"{q} order", F("kind_of", "valid_order"), *facts, *relax),
        one(f"{q} sales", F("kind_of", "net_sales"), F("uses_instead", f"{s}_order", "valid_order")),
        one(f"{q} gross profit", F("kind_of", "gross_profit"), F("uses_instead", f"{s}_sales", "net_sales")),
        one(f"{q} buyer", F("kind_of", "customer_account"), F("uses", f"{s}_order"), *relax, F("within", ORDERED, 12, "months")),
        one(f"Lapsed {low} buyer", F("kind_of", "customer_account"), F("uses", f"{s}_order"), *relax, F("not_within", ORDERED, 12, "months")),
        one(f"Average {low} order value", F("average", f"{s}_sales", f"{s}_order")),
        one(f"{q} order share", F("share", f"{s}_order", "valid_order")),
    ]
    return [t for t in out if t.id not in have]


def line_family(q, *facts):
    """The qualifier is on the order line, so sales count only the matching lines."""
    low, s = q[0].lower() + q[1:], slug(q)
    return [
        one(f"{q} order", F("kind_of", "valid_order"), *facts),
        one(f"{q} sales", F("kind_of", "net_sales"), *facts),
        one(f"{q} gross profit", F("kind_of", "gross_profit"), F("uses_instead", f"{s}_sales", "net_sales")),
        one(f"{q} buyer", F("kind_of", "customer_account"), F("uses", f"{s}_order"), F("within", ORDERED, 12, "months")),
        one(f"Lapsed {low} buyer", F("kind_of", "customer_account"), F("uses", f"{s}_order"), F("not_within", ORDERED, 12, "months")),
        one(f"{q} order share", F("share", f"{s}_order", "valid_order")),
        one(f"{q} sales share", F("share", f"{s}_sales", "net_sales")),
    ]


def invoice_family(q, *facts, relax=False):
    low, s = q[0].lower() + q[1:], slug(q)
    waive = [F("exception", KIND, "issued_invoice")] if relax else []
    waive_money = [F("exception", KIND, "billed_amount")] if relax else []
    return [
        one(f"{q} invoice", F("kind_of", "issued_invoice"), *waive, *facts),
        one(f"{q} billings", F("kind_of", "billed_amount"), *waive_money, *facts),
        one(f"{q} invoice share", F("share", f"{s}_invoice", "issued_invoice")),
        one(f"Average {low} invoice", F("average", f"{s}_billings", f"{s}_invoice")),
        one(f"{q} billed customer", F("kind_of", "billed_customer"), *([F("exception", KIND, "billed_customer")] if relax else []), *facts),
    ]


def payment_family(q, *facts):
    low, s = q[0].lower() + q[1:], slug(q)
    return [
        one(f"{q} payment", F("kind_of", "payment_received"), *facts),
        one(f"{q} receipts", F("kind_of", "receipts"), F("uses_instead", f"{s}_payment", "payment_received")),
        one(f"{q} payer", F("kind_of", "active_customer_finance"), *facts),
        one(f"Average {low} payment", F("average", f"{s}_receipts", f"{s}_payment")),
        one(f"{q} payment share", F("share", f"{s}_payment", "payment_received")),
    ]


def refund_family(q, *facts):
    low, s = q[0].lower() + q[1:], slug(q)
    return [
        one(f"{q} refund", F("kind_of", "refund_made"), *facts),
        one(f"{q} refund total", F("kind_of", "refund_total"), F("uses_instead", f"{s}_refund", "refund_made")),
        one(f"Average {low} refund", F("average", f"{s}_refund_total", f"{s}_refund")),
        one(f"{q} refund share", F("share", f"{s}_refund", "refund_made")),
    ]


def return_family(q, *facts):
    s = slug(q)
    return [
        one(f"{q} return", F("kind_of", "return"), *facts),
        one(f"{q} returned units", F("kind_of", "returned_units"), F("uses_instead", f"{s}_return", "return")),
        one(f"{q} return share", F("share", f"{s}_return", "return")),
    ]


def shipment_family(q, *facts):
    low, s = q[0].lower() + q[1:], slug(q)
    return [
        one(f"{q} shipment", F("kind_of", "outbound_shipment"), *facts),
        one(f"{q} shipping cost", F("kind_of", "shipping_cost"), F("uses_instead", f"{s}_shipment", "outbound_shipment")),
        one(f"Average {low} shipping cost", F("average", f"{s}_shipping_cost", f"{s}_shipment")),
        one(f"{q} shipment share", F("share", f"{s}_shipment", "outbound_shipment")),
    ]


def ticket_family(q, *facts):
    s = slug(q)
    return [
        one(f"{q} ticket", F("kind_of", "logged_ticket"), *facts),
        one(f"{q} ticket share", F("share", f"{s}_ticket", "logged_ticket")),
        one(f"{q} ticket raiser", F("kind_of", "customer_account"), F("uses", f"{s}_ticket"), F("within", "tickets.opened_on", 90, "days")),
    ]


def only(column, *values):
    return F("only", column, values)


def _families():
    """In the order they join the vocabulary: closest to the core terms first."""
    core_ids = {t.id for t in CORE}
    yield order_family("Wholesale", only(CHANNEL, "wholesale"), account_types=["customer", "partner"], have=core_ids)
    yield invoice_family("Wholesale", only(CHANNEL, "wholesale"))
    yield order_family("Partner", only(TYPE, "partner"), account_types=["partner"])
    yield payment_family("Wholesale", only(CHANNEL, "wholesale"))
    yield order_family("Marketplace", only(CHANNEL, "marketplace"))
    yield invoice_family("Standard", only(KIND, "standard"), relax=True)
    yield payment_family("Card", only("payments.method", "card"))
    yield order_family("Enterprise", only(SEGMENT, "enterprise"))
    yield refund_family("Goodwill", only("refunds.reason", "goodwill"))
    # Everything from here on is in the largest set only
    for q, v in {"Web": "web", "Phone": "phone"}.items():
        yield order_family(q, only(CHANNEL, v))
        yield invoice_family(q, only(CHANNEL, v))
        yield payment_family(q, only(CHANNEL, v))
        yield refund_family(q, only(CHANNEL, v))
        yield return_family(q, only(CHANNEL, v))
        yield shipment_family(q, only(CHANNEL, v))
    for q, v in SEGMENTS.items():
        if q != "Enterprise":
            yield order_family(q, only(SEGMENT, v))
        yield invoice_family(q, only(SEGMENT, v))
        yield payment_family(q, only(SEGMENT, v))
        yield refund_family(q, only(SEGMENT, v))
        yield return_family(q, only(SEGMENT, v))
        yield ticket_family(q, only(SEGMENT, v))
    yield order_family("Internal", only(TYPE, "internal"), account_types=["internal"])
    yield order_family("Rush", only("orders.priority", "rush"))
    yield order_family("Open", only(STATUS, "open"))
    yield order_family("Euro", only("orders.currency", "EUR"))
    yield order_family("Sterling", only("orders.currency", "GBP"))
    for c in ("packaging", "shelving", "safety", "cleaning"):
        yield line_family(c.title(), only("products.category", c))
        yield return_family(c.title(), only("products.category", c))
    yield line_family("Bulk", F("at_least", "order_lines.quantity", 50))
    yield line_family("Discounted", F("at_least", "order_lines.discount", 1))
    yield line_family("Small-quantity", F("below", "order_lines.quantity", 5))
    yield invoice_family("Credit note", only(KIND, "credit_note"), relax=True)
    yield invoice_family("Euro", only("invoices.currency", "EUR"))
    yield invoice_family("Sterling", only("invoices.currency", "GBP"))
    yield invoice_family("Marketplace", only(CHANNEL, "marketplace"))
    yield invoice_family("Partner", only(TYPE, "partner"))
    yield invoice_family("Large", F("at_least", "invoices.amount", 5000))
    yield invoice_family("Small", F("below", "invoices.amount", 250))
    for q, v in {"Bank transfer": "bank transfer", "Check": "check", "Direct debit": "direct debit"}.items():
        yield payment_family(q, only("payments.method", v))
    yield payment_family("Partner", only(TYPE, "partner"))
    yield payment_family("Marketplace", only(CHANNEL, "marketplace"))
    for q, v in {"Damaged-goods": "damaged", "Late-delivery": "late delivery", "Duplicate-charge": "duplicate charge"}.items():
        yield refund_family(q, only("refunds.reason", v))
    yield refund_family("Wholesale", only(CHANNEL, "wholesale"))
    for q, v in {"Damaged": "damaged", "Wrong-item": "wrong item", "Change-of-mind": "changed mind", "Faulty": "faulty"}.items():
        yield return_family(q, only("returns.reason", v))
    yield return_family("Wholesale", only(CHANNEL, "wholesale"))
    yield shipment_family("Wholesale", only(CHANNEL, "wholesale"))
    yield shipment_family("Rush", only("orders.priority", "rush"))
    for w in ("Dallas", "Reno", "Newark"):
        yield shipment_family(w, only("shipments.warehouse", w))
    for w in ("Bluebird", "Northline", "Swiftway"):
        yield shipment_family(w, only("shipments.carrier", w))
    for q, v in {"High-priority": "high", "Normal-priority": "normal", "Low-priority": "low"}.items():
        yield ticket_family(q, only("tickets.priority", v))
    for q in ("Billing", "Delivery", "Product", "Login"):
        yield ticket_family(q, only("tickets.topic", q.lower()))
    yield ticket_family("Open", only("tickets.status", "open"))
    yield payment_family("Overdue", F("later_than", PAID, "invoices.due_on"))
    yield payment_family("Euro", only("invoices.currency", "EUR"))
    yield payment_family("Sterling", only("invoices.currency", "GBP"))
    yield return_family("Marketplace", only(CHANNEL, "marketplace"))
    yield refund_family("Marketplace", only(CHANNEL, "marketplace"))
    for q, v in SEGMENTS.items():
        yield shipment_family(q, only(SEGMENT, v))


def _all():
    terms = CORE + BASES + NEIGHBORS + [t for family in _families() for t in family]
    assert len(terms) >= SIZES[-1], len(terms)
    return tuple(terms[:SIZES[-1]])


TERMS = _all()


def vocabulary(size):
    """The first `size` terms. Smaller sets sit inside larger ones."""
    if size not in SIZES:
        raise ValueError(f"size must be one of {SIZES}")
    return TERMS[:size]


def meanings(terms):
    return {m.id: m for t in terms for m in t.meanings}


__all__ = ["TERMS", "SIZES", "vocabulary", "meanings", "Term", "Meaning"]
