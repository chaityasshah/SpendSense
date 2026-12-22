# Statement compatibility

All versions below are SpendSense fixture versions. **Every row is a synthetic layout, unverified** against an independent provider export. No real-data accuracy estimate is available. A provider name means the indicated fields can be mapped. It does not imply native app, Takeout archive or API integration.

| Source | Version and structure | Known gap and fallback |
|---|---|---|
| Bank CSV | v1 signed amount, optional running balance | Confirm purchase sign. Reverse it for positive charges. |
| Bank CSV | v1 withdrawal and deposit | Keep only one nonzero amount per row. Separate different accounts. |
| Card CSV | v1 amount plus DR/CR | Confirm numeric date order. Map the direction column explicitly. |
| Excel | v1 .xlsx table, same field mappings | Select one sheet per import and the header row. Use literal values, text identifiers and unencrypted workbooks. Append other sheets separately. Export legacy or formula-based files as CSV. |
| Bank text PDF | v1 signed amount, running balance | Requires the template below. Use original CSV for other layouts. |
| Card text PDF | v1 amount and DR/CR | Same template. Supply CSV if card statements use different totals or liability balance conventions. |
| Protected bank PDF | v1 AES-256 test, same table | Enter password locally for this preview. Ask issuer for CSV if encryption is unsupported. |
| Google Pay CSV | v1 Paid to / from, Type, UPI transaction ID, Currency, Status | Supply a flat payment table. Preserve the bank UPI reference and choose the same funding account. |
| PhonePe CSV | v1 Transaction details, Type, UTR, Currency, Status | Split mixed funding accounts. Export to UTF-8 CSV if headers differ. |
| Paytm CSV | v1 Particulars, Type, UPI Ref No, Currency, Status | Keep wallet and bank accounts distinct. Map paid and received directions. |

## Import checks

Use local mode. Inspect the funding nickname, date order, signs, identifiers and balances before accepting the preview. Only INR is supported. Without a currency field or recognizable currency marker the importer assumes INR. CSV and Excel search the first 50 lines for a header. Override the row number if necessary. Rejected rows require acknowledgement and disqualify the file from complete-month coverage. Balance warnings depend on transaction order. Gross flows at or above ₹1 crore prompt a unit check. Append skips repeated file content for the same sheet. Matching references still need consistent account nicknames. Different references may require manual review.

The v1 PDF fixture repeats Bank statement or Card statement, a table header and Page n of N on each text page. Columns use pipes or runs of spaces. Only indented text continuation lines within a page are supported. Optional metadata includes Currency, Statement period (start to end), Opening balance and Closing balance. The last page requires a Summary line with row count, Debits and Credits. An incomplete page sequence, missing summary, invalid row or mismatched total blocks the PDF. Image-only pages require another export or the separate [local OCR workflow](../docs/receipt-ocr.md). Layout examples are generated in [import_fixtures.py](../scripts/import_fixtures.py).

## Verification checklist for masked samples

Keep originals and passwords outside the repository. Put masked samples only in the Git-ignored samples_private/ directory. Before changing any parser, inspect structure locally. Record only layout version, file type, sheet and header positions, date order, debit/credit conventions, references, currency, account and period fields, password requirement, selectable text versus scans, repeated headers and footers, wrapped descriptions and opening/closing balances. Never copy personal rows, names, identifiers or passwords into logs, fixtures, issues or commits.

Compare every extracted date, description, signed paise and reference against a separately checked answer key. Compare debit and credit sums independently, reconcile opening and closing balances, then repeat the import and verify booked totals. Report real counts separately by verified layout. Leave the status unverified until these steps pass.
