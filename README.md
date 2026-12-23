# SpendSense

**A personal spending dashboard for Indian bank, card and UPI statements.**

In a synthetic example, a ₹450 order can appear in both a bank statement and a payment app. Counting both makes dinner look twice as expensive. SpendSense keeps both records, links matching payments and shows how much was actually spent. When the evidence is ambiguous, the user can inspect the transactions and undo a decision.

Built with Python, Streamlit, pandas, DuckDB, scikit-learn and Plotly. The demo runs without an account or API key.

![Synthetic dashboard showing income, purchases less refunds, net savings and category breakdown](docs/images/overview.png)

## Two-minute demo

1. **0:00–0:25 · Overview** — Compare spending with income. Open an insight and trace a change to its payments.
2. **0:25–0:50 · Review center** — Inspect a possible duplicate, save a decision and undo it.
3. **0:50–1:10 · Forecast** — Compare the selected method with repeating last month.
4. **1:10–1:40 · AA Simulation** — Approve the fictional request, fetch twice and revoke access. The dashboard stays unchanged.
5. **1:40–2:00 · Receipt review** — Show the local screenshot below. Compare the total with the receipt and explain when to link a payment or add cash.

![Synthetic forecast showing the selected method, held-out errors and category estimates](docs/images/forecast.png)

## Receipt OCR · local only

Open **Scan receipts** in personal mode. RapidOCR reads the image on the local machine. Check the merchant, date and total beside the original. Link an existing payment to avoid counting it twice, or confirm a missing cash purchase. Unreadable scans prompt a retake or manual entry. The synthetic-only demo has no upload controls.

![Synthetic receipt beside the editable RapidOCR draft before confirmation](docs/images/receipt.png)

## Account Aggregator Simulation

Open **AA Simulation** and choose fictional accounts and dates in June 2026. Request consent, approve it as the simulated account holder, then fetch twice. The second fetch adds no rows. Try the outage switch, expiry and revocation. Results appear in a separate Simulation ledger, leaving your dashboard untouched.

This Simulation runs entirely inside the app with bundled examples. No credentials, live bank data or Setu requests are involved. **Provider verification pending.** [Simulation scope and limitations](docs/technical-notes.md)

![Synthetic Simulation ledger after a repeated fetch with no extra rows](docs/images/simulation.png)

## How it works

```mermaid
flowchart TD
    A[Built-in fictional history] --> D[Source records in integer paise]
    B[Local statements] --> C[Check mapping and balances]
    C --> D
    R[Local scan] --> O[RapidOCR and manual review]
    O -->|Confirmed statement rows| D
    O -->|Confirmed cash or receipt link| G
    D --> E[Match duplicates and transfers]
    E --> F[TF-IDF and logistic regression]
    F --> G[Session ledger]
    G --> H[DuckDB summaries and Plotly charts]
    G --> I[Budgets, recurring charges and unusual purchases]
    G --> J[Rolling monthly forecasts]
    G --> K[Review and undo]
    K --> G
    subgraph Simulation
        S[Choose fictional accounts and dates] --> T[Approve consent and fetch]
        T --> U[Run same matching code on fictional rows]
        U --> V[Isolated Simulation ledger]
        V --> W[Discard on revocation or expiry check]
    end
```

- **Keep the evidence.** Matching changes how records count. The source rows remain available for review. Amounts use integer paise to avoid rounding drift.
- **Make uncertainty visible.** Incomplete months stay out of forecasting. Estimated renewals never become booked purchases. Explanations use checked sums and templates.
- **Separate demo and local use.** The hosted entry point exposes only fictional data. Local imports and corrections live in one session. Only the bundled classifier and generated demo history use shared app caches.

## Results

Each row identifies the source of the evidence. No personal statements were used to estimate accuracy.

| Task | Evidence | Result |
|---|---|---|
| [Tilted receipt follow-up](data/tilt_study.json) | Synthetic | Both parsers matched 14/20 totals, left 6 blank and matched all merchants and dates. |
| [Receipt OCR](docs/receipt-ocr.md) | Synthetic | Release replay on development examples matched 18/24 merchants, 18/24 dates and 18/24 totals. All 6 blurred receipts were rejected. |
| [Statement extraction](docs/validation.md) | Third-party synthetic | 54/54 exact rows across three PDFs, including 24/24 on the originally held-out layout |
| [Purchase classification](data/kaggle_study.md) | Third-party synthetic | 0.957 macro F1 vs 0.937 for keyword rules on 6,598 mapped purchases across 19 templates |
| [Unseen merchants](data/classification_metrics.json) | Synthetic | 0.647 macro F1 across 13 classes on 104 reserved examples |
| [Subscription detection](data/recurring_evaluation.md) | Synthetic | 87.4% precision and 76.0% recall on the frozen challenge |
| [Unusual purchases](data/alert_test.json) | Synthetic | At 4% prevalence, precision rose from 31.9% to 84.2%, recall fell from 86.5% to 66.5% and false alarms fell from 7.4 to 0.5 per 100 purchases |
| [Net spending forecast](docs/technical-notes.md) | Synthetic | Across 25 rolling targets, Ridge reduced mean absolute error by 19.86% versus repeating last month |

The screenshot shows a separate six-month synthetic holdout. Ridge won on earlier validation months, then the three-month average made smaller errors on that holdout. The app preserves the original selection so the comparison stays honest.

The [release replay](docs/validation.md) reused the original fixtures to check reproducibility. Only the separate tilted study tested the receipt fix on unseen examples. Real-world performance remains unverified.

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

SpendSense relies on statement exports. It has no live bank connection. [Supported layouts](data/import_compatibility.md) cover INR and selected text PDFs. Scanned statement support is limited to simple signed tables. Both third-party synthetic AgamiAI samples exceeded upload limits and used unsupported layouts. The classification study groups several fine categories and excludes investment and EMI labels. Repeated templates limit what the high score says about unfamiliar merchants.

For offline receipt OCR with **RapidOCR**, install `python -m pip install -r requirements-ocr.txt` in the app environment and open **Scan receipts** in local mode. See [OCR setup, review steps and limits](docs/receipt-ocr.md). See the [V1 roadmap](docs/roadmap.md), [interview guide](docs/interview.md), [validation and packaging notes](docs/validation.md), [technical notes](docs/technical-notes.md) and [training data licence](data/README.md).
