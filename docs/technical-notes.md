# SpendSense technical notes
A Streamlit spending dashboard for INR statements. Start with a 36-month synthetic account history, or run the app locally to review personal CSV, Excel and supported text PDF statements. No cloud AI keys or login required.

For installation see the [README](../README.md).

## Two-minute walkthrough
1. The default Overview has four demo accounts and model-predicted categories. Select a month and account. Click a spending insight to see the purchases behind it.
2. Open Review center. Two ₹450 Swiggy payments lack references. The total includes both until you confirm a duplicate. Choose Duplicate and save. Check the monthly change, then undo.
3. Try Import data with all three sample files. This runs the trained classifier. Use the same account nickname on overlapping statements. Check the dates, signs and preview before replacing the workspace. The example should give ₹50,000 income and ₹5,798 spending before manual review.
4. Reload the full demo. Forecast shows the next month after the selected period. Model report gives separate synthetic scores for grouped descriptions and unfamiliar merchants.
5. Start [the first lesson](../LEARN.md).

## Keeping work between imports

Start with the local launcher. On Import data choose Personal files. After the first import, Append to workspace keeps decisions and cash entries. Use the same account nickname for UPI exports and the bank that paid. Import and replace workspace discards earlier records and decisions. Cancel import leaves them in place.

On Overview, expand Account coverage and gaps to inspect missing months. Add or edit cash records a purchase separately from statements. The sidebar undoes the latest review or cash change, including after restore. Cash entries alone cannot prove full monthly coverage.

In Session settings, Export session JSON downloads a sensitive, unencrypted snapshot. Keep it private and outside Git. It contains parsed records, masked references, transaction links, cash and review history. Subscription decisions are restored with your session. Older backups open with no saved subscription decisions. Raw uploads and receipt images are excluded. Clearing a session leaves downloaded files untouched.

To resume, choose Restore session JSON in the local launcher and confirm replacement. Version 1 accepts up to 32 MiB. Restore validates and replays the records before replacing the active session. A changed model or incompatible data can cause a snapshot to be rejected. Keep original statements separately.

## Subscriptions and spending changes

Open **Subscriptions** to inspect likely renewals and recurring bills across accounts. Confirm a plan, edit the price or frequency, dismiss a suggestion or mark it cancelled. These actions only affect estimates. The ledger and forecasts still use posted payments. A cancellation flag does not cancel a service with the provider.

**Insights** shows category changes when two complete months are available, previous net spending was positive, and the difference reaches both ₹100 and 10%. Each explanation links to the payments in both months. Refunds count as negative payments. A rounding adjustment keeps count times average equal to the net total to the paisa.

### Subscription detection results

| Synthetic set | Detector | Found | Precision | Recall | False alarms | Misses | Date MAE (days) |
|---|---|---:|---:|---:|---:|---:|---:|
| Original | Naive | 68 | 58.6% | 94.4% | 48 | 4 | 6.16 |
| Original | Before | 65 | 84.4% | 90.3% | 12 | 7 | 1.11 |
| Original | After | 69 | 100.0% | 95.8% | 0 | 3 | 1.29 |
| Frozen | Naive | 134 | 51.9% | 67.0% | 124 | 66 | 6.36 |
| Frozen | Before | 81 | 66.9% | 40.5% | 40 | 119 | 1.42 |
| Frozen | After | 152 | 87.4% | 76.0% | 22 | 48 | 1.34 |

The original 156 synthetic histories contain 72 subscription plans. The frozen challenge has 300 merchant histories with 200 plans, including 40 histories with two plans each. Date MAE measures the mean absolute error for detected plans only. **Independent real-data performance is unverified.**

The revised detector separates numbered instalments and likely loan payments from subscription totals. A regular payment without a loan or term marker can still be a false alarm. Overlapping plans with variable prices remain difficult. See [evaluation and scenario breakdown](../data/recurring_evaluation.md).

## Everyday views, budgets and forecasts

Overview opens on the selected statement month. Choose Today, This week (Monday onward) or This month for calendar summaries. The demo uses the end of its latest synthetic month. Personal sessions use today's local date. Zero requires observed coverage. Missing dates show No data. A partial period can still show its recorded payments.

Budgets repeat across accounts each month. Set Overall and category limits in INR, with two shared thresholds (80% and 100% by default). Remaining allowance starts tomorrow and rounds down to whole paise. Pace extrapolates recorded month-to-date spending only when the month is covered through today. Budgets, thresholds and dismissed observations are included in the private JSON download. Dismissal has no effect on actual payments.

The next forecast follows the latest complete month. With 1 to 3 months it repeats the last month. At 4 months it can compare against the trailing three-month average. At 18 months Ridge can win only on lower validation error. At 24 months the last six months are held out for rolling evaluation. Categories require at least six months, positive spend in two of the last three months and combined absolute error at most 25% of their net spending over those three months. The remainder reconciles to the total. Unsupported breakdowns show a reason.

[Read the synthetic MAE and unusual-purchase results](../data/m5_evaluation.md). Run `python -m scripts.evaluate_m5` for both tables. To test a local app in Edge with invented data, run `python -m scripts.check_m5 8501`.

### Additional synthetic evaluation

| Rolling method | Months | MAE (INR) | Improvement vs previous month |
|---|---:|---:|---:|
| Last month | 25 | 6,270.32 | 0.00% |
| Three-month average | 25 | 5,297.00 | 15.52% |
| Ridge regression | 25 | 5,024.73 | 19.86% |

| Original rule, synthetic prevalence | Purchases | TP | FP | FN | Precision | Recall | False alarms per 100 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Balanced (50%) | 240 | 97 | 15 | 23 | 86.6% | 80.8% | 6.25 |
| Low prevalence (4%) | 1000 | 36 | 76 | 4 | 32.1% | 90.0% | 7.60 |

Predict months 12 through 36 inclusive from earlier months only. Fit each method independently, including an experimental Ridge fit on 11 past observations at the first origin. This comparison does not change production method eligibility. Improvement uses the mean absolute error over all 25 shared targets.

The original balanced simulation uses seed 51423. The second uses seed 84722 with 40 unusual and 960 ordinary purchases, holding the scenario mix within each class constant. False alarms per 100 use all scored purchases as the denominator. The 4% prevalence is an assumption, not a measured rate. Neither set establishes real-world precision. Run `python -m scripts.rolling_evidence`.

### Unusual purchases, frozen synthetic comparison

| Rule | Purchases | TP | FP | FN | Precision | Recall | False alarms per 100 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original | 5,000 | 173 | 370 | 27 | 31.9% | 86.5% | 7.40 |
| Updated | 5,000 | 133 | 25 | 67 | 84.2% | 66.5% | 0.50 |

The updated rule prevented 345 false alarms and missed 40 additional unusual purchases. It requires a price at least 2.4 times the historical median and an excess of at least INR 100 and 5.5 median absolute deviations. This is a spending observation. Both rules use up to 30 earlier purchases, with at least five for a merchant or seven for a category.

Selection used 72 settings on 2,500 synthetic validation histories (seed 613009), maximizing F0.5 subject to at least 65% recall. The [one-time comparison](../data/alert_test.json) used new histories (seed 309871) from the same generator. Both sets assume 4% unusual purchases, split equally between moderate and large spikes. Each history contributes one scored probe. This simulation uses a single spending category and does not measure performance on personal statements. Run `python -m scripts.alert_experiment` for validation only. The earlier M5 tables retain the original rule.

## Third-party synthetic categorizer evaluation

Across 6,598 mapped Kaggle purchases, the unchanged model scored 0.9567 macro F1 and keywords scored 0.9366. The dataset contains just 19 mapped templates. On five reserved templates, the current model, validation-selected candidate and keyword rules tied at 1.0000. The original 13-class unseen-merchant score stayed at 0.6468. We kept the deployed model unchanged. See [mapping, confusion matrices and frozen comparison](../data/kaggle_study.md).

## Statement import evidence

See [compatibility, template constraints and fallback steps](../data/import_compatibility.md). **Each entry is a synthetic layout, unverified** with real exports. No independent real-data results are available. The app names describe illustrative flat CSV schemas only.

| Synthetic v1 layout | File | Exact rows | Exact totals (files) |
|---|---|---:|---:|
| Signed | csv | 2/2 | 1/1 |
| Split | csv | 2/2 | 1/1 |
| DR/CR | csv | 2/2 | 1/1 |
| Workbook | xlsx | 2/2 | 1/1 |
| Bank | pdf | 2/2 | 1/1 |
| Card | pdf | 2/2 | 1/1 |
| Encrypted bank | pdf | 2/2 | 1/1 |
| Google Pay | csv | 2/2 | 1/1 |
| PhonePe | csv | 2/2 | 1/1 |
| Paytm | csv | 2/2 | 1/1 |

Messy set rejected 1/9 rows (11.1%) across four files. All 8 valid rows matched.

Each row must match the date, description, signed paise and reference in order. A file passes totals only when gross debits and credits both match independently. These small equivalence fixtures reuse two payments across layouts. The messy test combines title rows, different date and sign formats, a second worksheet and one invalid date. Reproduce with `python -m scripts.evaluate_imports`.

## Full V1 roadmap

M3 expanded imports, M6 receipt OCR, M7 Account Aggregator Simulation and M8 validation and packaging are all **in scope**. M8 covers local packaging and validation. [M6](receipt-ocr.md) covers local receipt and limited statement OCR. M7 is a local Simulation. Setu provider verification is pending.

## Inputs and limits
- UTF-8 CSV with headers, date, description and either separate debit/credit fields, signed amount, or amount and DR/CR. Optional columns include Reference, Account Number, Balance, Statement Start and Statement End. Repeated account numbers generate stable masked names. Check nicknames when numbers are absent. The importer skips identical files and asks which account owns overlaps with matching references. Conflicting merchants stay in review. Examples are in examples/. There is no live bank connection.
- Upload together, up to eight files, 5 MiB per file and 12 MiB / 20,000 rows overall. Confirm the day order and charge sign. Invalid records require acknowledgement before skipping.
- Review possible matches. Rules can miss transfers or refunds with unfamiliar descriptions. For each selected account include both sides of internal transfers and card purchases. A bank repayment alone cannot reveal the underlying purchases. Label uncertain records manually. Subscriptions remain ordinary charges on the ledger.
- Income and net savings reflect covered rows only. Incomplete statements, partial months and missing accounts distort comparisons. Coverage is inferred from the first and last transaction dates in each file or mapped Statement Start and Statement End dates. Coverage requires a closed calendar month across all selected accounts. Rejected rows disqualify a file as evidence. Missing monthly account activity breaks the forecast history. Date spans cannot prove that a bank export includes every transaction. Forecasts are estimates. Test results on generated data do not establish real-world accuracy.
- Personal input stays in a temporary session on the local Streamlit server. Only the synthetic demo and trained model are shared caches. Keep originals outside the repository. Only masked verification samples belong in the ignored samples_private/ folder. Avoid exposing the local server through a tunnel. Clear session drops the app’s references to the current data. It does not securely erase memory or delete the source files.

## Verification

The model report compares a word and character classifier with keyword rules. On the included synthetic evaluation, macro F1 was 0.940 for grouped descriptions and 0.647 for the reserved merchants. The same synthetic splits have been inspected during development. Verify performance with independent labelled data before extrapolating to personal statements.

The reconciliation benchmark in spendsense/benchmark.py contains 17 labelled pairs. Each detector recognized three out of four true pairs automatically with no false matches in this small set. Uncertain positives routed to review count as misses. The review workload in Session settings measures flagged rows across all checks.

See [validation instructions](validation.md) for clean installation, browser checks and deployment boundaries. The dedicated hosted entry point is `cloud_demo.py`.

Run `python -m scripts.evaluate` only when you intend to refresh the bundled classification report. See [data provenance](../data/README.md). The classifier uses word and character TF-IDF with logistic regression.


## Account Aggregator Simulation

The Simulation reads only the bundled HDFC and ICICI examples. The account names identify fictional examples. Both the local and synthetic-only demo entry points use the same offline flow. No credentials are required in development or CI.

A request fixes the selected accounts and inclusive dates within June 2026. Approval authorizes read-only retrieval for spending analysis until ten minutes after the request. The simulated account holder can deny access instead. Expiry uses a monotonic clock checked on interaction, so an idle tab may display old results until the next interaction. The expiry button lets a reviewer exercise this branch immediately.

Retrieval parses the fictional rows, filters by the request and limits reported coverage to that range. Each account and range has a stable source key. The normal workspace and matching code deduplicate repeat fetches, reconcile transfers and classify spending. Results stay in a dedicated session object outside personal imports, exports and caches. An outage preserves any last successful result. Revocation, expiry on interaction, starting over and clearing the session discard access to the Simulation ledger. The bundled example files remain available for a new request.

The full Simulation range gives 10 source records, one duplicate copy and a matched transfer pair. The two unresolved dining charges remain included in provisional spending of INR 4,049. No live provider was contacted. Consent screens, outage handling and expiry are simulated locally. Real identity checks, redirects, network retries and provider revocation are unverified.
