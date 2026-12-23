# SpendSense

**A personal spending dashboard for Indian bank, card and UPI statements.**

A ₹450 order can appear in both a bank statement and a payment app. Counting both makes dinner look twice as expensive. SpendSense keeps both records, links matching payments and shows how much was actually spent. When the evidence is ambiguous, the user can inspect the transactions and undo a decision.

Built with Python, Streamlit, pandas, DuckDB, scikit-learn and Plotly. The demo runs without an account or API key.

![Synthetic dashboard showing income, purchases less refunds, net savings and category breakdown](docs/images/overview.png)

## Two-minute demo

1. **0:00–0:25 · Overview** — Switch from the selected month to this week. Compare spending with income and check whether the dates are covered.
2. **0:25–0:50 · Insights** — Open a category change. Follow the merchant contributions back to the payments in both months.
3. **0:50–1:15 · Review center** — Inspect a flagged payment, save a decision and undo it. Explain why uncertain totals stay provisional.
4. **1:15–1:35 · Subscriptions** — Compare a recurring charge with its annual cost. Dismissing a suggestion leaves posted spending unchanged.
5. **1:35–2:00 · Forecast** — Compare the selected method with repeating last month. Show how the estimate performed on later months.

![Synthetic forecast showing the selected method, held-out errors and category estimates](docs/images/forecast.png)

## Account Aggregator Simulation

Open **AA Simulation** and choose fictional accounts and dates in June 2026. Request consent, approve it as the simulated account holder, then fetch twice. The second fetch adds no rows. Try the outage switch, expiry and revocation. Results appear in a separate Simulation ledger, leaving your dashboard untouched.

This Simulation runs entirely inside the app with bundled examples. No credentials, live bank data or Setu requests are involved. **Provider verification pending.** [Simulation scope and limitations](docs/technical-notes.md#account-aggregator-simulation)

## How it works

```mermaid
flowchart TD
    S[AA Simulation] --> T[Scoped fictional records in a separate session ledger]
    T --> E
    A[Built-in fictional history] --> D[Source records in integer paise]
    B[Local CSV, Excel or text PDF] --> C[Map columns and validate balances]
    C --> D
    D --> E[Match duplicate payments and internal transfers]
    E --> F[TF-IDF and logistic regression]
    F --> G[Session ledger]
    G --> H[DuckDB summaries and Plotly charts]
    G --> I[Budgets, recurring charges and unusual purchases]
    G --> J[Rolling monthly forecasts]
    G --> K[Review and undo]
    K --> G
```

- **Keep the evidence.** Matching changes how records count. The source rows remain available for review. Amounts use integer paise to avoid rounding drift.
- **Make uncertainty visible.** Incomplete months stay out of forecasting. Estimated renewals never become booked purchases. Explanations use checked sums and templates.
- **Separate demo and local use.** The hosted entry point exposes only fictional data. Local imports and corrections live in one session. Only the bundled classifier and generated demo history use shared app caches.

## Results

Each row identifies the source of the evidence. No personal statements were used to estimate accuracy.

| Task | Evidence | Result |
|---|---|---|
| [Tilted receipt follow-up](data/tilt_study.json) | Synthetic | On 20 new tilted receipts both parsers read 14 totals and left six blank. All dates and merchants matched. |
| [Receipt OCR](docs/receipt-ocr.md) | Synthetic | 18/24 merchant names and dates each, 16/24 totals exact. Two needed correction and six were rejected. |
| [Statement extraction](docs/validation.md) | Third-party synthetic | 54/54 exact rows across three PDFs, including 24/24 on the held-out layout |
| [Purchase classification](data/kaggle_study.md) | Third-party synthetic | 0.957 macro F1 vs 0.937 for keyword rules on 6,598 mapped purchases across 19 templates |
| [Unseen merchants](data/classification_metrics.json) | Synthetic | 0.647 macro F1 across 13 classes on 104 reserved examples |
| [Subscription detection](data/recurring_evaluation.md) | Synthetic | 87.4% precision and 76.0% recall on the frozen challenge |
| [Unusual purchases](data/alert_test.json) | Synthetic | At 4% prevalence, precision rose from 31.9% to 84.2%, recall fell from 86.5% to 66.5% and false alarms fell from 7.4 to 0.5 per 100 purchases |
| [Net spending forecast](docs/technical-notes.md) | Synthetic | Across 25 rolling targets, Ridge reduced mean absolute error by 19.86% versus repeating last month |

The screenshot shows a separate six-month synthetic holdout. Ridge won on earlier validation months, then the three-month average made smaller errors on that holdout. The app preserves the original selection so the comparison stays honest.

## Run locally

From the repository root with Python 3.14 and PowerShell, run

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run cloud_demo.py --server.address 127.0.0.1
```

Open [the local demo](http://127.0.0.1:8501). On macOS or Linux use `.venv/bin/python` instead of the Windows interpreter path.

For personal imports on Windows, stop the demo and run `.\run_local.ps1`. On macOS or Linux run `SPENDSENSE_LOCAL=1 .venv/bin/python -m streamlit run app.py --server.address 127.0.0.1`. Keep this server private. Session exports are sensitive, unencrypted JSON. Clearing the session leaves downloads on disk.

## Limits and next steps

SpendSense relies on statement exports. It has no live bank connection. [Supported layouts](data/import_compatibility.md) cover INR and selected text PDFs. Scanned statement support is limited to simple signed tables. Both third-party synthetic AgamiAI samples failed the import limits and used unsupported layouts. The classification study groups several fine categories and excludes investment and EMI labels. Repeated templates limit what the high score says about unfamiliar merchants.

For offline receipt OCR with **RapidOCR**, install `python -m pip install -r requirements-ocr.txt` in the app environment and open **Scan receipts** in local mode. See [OCR setup, review steps and limits](docs/receipt-ocr.md). See the [interview guide](docs/interview.md), [validation and packaging notes](docs/validation.md), [technical notes](docs/technical-notes.md) and [training data licence](data/README.md).
