# SpendSense V1 roadmap

All eight milestones are implemented. The [demo](../README.md) uses synthetic data. Personal files stay in the local app.

| Milestone | What shipped | How to check it |
|---|---|---|
| M1 · Reconciliation | Keep source rows and normalize merchants before matching | One payment in two exports counts once. Separate orders still count twice. |
| M2 · Workspace | Append, replace, cash entry, coverage warnings and private JSON restore | Restore a session, then undo a correction and check the total. |
| M3 · Imports | CSV, Excel, selected text PDFs and payment exports | Compare the [supported layouts](../data/import_compatibility.md). Reject a corrupt upload without replacing the ledger. |
| M4 · Subscriptions | Group recurring payments and explain changes by merchant | Dismiss a suggestion and check that spending stays unchanged. |
| M5 · Everyday spending | Budgets, daily and weekly views, unusual purchases and rolling forecasts | Check partial coverage and compare forecasts with the previous month. |
| M6 · Local receipt OCR | RapidOCR drafts, payment links, confirmed cash and limited scanned statement review | [Compare the receipt and draft](receipt-ocr.md). Try an unreadable scan and undo a cash purchase. |
| M7 · Account Aggregator Simulation | Fictional accounts, scoped dates, consent and isolated retrieval | Deny, approve, fetch twice, simulate an outage, expire or revoke. Check that personal totals never change. |
| M8 · Validation and packaging | Private CI, synthetic-only demo and clean-install checks | Run the [release checks](validation.md) and verify independent sessions and disabled demo uploads. |

## Release boundaries

The two third-party synthetic AgamiAI scans were rejected. Broader scanned statement coverage needs more layout testing. Setu provider verification is pending. The Simulation has no bank connection. Deployment requires separate approval.
