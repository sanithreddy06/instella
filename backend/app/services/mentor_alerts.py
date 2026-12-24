"""Mentor-raised alerts: a mentor sees which mentee is low in which subject and sends them an alert.

The alert is an ordinary ``RiskAlert`` (so it appears in every alert list, counts, the student's Support & alerts
page and the assistant), marked ``is_system_generated = False`` and tied to the mentor who raised it. It uses a
per-university rule "Raised by your mentor" that is created the first time it is needed. The student gets a bell
notification that links to their alerts.

Reads go through the normal permission scope: a mentor only ever sees and alerts their own mentees.
"""
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.models.academic import Subject, SubjectAttendance
from app.models.intervention import Notification
from app.models.platform import University
from app.models.profile import Mentor, Student
from app.models.risk import RiskAlert, RiskAlertHistory, RiskRule
from app.models.user import User
from app.repositories.audit_repo import AuditRepository

RULE_CODE = "MENTOR_RAISED"
OPEN = ("RESOLVED", "CLOSED")


def _rules(db: Session, university_id: int) -> Dict[str, float]:
    uni = db.query(University).filter(University.id == university_id).first()
    s = (uni.academic_structure or {}) if uni else {}
    return {"target": float(s.get("minimum_attendance_percent", 75)), "floor": float(s.get("condonation_floor_percent", 65))}


def _name(db: Session, user_id: int) -> str:
    import re
    return re.sub(r"\s*\[.*?\]", "", db.query(User.full_name).filter(User.id == user_id).scalar() or "").strip()


def attendance_watch(db: Session) -> Dict[str, Any]:
    """Every (student, subject) below the attendance rule among the students the caller can see."""
    students = {s.id: s for s in db.query(Student).all()}
    if not students:
        return {"target": 75, "items": []}
    rules = _rules(db, next(iter(students.values())).university_id)
    rows = (db.query(SubjectAttendance, Subject.name, Subject.code)
            .join(Subject, Subject.id == SubjectAttendance.subject_id)
            .filter(SubjectAttendance.student_id.in_(list(students))).all())
    latest: Dict[int, int] = {}
    for rec, _, _ in rows:
        latest[rec.student_id] = max(latest.get(rec.student_id, 0), rec.semester_id)
    open_alerts = (db.query(RiskAlert).filter(RiskAlert.student_id.in_(list(students)),
                                              RiskAlert.status.notin_(OPEN), RiskAlert.subject_id.isnot(None)).all())
    by_key: Dict[tuple, RiskAlert] = {}
    for a in open_alerts:  # prefer an alert the mentor raised, then the most severe
        k = (a.student_id, a.subject_id)
        if k not in by_key or (not a.is_system_generated and by_key[k].is_system_generated):
            by_key[k] = a
    items = []
    for rec, subj, code in rows:
        if rec.semester_id != latest.get(rec.student_id) or not rec.total_classes:
            continue
        pct = round(100 * rec.attended_classes / rec.total_classes, 1)
        if pct >= rules["target"]:
            continue
        st = students[rec.student_id]
        a = by_key.get((rec.student_id, rec.subject_id))
        items.append({
            "student_id": st.id, "name": _name(db, st.user_id), "usn": st.usn, "semester": st.current_semester,
            "subject_id": rec.subject_id, "subject": subj, "code": code,
            "attended": rec.attended_classes, "held": rec.total_classes, "percent": pct,
            "severity": "CRITICAL" if pct < rules["floor"] else "HIGH",
            "alert": {"id": a.id, "status": a.status, "by_mentor": not a.is_system_generated} if a else None,
        })
    items.sort(key=lambda x: x["percent"])
    return {"target": rules["target"], "floor": rules["floor"], "items": items}


def _mentor_rule(db: Session, university_id: int, user_id: int) -> RiskRule:
    rule = db.query(RiskRule).filter(RiskRule.code == RULE_CODE).first()
    if rule:
        return rule
    rule = RiskRule(name="Raised by your mentor", code=RULE_CODE, category="ATTENDANCE", severity="HIGH",
                    indicator_type="attendance_percentage", operator="<", threshold_value=75.0,
                    description="Alerts a mentor sends personally after reviewing a student's attendance.",
                    suggested_action="Meet your mentor this week and agree an attendance plan.",
                    is_active=True, created_by_id=user_id, university_id=university_id)
    db.add(rule)
    db.flush()
    return rule


def raise_alert(db: Session, user: User, student_id: int, subject_id: Optional[int], message: str,
                severity: Optional[str]) -> RiskAlert:
    student = db.query(Student).filter(Student.id == student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    rules = _rules(db, student.university_id)
    observed, observed_display, threshold_display, period, subj = 0.0, None, f"below {rules['target']:.0f}%", None, None
    if subject_id:
        subj = db.query(Subject).filter(Subject.id == subject_id).first()
        rec = (db.query(SubjectAttendance).filter(SubjectAttendance.student_id == student.id,
                                                  SubjectAttendance.subject_id == subject_id)
               .order_by(SubjectAttendance.semester_id.desc()).first())
        if not subj or not rec:
            raise HTTPException(status_code=422, detail="No attendance is recorded for that subject.")
        observed = round(100 * rec.attended_classes / rec.total_classes, 1) if rec.total_classes else 0.0
        observed_display = f"{observed}% ({rec.attended_classes}/{rec.total_classes} classes)"
        period = f"Semester {student.current_semester}"
        dup = db.query(RiskAlert).join(RiskRule, RiskRule.id == RiskAlert.rule_id).filter(
            RiskAlert.student_id == student.id, RiskAlert.subject_id == subject_id, RiskRule.code == RULE_CODE,
            RiskAlert.status.notin_(OPEN)).first()
        if dup:
            raise HTTPException(status_code=409, detail="You already sent an alert for this subject. It is still open.")
    sev = (severity or ("CRITICAL" if subject_id and observed < rules["floor"] else "HIGH")).upper()
    if sev not in ("MODERATE", "HIGH", "CRITICAL"):
        raise HTTPException(status_code=422, detail="Severity must be moderate, high or critical.")
    mentor = db.query(Mentor).filter(Mentor.user_id == user.id).first()
    rule = _mentor_rule(db, student.university_id, user.id)
    me = _name(db, user.id)
    alert = RiskAlert(
        student_id=student.id, rule_id=rule.id, severity=sev, status="FLAGGED",
        observed_value=observed, observed_display=observed_display, threshold_value=rules["target"],
        threshold_display=threshold_display, academic_period=period, subject_id=subject_id,
        detected_date=utcnow(), is_system_generated=False, ai_explanation=message.strip(),
        suggested_action=f"Reply to {me} and meet this week to agree an attendance plan.",
        assigned_mentor_id=mentor.id if mentor else None, university_id=student.university_id,
    )
    db.add(alert)
    db.flush()
    db.add(RiskAlertHistory(alert_id=alert.id, action="CREATED", old_status=None, new_status="FLAGGED",
                            performed_by_id=user.id, notes=f"Raised by {me}."))
    db.add(Notification(
        user_id=student.user_id, university_id=student.university_id,
        title=f"{me} sent you an attendance alert" + (f" for {subj.name}" if subj else ""),
        message=message.strip()[:900], notification_type="RISK_ALERT",
        severity="CRITICAL" if sev == "CRITICAL" else "WARNING",
        reference_id=alert.id, reference_type="risk_alert", action_url="/app/support"))
    AuditRepository(db).log(action="MENTOR_ALERT_RAISED", user_id=user.id, resource_type="risk_alert",
                            resource_id=str(alert.id), university_id=student.university_id,
                            details={"student_id": student.id, "subject_id": subject_id, "severity": sev}, commit=False)
    db.commit()
    db.refresh(alert)
    return alert
