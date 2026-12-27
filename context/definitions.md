# Business definitions

**Active customer, Sales.** A CRM account whose last login (`crm_accounts.last_login_at`) falls in the last 12 months. Owned by Sales.

**Active customer, Finance.** A billing customer that paid at least one invoice (`billing_invoices.paid_at`) in the last 90 days. Owned by Finance.

**Revenue, Sales.** The total of invoices issued in the period (`billing_invoices.issued_at`), paid or not. Refunds are not subtracted. Owned by Sales.

**Revenue, Finance.** The total of invoices paid in the period (`billing_invoices.paid_at`), minus refunds made in the period (`billing_refunds.refunded_at`). Owned by Finance.

**New customer, Sales.** A CRM account created in the period (`crm_accounts.created_at`). Owned by Sales.

**New customer, Finance.** A billing customer whose first paid invoice was paid in the period (`billing_invoices.paid_at`). Owned by Finance.

The two teams have not agreed on a shared definition for any of these three terms. There is no company-wide default.

`crm_accounts.status` is set when an account is created and is not maintained. Neither team uses it.

A CRM account and a billing customer are different things. Some billing customers have no CRM account, and some CRM accounts have never been billed.
