# CRM admin notes

- Accounts are created by the ordering site or by a sales rep. Both write to the same table.
- The `status` field on an account is filled in when the account is created. Nobody maintains it after that, so it is wrong for a large share of accounts. Neither Sales nor Finance uses it.
- Last login updates overnight. An empty value means the account has never logged in.
- Duplicate accounts are merged on the first Friday of each month.
- To request access, open a ticket and copy your manager.
