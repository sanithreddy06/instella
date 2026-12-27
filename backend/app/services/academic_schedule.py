"""Published academic schedules. Never infer future dates from scores or term endpoints."""
import re
from datetime import date

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.academic import AcademicScheduleEvent, Semester, StudentAssessment, Subject
from app.models.profile import Student
from app.models.user import User
from app.services.student_academic_queries import current_term, subject_records

KINDS = ("INTERNAL_ASSESSMENT", "SEMESTER_EXAM", "PRACTICAL", "ASSIGNMENT")
LABELS = {"INTERNAL_ASSESSMENT": "Internal assessment", "SEMESTER_EXAM": "Semester-end exam",
          "PRACTICAL": "Practical exam", "ASSIGNMENT": "Assignment"}
TOPIC = re.compile(
    r"\b(exams?|examinations?|assessment(?:s)?|ia[123]?|iat[123]?|cia[123]?|internals?|tests?|midterms?|finals?|practicals?|assignments?|timetable|schedule)\b"
)
WHEN = re.compile(r"\b(when|dates?|schedule[d]?|timetable|upcoming|next|coming|today|tomorrow|days (?:until|left)|time(?:s)?|due)\b")


def schedule_intent(question: str, previous: str = "") -> bool:
    """Recognize temporal intent before marks; carry forward only an explicit prior scheduling question."""
    q = question.lower().strip()
    old = previous.lower().strip()
    if re.search(r"\b(?:marks?|scores?|grades?|percentage|results?|policy|regulations?|guidelines?|rules?)\b", q):
        return False
    if TOPIC.search(q) and WHEN.search(q):
        return bool(
            re.search(
                r"\b(my|i|me|our|this|upcoming|next|schedule|timetable|internal|ia[123]?|iat[123]?|semester|exam(?:s|inations?)?|assessment(?:s)?|practical(?:s)?)\b",
                q,
            )
        )
    return bool(
        old
        and TOPIC.search(old)
        and WHEN.search(old)
        and re.fullmatch(
            r"(?:internal assessments?|assessments?|ia[123]?|iat[123]?|cia[123]?|exams?|finals?|"
            r"practicals?|what about (?:ia|internals?|exams?|practicals?))(?:\s*\d+)?[?!. ]*",
            q,
        )
    )


def visible_events(db: Session, user: User):
    query = db.query(AcademicScheduleEvent, Subject, Semester).join(
        Subject, (AcademicScheduleEvent.subject_id == Subject.id) & (AcademicScheduleEvent.university_id == Subject.university_id)
    ).join(Semester, (AcademicScheduleEvent.semester_id == Semester.id) & (AcademicScheduleEvent.university_id == Semester.university_id)
    ).filter(AcademicScheduleEvent.university_id == user.university_id)
    if user.role == "student":
        student = db.query(Student).filter(Student.user_id == user.id).one_or_none()
        term = current_term(db, student.id, student.current_semester) if student else None
        if not student or not term:
            return []
        ids = [row["subject_id"] for row in subject_records(db, student.id, term.id)]
        query = query.filter(AcademicScheduleEvent.semester_id == term.id, AcademicScheduleEvent.subject_id.in_(ids),
                             or_(AcademicScheduleEvent.section == "", AcademicScheduleEvent.section == student.section))
    elif user.role != "admin":
        return []
    return query.order_by(AcademicScheduleEvent.scheduled_date, Subject.code, AcademicScheduleEvent.id).all()


def event_dict(row):
    event, subject, term = row
    return {"id": event.id, "semester_id": term.id, "semester_name": term.name, "subject_id": subject.id,
            "subject_code": subject.code, "subject_name": subject.name, "section": event.section, "kind": event.kind,
            "title": event.title, "scheduled_date": event.scheduled_date.isoformat(), "is_demo": event.is_demo}


def answer_schedule(db: Session, user: User, question: str, previous: str = "") -> str:
    q = question.lower()
    old = previous.lower()
    topic = q if TOPIC.search(q) else old + " " + q
    if re.search(r"\b(?:ia[123]?|iat[123]?|cia[123]?|internal(?:s)?|assessment(?:s)?|midterms?|tests?)\b", topic):
        kind = "INTERNAL_ASSESSMENT"
    elif re.search(r"\bpracticals?\b", topic):
        kind = "PRACTICAL"
    elif re.search(r"\bassignments?\b", topic):
        kind = "ASSIGNMENT"
    elif re.search(r"\b(?:exams?|examinations?|finals?)\b", topic):
        kind = "SEMESTER_EXAM"
    else:
        kind = None
    number = re.search(r"\b(?:ia|iat|cia|internal assessment)\s*([1-9])\b", topic)
    student = db.query(Student).filter(Student.user_id == user.id).one_or_none()
    term = current_term(db, student.id, student.current_semester) if student else None
    if not student or not term:
        return "I can’t identify your current academic term, so I can’t reliably look up your assessment or examination dates."
    records = subject_records(db, student.id, term.id)
    named = [r["subject_id"] for r in records if r["name"].lower() in q or re.search(rf"\b{re.escape(r['code'].lower())}\b", q)]
    events = [row for row in visible_events(db, user) if (kind is None or row[0].kind == kind)
              and (not named or row[0].subject_id in named)
              and (not number or re.search(rf"\b{number[1]}\b", row[0].title))]
    today = date.today()
    past = bool(re.search(r"\b(did|was|were|last|previous|past|completed)\b", q))
    selected = [row for row in events if (row[0].scheduled_date < today if past else row[0].scheduled_date >= today)]
    if selected:
        heading = "**Past published schedule**" if past else "**Upcoming published schedule**"
        lines = [heading]
        if any(event.is_demo for event, _, _ in selected):
            lines.append("*Synthetic demo timetable — these example dates are not an official university announcement.*")
        for event, subject, _ in selected[:25]:
            marker = " (demo)" if event.is_demo else ""
            days = (event.scheduled_date - today).days
            relative = " · today" if days == 0 else f" · in {days} day{'s' if days != 1 else ''}" if days > 0 else ""
            lines.append(f"- **{event.scheduled_date:%d %b %Y}**{relative}: {subject.name} ({subject.code}) — {event.title}{marker}")
        lines.append("\nExact start times and room assignments are not stored in this timetable.")
        return "\n".join(lines)
    label = LABELS.get(kind, "academic events").lower()
    answer = (f"No {'past' if past else 'upcoming'} {label} dates are published in your current academic "
        "schedule for that request. I won’t infer exam dates from your marks or semester end.")
    if kind == "INTERNAL_ASSESSMENT":
        rows = (db.query(StudentAssessment.assessment_type, StudentAssessment.assessment_date, Subject.name)
                .join(Subject, Subject.id == StudentAssessment.subject_id)
                .filter(StudentAssessment.student_id == student.id, StudentAssessment.semester_id == term.id,
                        StudentAssessment.assessment_date.is_not(None), StudentAssessment.assessment_date <= today)
                .order_by(StudentAssessment.assessment_date.desc()).all())
        rows = [r for r in rows if re.search(r"\b(?:internal|ia|iat|cia)\b", r.assessment_type.lower())
                and (not number or re.search(rf"\b{number[1]}\b", r.assessment_type))]
        if rows:
            answer += "\n\n**Completed assessment record dates (not future appointments):**\n" + "\n".join(
                f"- {r.name}: {r.assessment_type} — {r.assessment_date:%d %b %Y}" for r in rows[:10])
    if term.end_date and kind == "SEMESTER_EXAM":
        answer += f"\n\nYour academic term ends on {term.end_date:%d %b %Y}; that is not a confirmed exam date."
    return answer + "\n\nPlease check with your faculty or examination office until the schedule is published."
