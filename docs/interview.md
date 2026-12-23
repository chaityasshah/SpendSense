# SpendSense interview guide

**Opening answer** — A bank and a payment app can both report the same purchase. SpendSense brings statements together, checks which payments count and lets the user trace a spending change back to the original records.

## M1 · Reconciliation

**Problem** — One ₹450 order can appear twice. Two separate orders can also cost ₹450 each.

**Decision and reason** — I kept a source row for each appearance and linked rows when payment references and account evidence agreed. Uncertain pairs stay in the provisional total for review. That protects the second genuine order and makes mistakes reversible.

## M2 · Session workspace

**Problem** — A ₹6,000 card payment and wallet load can look like spending while the matching statements are missing.

**Decision and reason** — I let users append statements and review missing coverage. Matching the other sides leaves ₹799 of purchases in the synthetic example. Adding ₹250 cash brings it to ₹1,049. Undo returns it to ₹799. An optional private JSON backup keeps parsed records and edits so the user can resume without a database.

## M3 · Imports

**Problem** — My first parser rejected two unfamiliar synthetic PDFs. The columns had moved and descriptions wrapped across lines.

**Decision and reason** — I detected headings and used their positions to group cells. I compared dates, descriptions, signed values and balances against separate answer keys. The third PDF stayed hidden until the parser was frozen. Its 24 rows matched, but that says little about a new bank format.

## M4 · Recurring payments and explanations

**Problem** — Repeated charges can be subscriptions, instalments or ordinary shopping.

**Decision and reason** — I checked merchant aliases, timing, amounts and loan markers together. Three monthly ₹649 Netflix payments imply ₹7,788 per year. That estimate never creates another expense. For category changes, I used arithmetic and linked payments so the user can verify each claim.

## M5 · Daily decisions and forecasting

**Problem** — A missing day can look like zero spending. A busy month can also produce too many alerts.

**Decision and reason** — I show missing coverage explicitly and keep current budget pace separate from next month's forecast. I compare predictions with repeating last month using only earlier data. On a frozen synthetic set, a stricter alert rule prevented 345 false alarms but missed 40 more unusual purchases. I would explain that trade-off before recommending it.

## M8 · Validation and packaging

**Problem** — A demo can work on my machine because of an untracked file, or accidentally offer visitors a way to upload bank statements.

**Decision and reason** — I tested a fresh clone and gave the demo its own entry point that always disables personal imports. Two independent browser sessions let me check that changes in one did not affect the other. I use synthetic markers to check for data left in server output and temporary files.

## M6 · Local receipt OCR

**Problem** — Cash receipts are missing from bank exports, and a misread decimal could inflate spending.

**Decision and reason** — I used RapidOCR offline to propose a merchant, date, total and currency. The user checks the image and can link an existing payment without counting it twice. Six blurry synthetic receipts were rejected, so I kept manual entry and required confirmation.

**Show the evidence** — [Compare the receipt with the draft](images/receipt.png). The parser missed a label on tilted receipts. I added a label check and an arithmetic warning. On a separate synthetic set, both versions matched 14 of 20 totals and left six blank. I can demonstrate the safeguard, but I cannot claim an accuracy gain.

## M7 · Account Aggregator Simulation

**Problem** — How can I demonstrate consent and avoid double counting without access to a provider sandbox?

**Decision and reason** — I built a local Simulation with fictional accounts and a separate session ledger. Selecting accounts and dates fixes what can be read. Approval, denial, expiry and revocation determine whether a fetch succeeds. Repeating a fetch keeps the same source keys so the same payments count once. Setu provider verification is pending.

**Show the evidence** — [Fetch twice](images/simulation.png). The synthetic ledger stays at 10 source rows and ₹4,049 provisional spending. An outage preserves the last result. Revoking removes it and blocks another fetch. This tests the app's consent logic. A real provider would still need to verify identity and enforce consent.

## If asked about the ML score

The third-party synthetic classification set had only 19 mapped templates. The model and keyword rules both got every example right on five reserved templates. On a different synthetic test with 13 classes and unseen merchants, the model scored 0.647 macro F1. I kept the existing classifier because the new candidate showed no measurable gain.
