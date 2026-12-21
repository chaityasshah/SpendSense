# Learn SpendSense from the running app

## Lesson 1 · Where did ₹450 go?

Open Review center in the full demo. Filter by Duplicate. Two Swiggy charges have the same date and amount. The information available cannot prove that one is a duplicate. Predict what happens to spending, income and savings if you mark the second charge as a duplicate.

1. In spendsense/demo.py look for the loop that adds Swiggy twice. The amount passed in is −450 rupees. The app keeps it as −45000 paise to avoid rounding when matching records.
2. In spendsense/ledger.py, _duplicates checks references. With no reliable reference, the row keeps its expense type and gets a review flag.
3. In app.py, editor records the decision in the current Streamlit session. A tuple holds the row ID, type and category.
4. In spendsense/analysis.py, reviewed copies the source data and applies those tuples. Only expenses and refunds contribute to spending. A duplicate stays visible with zero effect.
5. In summaries, DuckDB groups the rows by month and category. The dashboard reads those totals in spendsense/views.py.

Confirm the duplicate. Spending should fall by ₹450, earnings should stay the same and net savings should rise by ₹450. Undo the decision. Explain why the original CSV did not need to change.

**Your exercise.** In a copy of examples/hdfc.csv give the two Swiggy rows different references. Import the copy locally. Verify both still count and the duplicate warning disappears. Compare with the two Uber rows sharing a reference.

## Follow-up lessons
- Python and pandas · Trace a signed amount through imports.py. Test a conflicting DR/CR sign in tests/test_ledger.py.
- SQL · Explain why a ₹150 refund reduces spending instead of increasing income. Compare one account with all accounts.
- Streamlit · Follow the reset callback and find the difference between cached synthetic history and session data.
- Classification · Trace a grocery purchase through classify.py. Explain the confidence threshold, repeated descriptions, keyword baseline and unseen merchant score using scripts/evaluate.py.
- Forecasting · Work through three monthly values by hand. In forecast.py find where each method is chosen using only earlier months. Explain why a rare travel purchase might stay in the remainder.
- Testing and deployment · Run the tests. Add a new case before making a change. Rehearse a demo that explains one tradeoff and one failure mode.

For interviews, describe the help you used, what you tested yourself, and which changes you can explain and reproduce. Report synthetic metrics as synthetic.
