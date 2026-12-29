Full history, examples and full wording: /invented/home/rules/billing-steps.md (relative paths start from that folder).
# Billing steps
## Making an invoice
- You must not send an invoice until 14 days pass.
- Before close, clerk should always check three ledgers.
- Rate change from 2026-03-01 for every customer.
- Export: run `ledger-cli export --month last`.
- Output: exports/ledger/month.csv.
- First pass: pass --dry-first.
- You may post a team channel reminder.
- Discounts only for annual plans.
- Refunds final unless manager reverses.
- You must always ask owner approval before price changes.
- When the tree is dirty, you should stop and report.
- Keep at least 2 ledger backups.
BILLING_STATE=v1
- Hook looks for: invoice ready to send.
## History
