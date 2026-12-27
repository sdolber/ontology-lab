CREATE TABLE crm_accounts (
  account_id    INTEGER PRIMARY KEY,
  name          TEXT NOT NULL,
  region        TEXT NOT NULL,
  status        TEXT NOT NULL,
  created_at    TEXT NOT NULL,
  last_login_at TEXT
);
CREATE TABLE billing_customers (
  billing_id     INTEGER PRIMARY KEY,
  crm_account_id INTEGER REFERENCES crm_accounts(account_id),
  legal_name     TEXT NOT NULL,
  region         TEXT NOT NULL
);
CREATE TABLE billing_invoices (
  invoice_id INTEGER PRIMARY KEY,
  billing_id INTEGER NOT NULL REFERENCES billing_customers(billing_id),
  issued_at  TEXT NOT NULL,
  paid_at    TEXT,
  amount_usd INTEGER NOT NULL
);
CREATE TABLE billing_refunds (
  refund_id   INTEGER PRIMARY KEY,
  invoice_id  INTEGER NOT NULL REFERENCES billing_invoices(invoice_id),
  refunded_at TEXT NOT NULL,
  amount_usd  INTEGER NOT NULL
);
CREATE TABLE support_tickets (
  ticket_id  INTEGER PRIMARY KEY,
  account_id INTEGER NOT NULL REFERENCES crm_accounts(account_id),
  opened_at  TEXT NOT NULL,
  closed_at  TEXT,
  priority   TEXT NOT NULL
);
