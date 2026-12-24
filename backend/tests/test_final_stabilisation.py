"""Synthetic regression checks for the final stabilisation fixes."""

import asyncio
import io
import threading

import openpyxl
import pytest
from conftest import REVA
from fastapi import HTTPException, UploadFile
from sqlalchemy.exc import IntegrityError

from app.core.database import SessionLocal
from app.models.department import Department
from app.models.placement import StudentApplication
from app.models.user import User
from app.services.smart_setup import SmartSetup

SMART = "/api/v1/imports/smart-setup"


def upload(client, headers, text, execute=False):
    return client.post(
        SMART + ("/execute" if execute else "/preview"),
        headers=headers,
        files={"files": ("students.csv", text, "text/csv")},
        data={"allocate_mentors": "false"},
    )


def student_csv(rows):
    return "usn,full_name,email,department,semester,cgpa,attendance\n" + "\n".join(rows) + "\n"


def test_invalid_setup_is_read_only_and_cannot_partially_commit(client, auth):
    headers = auth(REVA["admin"])
    text = student_csv(
        [
            "FINAL001,Synthetic One,final.one@reva.in,CSE,5,8,90",
            "FINAL002,Synthetic Two,final.two@reva.in,CSE,invalid,8,90",
        ]
    )
    with SessionLocal() as db:
        before = db.query(User).count()
    result = upload(client, headers, text)
    assert result.status_code == 200 and result.json()["error_count"] == 1 and not result.json()["ready"]
    assert upload(client, headers, text, True).status_code == 422
    with SessionLocal() as db:
        assert db.query(User).count() == before
        assert not db.query(User).filter(User.email == "final.one@reva.in").first()


@pytest.mark.parametrize(
    "semester,cgpa,attendance",
    [("3.5", "8", "90"), ("-1", "8", "90"), ("5", "nan", "90"), ("5", "11", "90"), ("5", "8", "101")],
)
def test_numeric_setup_validation(client, auth, semester, cgpa, attendance):
    text = student_csv([f"FINALN,Synthetic Numeric,numeric.final@reva.in,CSE,{semester},{cgpa},{attendance}"])
    result = upload(client, auth(REVA["admin"]), text).json()
    assert result["error_count"] and not result["ready"]


def test_setup_late_error_rolls_back_new_departments_and_accounts(client, auth, monkeypatch):
    from app.services.invitation_service import InvitationService

    original = InvitationService.create_user_with_invitation
    calls = []

    def failure(self, **kwargs):
        calls.append(True)
        if len(calls) == 2:
            raise HTTPException(503, "Synthetic late write failure")
        return original(self, **kwargs)

    monkeypatch.setattr(InvitationService, "create_user_with_invitation", failure)
    text = student_csv(
        [
            "FINALL1,Synthetic Late One,late.one.final@reva.in,Final Synthetic Department,5,8,90",
            "FINALL2,Synthetic Late Two,late.two.final@reva.in,Final Synthetic Department,5,8,90",
        ]
    )
    headers = auth(REVA["admin"])
    with SessionLocal() as db:
        users, depts = db.query(User).count(), db.query(Department).count()
    assert upload(client, headers, text, True).status_code == 503
    with SessionLocal() as db:
        assert (db.query(User).count(), db.query(Department).count()) == (users, depts)


def test_setup_cross_tenant_email_cannot_be_reused(client, auth):
    with SessionLocal() as db:
        foreign = db.query(User).filter(User.university_id != 1, User.role == "student").first().email
    text = student_csv([f"FINALCROSS,Synthetic Cross,{foreign},CSE,5,8,90"])
    result = upload(client, auth(REVA["admin"]), text)
    assert result.status_code == 200 and result.json()["error_count"] == 1
    assert not result.json()["ready"]


def test_setup_multisheet_preview_execution_repeat_and_duplicates(client, auth):
    workbook = openpyxl.Workbook()
    workbook.active.title = "Departments"
    workbook.active.append(["code", "name"])
    workbook.active.append(["FINSYN", "Final Synthetic Engineering"])
    subjects = workbook.create_sheet("Subjects")
    subjects.append(["subject_code", "subject_name", "department", "semester"])
    subjects.append(["FIN101", "Synthetic Subject", "FINSYN", 5])
    students = workbook.create_sheet("Students")
    students.append(["usn", "full_name", "email", "department", "semester", "roll_number"])
    students.append(["FINALSHEET", "Synthetic Sheet Student", "sheet.final@reva.in", "FINSYN", 5, "FIN-ROLL"])
    content = io.BytesIO()
    workbook.save(content)
    workbook.close()
    headers = auth(REVA["admin"])

    def call(mode):
        return client.post(
            f"{SMART}/{mode}",
            headers=headers,
            files={
                "files": (
                    "setup.xlsx",
                    content.getvalue(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
            data={"allocate_mentors": "false"},
        )

    preview = call("preview")
    assert preview.status_code == 200 and preview.json()["ready"]
    executed = call("execute")
    assert executed.status_code == 200, executed.text
    assert executed.json()["students"] == preview.json()["students"] == {"create": 1, "update": 0}
    repeat = call("execute")
    assert repeat.status_code == 200, repeat.text
    assert repeat.json()["students"] == {"create": 0, "update": 1}
    with SessionLocal() as db:
        assert db.query(User).filter_by(email="sheet.final@reva.in").count() == 1
    csv = student_csv(["FINROLL,Synthetic Duplicate,duplicate.roll@reva.in,FINSYN,5,8,90"])
    csv = csv.replace("attendance\n", "attendance,roll_number\n").replace(",90\n", ",90,FIN-ROLL\n")
    assert upload(client, headers, csv).json()["error_count"] == 1


def test_setup_duplicate_subjects_are_rejected(client, auth):
    result = client.post(
        f"{SMART}/preview",
        headers=auth(REVA["admin"]),
        files={
            "files": (
                "subjects.csv",
                "subject_code,subject_name,department,semester\nFIN-DUP,Synthetic A,CSE,5\nFIN-DUP,Synthetic B,CSE,5\n",
                "text/csv",
            )
        },
    )
    assert result.status_code == 200 and result.json()["error_count"] == 1 and not result.json()["ready"]


def test_setup_heavy_work_is_off_event_loop(monkeypatch):
    from app.api.v1.imports import smart_setup_preview

    loop_thread = threading.get_ident()
    monkeypatch.setattr(SmartSetup, "__init__", lambda *args: None)

    def plan(*args, **kwargs):
        assert threading.get_ident() != loop_thread
        return {"ready": True}

    monkeypatch.setattr(SmartSetup, "plan", plan)
    result = asyncio.run(
        smart_setup_preview(
            files=[UploadFile(filename="students.csv", file=io.BytesIO(b"usn,name\n"))],
            create_departments=True,
            allocate_mentors=False,
            db=None,
            current_user=None,
        )
    )
    assert result["ready"]


def test_setup_rejects_excess_rows_and_files(client, auth):
    from app.services.smart_setup import read_upload

    with pytest.raises(HTTPException):
        read_upload("students.csv", ("usn,name\n" + "x,Synthetic\n" * 10001).encode())
    response = client.post(
        f"{SMART}/preview",
        headers=auth(REVA["admin"]),
        files=[("files", (f"{i}.csv", "usn,name\n", "text/csv")) for i in range(11)],
    )
    assert response.status_code == 422


def test_application_uniqueness_is_enforced_by_database():
    with SessionLocal() as db:
        existing = db.query(StudentApplication).first()
        assert existing
        row = StudentApplication(
            university_id=existing.university_id, student_id=existing.student_id, opportunity_id=existing.opportunity_id
        )
        db.add(row)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_mentor_allocation_stays_in_department_and_respects_capacity():
    from app.models.profile import Mentor, Student

    with SessionLocal() as db:
        user = db.query(User).filter_by(email=REVA["admin"]).one()
        from app.core.tenancy import TenantScope, set_session_scope

        set_session_scope(db, TenantScope(tenant_id=user.university_id, role=user.role, user_id=user.id))
        mentors = db.query(Mentor).all()
        before = {m.id: m.max_mentees for m in mentors}
        try:
            for mentor in mentors:
                mentor.max_mentees = db.query(Student).filter_by(assigned_mentor_id=mentor.id).count()
            db.flush()
            dept = db.query(Department).filter_by(code="CSE").one()
            service = SmartSetup(db, user)
            plan = [{"usn": "SYN-CAP", "dept": dept.name, "mentor": "", "has_mentor": False}]
            result = service._allocate(plan, {}, False)
            assert result["unassigned"] == 1 and result["assigned"] == 0
            foreign = next(m for m in mentors if m.department_id != dept.id)
            plan[0]["mentor"] = foreign.user.email
            result = service._allocate(plan, {}, False)
            assert result["unassigned"] == 1 and result["assigned"] == 0
        finally:
            for mentor in mentors:
                mentor.max_mentees = before[mentor.id]
            db.rollback()


def test_regular_excel_preserves_blank_header_positions_and_handles_invalid_workbooks():
    from app.services.student_service import StudentIntelligenceService

    workbook = openpyxl.Workbook()
    workbook.active.append(["usn", None, "full_name"])
    workbook.active.append(["SYN-HEADER", "ignored", "Synthetic Header Student"])
    content = io.BytesIO()
    workbook.save(content)
    workbook.close()
    service = StudentIntelligenceService(None)
    rows, columns = service._parse_file_rows(content.getvalue(), True)
    assert columns == ["usn", "full_name"] and rows[0]["full_name"] == "Synthetic Header Student"
    with pytest.raises(HTTPException) as error:
        service._parse_file_rows(b"not a workbook", True)
    assert error.value.status_code == 422
    with pytest.raises(HTTPException):
        service._parse_file_rows(b"usn,usn\none,two\n", False)


@pytest.mark.parametrize(
    "field,value", [("semester", "3.5"), ("semester", "9"), ("cgpa", "nan"), ("cgpa", "-1"), ("attendance", "101")]
)
def test_regular_import_numeric_validation_matches_execution(field, value):
    from app.services.student_service import _number_errors

    assert _number_errors({field: value}, ints=["semester"], floats=["cgpa", "attendance"])
