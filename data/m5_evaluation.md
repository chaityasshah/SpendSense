# M5 evaluation on synthetic data

Reproduce from the project root with `python -m scripts.evaluate_m5`. No personal data is read. These are development measurements. Independent real-data performance remains unverified.

## Monthly net spending

The reproducible demo spans December 2023 through November 2026. The app's moving demo date may differ. The target is purchases less posted refunds. Matched transfers, duplicate copies and estimated future renewals do not count. Pending purchases under review retain their provisional treatment.

Compare the three methods using months 19 through 30 for validation. Freeze the selection before scoring June through November 2026. At each of the six steps, fit on earlier months only. Mean absolute error (MAE) averages the absolute difference in rupees between each prediction and actual net spending. Negative changes mean a smaller error than repeating last month.

| Method | MAE (INR) | Change vs baseline (INR) |
|---|---:|---:|
| Last month | 6,067.17 | +0.00 |
| Three-month average | 5,526.06 | -541.11 |
| Ridge regression | 5,895.52 | -171.65 |

Selected on earlier validation months: **Ridge regression**.

Ridge improved on repeating last month by 2.8% on the six test months. The three-month average was best on that test window, reducing MAE by 8.9%. That result was not used to change the validation selection.

## Unusual purchases

| Synthetic probe | TP | FP | FN | TN | Precision | Recall |
|---|---:|---:|---:|---:|---:|---:|
| Typical | 0 | 0 | 0 | 60 | - | - |
| Variable | 0 | 15 | 0 | 45 | 0.0% | - |
| Moderate spike | 37 | 0 | 23 | 0 | 100.0% | 61.7% |
| Large spike | 60 | 0 | 0 | 0 | 100.0% | 100.0% |
| All | 97 | 15 | 23 | 105 | 86.6% | 80.8% |

Seed 51423 produces 240 independent synthetic histories with 8 to 24 earlier purchases. Half of the final purchases use a new merchant to exercise the category fallback. Score only the final purchase. The detector cannot see the generator's labels. Typical and variable scenarios are negative cases. Moderate and large injected spikes are positive cases. The amount ranges overlap deliberately.

The detector uses up to 30 earlier purchases, requiring five at a merchant or seven in a category. Same-day and future purchases cannot influence the comparison. The excess over the median must reach the largest of INR 100, the median itself and 4.5 times the median absolute deviation. This keeps a zero deviation from triggering small changes.

TP means correctly flagged, FP means false alarms, FN means missed spikes and TN means correctly unflagged. Precision divides TP by TP + FP. Recall divides TP by TP + FN. A dash denotes an undefined rate. Fifteen variable purchases produced false alarms and 23 moderate spikes were missed. Labels represent simulated spending patterns only. They do not measure fraud detection or actual user preferences.
