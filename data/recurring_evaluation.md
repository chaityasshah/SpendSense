# M4 recurring payment evaluation

The original 156 synthetic histories contain 72 subscription plans. The frozen challenge has 300 merchant histories with 200 plans, including 40 histories with two plans each. Date MAE measures the mean absolute error for detected plans only. **Independent real-data performance is unverified.**

| Synthetic set | Detector | Found | Precision | Recall | False alarms | Misses | Date MAE (days) |
|---|---|---:|---:|---:|---:|---:|---:|
| Original | Naive | 68 | 58.6% | 94.4% | 48 | 4 | 6.16 |
| Original | Before | 65 | 84.4% | 90.3% | 12 | 7 | 1.11 |
| Original | After | 69 | 100.0% | 95.8% | 0 | 3 | 1.29 |
| Frozen | Naive | 134 | 51.9% | 67.0% | 124 | 66 | 6.36 |
| Frozen | Before | 81 | 66.9% | 40.5% | 40 | 119 | 1.42 |
| Frozen | After | 152 | 87.4% | 76.0% | 22 | 48 | 1.34 |

## What changed

The original set was used during development. Four of seven previously missed delayed debits were recovered. All 12 original instalments carried a finance-related description. Their term length was unknown. Excluding them improved precision but does not demonstrate recognition of unmarked loans. The date error increased on this set because the detected population and projection rules changed.

The new challenge used different dates, names and noise. All 20 numbered EMIs and 20 lender-labelled cases were excluded. All 20 unmarked instalments and two drifting purchases were false alarms. The revised detector missed seven shifted monthly series, one skipped-month series and all 40 variable-price overlapping subscriptions. It found all 40 fixed-price overlapping plans.

## Scoring protocol

- Freeze the original detector, revised detector, merchant helper, original generator and scorer before generating the challenge. [Freeze manifest](recurring_freeze.json) stores the seed, timestamp and source hashes. The [original snapshot](../scripts/recurring_before.py) preserves the prior detection logic.
- Original seed 2074 uses 12 histories per scenario. Frozen seed 918273 uses 20 per scenario. [Challenge generator](../scripts/frozen_recurring.py) produces four to eight historical charges per plan. New noise includes early and late payments, skipped months, variable amounts, overlapping plans, unmarked loans and irregular purchases. Rows are shuffled.
- The answer key and next debit dates stay separate. Each case represents one merchant. Inputs include synthetic categories. This evaluates detection after categorization rather than the entire import pipeline.
- The naive baseline groups normalized merchant and exact amount, requiring at least three debits. Its next date is the latest charge plus the rounded median gap. It does not filter bills or require regular timing.
- The [scorer](../scripts/recurring_score.py) matches one prediction to at most one plan by observed price within a merchant history. Concurrent plans have disjoint price bands. Surplus predictions count as false alarms and unmatched plans count as misses. Future dates never determine the match. Precision is found divided by found plus false alarms. Recall is found divided by found plus misses. A dash means no applicable denominator.
- The challenge was scored once after freezing. The script refuses to overwrite [recorded counts and day errors](recurring_scores.json). The original development set remains available via `python -m scripts.evaluate_recurring`.

## Frozen decision rules

At least three charges are required. Weekly and monthly schedules permit one double interval. Cumulative calendar offsets must stay within a four-day weekly or ten-day monthly span. Mean absolute deviation around the median offset must be at most 1.6 and 2.25 days respectively. With just three monthly charges the span must be at most five days. Annual gaps allow ten days of variation. Weekly projections adjust for usual weekday. Calendar projections use the upper median day clipped to month end.

Amounts normally stay within 35% of the median. Known plans allow a single price step up to twofold. Overlapping exact-price groups split only when each independently meets timing requirements. Fixed amounts with advancing instalment numbers and a consistent total are labelled instalment / recurring bill. The final payment has no next date. Finance or loan wording without counts receives a term-unknown flag. No bill contributes to projected subscription totals. Actual expenses remain unchanged.

## Original scenarios

| Scenario | Detector | Found | Precision | Recall | False alarms | Misses | Date MAE (days) |
|---|---|---:|---:|---:|---:|---:|---:|
| monthly | Naive | 12 | 100.0% | 100.0% | 0 | 0 | 1.83 |
| monthly | Before | 12 | 100.0% | 100.0% | 0 | 0 | 0.83 |
| monthly | After | 12 | 100.0% | 100.0% | 0 | 0 | 0.83 |
| weekly | Naive | 12 | 100.0% | 100.0% | 0 | 0 | 1.25 |
| weekly | Before | 12 | 100.0% | 100.0% | 0 | 0 | 0.83 |
| weekly | After | 12 | 100.0% | 100.0% | 0 | 0 | 0.92 |
| annual | Naive | 12 | 100.0% | 100.0% | 0 | 0 | 2.50 |
| annual | Before | 12 | 100.0% | 100.0% | 0 | 0 | 1.58 |
| annual | After | 12 | 100.0% | 100.0% | 0 | 0 | 1.58 |
| price change | Naive | 8 | 100.0% | 66.7% | 0 | 4 | 30.38 |
| price change | Before | 12 | 100.0% | 100.0% | 0 | 0 | 1.00 |
| price change | After | 12 | 100.0% | 100.0% | 0 | 0 | 1.00 |
| skipped month | Naive | 12 | 100.0% | 100.0% | 0 | 0 | 5.08 |
| skipped month | Before | 12 | 100.0% | 100.0% | 0 | 0 | 0.75 |
| skipped month | After | 12 | 100.0% | 100.0% | 0 | 0 | 0.75 |
| delayed debit | Naive | 12 | 100.0% | 100.0% | 0 | 0 | 4.00 |
| delayed debit | Before | 5 | 100.0% | 41.7% | 0 | 7 | 2.40 |
| delayed debit | After | 9 | 100.0% | 75.0% | 0 | 3 | 3.11 |
| irregular shopping | Naive | 0 | - | - | 0 | 0 | - |
| irregular shopping | Before | 0 | - | - | 0 | 0 | - |
| irregular shopping | After | 0 | - | - | 0 | 0 | - |
| irregular meals | Naive | 0 | - | - | 0 | 0 | - |
| irregular meals | Before | 0 | - | - | 0 | 0 | - |
| irregular meals | After | 0 | - | - | 0 | 0 | - |
| food orders | Naive | 0 | 0.0% | - | 12 | 0 | - |
| food orders | Before | 0 | - | - | 0 | 0 | - |
| food orders | After | 0 | - | - | 0 | 0 | - |
| rent | Naive | 0 | 0.0% | - | 12 | 0 | - |
| rent | Before | 0 | - | - | 0 | 0 | - |
| rent | After | 0 | - | - | 0 | 0 | - |
| electricity | Naive | 0 | - | - | 0 | 0 | - |
| electricity | Before | 0 | - | - | 0 | 0 | - |
| electricity | After | 0 | - | - | 0 | 0 | - |
| monthly instalment | Naive | 0 | 0.0% | - | 12 | 0 | - |
| monthly instalment | Before | 0 | 0.0% | - | 12 | 0 | - |
| monthly instalment | After | 0 | - | - | 0 | 0 | - |
| occasional transfer | Naive | 0 | 0.0% | - | 12 | 0 | - |
| occasional transfer | Before | 0 | - | - | 0 | 0 | - |
| occasional transfer | After | 0 | - | - | 0 | 0 | - |

## Frozen scenarios

| Scenario | Detector | Found | Precision | Recall | False alarms | Misses | Date MAE (days) |
|---|---|---:|---:|---:|---:|---:|---:|
| monthly shifts | Naive | 20 | 100.0% | 100.0% | 0 | 0 | 4.15 |
| monthly shifts | Before | 6 | 100.0% | 30.0% | 0 | 14 | 2.50 |
| monthly shifts | After | 13 | 100.0% | 65.0% | 0 | 7 | 3.00 |
| weekly shifts | Naive | 20 | 100.0% | 100.0% | 0 | 0 | 1.90 |
| weekly shifts | Before | 8 | 100.0% | 40.0% | 0 | 12 | 1.12 |
| weekly shifts | After | 20 | 100.0% | 100.0% | 0 | 0 | 1.35 |
| annual shifts | Naive | 20 | 100.0% | 100.0% | 0 | 0 | 4.15 |
| annual shifts | Before | 20 | 100.0% | 100.0% | 0 | 0 | 3.00 |
| annual shifts | After | 20 | 100.0% | 100.0% | 0 | 0 | 3.00 |
| skipped month | Naive | 20 | 100.0% | 100.0% | 0 | 0 | 3.85 |
| skipped month | Before | 7 | 100.0% | 35.0% | 0 | 13 | 2.00 |
| skipped month | After | 19 | 100.0% | 95.0% | 0 | 1 | 2.11 |
| amount variation | Naive | 1 | 100.0% | 5.0% | 0 | 19 | 1.00 |
| amount variation | Before | 20 | 100.0% | 100.0% | 0 | 0 | 0.55 |
| amount variation | After | 20 | 100.0% | 100.0% | 0 | 0 | 0.55 |
| price increase | Naive | 12 | 63.2% | 60.0% | 7 | 8 | 43.83 |
| price increase | Before | 20 | 100.0% | 100.0% | 0 | 0 | 0.30 |
| price increase | After | 20 | 100.0% | 100.0% | 0 | 0 | 0.30 |
| overlap fixed | Naive | 40 | 100.0% | 100.0% | 0 | 0 | 1.02 |
| overlap fixed | Before | 0 | - | 0.0% | 0 | 40 | - |
| overlap fixed | After | 40 | 100.0% | 100.0% | 0 | 0 | 0.53 |
| overlap variable | Naive | 1 | 100.0% | 2.5% | 0 | 39 | 3.00 |
| overlap variable | Before | 0 | - | 0.0% | 0 | 40 | - |
| overlap variable | After | 0 | - | 0.0% | 0 | 40 | - |
| numbered EMI | Naive | 0 | 0.0% | - | 20 | 0 | - |
| numbered EMI | Before | 0 | - | - | 0 | 0 | - |
| numbered EMI | After | 0 | - | - | 0 | 0 | - |
| lender | Naive | 0 | 0.0% | - | 20 | 0 | - |
| lender | Before | 0 | 0.0% | - | 20 | 0 | - |
| lender | After | 0 | - | - | 0 | 0 | - |
| unmarked instalment | Naive | 0 | 0.0% | - | 20 | 0 | - |
| unmarked instalment | Before | 0 | 0.0% | - | 20 | 0 | - |
| unmarked instalment | After | 0 | 0.0% | - | 20 | 0 | - |
| utility bill | Naive | 0 | - | - | 0 | 0 | - |
| utility bill | Before | 0 | - | - | 0 | 0 | - |
| utility bill | After | 0 | - | - | 0 | 0 | - |
| irregular purchases | Naive | 0 | 0.0% | - | 18 | 0 | - |
| irregular purchases | Before | 0 | - | - | 0 | 0 | - |
| irregular purchases | After | 0 | - | - | 0 | 0 | - |
| irregular meals | Naive | 0 | 0.0% | - | 19 | 0 | - |
| irregular meals | Before | 0 | - | - | 0 | 0 | - |
| irregular meals | After | 0 | - | - | 0 | 0 | - |
| same amount drifting | Naive | 0 | 0.0% | - | 20 | 0 | - |
| same amount drifting | Before | 0 | - | - | 0 | 0 | - |
| same amount drifting | After | 0 | 0.0% | - | 2 | 0 | - |
