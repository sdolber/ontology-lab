"""The one source for every definition in the third lab. Both formats are generated from here.

It reuses the second lab's fact kinds and database, and adds one kind of fact: what a term is for.
Questions describe a term by its use, not its name, so the definition has to be found first.

TERMS is in order: supporting terms, the 24 core terms, lookalikes, then filler.
The first 100 are the small set and all 1,500 the large one.
"""

from lab2 import terms as lab2
from lab2.facts import KINDS, refs
from lab2.facts import fact as F
from lab2.render import normal
from lab2.terms import (CHANNEL, CREATED, INVOICE_MONEY, ISSUED, KIND, LINE, LOGIN, ORDER_MONEY, ORDERED, PAID, PAID_MONEY, REFUND_MONEY,
                        SEGMENT, STATUS, TYPE, Meaning, Term, meanings, one, only, slug, two)

KINDS.setdefault("used_for", ("Used for: {purpose}.", dict(purpose="txt")))

SIZES = (100, 1500)
METHOD, REASON, PRIORITY = "payments.method", "refunds.reason", "orders.priority"
SHIPPED, REGION = "shipments.shipped_on", "crm_accounts.region"


def use(purpose):
    return F("used_for", purpose)


def kind(parent):
    return F("kind_of", parent)


def swap(new, old):
    return F("uses_instead", new, old)


def relax(column, source, *new):
    """An exception to an inherited rule, and the rule that takes its place."""
    return [F("exception", column, source), *new]


def without(column, *values):
    return F("leave_out", column, values)


def types(*values, source="customer_account"):
    return relax(TYPE, source, only(TYPE, *values))


def with_use(term, purpose):
    return Term(term.id, term.name, tuple(Meaning(m.id, m.label, (use(purpose), *m.facts)) for m in term.meanings))


OLD = {t.id: t for t in lab2.CORE + lab2.BASES}
BILLED_THING = lab2.BILLED_THING

SUPPORT = [with_use(OLD[i], p) for i, p in {
    "customer_account": "the account total on the intranet home page",
    "valid_order": "the daily order count on the office screen",
    "wholesale_order": "the trade order count in the channel overview",
    "net_sales": "the sales line in the weekly email",
    "wholesale_sales": "the trade line in the weekly email",
    "gross_profit": "the profit line in the weekly email",
    "billed_amount": "the month-end billing summary",
    "issued_invoice": "the invoice count in the month-end billing summary",
    "payment_received": "the payment count in the cash log",
    "receipts": "the daily cash log",
    "refund_made": "the refund count in the cash log",
    "refund_total": "the refund line in the cash log",
    "outbound_shipment": "the parcel count on the warehouse screen",
    "shipping_cost": "the carrier line in the operations report",
}.items()] + [
    one("Wholesale gross profit", use("the trade profit line in the weekly email"), kind("gross_profit"), swap("wholesale_sales", "net_sales")),
    one("Reseller order", use("the reseller order count in the channel overview"), kind("wholesale_order"), *types("partner", source="wholesale_order")),
    one("Direct order", use("the web and phone order count in the channel overview"), kind("valid_order"), without(CHANNEL, "wholesale", "marketplace")),
    one("Fulfilled order", use("the finished order count on the warehouse screen"), kind("valid_order"), only(STATUS, "delivered")),
    one("Staff order", use("the staff order count in the HR newsletter"), kind("valid_order"), *types("internal")),
    one("Lost order", use("the cancelled order count on the office screen"), kind("valid_order"), *relax(STATUS, "valid_order", only(STATUS, "cancelled"))),
    one("Rush order", use("the express order count on the warehouse screen"), kind("valid_order"), only(PRIORITY, "rush")),
    one("Overdue payment", use("the late payment count in the cash log"), kind("payment_received"), F("later_than", PAID, "invoices.due_on")),
]

LATE = F("later_than", "deliveries.delivered_on", "shipments.promised_on")
NO_DRAFTS = relax(STATUS, "valid_order", without(STATUS, "draft"))

CORE = [
    one("Trade commitment", use("the staffing plan for the trade desk"), kind("wholesale_order"), *NO_DRAFTS),
    one("Trade commitment value", use("the trade desk's sales targets"), kind("wholesale_sales"), swap("trade_commitment", "wholesale_order")),
    one("Reseller rush order", use("the weekend shift schedule"), kind("trade_commitment"), *types("partner", source="wholesale_order"), only(PRIORITY, "rush")),
    one("Reseller take", use("the yearly reseller rebate"), kind("wholesale_gross_profit"), swap("reseller_order", "wholesale_order")),
    one("Direct margin", use("the web and phone team's bonus"), kind("gross_profit"), swap("direct_order", "valid_order")),
    one("Completed sales", use("the quarterly statement to the bank"), kind("net_sales"), swap("fulfilled_order", "valid_order"),
        *relax(LINE, "net_sales", without(LINE, "gift_card"))),
    one("House account usage", use("the charge to the staff perks budget"), kind("net_sales"), swap("staff_order", "valid_order")),
    one("Lost order value", use("the monthly cancellations review"), kind("wholesale_sales"), swap("lost_order", "wholesale_order")),
    one("Steady buyer", use("invitations to the loyalty program"), kind("customer_account"), F("uses", "direct_order"), F("within", ORDERED, 90, "days")),
    one("Trade regular", use("deciding which accounts get a dedicated rep"), kind("customer_account"), F("uses", "wholesale_order"), *types("customer", "partner"),
        F("within", ORDERED, 90, "days")),
    one("Trade billings", use("the premium on the trade credit insurance"), kind("billed_amount"), only(CHANNEL, "wholesale")),
    one("Reseller gross billings", use("checking resellers' credit limits"), kind("trade_billings"), only(TYPE, "partner"),
        *relax(KIND, "billed_amount", only(KIND, "standard"))),
    one("Credit issued", use("the billing accuracy audit"), kind("billed_amount"), *relax(KIND, "billed_amount", only(KIND, "credit_note"))),
    one("Overdue receipts", use("the collections team's scorecard"), kind("receipts"), swap("overdue_payment", "payment_received")),
    one("Electronic trade receipts", use("checking the payment processor's fee"), kind("receipts"), only(CHANNEL, "wholesale"), without(METHOD, "check")),
    one("Service-failure refunds", use("the cost of poor service in the quality report"), kind("refund_total"), without(REASON, "goodwill")),
    one("Rush delivery spend", use("setting the price of express delivery"), kind("shipping_cost"), swap("rush_order", "valid_order"), F("period", SHIPPED)),
    one("Trade delivery spend", use("the trade freight contract talks"), kind("shipping_cost"), swap("wholesale_order", "valid_order"), F("period", SHIPPED)),
    two("Active customer",
        Sales=[use("the customer number on the company fact sheet"), kind("customer_account"), F("uses", "valid_order"), F("within", ORDERED, 12, "months")],
        Finance=[use("the customer number on the company fact sheet"), *BILLED_THING, F("within", PAID, 90, "days")]),
    two("Revenue",
        Sales=[use("the income figure in the board pack"), kind("billed_amount"), *relax(KIND, "billed_amount", without(KIND, "proforma", "credit_note"))],
        Finance=[use("the income figure in the board pack"), F("is_an_amount"), F("add_up", "payments.amount"), F("period", PAID),
                 F("take_away", "refunds.amount", "refunds.refunded_on"), F("any_value", TYPE), PAID_MONEY, REFUND_MONEY,
                 F("repeated_by", "payments", "refunds")]),
    two("New customer",
        Sales=[use("the growth target in the annual plan"), kind("customer_account"), F("period", CREATED)],
        Finance=[use("the growth target in the annual plan"), *BILLED_THING, F("first_in_period", PAID)]),
    two("Lapsed customer",
        Sales=[use("the mailing list for the win-back campaign"), kind("customer_account"), F("uses", "valid_order"), F("not_within", ORDERED, 12, "months")],
        Finance=[use("the mailing list for the win-back campaign"), *BILLED_THING, F("not_within", PAID, 180, "days")]),
    two("Average deal size",
        Sales=[use("the average in the sales forecast"), F("average", "net_sales", "valid_order")],
        Finance=[use("the average in the sales forecast"), F("average", "billed_amount", "issued_invoice")]),
    two("Late delivery",
        Operations=[use("the service-level review with the carriers"), kind("outbound_shipment"), LATE, F("period", SHIPPED)],
        Support=[use("the service-level review with the carriers"), kind("outbound_shipment"), LATE, only(PRIORITY, "rush"), F("period", SHIPPED)]),
]


# --- Lookalikes: five per core term. A similar name or use, and a different rule ------------------
# The first two of each join the small set. The rest join the large one.

def accounts(window, *more, kinds=None, uses="valid_order", column=ORDERED, unit="days", fact="within"):
    return [kind("customer_account"), F("uses", uses), *(types(*kinds) if kinds else []), F(fact, column, window, unit), *more]


def payers(window, *more, fact="within", unit="days"):
    return [*BILLED_THING, F(fact, PAID, window, unit), *more]


LOOKALIKES = {
    "trade_commitment": [
        ("Trade booking", "the training plan for the trade desk", [kind("wholesale_order"), *relax(STATUS, "valid_order", without(STATUS, "cancelled"))]),
        ("Trade backlog", "the overtime plan for the trade desk", [kind("wholesale_order"), only(STATUS, "open")]),
        ("Desk commitment", "the staffing plan for the phone desk", [kind("valid_order"), only(CHANNEL, "phone"), *NO_DRAFTS]),
        ("Marketplace commitment", "the staffing plan for the marketplace desk", [kind("valid_order"), only(CHANNEL, "marketplace"), *NO_DRAFTS]),
        ("Trade enquiry", "the headset budget for the trade desk", [kind("wholesale_order"), *relax(STATUS, "valid_order", only(STATUS, "draft"))])],
    "trade_commitment_value": [
        ("Trade booking value", "the trade desk's stretch targets", [kind("wholesale_sales"), swap("trade_booking", "wholesale_order")]),
        ("Trade backlog value", "the trade desk's pipeline targets", [kind("wholesale_sales"), swap("trade_backlog", "wholesale_order")]),
        ("Desk commitment value", "the phone desk's sales targets", [kind("net_sales"), swap("desk_commitment", "valid_order")]),
        ("Marketplace commitment value", "the marketplace desk's sales targets", [kind("net_sales"), swap("marketplace_commitment", "valid_order")]),
        ("Trade enquiry value", "the trade desk's quote targets", [kind("wholesale_sales"), swap("trade_enquiry", "wholesale_order")])],
    "reseller_rush_order": [
        ("Trade rush order", "the evening shift schedule", [kind("trade_commitment"), only(PRIORITY, "rush")]),
        ("Direct rush order", "the early shift schedule", [kind("direct_order"), only(PRIORITY, "rush")]),
        ("Reseller standard order", "the weekday shift schedule", [kind("trade_commitment"), *types("partner", source="wholesale_order"), only(PRIORITY, "standard")]),
        ("Reseller open order", "the holiday shift schedule", [kind("reseller_order"), only(STATUS, "open")]),
        ("Reseller rush delivery", "the weekend van schedule", [kind("reseller_order"), only(PRIORITY, "rush"), only(STATUS, "delivered")])],
    "reseller_take": [
        ("Trade customer take", "the yearly trade customer rebate", [kind("wholesale_gross_profit"), swap("trade_customer_order", "wholesale_order")]),
        ("Reseller goods take", "the yearly reseller gift", [kind("gross_profit"), swap("reseller_order", "valid_order")]),
        ("Reseller sales", "the yearly reseller ranking", [kind("wholesale_sales"), swap("reseller_order", "wholesale_order")]),
        ("Reseller rush take", "the yearly reseller surcharge review", [kind("wholesale_gross_profit"), swap("reseller_rush_order", "wholesale_order")]),
        ("Trade commitment take", "the yearly trade desk rebate", [kind("wholesale_gross_profit"), swap("trade_commitment", "wholesale_order")])],
    "direct_margin": [
        ("Direct sales", "the web and phone team's commission", [kind("net_sales"), swap("direct_order", "valid_order")]),
        ("Web margin", "the web designers' bonus", [kind("gross_profit"), swap("web_only_order", "valid_order")]),
        ("Direct rush margin", "the web and phone team's holiday party fund", [kind("gross_profit"), swap("direct_rush_order", "valid_order")]),
        ("Completed direct margin", "the web and phone team leader's bonus", [kind("direct_margin"), only(STATUS, "delivered")]),
        ("Direct full margin", "the web and phone team's equipment budget", [kind("direct_margin"), *relax(LINE, "net_sales", without(LINE, "gift_card"))])],
    "completed_sales": [
        ("Completed goods sales", "the quarterly statement to the landlord", [kind("net_sales"), swap("fulfilled_order", "valid_order")]),
        ("Open order sales", "the quarterly forecast for the bank", [kind("net_sales"), swap("unfinished_order", "valid_order")]),
        ("Completed full sales", "the quarterly statement to the tax adviser", [kind("completed_sales"), *relax(LINE, "completed_sales", F("any_value", LINE))]),
        ("Completed trade sales", "the quarterly statement to the trade insurer", [kind("wholesale_sales"), only(STATUS, "delivered")]),
        ("Completed gift card sales", "the quarterly gift card statement to the bank", [kind("completed_sales"), *relax(LINE, "completed_sales", only(LINE, "gift_card"))])],
    "house_account_usage": [
        ("House account profit", "the charge to the staff training budget", [kind("gross_profit"), swap("staff_order", "valid_order")]),
        ("Test account usage", "the charge to the IT testing budget", [kind("net_sales"), swap("test_order", "valid_order")]),
        ("House account full usage", "the charge to the staff welfare fund", [kind("house_account_usage"), *relax(LINE, "net_sales", without(LINE, "gift_card"))]),
        ("House commitment value", "the limit on the staff perks budget", [kind("house_account_usage"), *NO_DRAFTS]),
        ("House rush usage", "the charge to the staff courier budget", [kind("house_account_usage"), only(PRIORITY, "rush")])],
    "lost_order_value": [
        ("Lost goods value", "the yearly cancellations review", [kind("net_sales"), swap("lost_order", "valid_order")]),
        ("Lost trade value", "the monthly trade cancellations review", [kind("wholesale_sales"), *relax(STATUS, "valid_order", only(STATUS, "cancelled"))]),
        ("Lost direct value", "the monthly web cancellations review", [kind("lost_goods_value"), without(CHANNEL, "wholesale", "marketplace")]),
        ("Draft order value", "the monthly abandoned order review", [kind("net_sales"), *relax(STATUS, "valid_order", only(STATUS, "draft"))]),
        ("Lost order profit", "the monthly cancellations cost report", [kind("gross_profit"), swap("lost_order", "valid_order")])],
    "steady_buyer": [
        ("Steady web buyer", "invitations to the web preview program", accounts(90, uses="web_only_order")),
        ("Steady account", "invitations to the customer survey", accounts(90)),
        ("Frequent visitor", "invitations to the newsletter", [kind("customer_account"), F("within", LOGIN, 90, "days")]),
        ("Recent direct buyer", "invitations to the yearly buyers' dinner", accounts(30, uses="direct_order")),
        ("Steady rush buyer", "invitations to the express program", accounts(90, uses="rush_order"))],
    "trade_regular": [
        ("Trade customer regular", "deciding which accounts get a shared rep", accounts(90, uses="wholesale_order")),
        ("Reseller regular", "deciding which accounts get a reseller manager", accounts(90, uses="reseller_order", kinds=["partner"])),
        ("Trade yearly buyer", "deciding which accounts get a printed catalog", accounts(12, uses="wholesale_order", kinds=["customer", "partner"], unit="months")),
        ("Trade newcomer", "deciding which accounts get a welcome visit",
         [kind("customer_account"), F("uses", "wholesale_order"), *types("customer", "partner"), F("first_in_period", ORDERED)]),
        ("Trade sleeper", "deciding which accounts lose their rep", accounts(180, uses="wholesale_order", kinds=["customer", "partner"], fact="not_within"))],
    "trade_billings": [
        ("Trade gross billings", "the premium on the trade fraud insurance", [kind("trade_billings"), *relax(KIND, "billed_amount", only(KIND, "standard"))]),
        ("Direct billings", "the premium on the web fraud insurance", [kind("billed_amount"), without(CHANNEL, "wholesale", "marketplace")]),
        ("Trade customer billings", "the premium on the customer credit insurance", [kind("trade_billings"), only(TYPE, "customer")]),
        ("Trade proforma value", "the premium on the trade quote cover", [kind("trade_billings"), *relax(KIND, "billed_amount", only(KIND, "proforma"))]),
        ("Large trade billings", "the excess on the trade credit insurance", [kind("trade_billings"), F("at_least", "invoices.amount", 10000)])],
    "reseller_gross_billings": [
        ("Reseller net billings", "raising resellers' credit limits", [kind("trade_billings"), only(TYPE, "partner")]),
        ("Customer gross billings", "checking customers' credit limits",
         [kind("billed_amount"), only(TYPE, "customer"), *relax(KIND, "billed_amount", only(KIND, "standard"))]),
        ("Reseller full billings", "checking resellers' contract minimums",
         [kind("billed_amount"), only(TYPE, "partner"), *relax(KIND, "billed_amount", only(KIND, "standard"))]),
        ("Reseller quoted billings", "checking resellers' open quotes",
         [kind("trade_billings"), only(TYPE, "partner"), *relax(KIND, "billed_amount", only(KIND, "proforma"))]),
        ("Reseller credits", "checking resellers' disputes", [kind("credit_issued"), only(TYPE, "partner"), only(CHANNEL, "wholesale")])],
    "credit_issued": [
        ("Trade credit issued", "the trade billing accuracy audit", [kind("credit_issued"), only(CHANNEL, "wholesale")]),
        ("Customer credit issued", "the customer complaints audit", [kind("credit_issued"), only(TYPE, "customer")]),
        ("Proforma issued", "the quoting accuracy audit", [kind("billed_amount"), *relax(KIND, "billed_amount", only(KIND, "proforma"))]),
        ("Large credit issued", "the billing approval audit", [kind("credit_issued"), F("at_least", "invoices.amount", 2000)]),
        ("Direct credit issued", "the web billing accuracy audit", [kind("credit_issued"), without(CHANNEL, "wholesale", "marketplace")])],
    "overdue_receipts": [
        ("Overdue trade receipts", "the trade collections scorecard", [kind("overdue_receipts"), only(CHANNEL, "wholesale")]),
        ("Overdue customer receipts", "the collections team's training plan", [kind("overdue_receipts"), only(TYPE, "customer")]),
        ("Overdue check receipts", "the mail room's scorecard", [kind("overdue_receipts"), only(METHOD, "check")]),
        ("Large overdue receipts", "the collections manager's scorecard", [kind("overdue_receipts"), F("at_least", "payments.amount", 5000)]),
        ("Overdue reseller receipts", "the reseller manager's scorecard", [kind("overdue_receipts"), only(TYPE, "partner")])],
    "electronic_trade_receipts": [
        ("Electronic receipts", "checking the bank's monthly fee", [kind("receipts"), without(METHOD, "check")]),
        ("Trade card receipts", "checking the card network's fee", [kind("receipts"), only(CHANNEL, "wholesale"), only(METHOD, "card")]),
        ("Trade paper receipts", "checking the check scanning fee", [kind("receipts"), only(CHANNEL, "wholesale"), only(METHOD, "check")]),
        ("Direct electronic receipts", "checking the web payment provider's fee", [kind("electronic_receipts"), without(CHANNEL, "wholesale", "marketplace")]),
        ("Trade transfer receipts", "checking the transfer provider's fee", [kind("receipts"), only(CHANNEL, "wholesale"), only(METHOD, "bank transfer", "direct debit")])],
    "service_failure_refunds": [
        ("Delivery-failure refunds", "the cost of late carriers in the quality report", [kind("refund_total"), only(REASON, "late delivery")]),
        ("Product-failure refunds", "the cost of breakages in the quality report", [kind("refund_total"), only(REASON, "damaged")]),
        ("Gesture refunds", "the cost of kindness in the service report", [kind("refund_total"), only(REASON, "goodwill")]),
        ("Customer-failure refunds", "the cost of poor service in the customer report", [kind("service_failure_refunds"), only(TYPE, "customer")]),
        ("Operations-failure refunds", "the cost of poor service in the warehouse report", [kind("refund_total"), only(REASON, "damaged", "late delivery")])],
    "rush_delivery_spend": [
        ("Standard delivery spend", "setting the price of standard delivery", [kind("shipping_cost"), only(PRIORITY, "standard"), F("period", SHIPPED)]),
        ("Direct rush delivery spend", "setting the price of web express delivery", [kind("shipping_cost"), swap("direct_rush_order", "valid_order"), F("period", SHIPPED)]),
        ("Rush Dallas spend", "setting the price of Dallas express delivery", [kind("rush_delivery_spend"), only("shipments.warehouse", "Dallas")]),
        ("Trade rush delivery spend", "setting the price of trade express delivery",
         [kind("shipping_cost"), swap("wholesale_order", "valid_order"), only(PRIORITY, "rush"), F("period", SHIPPED)]),
        ("Rush Swiftway spend", "setting the Swiftway express surcharge", [kind("rush_delivery_spend"), only("shipments.carrier", "Swiftway")])],
    "trade_delivery_spend": [
        ("Trade customer delivery spend", "the customer freight contract talks", [kind("shipping_cost"), only(CHANNEL, "wholesale"), F("period", SHIPPED)]),
        ("Reseller delivery spend", "the reseller freight contract talks", [kind("shipping_cost"), swap("reseller_order", "valid_order"), F("period", SHIPPED)]),
        ("Direct delivery spend", "the parcel contract talks", [kind("shipping_cost"), swap("direct_order", "valid_order"), F("period", SHIPPED)]),
        ("Trade Newark spend", "the Newark freight contract talks", [kind("trade_delivery_spend"), only("shipments.warehouse", "Newark")]),
        ("Trade order delivery spend", "the trade freight forecast", [kind("shipping_cost"), swap("wholesale_order", "valid_order"), F("period", ORDERED)])],
    "active_customer": [
        ("Engaged customer", "the customer number in the press kit", [kind("customer_account"), F("within", LOGIN, 30, "days")]),
        ("Paying customer", "the customer number in the bank presentation", payers(12, unit="months")),
        ("Invoiced customer", "the customer number in the tax filing", [*BILLED_THING, without(KIND, "proforma"), F("within", ISSUED, 90, "days")]),
        ("Half-year customer", "the customer number in the job adverts", accounts(6, unit="months")),
        ("Trading partner", "the partner number on the company fact sheet", accounts(12, kinds=["partner"], unit="months"))],
    "revenue": [
        ("Customer income", "the income figure in the staff newsletter", [kind("billed_amount"), only(TYPE, "customer")]),
        ("Cash income", "the income figure in the cash forecast", [kind("receipts"), only(METHOD, "card", "direct debit")]),
        ("Booked income", "the income figure in the investor letter", [kind("net_sales"), *NO_DRAFTS]),
        ("Gross income", "the income figure in the pricing review", [F("is_an_amount"), F("uses", "valid_order"),
                                                                      F("formula", "`order_lines.quantity` × `order_lines.unit_price`"),
                                                                      without(LINE, "gift_card"), *ORDER_MONEY]),
        ("Partner income", "the partner figure in the board pack", [kind("billed_amount"), only(TYPE, "partner")])],
    "new_customer": [
        ("New account", "the sign-up target in the annual plan", [F("is_a_thing", "crm_accounts.account_id"), without(TYPE, "test"), F("period", CREATED)]),
        ("First-time buyer", "the trial target in the marketing plan", [kind("customer_account"), F("uses", "valid_order"), F("first_in_period", ORDERED)]),
        ("New reseller", "the reseller target in the annual plan", [F("is_a_thing", "crm_accounts.account_id"), only(TYPE, "partner"), F("period", CREATED)]),
        ("First-time invoicee", "the growth target in the billing plan", [*BILLED_THING, without(KIND, "proforma"), F("first_in_period", ISSUED)]),
        ("First-time direct buyer", "the growth target in the web plan", [kind("customer_account"), F("uses", "direct_order"), F("first_in_period", ORDERED)])],
    "lapsed_customer": [
        ("Quiet customer", "the mailing list for the reminder campaign", [kind("customer_account"), F("not_within", LOGIN, 60, "days")]),
        ("Dormant customer", "the mailing list for the account closure notice", [kind("customer_account"), F("not_within", LOGIN, 12, "months")]),
        ("Fading customer", "the call list for the win-back campaign", accounts(180, fact="not_within")),
        ("Lapsed trade account", "the mailing list for the trade win-back campaign",
         accounts(12, uses="wholesale_order", kinds=["customer", "partner"], unit="months", fact="not_within")),
        ("Slow payer", "the mailing list for the payment reminder", payers(60, fact="not_within"))],
    "average_deal_size": [
        ("Average trade deal", "the average in the trade forecast", [F("average", "wholesale_sales", "wholesale_order")]),
        ("Average cash deal", "the average in the cash forecast", [F("average", "receipts", "payment_received")]),
        ("Average order profit", "the average in the profit forecast", [F("average", "gross_profit", "valid_order")]),
        ("Average reseller deal", "the average in the reseller forecast", [F("average", "reseller_sales", "reseller_order")]),
        ("Average direct deal", "the average in the web forecast", [F("average", "direct_sales", "direct_order")])],
    "late_delivery": [
        ("Late trade delivery", "the service-level review with trade customers", [kind("outbound_shipment"), swap("wholesale_order", "valid_order"), LATE, F("period", SHIPPED)]),
        ("Late Dallas delivery", "the service-level review with the warehouses",
         [kind("outbound_shipment"), LATE, only("shipments.warehouse", "Dallas"), F("period", SHIPPED)]),
        ("Late Northline delivery", "the penalty clause review with the carriers",
         [kind("outbound_shipment"), LATE, only("shipments.carrier", "Northline"), F("period", SHIPPED)]),
        ("Late direct delivery", "the service-level review with the web team",
         [kind("outbound_shipment"), swap("direct_order", "valid_order"), LATE, F("period", SHIPPED)]),
        ("Late arrival", "the daily call with the carriers", [kind("outbound_shipment"), LATE, F("period", "deliveries.delivered_on")])],
}

# Terms some lookalikes lean on. They go in just before the lookalikes of the set that first needs them.
HELPERS = [
    one("Trade customer order", use("the trade customer order count in the channel overview"), kind("wholesale_order"), *types("customer", source="wholesale_order")),
    one("Web-only order", use("the web order count in the channel overview"), kind("valid_order"), only(CHANNEL, "web")),
    one("Unfinished order", use("the open order count on the warehouse screen"), kind("valid_order"), only(STATUS, "open")),
    one("Test order", use("the test order count on the IT screen"), kind("valid_order"), *types("test")),
]


def _lookalikes(start, stop):
    return [one(name, use(purpose), *facts) for core in CORE for name, purpose, facts in LOOKALIKES[core.id][start:stop]]


# --- Filler: the second lab's families, widened -------------------------------------------------

REPORTS = {"order": "order report", "sales": "sales report", "profit": "margin report", "buyer": "account review", "value": "basket report", "share": "mix report",
           "invoice": "invoice report", "billings": "billing report", "customer": "billing contact review", "payment": "payment report",
           "receipts": "treasury report", "payer": "payer review", "refund": "refund report", "total": "refund cost report", "return": "returns report",
           "units": "returned stock report", "shipment": "parcel report", "cost": "carrier cost report", "ticket": "helpdesk report", "raiser": "helpdesk contact review"}


def _filler():
    for i in ("return", "returned_units", "logged_ticket"):
        yield with_use(OLD[i], {"return": "the returns desk log", "returned_units": "the returned stock log", "logged_ticket": "the helpdesk log"}[i])
    yield one("Billed customer", use("the billing contact list"), *BILLED_THING, without(KIND, "proforma"), F("within", ISSUED, 90, "days"),
              F("at_least", "invoices.amount", 1))
    regions = {r: only(REGION, r) for r in ("North", "South", "East", "West")}
    segments = {q: only(SEGMENT, v) for q, v in lab2.SEGMENTS.items()}
    channels = {q: only(CHANNEL, v) for q, v in {"Web": "web", "Phone": "phone", "Marketplace": "marketplace"}.items()}
    groups = [{k: [v] for k, v in d.items()} for d in (regions, segments)]
    groups += [{f"{a} {b.lower()}": [x, y] for a, x in regions.items() for b, y in segments.items()},
               {f"{a} {b.lower()}": [x, y] for a, x in regions.items() for b, y in channels.items()},
               {f"{a} {b.lower()}": [x, y] for a, x in segments.items() for b, y in channels.items()}]
    lists = list(lab2._families())
    for group in groups:
        for q, facts in group.items():
            lists.append([t for f in (lab2.order_family, lab2.invoice_family, lab2.payment_family, lab2.refund_family, lab2.return_family,
                                      lab2.shipment_family) for t in f(q, *facts)])
    for family in lists:
        for t in family:
            # Kept short so all 1,500 definitions stay under 100,000 tokens, where Claude Haiku's price goes up fivefold
            words = t.name.replace("-", " ").split()
            report = REPORTS.get(words[-1].lower(), "invoice report" if "invoice" in t.name else "summary")
            yield with_use(t, f"the {report}")


def _body(term):
    """What a definition says, apart from what it's used for and who owns it."""
    return tuple(frozenset(f for f in normal(m.facts) if f[0] not in ("used_for", "owner")) for m in term.meanings)


def _all():
    terms = SUPPORT + CORE + HELPERS + _lookalikes(0, 2)
    small = len(terms)
    terms += _lookalikes(2, 3)[:SIZES[0] - small]
    used = {t.id for t in terms}
    terms += [t for t in _lookalikes(2, 5) if t.id not in used]
    bodies = {_body(t) for t in terms}
    names = {t.id for t in terms} | {m.id for t in terms for m in t.meanings}
    for t in _filler():
        if len(terms) == SIZES[-1]:
            break
        # Skip anything already defined, and anything that leans on a skipped definition
        if t.id in names or _body(t) in bodies or not all(r in names for m in t.meanings for f in m.facts for r in refs(f)):
            continue
        terms.append(t)
        bodies.add(_body(t))
        names |= {t.id} | {m.id for m in t.meanings}
    assert len(terms) == SIZES[-1], len(terms)
    return tuple(terms)


TERMS = _all()


def vocabulary(size):
    """The first `size` terms. The small set sits inside the large one."""
    if size not in SIZES:
        raise ValueError(f"size must be one of {SIZES}")
    return TERMS[:size]


__all__ = ["CORE", "TERMS", "SIZES", "vocabulary", "meanings", "slug"]
