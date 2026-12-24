"""Dated faculty registers: synthetic seeded tenants and disposable SQLite only."""

from datetime import datetime

import pytest
from conftest import REVA

from app.core.database import SessionLocal
from app.models.academic import FacultyCourseAssignment, Subject, SubjectAttendance
from app.models.audit import AuditLog
from app.models.faculty_attendance import AttendanceMark, AttendanceSession
from app.models.profile import Faculty, Student
from app.models.user import User
from app.services import faculty_attendance

BASE = "/api/v1/academics/attendance"


@pytest.fixture
def register(client, auth, monkeypatch):
    monkeypatch.setattr(faculty_attendance, "utcnow", lambda: datetime(2026, 10, 1, 12))
    headers = auth(REVA["faculty"])
    with SessionLocal() as db:
        user = db.query(User).filter_by(email=REVA["faculty"]).one()
        faculty = db.query(Faculty).filter_by(user_id=user.id).one()
        template = db.query(FacultyCourseAssignment).filter_by(faculty_id=faculty.id).first()
        subject = Subject(
            university_id=user.university_id,
            code="ATT-TEST",
            name="Synthetic attendance class",
            department_id=template.subject.department_id,
            semester_number=template.subject.semester_number,
        )
        db.add(subject)
        db.flush()
        assignment = FacultyCourseAssignment(
            university_id=user.university_id,
            faculty_id=faculty.id,
            subject_id=subject.id,
            semester_id=template.semester_id,
            section=template.section,
            academic_year=template.academic_year,
        )
        db.add(assignment)
        db.commit()
        aid, sid, tenant, uid = assignment.id, subject.id, user.university_id, user.id
    response = client.get(f"{BASE}/{aid}", params={"class_date": "2026-10-01", "slot": "1"}, headers=headers)
    assert response.status_code == 200, response.text
    roster = response.json()["students"]
    assert roster
    with SessionLocal() as db:
        snapshots = {s.id: s.attendance_percentage for s in db.query(Student).filter(Student.id.in_([s["id"] for s in roster]))}
    payload = {
        "class_date": "2026-10-01",
        "slot": "1",
        "version": 0,
        "marks": [{"student_id": s["id"], "status": "PRESENT"} for s in roster],
    }
    yield {
        "id": aid,
        "subject": sid,
        "tenant": tenant,
        "user": uid,
        "headers": headers,
        "body": payload,
        "roster": roster,
    }
    with SessionLocal() as db:
        sessions = db.query(AttendanceSession.id).filter_by(subject_id=sid).all()
        ids = [r[0] for r in sessions]
        if ids:
            db.query(AttendanceMark).filter(AttendanceMark.session_id.in_(ids)).delete(synchronize_session=False)
            db.query(AuditLog).filter(
                AuditLog.resource_type == "attendance_session", AuditLog.resource_id.in_([str(i) for i in ids])
            ).delete(synchronize_session=False)
        db.query(AttendanceSession).filter_by(subject_id=sid).delete()
        db.query(SubjectAttendance).filter_by(subject_id=sid).delete()
        db.query(FacultyCourseAssignment).filter_by(id=aid).delete()
        db.query(Subject).filter_by(id=sid).delete()
        for student_id, attendance in snapshots.items():
            db.query(Student).filter_by(id=student_id).update({"attendance_percentage": attendance})
        db.commit()


def submit(client, register, body=None):
    return client.put(f"{BASE}/{register['id']}", headers=register["headers"], json=body or register["body"])


def test_assigned_classes_and_roster(client, register):
    result = client.get(f"{BASE}/assignments", headers=register["headers"])
    assert result.status_code == 200
    assert register["id"] in [row["id"] for row in result.json()["assignments"]]
    with SessionLocal() as db:
        faculty = db.query(Faculty).filter_by(user_id=register["user"]).one()
        own = {r.id for r in db.query(FacultyCourseAssignment).filter_by(faculty_id=faculty.id)}
        assert set(row["id"] for row in result.json()["assignments"]) <= own


def test_creation_retry_correction_and_audit(client, register):
    result = submit(client, register)
    assert result.status_code == 200, result.text
    assert result.json()["version"] == 1
    assert submit(client, register).status_code == 200  # Retry is idempotent.
    with SessionLocal() as db:
        assert db.query(AttendanceSession).filter_by(subject_id=register["subject"]).count() == 1
        assert db.query(AttendanceMark).filter(
            AttendanceMark.student_id.in_([s["id"] for s in register["roster"]]),
            AttendanceMark.session_id == result.json()["session_id"],
        ).count() == len(register["roster"])
        assert all(
            (r.total_classes, r.attended_classes) == (1, 1)
            for r in db.query(SubjectAttendance).filter_by(subject_id=register["subject"])
        )
    body = register["body"]
    body["marks"][0]["status"] = "ABSENT"
    body["version"] = 1
    assert submit(client, register).status_code == 422  # Mandatory reason.
    body["reason"] = "Corrected after register review"
    assert submit(client, register).status_code == 200
    with SessionLocal() as db:
        row = (
            db.query(SubjectAttendance)
            .filter_by(subject_id=register["subject"], student_id=body["marks"][0]["student_id"])
            .one()
        )
        assert (row.total_classes, row.attended_classes) == (1, 0)
        audit = (
            db.query(AuditLog)
            .filter_by(action="ATTENDANCE_CORRECTED", resource_id=str(result.json()["session_id"]))
            .one()
        )
        assert audit.user_id == register["user"] and audit.created_at
        assert audit.details["previous_status"] == "PRESENT" and audit.details["new_status"] == "ABSENT"
        assert audit.details["reason"] == body["reason"]
        assert db.query(AuditLog).filter_by(
            action="ATTENDANCE_SUBMITTED", resource_id=str(result.json()["session_id"])
        ).count() == len(body["marks"])
    body["marks"][0]["status"] = "PRESENT"
    assert submit(client, register).status_code == 409  # Stale version cannot overwrite.
    sessions = client.get(f"{BASE}/{register['id']}/sessions", headers=register["headers"]).json()
    assert len(sessions) == 1 and sessions[0]["version"] == 2


def test_preserves_existing_totals_and_distinct_sessions(client, register):
    with SessionLocal() as db:
        db.add(
            SubjectAttendance(
                university_id=register["tenant"],
                student_id=register["roster"][0]["id"],
                subject_id=register["subject"],
                semester_id=db.get(FacultyCourseAssignment, register["id"]).semester_id,
                total_classes=45,
                attended_classes=40,
            )
        )
        db.commit()
    assert submit(client, register).status_code == 200
    register["body"]["slot"] = "2"
    assert submit(client, register).status_code == 200
    with SessionLocal() as db:
        row = (
            db.query(SubjectAttendance)
            .filter_by(subject_id=register["subject"], student_id=register["roster"][0]["id"])
            .one()
        )
        assert (row.total_classes, row.attended_classes) == (47, 42)


@pytest.mark.parametrize("foreign_tenant", [False, True])
def test_unassigned_and_cross_tenant_denied(client, register, foreign_tenant):
    with SessionLocal() as db:
        query = db.query(FacultyCourseAssignment).join(Faculty).filter(Faculty.user_id != register["user"])
        query = (
            query.filter(FacultyCourseAssignment.university_id != register["tenant"])
            if foreign_tenant
            else query.filter(FacultyCourseAssignment.university_id == register["tenant"])
        )
        aid = query.first().id
    for suffix in ("", "/sessions"):
        result = client.get(f"{BASE}/{aid}{suffix}", params={"class_date": "2026-10-01"}, headers=register["headers"])
        assert result.status_code == 404
    assert client.put(f"{BASE}/{aid}", json=register["body"], headers=register["headers"]).status_code == 404


@pytest.mark.parametrize("role", ["student", "mentor", "admin", "placement"])
def test_non_faculty_denied(client, auth, register, role):
    headers = auth(REVA[role])
    assert client.get(f"{BASE}/assignments", headers=headers).status_code == 403
    assert client.put(f"{BASE}/{register['id']}", json=register["body"], headers=headers).status_code == 403


@pytest.mark.parametrize("change", ["duplicate", "missing", "outside", "invalid"])
def test_full_enrollment_and_status_validation(client, register, change):
    marks = register["body"]["marks"]
    if change == "duplicate":
        marks.append(dict(marks[0]))
    elif change == "missing":
        marks.pop()
    elif change == "outside":
        marks[0]["student_id"] = 999999
    else:
        marks[0]["status"] = "EXCUSED"
    assert submit(client, register).status_code == 422
    with SessionLocal() as db:
        assert db.query(AttendanceSession).filter_by(subject_id=register["subject"]).count() == 0


def test_edit_window_and_future_date(client, register, monkeypatch):
    assert submit(client, register).status_code == 200
    register["body"]["class_date"] = "2026-10-02"
    assert submit(client, register).status_code == 422
    register["body"]["class_date"] = "2026-10-01"
    monkeypatch.setattr(faculty_attendance, "utcnow", lambda: datetime(2026, 10, 3, 12))
    assert submit(client, register).status_code == 403
    result = client.get(f"{BASE}/{register['id']}", params={"class_date": "2026-10-01"}, headers=register["headers"])
    assert result.status_code == 200 and not result.json()["editable"]
    register["body"]["slot"] = "2"
    assert submit(client, register).status_code == 403


def test_configured_window_and_semester_bounds(client, register, monkeypatch):
    monkeypatch.setattr(faculty_attendance.settings, "FACULTY_ATTENDANCE_EDIT_WINDOW_HOURS", 72)
    monkeypatch.setattr(faculty_attendance, "utcnow", lambda: datetime(2026, 10, 3, 12))
    assert submit(client, register).status_code == 200
    register["body"]["class_date"] = "2026-07-01"
    assert submit(client, register).status_code == 422


def test_transaction_rolls_back_on_audit_failure(client, register, monkeypatch):
    from app.repositories.audit_repo import AuditRepository

    def fail(*args, **kwargs):
        raise RuntimeError("synthetic audit failure")

    monkeypatch.setattr(AuditRepository, "log", fail)
    with pytest.raises(RuntimeError, match="synthetic audit failure"):
        submit(client, register)
    with SessionLocal() as db:
        assert db.query(AttendanceSession).filter_by(subject_id=register["subject"]).count() == 0
        assert db.query(SubjectAttendance).filter_by(subject_id=register["subject"]).count() == 0


def test_other_submitter_and_revoked_assignment_denied(client, register):
    assert submit(client, register).status_code == 200
    with SessionLocal() as db:
        row = db.query(AttendanceSession).filter_by(subject_id=register["subject"]).one()
        other = (
            db.query(User)
            .filter(User.role == "faculty", User.id != register["user"], User.university_id == register["tenant"])
            .first()
        )
        other_id = other.id
        row.faculty_user_id = other_id
        db.commit()
    assert submit(client, register).status_code == 403
    assert (
        client.get(
            f"{BASE}/{register['id']}", params={"class_date": "2026-10-01"}, headers=register["headers"]
        ).status_code
        == 403
    )
    with SessionLocal() as db:
        assignment = db.get(FacultyCourseAssignment, register["id"])
        assignment.faculty_id = db.query(Faculty).filter_by(user_id=other_id).one().id
        db.commit()
    assert submit(client, register).status_code == 404


def test_inactive_and_wrong_section_students_excluded(client, register):
    from app.models.profile import Student

    sid = register["roster"][0]["id"]
    with SessionLocal() as db:
        student = db.get(Student, sid)
        status, section = student.status, student.section
        student.status = "Inactive"
        db.commit()
    try:
        result = client.get(
            f"{BASE}/{register['id']}", params={"class_date": "2026-10-01"}, headers=register["headers"]
        )
        assert sid not in [s["id"] for s in result.json()["students"]]
        assert submit(client, register).status_code == 422
        with SessionLocal() as db:
            student = db.get(Student, sid)
            student.status, student.section = status, "ZZ"
            db.commit()
        assert submit(client, register).status_code == 422
    finally:
        with SessionLocal() as db:
            student = db.get(Student, sid)
            student.status, student.section = status, section
            db.commit()


def test_existing_admin_import_remains_available(client, auth, register):
    headers = auth(REVA["admin"])
    content = f"usn,subject_code,total_classes,attended_classes\n{register['roster'][0]['identifier']},ATT-TEST,45,40\n"
    result = client.post(
        "/api/v1/imports/execute",
        headers=headers,
        data={"import_type": "attendance"},
        files={"file": ("attendance.csv", content, "text/csv")},
    )
    assert result.status_code == 201, result.text
    assert result.json()["successful_rows"] == 1 and result.json()["failed_rows"] == 0
    assert (
        client.post(
            "/api/v1/imports/execute",
            headers=register["headers"],
            data={"import_type": "attendance"},
            files={"file": ("attendance.csv", content, "text/csv")},
        ).status_code
        == 403
    )
    assert submit(client, register).status_code == 200
    with SessionLocal() as db:
        row = (
            db.query(SubjectAttendance)
            .filter_by(subject_id=register["subject"], student_id=register["roster"][0]["id"])
            .one()
        )
        assert (row.total_classes, row.attended_classes) == (46, 41)


def test_snapshot_matches_weighted_counts_after_create_and_correction(client, register):
    assert submit(client, register).status_code == 200
    sid = register['roster'][0]['id']
    def check_snapshot():
        with SessionLocal() as db:
            rows = db.query(SubjectAttendance).filter_by(student_id=sid).all()
            expected = round(100 * sum(r.attended_classes for r in rows) / sum(r.total_classes for r in rows), 2)
            assert db.get(Student, sid).attendance_percentage == expected
    check_snapshot()
    register['body']['version'] = 1
    register['body']['reason'] = 'Synthetic snapshot correction'
    register['body']['marks'][0]['status'] = 'ABSENT'
    assert submit(client, register).status_code == 200
    check_snapshot()
