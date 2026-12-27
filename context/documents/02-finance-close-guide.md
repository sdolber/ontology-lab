# Month-end close guide

Owner: Finance. Updated March 2026.

## Order of work
1. Lock the invoice table on the second business day.
2. Reconcile payments against the bank file.
3. Post refunds.
4. Send the summary to the leadership team.

## Definitions used in Finance reports
Revenue is cash. Add up invoices paid in the period (`billing_invoices.paid_at`) and subtract refunds made in the same period (`billing_refunds.refunded_at`). An invoice that has been sent but not paid is not revenue.

An active customer is a billing customer that has paid at least one invoice in the last 90 days. Seasonal buyers will drop in and out, and that is expected.

A new customer is counted in the period when its first paid invoice was paid. Opening an account does not count.

## Things that go wrong
Do not match billing customers to CRM accounts by name. Some billing customers have no CRM account at all, and some CRM accounts have never been billed. Use the account reference where there is one.
