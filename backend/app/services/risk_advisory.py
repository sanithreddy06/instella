"""Explainable academic review suggestions, with an isolated synthetic-model preview."""
import math
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import settings
from app.models.academic import Semester
from app.models.platform import University
from app.models.profile import Student
from app.schemas.risk_advisory import AdvisoryAction, ResearchRiskModel, RiskContribution, StudentRiskAdvisory
from app.services.risk_service import RiskService

FEATURES = (
    "overall_attendance_pct", "weakest_attendance_pct", "weakest_assessment_pct",
    "prior_sgpa_drop", "prior_backlog_count", "no_assessment_recorded",
)
DATASET_VERSION = "kamppro-synthetic-risk-v1"


def finite_between(value, minimum: float, maximum: float) -> bool:
    return type(value) in (float, int) and minimum <= value <= maximum


@dataclass(frozen=True)
class AcademicSnapshot:
    attendance: list[tuple[int, int]]  # held, attended
    assessments: list[tuple[float, float]]  # maximum, obtained
    prior_terms: list[tuple[int, float | None, int | None]]  # term, SGPA, backlogs
    current_term_known: bool = True
    within_research_window: bool = True

    def features(self) -> dict[str, float | None]:
        attendance = [(held, attended) for held, attended in self.attendance
                      if type(held) is int and type(attended) is int and held > 0 and 0 <= attended <= held]
        marks = [100 * obtained / maximum for maximum, obtained in self.assessments
                 if finite_between(maximum, 1e-9, 10_000) and finite_between(obtained, 0, maximum)]
        terms = sorted(self.prior_terms, key=lambda row: row[0])
        drop = None
        if len(terms) >= 2:
            earlier, latest = terms[-2:]
            if latest[0] == earlier[0] + 1 and all(finite_between(row[1], 0.01, 10) for row in (earlier, latest)):
                drop = max(0.0, earlier[1] - latest[1])
        backlog = terms[-1][2] if terms else None
        return {
            "overall_attendance_pct": round(100 * sum(a for _, a in attendance) / sum(h for h, _ in attendance), 2)
            if attendance else None,
            "weakest_attendance_pct": round(min(100 * a / h for h, a in attendance), 2) if attendance else None,
            "weakest_assessment_pct": round(min(marks), 2) if marks else None,
            "prior_sgpa_drop": None if drop is None else round(drop, 2),
            "prior_backlog_count": backlog if type(backlog) is int and 0 <= backlog <= 500 else None,
            "no_assessment_recorded": float(not marks) if self.current_term_known else None,
        }


def snapshot_for_student(db: Session, student: Student) -> AcademicSnapshot:
    today = utcnow().date()
    terms = db.query(Semester).filter(
        Semester.university_id == student.university_id, Semester.semester_number == student.current_semester,
        Semester.is_current.is_(True),
    ).all()
    current = terms[0] if len(terms) == 1 else None
    if current and (current.start_date and current.start_date > today or current.end_date and current.end_date < today):
        current = None
    attendance = [(row.total_classes, row.attended_classes) for row in student.attendance_records
                  if current and row.semester_id == current.id]
    assessments = [(row.max_marks, row.marks_obtained) for row in student.assessments
                   if current and row.semester_id == current.id and row.assessment_date is not None
                   and (current.start_date is None or row.assessment_date >= current.start_date)
                   and row.assessment_date <= today]
    history = {}
    for record in student.semester_records:
        if record.semester_number in (student.current_semester - 2, student.current_semester - 1):
            history.setdefault(record.semester_number, []).append(record)
    prior = [
        (number, rows[0].sgpa, rows[0].backlogs_count) if len(rows) == 1 else (number, None, None)
        for number, rows in history.items()
    ]
    # A missing immediately prior term is not a zero-backlog term.
    if student.current_semester > 1 and student.current_semester - 1 not in history:
        prior.append((student.current_semester - 1, None, None))
    within_window = bool(
        current and current.start_date and current.end_date and current.start_date < current.end_date
        and today <= current.start_date + (current.end_date - current.start_date) // 2
    )
    return AcademicSnapshot(attendance, assessments, prior, current is not None, within_window)


def load_research_model(path: str) -> ResearchRiskModel | None:
    """Read a bounded JSON artifact. No pickle, imports or executable model objects."""
    try:
        with Path(path).open("rb") as file:
            raw = file.read(32769)
        if len(raw) > 32768:
            return None
        model = ResearchRiskModel.model_validate_json(raw)
        if tuple(model.features) != FEATURES:
            return None
        for values in (model.medians, model.means, model.scales, model.coefficients):
            if len(values) != len(FEATURES) or not all(abs(value) < 1e6 for value in values):
                return None
        if any(scale < 1e-8 for scale in model.scales) or abs(model.intercept) >= 1e6:
            return None
        return model
    except (OSError, ValidationError):
        return None


def explain_prediction(model: ResearchRiskModel, features: dict[str, float | None]) -> tuple[float, list[RiskContribution]]:
    """Exact additive contributions to log odds relative to the training feature means."""
    contributions = []
    for i, feature in enumerate(FEATURES):
        value = features[feature]
        transformed = ((model.medians[i] if value is None else value) - model.means[i]) / model.scales[i]
        contribution = transformed * model.coefficients[i]
        contributions.append(RiskContribution(
            feature=feature, value=value, imputed=value is None, log_odds_contribution=contribution,
            direction="increases" if contribution > 0 else "decreases" if contribution < 0 else "neutral",
        ))
    log_odds = model.intercept + sum(item.log_odds_contribution for item in contributions)
    tail = math.exp(-abs(log_odds))
    probability = 1 / (1 + tail) if log_odds >= 0 else tail / (1 + tail)
    return probability, sorted(contributions, key=lambda item: (-abs(item.log_odds_contribution), item.feature))


def has_research_evidence(snapshot: AcademicSnapshot, features: dict[str, float | None]) -> bool:
    attendance = features["overall_attendance_pct"] is not None
    assessment = features["weakest_assessment_pct"] is not None
    prior = features["prior_sgpa_drop"] is not None or features["prior_backlog_count"] is not None
    return (
        snapshot.current_term_known and snapshot.within_research_window
        and (attendance or assessment) and sum((attendance, assessment, prior)) >= 2
    )


def recommendations(
    student_id: int, features: dict[str, float | None], target: float, rules: list[dict], recommendations_enabled: bool = True,
) -> list[AdvisoryAction]:
    actions = []
    indicators = {match["indicator"] for match in rules}
    attendance, grade = features["weakest_attendance_pct"], features["weakest_assessment_pct"]
    if attendance is not None and (attendance < target or "attendance_percentage" in indicators):
        actions.append(AdvisoryAction(
            workflow="attendance_recovery",
            reason="A current subject has low recorded attendance. Review feasible recovery with the attendance planner.",
            read_endpoint=f"/api/v1/assistant/attendance-plan?student_id={student_id}",
        ))
    if (grade is not None and grade < 50) or "sgpa_drop" in indicators:
        actions.append(AdvisoryAction(
            workflow="academic_improvement", reason="Review recorded assessment results or a prior-term SGPA decline.",
            read_endpoint=f"/api/v1/recommendations/students/{student_id}/learning-path" if recommendations_enabled else None,
        ))
    backlog = features["prior_backlog_count"]
    if features["no_assessment_recorded"] == 1 or (backlog is not None and backlog > 0):
        actions.append(AdvisoryAction(
            workflow="mentor_follow_up",
            reason="Verify missing assessment records or review recorded prior backlogs with the assigned mentor.",
        ))
    if len(actions) > 1:
        actions.append(AdvisoryAction(workflow="mentor_review", reason="Multiple observed concerns warrant a staff review."))
    return actions


def student_advisory(db: Session, student: Student) -> StudentRiskAdvisory:
    snapshot = snapshot_for_student(db, student)
    features = snapshot.features()
    active_rules = RiskService.get_rules(db, is_active=True)
    rules = RiskService.preview_rule_matches(student, active_rules)
    university = db.query(University).filter(University.id == student.university_id).first()
    config = (university.academic_structure or {}) if university else {}
    target = config.get("minimum_attendance_percent", 75)
    if not finite_between(target, 0, 100):
        target = 75.0
    missing = [key for key, value in features.items() if value is None]
    reason = "research_disabled"
    probability, explanations, model = None, [], None
    path = settings.STUDENT_RISK_RESEARCH_MODEL_PATH
    if path:
        if (settings.ENVIRONMENT not in {"development", "test"} or not university or not university.is_synthetic
                or not student.user or not student.user.is_synthetic):
            reason = "outside_synthetic_scope"
        elif student.status != "Active" or not has_research_evidence(snapshot, features):
            reason = "incomplete_data"
        elif model := load_research_model(path):
            probability, explanations = explain_prediction(model, features)
            reason = None
        else:
            reason = "model_unavailable"

    limitations = [
        "The advisory suggests staff review. It makes no academic or disciplinary decision.",
        "Academic records may be incomplete or stale. An absent assessment record does not establish missing coursework.",
    ]
    if not snapshot.current_term_known:
        limitations.append("A unique active current term was unavailable for the research features.")
    elif not snapshot.within_research_window:
        limitations.append("The model preview requires a dated active term within its first half.")
    if not active_rules:
        limitations.append("The university has no active rules configured for fallback review.")
    if model:
        category = "review_suggested" if probability >= model.threshold else "below_review_threshold"
        limitations += [
            "This probability was trained on synthetic data and is only a research preview.",
            "Contributions describe associations in the model and do not establish causes.",
        ]
    elif rules:
        category = "review_suggested"
    elif student.status != "Active" or not active_rules or not any(features[key] is not None for key in FEATURES[:-1]):
        category = "insufficient_data"
    else:
        category = "no_rule_match"
    actions = recommendations(
        student.id, features, target, rules, bool(university and "recommendations" in (university.enabled_modules or [])),
    )
    if model and category == "review_suggested" and not actions:
        actions.append(AdvisoryAction(
            workflow="mentor_review", reason="Review the observed records and context before considering support.",
        ))
    return StudentRiskAdvisory(
        student_id=student.id, source="synthetic_research_model" if model else "rules",
        category=category, probability=probability, model_version=model.model_version if model else None,
        probability_threshold=model.threshold if model else None, baseline_log_odds=model.intercept if model else None,
        contributions=explanations, rule_matches=rules, fallback_reason=reason, missing_features=missing,
        recommendations=actions,
        limitations=limitations,
    )
