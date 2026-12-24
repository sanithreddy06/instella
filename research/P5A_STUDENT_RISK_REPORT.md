# P5A — Explainable student intelligence

## Existing workflow and available evidence

Instella's risk service evaluates tenant-configured attendance, assessment, SGPA, backlog, missing-assessment and compound rules. It refreshes known alerts, stores observations and explanations, and dispatches configured notifications. Mentor priorities use open-alert severity, attendance and CGPA. The Attendance Recovery Planner calculates a class-by-class what-if from recorded attendance and tenant thresholds. These alert, priority, planner and intervention workflows remain in place. The new advisory evaluates matching rules without saving alerts and leaves support decisions with authorized staff.

Subject attendance provides cumulative held and attended counts by term. Assessments provide a date, maximum marks and marks obtained. Prior semester records provide SGPA and backlog counts. Subject results contain course results and backlog indicators. Instella does not establish a consistent historical midterm snapshot, a historical attendance cutoff or a complete coursework submission ledger. A profile's default 100% attendance and a zero SGPA can reflect incomplete data. The preview uses valid current-term counts and dated assessments, two adjacent prior SGPAs when available, and an immediately prior backlog count. It excludes current-term SGPA and final course results. Missing assessments mean no usable recorded results. They do not establish missed coursework.

## Dataset and methodology

The dataset is generated entirely in memory by [student_risk_dataset.py](../backend/scripts/student_risk_dataset.py), with no reads of Instella student records, public transcripts or university datasets. The generated tabular fixture is dedicated under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). That designation is limited to the generated synthetic data. Dataset version is `kamppro-synthetic-risk-v1`, seed **58231**, and SHA-256 **71fee43a4c5a2823189f0b5478d287f20d53163b11fe98f57531b53b2490fe31** under the generator's canonical encoding.

The target is at least one simulated course failure by the end of term 3, after a midterm feature snapshot. A simulated subsequent event depends on latent preparedness, engagement, temporary pressure, cohort variation and an independent shock. The label is never computed from the existing rules, observed marks or a feature's missingness. Ten synthetic cohort groups are disjoint across the splits.

| Split | Cohorts | Rows | Positive |
|---|---:|---:|---:|
| Train | 5 | 3,000 | 771 |
| Validation | 2 | 900 | 222 |
| Held out | 3 | 1,200 | 308 |

The six predictors are overall and weakest-subject attendance, weakest recorded assessment percentage, prior-term SGPA decline, prior-term backlog count and an assessment-record absence indicator. The generator imposes two artificial recording regimes with different omission rates. No names, institutional IDs, demographic fields, alert outcomes or intervention outcomes are model features. The split, preprocessor and estimator are fixed by the runner. Medians and logistic scaling statistics use only training data. Unweighted fitting preserves the simulated class prevalence. Thresholds maximize validation F2 subject to no more than 25% validation false positives among negative rows. Ties favor recall, fewer false positives and then the higher threshold. Test data is used for evaluation, with results saved separately from train and validation.

The baseline calls the production default rule predicates on transient synthetic records and treats any matching rule as a positive. Thus it retains legacy missing-assessment behavior and the legacy default attendance value when there are no attendance rows. Logistic regression is the planned explainable preview. A shallow decision tree, random forest and histogram gradient boosting check simple and ensemble nonlinear alternatives using scikit-learn. The hard rule decision has no probability calibration curve. The probabilistic models report ROC-AUC, average precision, Brier score and reliability bins. [scikit-learn calibration documentation](https://scikit-learn.org/1.8/modules/calibration.html)

## Held-out results

| Model | Threshold | Precision | Recall | F1 | ROC-AUC | Brier | TP / FP / TN / FN |
|---|---:|---:|---:|---:|---:|---:|---:|
| Default rules | — | .328 | .799 | .466 | — | — | 246 / 503 / 389 / 62 |
| Logistic regression | .29 | .456 | .539 | .494 | .714 | .1682 | 166 / 198 / 694 / 142 |
| Decision tree | .27 | .439 | .494 | .465 | .687 | .1735 | 152 / 194 / 698 / 156 |
| Random forest | .30 | .447 | .519 | .481 | .710 | .1674 | 160 / 198 / 694 / 148 |
| Histogram gradient boosting | .31 | .451 | .506 | .477 | .702 | .1714 | 156 / 190 / 702 / 152 |

Logistic regression reduced false positives by 305 while missing 80 additional simulated failures relative to the default rules. Validation recall was .649 and held-out recall was .539 at the chosen threshold. Its held-out ten-bin calibration error was .0347. This experiment does not justify replacing the rule alerts. The simulated research-coverage gate used the model for 1,142 held-out rows and fell back to rules for 58. This gated variant recorded 175 TP, 222 FP, 670 TN and 133 FN. The runtime additionally requires an explicitly scoped synthetic preview and a dated early-term observation window.

In the recording-regime slices, logistic recall was .596 on regular records (813 rows, 203 positives) and .429 on sparse records (387 rows, 105 positives). False-positive rates were .238 and .188. These synthetic slices show a data-coverage concern. They provide no fairness evidence about real demographic or educational populations.

Each per-student timing uses 250 warmed, single-record calls on Python 3.14, macOS arm64 and scikit-learn 1.8.0. The experiment records p50/p95 latency for each model in the [metrics JSON](results/student_risk_metrics_v1.json). Portable logistic scoring with all six contributions measured about .005 ms p95. This excludes database loading, authorization, HTTP and model-file reading. Re-training reproduced the [JSON artifact](results/student_risk_logistic_v1.json) byte for byte in the isolated environment. Portable probabilities matched scikit-learn on all 1,200 held-out rows within (2.23 × 10^{-16}).

## Advisory preview and explanations

The additive read-only route is `GET /api/v1/risk/students/{student_id}/advisory`. It reuses the university, module, tenant and student scope. Placement officers have no individual advisory access. With no model configured, the route previews current active rules and returns no probability. For a research preview, set `STUDENT_RISK_RESEARCH_MODEL_PATH` to the generated JSON artifact in a development or test environment and use a synthetic student at a synthetic university. The preview requires a unique, dated current term in its first half and multiple sources of usable evidence. Missing, incompatible, or unavailable model artifacts fall back to rules. The JSON contains coefficients and preprocessing parameters. It has no executable pickled objects or training rows.

Each synthetic prediction returns the selected review category, probability, threshold, model version, missing features, baseline log odds and feature contributions sorted by magnitude. Contributions are coefficient times standardized input and sum with the intercept to the model's log odds. Imputed features are marked and their observed values stay null. A positive contribution raises the score relative to the model's reference point. It does not show that changing the feature will change the student's outcome.

The advisory links observed attendance issues to recovery planning and academic marks or SGPA concerns to a learning-path review. Missing records or prior backlogs suggest a mentor check-in. Multiple concerns suggest coordinated mentor review. These are voluntary workflow suggestions. The advisory does not create alerts, assign cases, notify anyone, change priorities or make disciplinary or eligibility decisions.

## Reproduction and limits

From `backend/`, use an isolated environment with the existing backend dependencies and [optional research dependencies](../backend/requirements-research.txt):

```sh
python -m pip install -r requirements-dev.txt -r requirements-research.txt
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m scripts.student_risk_experiment
python -m pytest -q tests/test_risk_advisory.py tests/test_risk_intelligence.py tests/test_business_rules.py
```

The test harness uses disposable SQLite by default. The source and evaluation artifacts contain no real student data. Production predictions require authorized time-stamped historical snapshots, independently defined outcomes, temporal validation, calibration and audited performance across sufficiently sized groups. Current semester data can be edited and cumulative attendance cannot reconstruct old snapshots. Feature alignment, consent and review thresholds would need validation before using a model with real students.
