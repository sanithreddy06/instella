"""Assignment-scoped registers with atomic aggregate deltas and audit history."""

from datetime import datetime, time, timedelta

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import joinedload

from app.core.clock import utcnow
from app.core.config import settings
from app.models.academic import FacultyCourseAssignment, SubjectAttendance
from app.models.faculty_attendance import AttendanceMark, AttendanceSession
from app.models.profile import Faculty, Student
from app.repositories.audit_repo import AuditRepository
from app.services.attendance_summary import refresh_attendance_snapshots


class FacultyAttendanceService:
    def __init__(self, db, user):
        if user.role != "faculty":
            raise HTTPException(403, "Only faculty can manage attendance for their assigned classes.")
        self.db, self.user = db, user

    def assignments(self):
        return (
            self.db.query(FacultyCourseAssignment)
            .join(Faculty)
            .filter(Faculty.user_id == self.user.id, FacultyCourseAssignment.university_id == self.user.university_id)
            .options(joinedload(FacultyCourseAssignment.subject), joinedload(FacultyCourseAssignment.semester))
            .order_by(FacultyCourseAssignment.id)
            .all()
        )

    def assignment(self, assignment_id):
        row = next((row for row in self.assignments() if row.id == assignment_id), None)
        if (
            not row
            or not row.subject
            or not row.semester
            or row.subject.university_id != self.user.university_id
            or row.semester.university_id != self.user.university_id
            or row.subject.semester_number != row.semester.semester_number
            or row.academic_year != row.semester.academic_year
        ):
            raise HTTPException(404, "Teaching assignment is unavailable.")
        return row

    def roster(self, assignment):
        # Existing teaching assignments define enrollment by subject curriculum, term and section.
        return (
            self.db.query(Student)
            .filter(
                Student.university_id == self.user.university_id,
                Student.department_id == assignment.subject.department_id,
                Student.current_semester == assignment.semester.semester_number,
                Student.section == assignment.section,
                Student.status == "Active",
            )
            .options(joinedload(Student.user))
            .order_by(Student.id)
            .all()
        )

    def sessions(self, assignment_id):
        assignment = self.assignment(assignment_id)
        return (
            self.db.query(AttendanceSession)
            .filter(*self.session_scope(assignment), AttendanceSession.faculty_user_id == self.user.id)
            .order_by(AttendanceSession.class_date.desc(), AttendanceSession.id.desc())
            .limit(100)
            .all()
        )

    def session_scope(self, assignment):
        return (
            AttendanceSession.university_id == self.user.university_id,
            AttendanceSession.subject_id == assignment.subject_id,
            AttendanceSession.semester_id == assignment.semester_id,
            AttendanceSession.section == assignment.section,
        )

    def deadline(self, class_date):
        return datetime.combine(class_date, time.min) + timedelta(hours=settings.FACULTY_ATTENDANCE_EDIT_WINDOW_HOURS)

    def read(self, assignment_id, class_date, slot):
        assignment = self.assignment(assignment_id)
        normalized = slot.strip().upper()
        session = (
            self.db.query(AttendanceSession)
            .filter(
                *self.session_scope(assignment),
                AttendanceSession.class_date == class_date,
                AttendanceSession.slot == normalized,
            )
            .first()
        )
        if session and session.faculty_user_id != self.user.id:
            raise HTTPException(
                403, "Another faculty member submitted this session. Administrator approval is required."
            )
        roster = self.roster(assignment)
        marks = (
            {
                mark.student_id: mark.status
                for mark in self.db.query(AttendanceMark).filter(AttendanceMark.session_id == session.id).all()
            }
            if session
            else {}
        )
        deadline = self.deadline(class_date)
        return {
            "session_id": session.id if session else None,
            "version": session.version if session else 0,
            "class_date": class_date,
            "slot": normalized,
            "today": utcnow().date(),
            "editable_until": deadline.isoformat() + "Z",
            "editable": (
                utcnow() <= deadline
                and class_date <= utcnow().date()
                and (not assignment.semester.start_date or class_date >= assignment.semester.start_date)
                and (not assignment.semester.end_date or class_date <= assignment.semester.end_date)
            ),
            "students": [
                {
                    "id": student.id,
                    "name": student.user.full_name,
                    "identifier": student.usn or student.roll_number,
                    "status": marks.get(student.id),
                }
                for student in roster
            ],
        }

    def submit(self, assignment_id, body):
        try:
            return self._submit(assignment_id, body)
        except (IntegrityError, OperationalError) as error:
            self.db.rollback()
            raise HTTPException(409, "Attendance changed concurrently. Reload the session and try again.") from error
        except Exception:
            self.db.rollback()
            raise

    def _submit(self, assignment_id, body):
        assignment = self.assignment(assignment_id)
        now = utcnow()
        if body.class_date > now.date():
            raise HTTPException(422, "Future attendance cannot be submitted.")
        if (assignment.semester.start_date and body.class_date < assignment.semester.start_date) or (
            assignment.semester.end_date and body.class_date > assignment.semester.end_date
        ):
            raise HTTPException(422, "The class date must be inside the assigned semester.")
        if now > self.deadline(body.class_date):
            raise HTTPException(
                403,
                "The attendance editing window has closed. Administrator approval is required; correction requests are not supported yet.",
            )
        roster = self.roster(assignment)
        ids = {student.id for student in roster}
        submitted = {item.student_id: item.status for item in body.marks}
        if len(submitted) != len(body.marks) or set(submitted) != ids:
            raise HTTPException(
                422, "Submit each enrolled student exactly once; students outside this class are not allowed."
            )
        # Serialize creation of aggregate rows across different class sessions on PostgreSQL.
        self.db.query(Student).filter(Student.id.in_(ids)).order_by(Student.id).with_for_update().all()
        session = (
            self.db.query(AttendanceSession)
            .filter(
                *self.session_scope(assignment),
                AttendanceSession.class_date == body.class_date,
                AttendanceSession.slot == body.slot,
            )
            .first()
        )
        marks = {}
        if session:
            if session.faculty_user_id != self.user.id:
                raise HTTPException(
                    403,
                    "Only the submitting faculty member can correct this session. Administrator approval is required.",
                )
            marks = {
                mark.student_id: mark
                for mark in self.db.query(AttendanceMark).filter(AttendanceMark.session_id == session.id).all()
            }
            if set(marks) != ids:
                raise HTTPException(409, "Enrollment has changed since submission. Administrator approval is required.")
            if all(marks[sid].status == status for sid, status in submitted.items()):
                return self.read(assignment_id, body.class_date, body.slot)
            if body.version != session.version:
                raise HTTPException(409, "This attendance version is stale. Reload before correcting it.")
            if len(body.reason.strip()) < 5:
                raise HTTPException(422, "Provide a correction reason of at least five characters.")
            changed = (
                self.db.query(AttendanceSession)
                .filter(AttendanceSession.id == session.id, AttendanceSession.version == body.version)
                .update({"version": body.version + 1}, synchronize_session=False)
            )
            if changed != 1:
                raise HTTPException(409, "This attendance changed concurrently. Reload before correcting it.")
        else:
            if body.version != 0:
                raise HTTPException(409, "The selected session no longer matches this version. Reload it.")
            session = AttendanceSession(
                university_id=self.user.university_id,
                subject_id=assignment.subject_id,
                semester_id=assignment.semester_id,
                section=assignment.section,
                class_date=body.class_date,
                slot=body.slot,
                faculty_user_id=self.user.id,
                version=1,
            )
            self.db.add(session)
            self.db.flush()
        for sid in sorted(ids):
            new_status = submitted[sid]
            old = marks.get(sid)
            if old and old.status == new_status:
                continue
            aggregate = self.db.query(SubjectAttendance).filter(
                SubjectAttendance.student_id == sid,
                SubjectAttendance.subject_id == assignment.subject_id,
                SubjectAttendance.semester_id == assignment.semester_id,
            )
            if old:
                aggregate = aggregate.filter(SubjectAttendance.id == old.aggregate_id)
            row = aggregate.order_by(SubjectAttendance.id).first()
            if not row:
                if old:
                    raise HTTPException(409, "The attendance summary changed. Administrator approval is required.")
                row = SubjectAttendance(
                    university_id=self.user.university_id,
                    student_id=sid,
                    subject_id=assignment.subject_id,
                    semester_id=assignment.semester_id,
                    total_classes=0,
                    attended_classes=0,
                )
                self.db.add(row)
                self.db.flush()
            delta = int(new_status == "PRESENT") - int(old.status == "PRESENT") if old else int(new_status == "PRESENT")
            changed = self.db.execute(
                update(SubjectAttendance)
                .where(
                    SubjectAttendance.id == row.id,
                    SubjectAttendance.university_id == self.user.university_id,
                    SubjectAttendance.attended_classes + delta >= 0,
                    SubjectAttendance.attended_classes + delta <= SubjectAttendance.total_classes + int(old is None),
                )
                .values(
                    total_classes=SubjectAttendance.total_classes + int(old is None),
                    attended_classes=SubjectAttendance.attended_classes + delta,
                )
                .execution_options(synchronize_session=False)
            )
            if changed.rowcount != 1:
                raise HTTPException(409, "Attendance totals are inconsistent. Administrator approval is required.")
            AuditRepository(self.db).log(
                action="ATTENDANCE_CORRECTED" if old else "ATTENDANCE_SUBMITTED",
                user_id=self.user.id,
                university_id=self.user.university_id,
                resource_type="attendance_session",
                resource_id=str(session.id),
                details={
                    "student_id": sid,
                    "session_id": session.id,
                    "subject_id": assignment.subject_id,
                    "semester_id": assignment.semester_id,
                    "section": assignment.section,
                    "class_date": body.class_date.isoformat(),
                    "slot": body.slot,
                    "previous_status": old.status if old else None,
                    "new_status": new_status,
                    "reason": body.reason.strip() if old else None,
                },
                commit=False,
            )
            if old:
                old.status = new_status
            else:
                self.db.add(
                    AttendanceMark(
                        university_id=self.user.university_id,
                        session_id=session.id,
                        student_id=sid,
                        aggregate_id=row.id,
                        status=new_status,
                    )
                )
        refresh_attendance_snapshots(self.db, ids)
        self.db.commit()
        self.db.expire_all()
        return self.read(assignment_id, body.class_date, body.slot)
