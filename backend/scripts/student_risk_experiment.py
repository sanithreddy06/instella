"""Train and evaluate P5A models on frozen synthetic cohorts, never on the app database."""
import json
import platform
from pathlib import Path
from statistics import median
from time import perf_counter_ns

import numpy as np
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, confusion_matrix, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

from app.models.risk import RiskRule
from app.schemas.risk_advisory import ResearchRiskModel
from app.services.risk_advisory import DATASET_VERSION, FEATURES, explain_prediction, has_research_evidence
from app.services.risk_service import RiskService
from scripts.student_risk_dataset import COHORTS, SEED, digest, generate, legacy_student

RESULTS = Path(__file__).resolve().parents[2] / "research" / "results"
MAX_VALIDATION_FPR = 0.25
MODELS = {
    "logistic_regression": LogisticRegression(max_iter=500, random_state=SEED),
    "decision_tree": DecisionTreeClassifier(max_depth=4, min_samples_leaf=55, random_state=SEED),
    "random_forest": RandomForestClassifier(n_estimators=100, max_depth=6, min_samples_leaf=24, n_jobs=1, random_state=SEED),
    "histogram_gradient_boosting": HistGradientBoostingClassifier(
        max_iter=80, max_leaf_nodes=12, min_samples_leaf=40, l2_regularization=1, random_state=SEED,
    ),
}


def metrics(target, prediction, probabilities=None):
    tn, fp, fn, tp = map(int, confusion_matrix(target, prediction, labels=[0, 1]).ravel())
    report = {
        "n": len(target), "positives": tp + fn, "tn": tn, "fp": fp, "fn": fn, "tp": tp,
        "precision": tp / (tp + fp) if tp + fp else 0.0,
        "recall": tp / (tp + fn) if tp + fn else 0.0,
        "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0,
        "false_positive_rate": fp / (fp + tn) if fp + tn else 0.0,
        "false_negative_rate": fn / (fn + tp) if fn + tp else 0.0,
    }
    if probabilities is not None:
        bins = []
        for index in range(10):
            mask = np.minimum((probabilities * 10).astype(int), 9) == index
            if mask.any():
                bins.append({
                    "bin": index, "n": int(mask.sum()), "predicted": float(probabilities[mask].mean()),
                    "observed": float(target[mask].mean()),
                })
        report.update({
            "roc_auc": float(roc_auc_score(target, probabilities)),
            "average_precision": float(average_precision_score(target, probabilities)),
            "brier": float(brier_score_loss(target, probabilities)),
            "calibration_error_10_bins": sum(row["n"] * abs(row["predicted"] - row["observed"])
                                             for row in bins) / len(target),
            "calibration_bins": bins,
        })
    return report


def choose_threshold(target, probabilities):
    candidates = []
    for threshold in [round(step / 100, 2) for step in range(5, 100)] + [0.99999]:
        predicted = probabilities >= threshold
        fp = int((predicted & (target == 0)).sum())
        if fp / int((target == 0).sum()) > MAX_VALIDATION_FPR:
            continue
        tp = int((predicted & (target == 1)).sum())
        fn = int((~predicted & (target == 1)).sum())
        f2 = 5 * tp / (5 * tp + 4 * fn + fp)
        candidates.append((f2, tp, -fp, threshold))
    if not candidates:
        raise ValueError("No validation operating point meets the false-positive budget")
    return max(candidates)[-1]


def latency(score, rows):
    for row in rows[:10]:
        score(row)
    samples = []
    for row in rows[:250]:
        start = perf_counter_ns()
        score(row)
        samples.append((perf_counter_ns() - start) / 1_000_000)
    return {"n": len(samples), "p50": median(samples), "p95": float(np.quantile(samples, .95))}


def subgroup_metrics(examples, target, prediction):
    results = {}
    for group in ["regular", "sparse"]:
        mask = np.array([example.recording_regime == group for example in examples])
        labels = target[mask]
        positives = int(labels.sum())
        if positives >= 25 and len(labels) - positives >= 25:
            results[group] = metrics(labels, prediction[mask])
    return results


def main():
    examples = generate()
    dataset_hash = digest(examples)
    splits = {key: [example for example in examples if example.split == key] for key in COHORTS}
    features = {key: [example.snapshot.features() for example in rows] for key, rows in splits.items()}
    inputs = {key: np.array([[row[feature] for feature in FEATURES] for row in rows], dtype=float)
              for key, rows in features.items()}
    target = {key: np.array([row.future_course_failure for row in rows]) for key, rows in splits.items()}
    defaults = [RiskRule(**config) for config in RiskService.DEFAULT_RULES]
    baseline_inputs = {key: [legacy_student(example.snapshot) for example in rows] for key, rows in splits.items()}

    def baseline(student):
        return bool(RiskService.preview_rule_matches(student, defaults))

    baseline_predictions = {key: np.array([baseline(row) for row in rows]) for key, rows in baseline_inputs.items()}
    results = {
        "existing_default_rules": {
            "policy": "any current default rule on synthetic snapshot, including current no-assessment and default attendance behavior",
            "probabilities": "unavailable; ROC-AUC and calibration omitted",
            **{key: metrics(target[key], preds) for key, preds in baseline_predictions.items()},
            "test_by_recording_regime": subgroup_metrics(splits["test"], target["test"], baseline_predictions["test"]),
            "inference_ms": latency(baseline, baseline_inputs["test"]),
        },
    }
    for name, estimator in MODELS.items():
        steps = [("impute", SimpleImputer(strategy="median"))]
        if name == "logistic_regression":
            steps.append(("scale", StandardScaler()))
        pipeline = Pipeline([*steps, ("model", estimator)])
        pipeline.fit(inputs["train"], target["train"])
        probabilities = {key: pipeline.predict_proba(rows)[:, 1] for key, rows in inputs.items()}
        threshold = choose_threshold(target["validation"], probabilities["validation"])
        predictions = {key: values >= threshold for key, values in probabilities.items()}
        results[name] = {
            "model_version": f"{name}-v1-{dataset_hash[:12]}",
            "estimator_parameters": estimator.get_params(),
            "threshold": threshold,
            **{key: metrics(target[key], predictions[key], probs) for key, probs in probabilities.items()},
            "test_by_recording_regime": subgroup_metrics(splits["test"], target["test"], predictions["test"]),
            "inference_ms": latency(lambda row, fitted=pipeline: fitted.predict_proba(row.reshape(1, -1)), inputs["test"]),
        }
        if name == "logistic_regression":
            artifact = ResearchRiskModel(
                schema_version=1, domain="synthetic_only", dataset_version=DATASET_VERSION,
                model_version=results[name]["model_version"], features=list(FEATURES),
                medians=pipeline["impute"].statistics_.tolist(), means=pipeline["scale"].mean_.tolist(),
                scales=pipeline["scale"].scale_.tolist(), coefficients=estimator.coef_[0].tolist(),
                intercept=float(estimator.intercept_[0]), threshold=threshold,
            )
            portable = np.array([explain_prediction(artifact, row)[0] for row in features["test"]])
            error = float(np.max(np.abs(portable - probabilities["test"])))
            assert error < 1e-10
            results[name]["portable_probability_max_abs_error"] = error
            results[name]["portable_explanation_ms"] = latency(
                lambda row, fitted=artifact: explain_prediction(fitted, row), features["test"],
            )
            eligible = np.array([
                has_research_evidence(example.snapshot, record)
                for example, record in zip(splits["test"], features["test"], strict=True)
            ])
            gated = np.where(eligible, predictions["test"], baseline_predictions["test"])
            results[name]["test_preview_with_rule_fallback"] = {
                "research_model_count": int(eligible.sum()), "rule_fallback_count": int((~eligible).sum()),
                **metrics(target["test"], gated),
            }

    report = {
        "dataset_version": DATASET_VERSION, "dataset_sha256": dataset_hash, "seed": SEED,
        "python": platform.python_version(), "environment": platform.platform(), "scikit_learn": sklearn.__version__,
        "numpy": np.__version__, "cohorts": COHORTS,
        "target": "At least one simulated course failure by the end of term 3 following the midterm snapshot.",
        "preprocessing": "Train-only median imputation; train-only standard scaling for logistic regression.",
        "threshold_selection": "Validation F2 with FPR <= 0.25; ties favor recall, fewer false positives, then higher threshold.",
        "features": FEATURES, "test_subgroups": "Synthetic recording regimes, reported only when each class has at least 25 examples.",
        "models": results,
    }
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "student_risk_metrics_v1.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    (RESULTS / "student_risk_logistic_v1.json").write_text(artifact.model_dump_json(indent=2) + "\n")
    print(RESULTS / "student_risk_metrics_v1.json")


if __name__ == "__main__":
    main()
