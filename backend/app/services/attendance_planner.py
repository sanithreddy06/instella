"""Attendance Recovery Planner: how many classes a student must attend, per subject, to get back above the rule.

Works from the recorded classes held and attended in each subject this semester, the university's own attendance
rule (``academic_structure.minimum_attendance_percent``, default 75) and the condonation floor
(``condonation_floor_percent``, default 65). Classes still to come are not recorded, so the caller says how many are
left; the default is 15 per subject (about five weeks).

Every read goes through the normal permission scope, so a mentor gets plans only for their mentees and a student
only for themselves.
"""
import math
import re
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.models.academic import Semester, Subject, SubjectAttendance
from app.models.platform import University
from app.models.profile import Student
from app.models.user import User


def _pct(a: float, h: float) -> float:
    return round(100.0 * a / h, 1) if h else 0.0


def plan(db: Session, student_id: int, remaining: int = 15) -> Optional[Dict[str, Any]]:
    student = db.query(Student).filter(Student.id == student_id).first()
    if not student:
        return None  # not visible to this caller
    remaining = max(1, min(int(remaining or 15), 60))
    uni = db.query(University).filter(University.id == student.university_id).first()
    rules = (uni.academic_structure or {}) if uni else {}
    target = float(rules.get("minimum_attendance_percent", 75))
    floor = float(rules.get("condonation_floor_percent", 65))

    rows = (db.query(SubjectAttendance, Subject.name, Subject.code)
            .join(Subject, Subject.id == SubjectAttendance.subject_id)
            .join(Semester, Semester.id == SubjectAttendance.semester_id)
            .filter(SubjectAttendance.student_id == student.id,
                    Semester.semester_number == student.current_semester,
                    SubjectAttendance.total_classes > 0,
                    SubjectAttendance.attended_classes >= 0,
                    SubjectAttendance.attended_classes <= SubjectAttendance.total_classes).all())
    if rows:
        # Prefer the registered current term; do not silently fall back to a previous semester.
        latest = max(row[0].semester_id for row in rows)
        rows = [row for row in rows if row[0].semester_id == latest]

    subjects = []
    for rec, name, code in rows:
        a, h, r = rec.attended_classes, rec.total_classes, remaining
        total = h + r
        need = max(0, math.ceil(target / 100 * total - a))          # classes to attend out of the next r
        need_floor = max(0, math.ceil(floor / 100 * total - a))
        best = _pct(a + r, total)                                    # if they attend every remaining class
        if _pct(a, h) >= target and need <= r:
            # Above the rule now: say how many of the coming classes can be missed and still stay above it.
            can_miss = r - need
            status, msg = "safe", (f"On track. Attend at least {need} of the next {r} to stay above {target:.0f}% "
                                   f"(you can miss up to {can_miss})." if need else
                                   f"On track. You stay above {target:.0f}% even if you miss all {r} upcoming classes.")
        elif need <= r:
            can_miss = r - need
            status, msg = "recoverable", f"Attend at least {need} of the next {r} classes to get back to {target:.0f}%."
        elif need_floor <= r:
            can_miss = 0
            status, msg = "condonation", (f"{target:.0f}% is out of reach this semester. Attending all {r} classes gets "
                                          f"you to {best:.0f}%, inside the condonation band, so apply for condonation.")
        else:
            can_miss = 0
            status, msg = "critical", (f"Even attending every class only reaches {best:.0f}%, below the {floor:.0f}% "
                                       "condonation floor. Talk to your mentor and HOD now.")
        subjects.append({
            "subject": name, "code": code, "attended": a, "held": h, "current": _pct(a, h), "remaining": r,
            "need": min(need, r), "need_raw": need, "can_miss": can_miss,
            "best_possible": best, "status": status, "message": msg,
        })

    order = {"critical": 0, "condonation": 1, "recoverable": 2, "safe": 3}
    subjects.sort(key=lambda s: (order[s["status"]], s["current"]))
    att, held = sum(s["attended"] for s in subjects), sum(s["held"] for s in subjects)
    to_fix = [s for s in subjects if s["status"] != "safe"]
    name = re.sub(r"\s*\[.*?\]", "", db.query(User.full_name).filter(User.id == student.user_id).scalar() or "").strip()
    if not subjects:
        summary = "No attendance has been recorded for this semester yet."
    elif not to_fix:
        summary = f"Every subject is above {target:.0f}%. Keep it up."
    else:
        worst = to_fix[0]
        reach = [s for s in to_fix if s["status"] == "recoverable"]
        summary = (f"{len(to_fix)} of {len(subjects)} subjects are below {target:.0f}%. "
                   + (f"Attend at least {sum(s['need'] for s in reach)} of the next {remaining * len(reach)} classes across "
                      f"{len(reach)} subject{'s' if len(reach) != 1 else ''} to recover. " if reach else "")
                   + f"Start with {worst['subject']}: {worst['message'][0].lower() + worst['message'][1:]}")
    return {
        "student_id": student.id, "name": name,
        "usn": student.usn, "target": target, "floor": floor, "remaining": remaining,
        "overall_current": _pct(att, held), "subjects": subjects, "summary": summary,
        "below": len(to_fix),
    }


def own_student_id(db: Session, user: User) -> Optional[int]:
    return db.query(Student.id).filter(Student.user_id == user.id).scalar()


def as_markdown(p: Dict[str, Any], include_safe: bool = False) -> str:
    """Compact text for Instella Assistant and meeting prep."""
    lines = [p["summary"]]
    for s in p["subjects"]:
        if s["status"] == "safe" and not include_safe:
            continue
        lines.append(f"- **{s['subject']}**: {s['current']:.0f}% now ({s['attended']}/{s['held']}). {s['message']}")
    if len(lines) == 1 and p["subjects"]:
        lines.append(f"Overall attendance is {p['overall_current']:.0f}%.")
    lines.append(f"\n_Assumes {p['remaining']} classes left in each subject. Try other numbers in the Attendance planner._")
    return "\n".join(lines)
