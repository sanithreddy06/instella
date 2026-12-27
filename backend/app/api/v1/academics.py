from datetime import date
from typing import Any, List, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_active_user, require_role
from app.core.config import settings
from app.core.database import get_db
from app.models.academic import AcademicScheduleEvent, FacultyCourseAssignment, Semester, Subject
from app.models.department import Department
from app.models.profile import Faculty
from app.models.user import User, UserRole
from app.repositories.audit_repo import AuditRepository
from app.schemas.academic import (
    FacultyCourseAssignmentOut,
    SemesterCreate,
    SemesterOut,
    SubjectCreate,
    SubjectOut,
    TeachingAssignmentCreate,
)
from app.schemas.faculty_attendance import AttendanceSubmission

router = APIRouter(prefix="/academics", tags=["Academic Structure"])


class ScheduleEventIn(BaseModel):
    semester_id: int = Field(gt=0)
    subject_id: int = Field(gt=0)
    section: str = Field(default="", max_length=10)
    kind: Literal["INTERNAL_ASSESSMENT", "SEMESTER_EXAM", "PRACTICAL", "ASSIGNMENT"]
    title: str = Field(min_length=1, max_length=120)
    scheduled_date: date


@router.get("/schedule")
def list_academic_schedule(current_user: User = Depends(require_role("admin", "student")),
                           db: Session = Depends(get_db)):
    from app.services.academic_schedule import event_dict, visible_events
    return [event_dict(row) for row in visible_events(db, current_user)]


@router.post("/schedule", status_code=201)
def publish_academic_schedule(body: ScheduleEventIn, current_user: User = Depends(require_role("admin")),
                              db: Session = Depends(get_db)):
    from app.services.academic_schedule import event_dict
    subject = db.query(Subject).filter(Subject.id == body.subject_id).one_or_none()
    term = db.query(Semester).filter(Semester.id == body.semester_id).one_or_none()
    if not subject or not term or subject.semester_number != term.semester_number:
        raise HTTPException(status_code=422, detail="Choose a subject and term in your university with matching semester numbers.")
    title = body.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="Enter an event title.")
    if term.start_date and body.scheduled_date < term.start_date:
        raise HTTPException(status_code=422, detail="The event date cannot precede the selected term.")
    event = AcademicScheduleEvent(university_id=current_user.university_id, semester_id=term.id, subject_id=subject.id,
                                  section=body.section.strip().upper(), kind=body.kind, title=title, scheduled_date=body.scheduled_date,
                                  is_demo=bool(settings.ENVIRONMENT == "development" and current_user.is_synthetic))
    db.add(event)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="That schedule event already exists.") from exc
    db.refresh(event)
    return event_dict((event, subject, term))


@router.delete("/schedule/{event_id}", status_code=204)
def remove_academic_schedule(event_id: int, current_user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    event = db.query(AcademicScheduleEvent).filter(AcademicScheduleEvent.id == event_id,
                                                 AcademicScheduleEvent.university_id == current_user.university_id).one_or_none()
    if not event:
        raise HTTPException(status_code=404, detail="Schedule event not found.")
    db.delete(event)
    db.commit()


@router.get("/semesters", response_model=List[SemesterOut])
def list_semesters(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
) -> Any:
    """List all configured academic semesters."""
    return db.query(Semester).order_by(Semester.semester_number.asc()).all()


@router.post("/semesters", response_model=SemesterOut, status_code=status.HTTP_201_CREATED)
def create_semester(
    sem_in: SemesterCreate,
    current_user: User = Depends(require_role(UserRole.ADMIN.value)),
    db: Session = Depends(get_db)
) -> Any:
    """Create a term (Admin only). Marking it current un-marks any previous current term."""
    if db.query(Semester).filter(Semester.semester_number == sem_in.semester_number,
                                 Semester.academic_year == sem_in.academic_year).first():
        raise HTTPException(status_code=400, detail="This term already exists for that academic year.")
    if sem_in.is_current:
        db.query(Semester).filter(Semester.is_current.is_(True)).update({"is_current": False})
    semester = Semester(**sem_in.model_dump())
    db.add(semester)
    db.commit()
    db.refresh(semester)
    return semester


@router.get("/subjects", response_model=List[SubjectOut])
def list_subjects(
    department_id: int = None,
    semester_number: int = None,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
) -> Any:
    """List all subjects with optional filters."""
    query = db.query(Subject)
    if department_id:
        query = query.filter(Subject.department_id == department_id)
    if semester_number:
        query = query.filter(Subject.semester_number == semester_number)
    return query.all()


@router.post("/subjects", response_model=SubjectOut, status_code=status.HTTP_201_CREATED)
def create_subject(
    sub_in: SubjectCreate,
    current_user: User = Depends(require_role(UserRole.ADMIN.value)),
    db: Session = Depends(get_db)
) -> Any:
    """Register a new subject curriculum (Admin only)."""
    existing = db.query(Subject).filter(Subject.code == sub_in.code.upper()).first()
    if existing:
        raise HTTPException(status_code=400, detail="Subject with this code already exists")
    # The session is tenant-scoped, so another university's department is indistinguishable from a missing one.
    if not db.query(Department).filter(Department.id == sub_in.department_id).first():
        raise HTTPException(status_code=422, detail="Department not found in your university.")

    subject = Subject(**sub_in.model_dump())
    subject.code = subject.code.upper()
    db.add(subject)
    db.commit()
    db.refresh(subject)
    return subject


@router.get("/assignments", response_model=List[FacultyCourseAssignmentOut])
def list_course_assignments(
    faculty_id: int = None,
    semester_id: int = None,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
) -> Any:
    """List faculty course assignments."""
    query = db.query(FacultyCourseAssignment)
    if faculty_id:
        query = query.filter(FacultyCourseAssignment.faculty_id == faculty_id)
    if semester_id:
        query = query.filter(FacultyCourseAssignment.semester_id == semester_id)

    assignments = query.all()
    results = []
    for a in assignments:
        item = FacultyCourseAssignmentOut(
            id=a.id,
            faculty_id=a.faculty_id,
            subject_id=a.subject_id,
            semester_id=a.semester_id,
            section=a.section,
            academic_year=a.academic_year,
            faculty_name=a.faculty.user.full_name if a.faculty and a.faculty.user else "Faculty",
            subject_name=a.subject.name if a.subject else "Subject",
            subject_code=a.subject.code if a.subject else "N/A"
        )
        results.append(item)
    return results


@router.post("/assignments", response_model=FacultyCourseAssignmentOut, status_code=status.HTTP_201_CREATED)
def create_course_assignment(
    body: TeachingAssignmentCreate,
    current_user: User = Depends(require_role(UserRole.ADMIN.value)),
    db: Session = Depends(get_db),
) -> Any:
    """Assign a faculty member to a subject section (Admin only). This decides which students they can see."""
    faculty = db.query(Faculty).filter(Faculty.user_id == body.faculty_user_id).first()
    if not faculty:
        raise HTTPException(status_code=422, detail="That person has no faculty profile in your university.")
    subject = db.query(Subject).filter(Subject.id == body.subject_id).first()
    term = db.query(Semester).filter(Semester.id == body.semester_id).first()
    if not subject or not term:
        raise HTTPException(status_code=422, detail="Subject or term not found in your university.")
    section = body.section.strip().upper()
    duplicate = db.query(FacultyCourseAssignment).filter(
        FacultyCourseAssignment.faculty_id == faculty.id, FacultyCourseAssignment.subject_id == subject.id,
        FacultyCourseAssignment.semester_id == term.id, FacultyCourseAssignment.section == section).first()
    if duplicate:
        raise HTTPException(status_code=400, detail="This teaching assignment already exists.")
    assignment = FacultyCourseAssignment(faculty_id=faculty.id, subject_id=subject.id, semester_id=term.id,
                                         section=section, academic_year=body.academic_year.strip())
    db.add(assignment)
    AuditRepository(db).log(action="TEACHING_ASSIGNMENT_CREATED", user_id=current_user.id,
                            resource_type="teaching_assignment", resource_id=f"{faculty.id}:{subject.id}:{section}",
                            details={"faculty_user_id": body.faculty_user_id, "subject": subject.code,
                                     "term_id": term.id, "section": section}, commit=False)
    db.commit()
    db.refresh(assignment)
    return FacultyCourseAssignmentOut(
        id=assignment.id, faculty_id=faculty.id, subject_id=subject.id, semester_id=term.id, section=section,
        academic_year=assignment.academic_year, faculty_name=faculty.user.full_name if faculty.user else None,
        subject_name=subject.name, subject_code=subject.code,
    )


@router.delete("/assignments/{assignment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_course_assignment(
    assignment_id: int,
    current_user: User = Depends(require_role(UserRole.ADMIN.value)),
    db: Session = Depends(get_db),
) -> None:
    """Remove a teaching assignment; the faculty member loses access to that section's students."""
    assignment = db.query(FacultyCourseAssignment).filter(FacultyCourseAssignment.id == assignment_id).first()
    if not assignment:
        raise HTTPException(status_code=404, detail="Teaching assignment not found.")
    db.delete(assignment)
    AuditRepository(db).log(action="TEACHING_ASSIGNMENT_REMOVED", user_id=current_user.id,
                            resource_type="teaching_assignment", resource_id=str(assignment_id), commit=False)
    db.commit()


# Faculty writes deliberately require a teaching assignment, not a general student-access grant.
@router.get('/attendance/assignments')
def attendance_assignments(
    current_user: User = Depends(require_role(UserRole.FACULTY.value)),
    db: Session = Depends(get_db),
):
    from app.core.clock import utcnow
    from app.services.faculty_attendance import FacultyAttendanceService

    service = FacultyAttendanceService(db, current_user)
    return {'today': utcnow().date(), 'assignments': [
        {'id': row.id, 'subject': row.subject.name, 'code': row.subject.code,
         'section': row.section, 'semester': row.semester.name,
         'start_date': row.semester.start_date, 'end_date': row.semester.end_date}
        for row in service.assignments() if row.subject and row.semester]}


@router.get('/attendance/{assignment_id}/sessions')
def attendance_sessions(
    assignment_id: int,
    current_user: User = Depends(require_role(UserRole.FACULTY.value)),
    db: Session = Depends(get_db),
):
    from app.services.faculty_attendance import FacultyAttendanceService

    return [{'class_date': row.class_date, 'slot': row.slot, 'version': row.version}
            for row in FacultyAttendanceService(db, current_user).sessions(assignment_id)]


@router.get('/attendance/{assignment_id}')
def attendance_register(
    assignment_id: int, class_date: 'date', slot: str = '1',
    current_user: User = Depends(require_role(UserRole.FACULTY.value)),
    db: Session = Depends(get_db),
):
    from app.services.faculty_attendance import FacultyAttendanceService

    if not 1 <= len(slot.strip()) <= 32:
        raise HTTPException(422, 'Session must contain between 1 and 32 characters.')
    return FacultyAttendanceService(db, current_user).read(assignment_id, class_date, slot)


@router.put('/attendance/{assignment_id}')
def submit_attendance(
    assignment_id: int, body: 'AttendanceSubmission',
    current_user: User = Depends(require_role(UserRole.FACULTY.value)),
    db: Session = Depends(get_db),
):
    from app.services.faculty_attendance import FacultyAttendanceService

    return FacultyAttendanceService(db, current_user).submit(assignment_id, body)
