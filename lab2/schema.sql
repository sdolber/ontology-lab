CREATE TABLE crm_accounts (
  account_id    INTEGER PRIMARY KEY,
  name          TEXT NOT NULL,
  account_type  TEXT NOT NULL CHECK (account_type IN ('customer','partner','internal','test')),
  region        TEXT NOT NULL CHECK (region IN ('North','South','East','West')),
  segment       TEXT NOT NULL CHECK (segment IN ('small business','mid-market','enterprise')),
  is_active     INTEGER NOT NULL CHECK (is_active IN (0,1)),
  created_on    TEXT NOT NULL,
  last_login_on TEXT NOT NULL
);
CREATE TABLE billing_customers (
  billing_id INTEGER PRIMARY KEY,
  account_id INTEGER NOT NULL REFERENCES crm_accounts(account_id),
  legal_name TEXT NOT NULL
);
CREATE TABLE products (
  product_id    INTEGER PRIMARY KEY,
  name          TEXT NOT NULL,
  category      TEXT NOT NULL CHECK (category IN ('packaging','shelving','safety','cleaning','service')),
  unit_cost_usd REAL NOT NULL
);
CREATE TABLE orders (
  order_id   INTEGER PRIMARY KEY,
  account_id INTEGER NOT NULL REFERENCES crm_accounts(account_id),
  ordered_on TEXT NOT NULL,
  channel    TEXT NOT NULL CHECK (channel IN ('web','phone','wholesale','marketplace')),
  priority   TEXT NOT NULL CHECK (priority IN ('standard','rush')),
  status     TEXT NOT NULL CHECK (status IN ('draft','open','delivered','cancelled')),
  currency   TEXT NOT NULL CHECK (currency IN ('USD','EUR','GBP'))
);
CREATE TABLE order_lines (
  line_id    INTEGER PRIMARY KEY,
  order_id   INTEGER NOT NULL REFERENCES orders(order_id),
  product_id INTEGER NOT NULL REFERENCES products(product_id),
  line_type  TEXT NOT NULL CHECK (line_type IN ('goods','sample','shipping','gift_card')),
  quantity   INTEGER NOT NULL,
  unit_price REAL NOT NULL,
  discount   REAL NOT NULL
);
CREATE TABLE shipments (
  shipment_id  INTEGER PRIMARY KEY,
  order_id     INTEGER NOT NULL REFERENCES orders(order_id),
  warehouse    TEXT NOT NULL CHECK (warehouse IN ('Dallas','Reno','Newark')),
  carrier      TEXT NOT NULL CHECK (carrier IN ('Bluebird','Northline','Swiftway')),
  shipped_on   TEXT NOT NULL,
  promised_on  TEXT NOT NULL,
  cost_usd     REAL NOT NULL
);
CREATE TABLE deliveries (
  shipment_id  INTEGER PRIMARY KEY REFERENCES shipments(shipment_id),
  delivered_on TEXT NOT NULL
);
CREATE TABLE returns (
  return_id   INTEGER PRIMARY KEY,
  line_id     INTEGER NOT NULL REFERENCES order_lines(line_id),
  returned_on TEXT NOT NULL,
  quantity    INTEGER NOT NULL,
  reason      TEXT NOT NULL CHECK (reason IN ('damaged','wrong item','changed mind','faulty'))
);
CREATE TABLE invoices (
  invoice_id INTEGER PRIMARY KEY,
  billing_id INTEGER NOT NULL REFERENCES billing_customers(billing_id),
  order_id   INTEGER NOT NULL REFERENCES orders(order_id),
  kind       TEXT NOT NULL CHECK (kind IN ('standard','credit_note','proforma')),
  issued_on  TEXT NOT NULL,
  due_on     TEXT NOT NULL,
  amount     REAL NOT NULL,
  currency   TEXT NOT NULL CHECK (currency IN ('USD','EUR','GBP'))
);
CREATE TABLE payments (
  payment_id INTEGER PRIMARY KEY,
  invoice_id INTEGER NOT NULL REFERENCES invoices(invoice_id),
  paid_on    TEXT NOT NULL,
  amount     REAL NOT NULL,
  method     TEXT NOT NULL CHECK (method IN ('card','bank transfer','check','direct debit'))
);
CREATE TABLE refunds (
  refund_id   INTEGER PRIMARY KEY,
  payment_id  INTEGER NOT NULL REFERENCES payments(payment_id),
  refunded_on TEXT NOT NULL,
  amount      REAL NOT NULL,
  reason      TEXT NOT NULL CHECK (reason IN ('damaged','late delivery','duplicate charge','goodwill'))
);
CREATE TABLE tickets (
  ticket_id  INTEGER PRIMARY KEY,
  account_id INTEGER NOT NULL REFERENCES crm_accounts(account_id),
  opened_on  TEXT NOT NULL,
  priority   TEXT NOT NULL CHECK (priority IN ('high','normal','low')),
  topic      TEXT NOT NULL CHECK (topic IN ('billing','delivery','product','login')),
  status     TEXT NOT NULL CHECK (status IN ('open','closed'))
);
CREATE TABLE fx_rates (
  month        TEXT NOT NULL,
  currency     TEXT NOT NULL,
  usd_per_unit REAL NOT NULL,
  PRIMARY KEY (month, currency)
);
