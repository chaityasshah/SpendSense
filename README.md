# SpendSense
A Streamlit spending dashboard for INR statements. Start with a 36-month synthetic account history, or run the app locally to review personal CSVs. No cloud AI keys or login required.

## Run on Windows
Open PowerShell in this folder. On a fresh checkout, set up Python 3.12–3.14 first.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt pytest
```

Start the synthetic demo with the following command.

```powershell
.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

For local personal imports, run `.\run_local.ps1` instead. If PowerShell scripts are disabled, use these commands in a fresh terminal.

```powershell
$env:SPENDSENSE_LOCAL = "1"
.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

Open [SpendSense](http://127.0.0.1:8501). Stop the terminal server with Ctrl+C. A reload or session reset can discard your work.

## Two-minute walkthrough
1. The default Overview has four demo accounts and model-predicted categories. Select a month and account. Click a spending insight to see the purchases behind it.
2. Open Review center. Two ₹450 Swiggy payments lack references. The total includes both until you confirm a duplicate. Choose Duplicate and save. Check the monthly change, then undo.
3. Try Import data with all three sample files. This runs the trained classifier. Use the same account nickname on overlapping statements. Check the dates, signs and preview before replacing the workspace. The example should give ₹50,000 income and ₹5,798 spending before manual review.
4. Reload the full demo. Forecast shows the next month after the selected period. Model report gives separate synthetic scores for grouped descriptions and unfamiliar merchants.
5. Start [the first lesson](LEARN.md).

## Inputs and limits
- UTF-8 CSV with headers, date, description and either separate debit/credit fields, signed amount, or amount and DR/CR. Optional columns include Reference, Account Number, Balance, Statement Start and Statement End. Repeated account numbers generate stable masked names. Check nicknames when numbers are absent. The importer skips identical files and asks which account owns overlaps with matching references. Conflicting merchants stay in review. Examples are in examples/. No live bank connection or PDF extraction.
- Upload together, up to eight files, 5 MiB per file and 12 MiB / 20,000 rows overall. Confirm the day order and charge sign. Invalid records require acknowledgement before skipping.
- Review possible matches. Rules can miss transfers or refunds with unfamiliar descriptions. For each selected account include both sides of internal transfers and card purchases. A bank repayment alone cannot reveal the underlying purchases. Label uncertain records manually. Subscriptions appear as ordinary charges.
- Income and net savings reflect covered rows only. Incomplete statements, partial months and missing accounts distort comparisons. Coverage is inferred from the first and last transaction dates in each file or mapped Statement Start and Statement End dates. Coverage requires a closed calendar month across all selected accounts. Rejected rows disqualify a file as evidence. Missing monthly account activity breaks the forecast history. Date spans cannot prove that a bank export includes every transaction. Forecasts are estimates. Test results on generated data do not establish real-world accuracy.
- Personal input stays in a temporary session on the local Streamlit server. Only the synthetic demo and trained model are shared caches. Keep your statements outside this folder. Avoid exposing the local server through a tunnel. Clear session drops the app’s references to the current data. It does not securely erase memory or delete the source files.

## Verification

The model report compares a word and character classifier with keyword rules. On the included synthetic evaluation, macro F1 was 0.940 for grouped descriptions and 0.647 for the reserved merchants. The same synthetic splits have been inspected during development. Verify performance with independent labelled data before extrapolating to personal statements.

The reconciliation benchmark in spendsense/benchmark.py contains 17 labelled pairs. Each detector recognized three out of four true pairs automatically with no false matches in this small set. Uncertain positives routed to review count as misses. The review workload in Session settings measures flagged rows across all checks.

To exercise the real browser flow, run the local launcher, then run these commands in a second terminal. The test uses two isolated browser contexts and fictional in-memory files. It requires Microsoft Edge on Windows.

~~~powershell
.venv\Scripts\python.exe -m pip install playwright
.venv\Scripts\python.exe -m scripts.check_browser --channel msedge
~~~

## Reproduce and deploy
```powershell
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m scripts.evaluate
```

The second command refreshes data/classification_metrics.json. See [data provenance](data/README.md). The classifier uses word and character TF-IDF with logistic regression. Validation groups repeated normalized text and separately reserves named merchants. Demo backtesting uses one-month-ahead predictions, selects a method on prior months and compares against last month on six held-out months.

For a hosted demo, publish only the repository source, example CSVs and bundled training data, then point a Streamlit deployment at app.py. Leave SPENDSENSE_LOCAL unset. Verify that only the bundled file picker appears on Import data. Exclude .venv, .packages, secrets and personal files. No public site is provisioned by this project.
