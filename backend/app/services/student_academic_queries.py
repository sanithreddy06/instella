"""Read-only student tools for actual subject records and tightly scoped demo aggregates."""
from datetime import date

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.tenancy import as_tenant, get_scope
from app.models.academic import Semester, StudentAssessment, Subject, SubjectAttendance, SubjectResult
from app.models.profile import Student
from app.models.user import User


def current_term(db: Session, student_id: int, semester_number: int) -> Semester | None:
    """Select an unambiguous term without silently assuming a past academic year."""
    terms = db.query(Semester).filter(Semester.semester_number == semester_number).all()
    current = [term for term in terms if term.is_current]
    if len(current) == 1:
        return current[0]
    if len(terms) == 1:
        return terms[0]
    ids = set()
    for record in (SubjectAttendance, StudentAssessment, SubjectResult):
        ids.update(row[0] for row in db.query(record.semester_id).filter(record.student_id == student_id).distinct().all())
    matches = [term for term in (current or terms) if term.id in ids]
    return matches[0] if len(matches) == 1 else None


def subject_records(db: Session, student_id: int, term_id: int) -> list[dict]:
    """Use subjects associated with the student's records, not the department's entire curriculum."""
    ids = set()
    for record in (SubjectAttendance, StudentAssessment, SubjectResult):
        ids.update(row[0] for row in db.query(record.subject_id).filter(
            record.student_id == student_id, record.semester_id == term_id).distinct().all())
    if not ids:
        return []
    rows = db.query(SubjectAttendance).filter(SubjectAttendance.student_id == student_id,
                                             SubjectAttendance.semester_id == term_id).all()
    by_subject = {}
    for row in rows:
        by_subject.setdefault(row.subject_id, []).append(row)
    assessments = db.query(StudentAssessment).filter(StudentAssessment.student_id == student_id,
                                                      StudentAssessment.semester_id == term_id).all()
    scores = {}
    for row in assessments:
        if (row.assessment_date and row.assessment_date <= date.today() and row.max_marks > 0
                and 0 <= row.marks_obtained <= row.max_marks):
            totals = scores.setdefault(row.subject_id, [0.0, 0.0, 0])
            totals[0] += row.marks_obtained
            totals[1] += row.max_marks
            totals[2] += 1
    result = []
    for subject in db.query(Subject).filter(Subject.id.in_(ids)).order_by(Subject.code).all():
        attendance = by_subject.get(subject.id, [])
        counts = None
        if len(attendance) == 1:
            a = attendance[0]
            if a.total_classes > 0 and 0 <= a.attended_classes <= a.total_classes:
                counts = (a.attended_classes, a.total_classes)
        result.append({"subject_id": subject.id, "code": subject.code, "name": subject.name, "credits": subject.credits, "counts": counts,
                       "assessments": scores.get(subject.id)})
    return result


def performance_answer(subjects: list[dict], threshold: float, *, metric: str = "both", direction: str = "low",
                       named: list[dict] | None = None) -> str:
    """Separate observed assessment achievement from attendance; do not invent a difficulty score."""
    if not subjects:
        return "There are no current-term subject records available yet, so I can’t identify which subject needs attention."
    def attendance(s):
        return 100 * s["counts"][0] / s["counts"][1] if s["counts"] else None
    def marks(s):
        return 100 * s["assessments"][0] / s["assessments"][1] if s["assessments"] else None
    def details(s):
        a, m = attendance(s), marks(s)
        items = []
        if m is not None and metric != "attendance":
            got, possible, n = s["assessments"]
            items.append(f"assessment average **{m:.1f}%** ({got:g}/{possible:g} across {n} recorded assessments)")
        elif metric != "attendance":
            items.append("no valid dated assessments recorded")
        if a is not None and metric != "marks":
            at, held = s["counts"]
            items.append(f"attendance **{a:.1f}%** ({at}/{held} classes)" + (f", below {threshold:g}%" if a < threshold else ""))
        elif metric != "marks":
            items.append("no reliable attendance count recorded")
        return f"**{s['name']}** ({s['code']}): " + "; ".join(items) + "."
    if named:
        return (
            "Here’s what your current-semester records show:\n\n"
            + "\n".join("- " + details(s) for s in named)
            + "\n\nThese are recorded indicators, not a diagnosis of how difficult the subject feels to you."
        )
    lines = []
    if direction == "all":
        lines = ["Here’s your current performance across recorded subjects:"] + ["- " + details(s) for s in subjects]
    else:
        best = direction == "high"
        for label, get_value, included in (("assessment performance", marks, metric != "attendance"),
                                           ("attendance", attendance, metric != "marks")):
            if not included:
                continue
            available = [(s, get_value(s)) for s in subjects if get_value(s) is not None]
            if not available:
                lines.append(f"I don’t have reliable {label} data for this term.")
                continue
            extreme = (max if best else min)(value for _, value in available)
            tied = [s for s, value in available if abs(value - extreme) < 1e-8]
            lines.append(f"**{'Highest' if best else 'Lowest'} {label}:**")
            lines.extend("- " + details(s) for s in tied)
        if direction == "low":
            lines.append(
                "\nIf you’re deciding what to work on first, review the lowest-scoring subject’s returned assessments and ask its "
                "faculty member for targeted practice. For attendance gaps, use the attendance planner and speak to your mentor."
            )
    lines.append(
        "\nAssessment percentages use total marks earned divided by total possible marks so far. "
        "Attendance is calculated from recorded classes, separately. Missing data is not treated as zero."
    )
    return "\n".join(lines)


def demo_class_attendance(db: Session, user: User, term_id: int, threshold: float) -> dict | None:
    """Fixed-cohort aggregate ONLY in the synthetic development demo.

    Student scopes must never be widened for record retrieval. The following narrowly scoped
    aggregate SELECT is the only exception, and returns no individual rows or identifiers.
    No arbitrary peer, section, threshold or term filter is accepted from the user.
    """
    scope = get_scope(db)
    if not (settings.ENVIRONMENT == "development" and settings.INSTELLA_DEMO_LOGIN and user.is_synthetic
            and user.role == "student" and user.university_id and scope and not scope.bypass
            and scope.tenant_id == user.university_id and scope.user_id == user.id and scope.role == "student"):
        return None
    me = db.query(Student).filter(Student.user_id == user.id, Student.university_id == user.university_id).one_or_none()
    term = db.query(Semester).filter(Semester.id == term_id, Semester.university_id == user.university_id,
                                    Semester.semester_number == me.current_semester).one_or_none() if me else None
    if not me or not term or not term.is_current or not scope.student_ids or me.id not in scope.student_ids:
        return None
    tenant = user.university_id
    # Explicit predicates on every table as well as the tenant scope. No identifiable peer data is materialized.
    with as_tenant(db, tenant):
        cohort = (select(Student.id.label("id"), User.is_synthetic.label("synthetic"))
                  .join(User, (User.id == Student.user_id) & (User.university_id == tenant))
                  .where(Student.university_id == tenant, Student.department_id == me.department_id,
                         Student.current_semester == me.current_semester, Student.batch_year == me.batch_year,
                         Student.program == me.program, Student.section == me.section, Student.status == "Active")
                  .subquery())
        totals = (select(SubjectAttendance.student_id.label("sid"),
                         (100.0 * func.sum(SubjectAttendance.attended_classes) / func.sum(SubjectAttendance.total_classes)).label("pct"))
                  .where(SubjectAttendance.university_id == tenant, SubjectAttendance.semester_id == term.id,
                         SubjectAttendance.student_id.in_(select(cohort.c.id)), SubjectAttendance.total_classes > 0,
                         SubjectAttendance.attended_classes >= 0, SubjectAttendance.attended_classes <= SubjectAttendance.total_classes)
                  .group_by(SubjectAttendance.student_id).subquery())
        size, synthetic, recorded, low = db.execute(select(
            func.count(cohort.c.id), func.sum(case((cohort.c.synthetic.is_(True), 1), else_=0)),
            func.count(totals.c.pct), func.sum(case((totals.c.pct < threshold, 1), else_=0)),
        ).select_from(cohort.outerjoin(totals, cohort.c.id == totals.c.sid))).one()
    if size < 10 or synthetic != size or recorded < 10:
        return None
    return {"size": size, "recorded": recorded, "low": low, "threshold": threshold, "section": me.section,
            "semester": me.current_semester}
