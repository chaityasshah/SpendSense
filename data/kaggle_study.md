# SpendSense categorizer evaluation

**Third-party synthetic** · [Indian Banking Transaction Text Dataset](https://www.kaggle.com/datasets/coderanand/indian-banking-transaction-text-dataset) · coderanand · version 1 · Kaggle licence metadata [Apache 2.0](https://www.apache.org/licenses/LICENSE-2.0).

## Current model before adaptation

The original classifier was initialized from the bundled training data only. No external examples were added for this audit. The keyword comparator uses the original first-match rules. Both read the full narration. Proposals marked for review still count. No labels, amounts or provider rows are included in the repository as training data from this study.

| Kaggle label | Count | Accepted SpendSense predictions |
|---|---:|---|
| Food | 2,196 | Dining, Groceries |
| Shopping | 2,220 | Shopping |
| Travel | 2,182 | Travel, Transport |
| Investment | 2,250 | Unmapped, outside purchase taxonomy |
| EMI | 2,152 | Unmapped, loan instalment |

The three mapped classes cover 6,598 of 11,000 rows (60.0%). We aggregate predictions because Food includes grocery purchases and Travel includes local rides. The dataset cannot verify those finer distinctions. Macro F1 weights the three mapped classes equally. Predictions outside them count against recall.

| Class | Model precision | Model recall | Keyword precision | Keyword recall |
|---|---:|---:|---:|---:|
| Food | 88.48% | 100% | 100% | 85.52% |
| Shopping | 100% | 87.12% | 100% | 79.82% |
| Travel | 100% | 100% | 100% | 100% |

### Confusion matrices

Rows show the actual label. Columns show predictions. Outside includes Other and any unsupported prediction.

| Method and actual | Food | Shopping | Travel | Outside |
|---|---:|---:|---:|---:|
| Model · Food | 2,196 | 0 | 0 | 0 |
| Model · Shopping | 286 | 1,934 | 0 | 0 |
| Model · Travel | 0 | 0 | 2,182 | 0 |
| Keywords · Food | 1,878 | 0 | 0 | 318 |
| Keywords · Shopping | 0 | 1,772 | 0 | 448 |
| Keywords · Travel | 0 | 0 | 2,182 | 0 |

[Original scores and fine-grained confusion counts](kaggle_baseline.json)

## Template overlap and sensitivity

The 6,598 mapped strings had zero exact duplicates, 2,503 distinct model-normalized strings and only 19 base narrations after removing pipe-separated reference and amount metadata. All 19 occurred in both supplied files. We normalized the base text, removed tokens containing digits and grouped connected variants with binary character 3–4 gram cosine similarity of at least 0.85. This produced 19 groups. No exact base template overlapped the bundled training templates.

| Full audit metric | Model macro F1 | Keywords macro F1 |
|---|---:|---:|
| Every row counts equally | 0.9567 | 0.9366 |
| Each template has total weight one | 0.9627 | 0.9373 |
| Strict Food → Dining, Shopping → Shopping, Travel → Travel | 0.8600 | 0.7717 |

Equal template weighting increased the model score by 0.0061 and the keyword score by 0.0007. Repetition did not inflate this particular row-weighted score. It does severely limit independent evidence. All 286 model errors came from one Shopping template in the training partition, predicted as Groceries. The strict comparison penalizes valid subcategories and is a sensitivity check.

## Frozen grouped evaluation

We pooled the two supplied files and assigned entire templates within each class with seed 491703. The partition was fixed before the initial audit. The requested full-data baseline includes the eventual test rows. Its original predictions were reused for the paired comparison. The candidate was evaluated on test once. This is a grouped retrospective comparison, not a blind external replication.

| Partition | Templates | Rows |
|---|---:|---:|
| Training | 9 | 3,234 |
| Validation | 5 | 1,671 |
| Test | 5 | 1,693 |

We tested 16 combinations of training weight (0, 1, 2, 4 examples per group), stripping reference metadata and keyword fallback for unknown predictions. Only training templates could augment fitting. Compatible fine labels came from existing keyword and model predictions with the primary class as fallback. All candidates tied at 1.000 validation macro F1. The fixed tie-break preferred zero extra rows, stripped metadata and no fallback. [Validation scores and frozen hashes](kaggle_selection.json)

| Evaluation | Current | Candidate | Keyword |
|---|---:|---:|---:|
| Third-party synthetic grouped test, 3 classes | 1.0000 | 1.0000 | 1.0000 |
| Original synthetic unseen merchants, 104 rows, 13 classes | 0.6468 | 0.6468 | 0.6014 |

All three grouped matrices were diagonal with counts 607 Food, 453 Shopping and 633 Travel. Per-class precision and recall were 100% for each. The original unseen-merchant evaluation fits on 571 bundled development rows and reserves the original merchant list. The two evaluations have different label sets and difficulty.

**Decision:** Keep the deployed classifier unchanged. The selected candidate showed no measured gain. Five held-out templates do not support a claim of perfect generalization or real banking accuracy. [Frozen results](kaggle_result.json)

## Reproducibility and privacy

For a fresh independent run use a separate checkout without pre-existing output reports. Place the two source CSVs in the ignored samples_thirdparty/kaggle directory. Run `python -m scripts.kaggle_study`, then `python -m scripts.kaggle_candidate`, then `python -m scripts.kaggle_candidate --score`. The scripts use exclusive output creation. The local prediction cache contains only paired class predictions and stays ignored. CI uses invented examples and never scores the reserved data.
