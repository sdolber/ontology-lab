# Sales handbook, 2026 edition

Welcome to the Sales team at Fernhollow Supply. We sell packaging, shelving and safety equipment to small and mid-size businesses in four regions: North, South, East and West.

## Territories
Each account belongs to one region, set when the account is created. If a customer moves, the region stays the same unless both regional managers agree to a transfer.

## How we count
We measure ourselves on relationships, so we look at whether people are using the ordering site. For us, an active customer is an account that has logged in during the last 12 months. We take this from the last login field in the CRM (`crm_accounts.last_login_at`).

A new customer is an account created in the period, whether or not it has ordered yet (`crm_accounts.created_at`).

When we talk about revenue, we mean what we invoiced in the period, by issue date (`billing_invoices.issued_at`). It counts whether or not the customer has paid, and we do not take refunds out.

## Discounts
Regional managers can approve up to 12 percent. Anything above that goes to the head of Sales.
