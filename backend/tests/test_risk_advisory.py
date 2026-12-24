"""P5A research-preview data rules, safe inference and API scope."""
import json
import math
from datetime import timedelta
from pathlib import Path

import pytest
from scripts.student_risk_dataset import digest, generate

from app.core.clock import utcnow
from app.core.config import settings
from app.core.database import SessionLocal
from app.models.academic import Semester, StudentAssessment, StudentSemesterRecord, Subject, SubjectAttendance
from app.models.profile import Student
from app.models.risk import RiskAlert, RiskEvaluation
from app.services import risk_advisory
from app.services.risk_advisory import (
    AcademicSnapshot,
    explain_prediction,
    has_research_evidence,
    load_research_model,
    recommendations,
    snapshot_for_student,
)

ARTIFACT = Path(__file__).resolve().parents[2] / "research" / "results" / "student_risk_logistic_v1.json"


def test_incomplete_invalid_and_zero_observations_are_distinguished():
    absent = AcademicSnapshot([], [], [], False)
    assert all(value is None for value in absent.features().values())
    assert not has_research_evidence(absent, absent.features())

    snapshot = AcademicSnapshot(
        [(0, 0), (20, 22), (10, 0)], [(0, 0), (20, -1), (20, 0), (20, float("nan"))],
        [(1, 7.2, 0), (3, 6.0, -1)],
    )
    result = snapshot.features()
    assert result == {
        "overall_attendance_pct": 0.0, "weakest_attendance_pct": 0.0, "weakest_assessment_pct": 0.0,
        "prior_sgpa_drop": None, "prior_backlog_count": None, "no_assessment_recorded": 0.0,
    }
    assert has_research_evidence(snapshot, result)
    only_attendance = AcademicSnapshot([(20, 15)], [], [])
    assert not has_research_evidence(only_attendance, only_attendance.features())


def test_synthetic_cohorts_are_reproducible_and_disjoint():
    examples = generate()
    groups = {}
    for example in examples:
        groups.setdefault(example.split, set()).add(example.cohort)
    assert len(examples) == 5100
    assert not (groups["train"] & groups["validation"] or groups["train"] & groups["test"] or groups["validation"] & groups["test"])
    report = json.loads(ARTIFACT.with_name("student_risk_metrics_v1.json").read_text())
    assert digest(examples) == report["dataset_sha256"] == digest(generate())


def test_explanations_sum_to_model_log_odds_and_flag_imputation():
    model = load_research_model(str(ARTIFACT))
    assert model is not None
    features = AcademicSnapshot([(20, 12)], [], [(1, 7.5, 0), (2, 6.2, 1)]).features()
    probability, contributions = explain_prediction(model, features)
    reconstructed = model.intercept + sum(item.log_odds_contribution for item in contributions)
    assert probability == pytest.approx(1 / (1 + math.exp(-reconstructed)))
    assert (probability, contributions) == explain_prediction(model, features)
    assert [item.imputed for item in contributions if item.feature == "weakest_assessment_pct"] == [True]
    for item in contributions:
        assert item.direction == ("increases" if item.log_odds_contribution > 0
                                  else "decreases" if item.log_odds_contribution < 0 else "neutral")


@pytest.mark.parametrize("change", [
    {"domain": "production"}, {"threshold": 0}, {"scales": [0] * 6},
    {"features": ["unexpected"] * 6}, {"coefficients": [float("inf")] * 6},
])
def test_malformed_artifacts_fail_closed(tmp_path, change):
    invalid = tmp_path / "invalid.json"
    invalid.write_text(json.dumps({**json.loads(ARTIFACT.read_text()), **change}))
    assert load_research_model(str(invalid)) is None


def test_recommendations_point_to_existing_review_workflows():
    features = AcademicSnapshot([(20, 10)], [(25, 10)], [(2, 7, 1)]).features()
    actions = recommendations(7, features, 75, [])
    assert [action.workflow for action in actions] == [
        "attendance_recovery", "academic_improvement", "mentor_follow_up", "mentor_review",
    ]
    assert actions[0].read_endpoint == "/api/v1/assistant/attendance-plan?student_id=7"
    assert actions[1].read_endpoint.endswith("/students/7/learning-path")


@pytest.fixture
def preview_student(client, auth):
    headers = auth("student@northfield.example")
    student_id = client.get("/api/v1/auth/me", headers=headers).json()["student_id"]
    today = utcnow().date()
    with SessionLocal.begin() as db:
        student = db.get(Student, student_id)
        previous_number = student.current_semester
        tenant = student.university_id
        student.current_semester = 8
        terms = db.query(Semester).filter(
            Semester.university_id == tenant, Semester.semester_number == 8, Semester.is_current.is_(True),
        ).all()
        previous_current = [term.id for term in terms]
        for term in terms:
            term.is_current = False
        period = Semester(
            university_id=tenant, name="Synthetic P5A current", academic_year="synthetic-preview",
            semester_number=8, is_current=True, start_date=today - timedelta(days=10), end_date=today + timedelta(days=20),
        )
        db.add(period)
        db.flush()
        period_id = period.id
        subject = db.query(Subject).filter(Subject.university_id == tenant).first()
        attendance = SubjectAttendance(
            university_id=tenant, student_id=student_id, subject_id=subject.id, semester_id=period_id,
            total_classes=20, attended_classes=12,
        )
        assessment = StudentAssessment(
            university_id=tenant, student_id=student_id, subject_id=subject.id, semester_id=period_id,
            assessment_type="Synthetic preview quiz", max_marks=25, marks_obtained=10, assessment_date=today,
        )
        future_mark = StudentAssessment(
            university_id=tenant, student_id=student_id, subject_id=subject.id, semester_id=period_id,
            assessment_type="Future quiz", max_marks=25, marks_obtained=1, assessment_date=today + timedelta(days=1),
        )
        future_outcome = StudentSemesterRecord(
            university_id=tenant, student_id=student_id, semester_id=period_id, semester_number=8, sgpa=1, backlogs_count=8,
        )
        db.add_all([attendance, assessment, future_mark, future_outcome])
        db.flush()
        assessment_ids = [assessment.id, future_mark.id]
        outcome_id, attendance_id = future_outcome.id, attendance.id
    yield headers, student_id
    with SessionLocal.begin() as db:
        db.delete(db.get(StudentSemesterRecord, outcome_id))
        for assessment_id in assessment_ids:
            db.delete(db.get(StudentAssessment, assessment_id))
        db.delete(db.get(SubjectAttendance, attendance_id))
        db.delete(db.get(Semester, period_id))
        db.get(Student, student_id).current_semester = previous_number
        for term_id in previous_current:
            db.get(Semester, term_id).is_current = True


def test_preview_model_api_and_missing_artifact_fallback(client, preview_student, monkeypatch, tmp_path):
    headers, student_id = preview_student
    path = f"/api/v1/risk/students/{student_id}"
    advice_path = f"{path}/advisory"
    before = client.get(path, headers=headers).json()
    with SessionLocal() as db:
        counts = db.query(RiskAlert).count(), db.query(RiskEvaluation).count()
        snapshot = snapshot_for_student(db, db.get(Student, student_id))
        features = snapshot.features()
        assert features["weakest_assessment_pct"] == 40
        assert features["prior_backlog_count"] != 8
    monkeypatch.setattr(settings, "STUDENT_RISK_RESEARCH_MODEL_PATH", str(ARTIFACT))
    reply = client.get(advice_path, headers=headers)
    assert reply.status_code == 200
    prediction = reply.json()
    assert prediction["source"] == "synthetic_research_model"
    assert 0 < prediction["probability"] < 1
    assert prediction["model_version"] and len(prediction["contributions"]) == 6
    assert "name" not in prediction and "usn" not in prediction
    assert client.get(advice_path, headers=headers).json() == prediction
    with monkeypatch.context() as later:
        now = utcnow()
        later.setattr(risk_advisory, "utcnow", lambda: now + timedelta(days=9))
        late_preview = client.get(advice_path, headers=headers).json()
        assert late_preview["source"] == "rules" and late_preview["fallback_reason"] == "incomplete_data"

    monkeypatch.setattr(settings, "STUDENT_RISK_RESEARCH_MODEL_PATH", str(tmp_path / "missing.json"))
    fallback = client.get(advice_path, headers=headers).json()
    assert fallback["source"] == "rules" and fallback["fallback_reason"] == "model_unavailable"
    assert fallback["probability"] is None and not fallback["contributions"]
    assert fallback["rule_matches"]
    assert client.get(path, headers=headers).json() == before
    assert client.get("/api/v1/assistant/attendance-plan", headers=headers,
                      params={"student_id": student_id}).status_code == 200
    with SessionLocal() as db:
        assert counts == (db.query(RiskAlert).count(), db.query(RiskEvaluation).count())


def test_advisory_uses_tenant_and_staff_scope(client, auth, monkeypatch):
    from conftest import REVA

    monkeypatch.setattr(settings, "STUDENT_RISK_RESEARCH_MODEL_PATH", str(ARTIFACT))
    user = auth("student@northfield.example")
    own = client.get("/api/v1/auth/me", headers=user).json()["student_id"]
    advisor = auth("mentor@northfield.example")
    students = client.get("/api/v1/students/", headers=advisor).json()
    mentee = students[0]["id"]
    admin = auth("admin@northfield.example")
    other = next(s["id"] for s in client.get("/api/v1/students/", headers=admin).json()
                 if s["id"] not in {student["id"] for student in students})
    assert client.get(f"/api/v1/risk/students/{mentee}/advisory", headers=advisor).status_code == 200
    assert client.get(f"/api/v1/risk/students/{other}/advisory", headers=advisor).status_code == 403
    faculty = auth("faculty@northfield.example")
    faculty_students = {row["id"] for row in client.get("/api/v1/students/", headers=faculty).json()}
    assert faculty_students
    assert client.get(f"/api/v1/risk/students/{min(faculty_students)}/advisory", headers=faculty).status_code == 200
    outside_faculty = next(row["id"] for row in client.get("/api/v1/students/", headers=admin).json()
                           if row["id"] not in faculty_students)
    assert client.get(f"/api/v1/risk/students/{outside_faculty}/advisory", headers=faculty).status_code == 403
    not_own = next(s["id"] for s in client.get("/api/v1/students/", headers=admin).json() if s["id"] != own)
    assert client.get(f"/api/v1/risk/students/{not_own}/advisory", headers=user).status_code == 403

    reva = auth(REVA["student"])
    real_scope = client.get("/api/v1/auth/me", headers=reva).json()["student_id"]
    denied = client.get(f"/api/v1/risk/students/{own}/advisory", headers=reva)
    assert denied.status_code == 404
    fallback = client.get(f"/api/v1/risk/students/{real_scope}/advisory", headers=reva).json()
    assert fallback["source"] == "rules" and fallback["fallback_reason"] == "outside_synthetic_scope"
    assert fallback["probability"] is None
    assert client.get(f"/api/v1/risk/students/{real_scope}/advisory",
                      headers=auth(REVA["placement"])).status_code == 403
