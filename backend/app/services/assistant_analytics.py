"""Deterministic, read-only analytics over the authenticated request's student scope."""
import re
from collections import defaultdict
from datetime import timezone
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy.orm import selectinload

from app.core.clock import utcnow
from app.core.tenancy import get_scope
from app.models.academic import StudentAssessment, SubjectAttendance, SubjectResult
from app.models.intervention import Intervention
from app.models.platform import University
from app.models.profile import Student
from app.models.risk import RiskAlert, RiskRule
from app.services.risk_service import ACTIVE_ALERT_STATUSES, RiskService

DOCUMENT = re.compile(r"\b(polic(?:y|ies)|regulations?|procedures?|handbooks?|guidelines?|rules?)\b")
ANALYTICAL = re.compile(
    r"\b(rank|ranking|compar\w*|prioriti[sz]\w*|urgenc\w*|urgent|attention|contact|declin\w*|improv\w*|poor|low|below|"
    r"multiple|unresolved|trends?|at risk|problems?|issues?|summari[sz]\w*)\b"
)
LIVE_TOPIC = re.compile(r"\b(students?|mentees|who|attendance|cgpa|sgpa|academic\w*|department|performance|placement|applicants?|readiness)\b")
SEVERITY_POINTS = {"CRITICAL": 3, "HIGH": 2, "MODERATE": 1}
METHOD = (
    "Review heuristic v1: start at 1, add at most 3 points per distinct triggered institutional indicator "
    "(critical 3, high 2, moderate 1). Existing open alerts use the same indicator channel, without double counting. "
    "Add 1 for multiple unresolved alerts, 1 for an open intervention and 1 if its oldest creation date is at least "
    "14 days ago. Cap at 10. Urgent 8–10, high 6–7, moderate 3–5, low 1–2. "
    "The intervention-age threshold is a disclosed review heuristic, not an institutional rule. "
    "A critical indicator or open critical alert sets a minimum of 8, recorded as a separate contribution. "
    "Scores require two recorded academic signal families or a triggered institutional rule/open alert/intervention. "
    "This is not a validated prediction; an authorized person decides what support to offer."
)


def classify(question):
    text = question.lower().replace('’', "'")
    if DOCUMENT.search(text) and not re.search(r'\b(students?|mentees|who|my|records?|problems?|issues?)\b', text):
        return None
    if not ANALYTICAL.search(text) or not LIVE_TOPIC.search(text):
        return None
    if re.search(r"\b(placement|applicants?|readiness)\b", text):
        operation = "placement"
    elif re.search(r"\b(improv\w*|better)\b", text):
        operation = "improved"
    elif re.search(r"\b(declin\w*|dropp\w*|worse)\b", text):
        operation = "declining"
    elif "attendance" in text and re.search(r"\b(poor|low|below)\b", text):
        operation = "attendance"
    elif "alert" in text and re.search(r"\b(multiple|unresolved)\b", text):
        operation = "alerts"
    elif re.search(r"\b(compar\w*)\b", text):
        operation = "compare"
    elif "department" in text and re.search(r"\b(problems?|issues?|summari[sz]\w*)\b", text):
        operation = "department"
    elif "at risk" in text:
        operation = "risk"
    else:
        operation = "priority"
    return {"operation": operation, "mixed": bool(DOCUMENT.search(text))}


def timestamp(value):
    return value.replace(tzinfo=timezone.utc).isoformat() if value else None


def trend(terms):
    ordered = sorted(terms, key=lambda item: item.semester_number)
    if len(ordered) < 2:
        return None
    previous, latest = ordered[-2:]
    if latest.semester_number != previous.semester_number + 1:
        return None
    return round(latest.sgpa - previous.sgpa, 2)


def score_student(student, rules, alerts, cases, now):
    """Project valid evidence before reusing risk observers, without modifying ORM records."""
    alerts = sorted(alerts, key=lambda alert: -SEVERITY_POINTS.get(alert.severity, 0))
    attendance = [row for row in student.attendance_records
                  if row.semester and row.semester.semester_number == student.current_semester
                  and row.total_classes > 0 and 0 <= row.attended_classes <= row.total_classes]
    terms = [row for row in student.semester_records
             if row.semester_number <= student.current_semester and 0 < row.sgpa <= 10]
    # Conflicting duplicate term snapshots cannot establish a trend.
    unique_terms = len({row.semester_number for row in terms}) == len(terms)
    change = trend(terms) if unique_terms else None
    marks = [row for row in student.assessments if row.semester and row.semester.semester_number == student.current_semester
             and row.assessment_date and row.assessment_date <= now.date()
             and row.max_marks > 0 and 0 <= row.marks_obtained <= row.max_marks]
    results = [row for row in student.subject_results if row.semester and row.semester.semester_number <= student.current_semester]
    pct = round(100 * sum(row.attended_classes for row in attendance) / sum(row.total_classes for row in attendance), 2) if attendance else None
    previous_attendance = [row for row in student.attendance_records
                           if row.semester and row.semester.semester_number == student.current_semester - 1
                           and row.total_classes > 0 and 0 <= row.attended_classes <= row.total_classes]
    previous_pct = (100 * sum(row.attended_classes for row in previous_attendance)
                    / sum(row.total_classes for row in previous_attendance)) if previous_attendance else None
    attendance_change = round(pct - previous_pct, 2) if pct is not None and previous_pct is not None else None
    cgpa = student.cgpa if student.cgpa is not None and 0 < student.cgpa <= 10 else None
    latest = max(terms, key=lambda row: row.semester_number) if terms else None
    backlogs = max(latest.backlogs_count if latest else 0, len({row.subject_id for row in results if row.is_backlog})) if latest or results else None
    available = {
        "attendance_percentage": pct is not None, "assessment_percentage": bool(marks),
        "sgpa_drop": change is not None, "backlog_count": backlogs is not None,
        "composite": pct is not None and bool(marks),
    }
    projection = SimpleNamespace(
        id=student.id, status=student.status, user=student.user, roll_number=student.roll_number,
        current_semester=student.current_semester, attendance_records=attendance,
        attendance_percentage=pct, assessments=marks,
        semester_records=sorted(terms, key=lambda item: item.semester_number)[-2:] if change is not None else terms[-1:],
        subject_results=results,
    )
    selected = [rule for rule in rules if available.get(rule.indicator_type, False)]
    matches = RiskService.preview_rule_matches(projection, selected) if selected else []
    channels = {}
    evidence = []
    for match in matches:
        indicator = match['indicator']
        if indicator == 'composite' and any(row['indicator'] in {'attendance_percentage', 'assessment_percentage'} for row in matches):
            continue
        points = SEVERITY_POINTS.get(match['severity'], 0)
        channels[indicator] = max(channels.get(indicator, 0), points)
        evidence.append({"factor": indicator, "detail": f"{match['code']}: {match['observed']} ({match['operator']} {match['threshold']})",
                         "points": points, "source": "configured_rule"})
    for alert in alerts:
        indicator = alert.rule.indicator_type if alert.rule else 'open_alert'
        points = SEVERITY_POINTS.get(alert.severity, 0)
        channels[indicator] = max(channels.get(indicator, 0), points)
        evidence.append({"factor": indicator, "detail": f"Open {alert.severity.lower()} alert: {alert.rule.name if alert.rule else 'rule unavailable'}",
                         "points": points, "source": "existing_alert"})
    contributions = [{"factor": key, "points": value} for key, value in sorted(channels.items())]
    if len(alerts) >= 2:
        contributions.append({"factor": "multiple_open_alerts", "points": 1})
    if cases:
        contributions.append({"factor": "open_intervention", "points": 1})
        dated = [case.created_at for case in cases if case.created_at and case.created_at <= now]
        age = (now - min(dated)).days if dated else None
        if age is not None and age >= 14:
            contributions.append({"factor": "intervention_age_14_days", "points": 1})
        evidence.append({"factor": "open_intervention", "detail": f"{len(cases)} open interventions; oldest age {age} days" if age is not None
                         else f"{len(cases)} open interventions; creation date unavailable", "points": 1, "source": "intervention"})
    sufficient = sum((pct is not None, cgpa is not None, bool(terms), bool(marks), bool(results))) >= 2 or bool(matches or alerts or cases)
    subtotal = 1 + sum(row['points'] for row in contributions)
    critical = any(match['severity'] == 'CRITICAL' for match in matches) or any(alert.severity == 'CRITICAL' for alert in alerts)
    if critical and sufficient and subtotal < 8:
        contributions.append({'factor': 'critical_review_floor', 'points': 8 - subtotal})
    score = min(10, 1 + sum(row['points'] for row in contributions)) if sufficient else None
    category = 'insufficient' if score is None else 'urgent' if score >= 8 else 'high' if score >= 6 else 'moderate' if score >= 3 else 'low'
    limitations = ["CGPA is a current snapshot; no historical CGPA series is stored.",
                   "Subject counts are cumulative; any attendance change compares adjacent terms, not a dated within-term trend.",
                   "Backlog flags may include historical subject results; the latest semester count is also considered."]
    if pct is None:
        limitations.append('No usable current-term attendance counts; the default stored percentage was not substituted.')
    if not marks:
        limitations.append('No usable dated current-term assessment records were available.')
    if change is None:
        limitations.append('Two unambiguous adjacent SGPA records are unavailable.')
    if not sufficient:
        limitations.append('Insufficient recorded academic evidence for a priority score.')
    updates = [row.updated_at for row in [student, *attendance, *terms, *marks, *results, *alerts, *cases] if row.updated_at]
    recommendation = ('Review the recorded evidence and agree a human-reviewed support plan.' if contributions
                      else 'Continue routine check-ins; no configured trigger was observed in the available data.')
    if score is None:
        recommendation = 'Confirm attendance and academic records before assigning a priority.'
    elif alerts:
        recommendation = alerts[0].suggested_action or recommendation
    return {"student_id": student.id, "name": student.user.full_name, "identifier": student.usn or student.roll_number,
            "department_id": student.department_id, "semester": student.current_semester, "score": score, "category": category,
            "indicators": {"attendance": pct, "attendance_change": attendance_change, "cgpa": cgpa, "sgpa_change": change, "backlogs": backlogs,
                           "open_alerts": len(alerts), "open_interventions": len(cases)},
            "evidence": evidence, "contributions": contributions, "recommendation": recommendation,
            "limitations": limitations, "last_updated": timestamp(max(updates)) if updates else None}


class AssistantAnalytics:
    def __init__(self, db, user):
        self.db, self.user = db, user

    def answer(self, question, intent, department_id=None, student_ids=None):
        user = self.user
        if intent['operation'] == 'placement' and user.role in {'admin', 'faculty', 'mentor', 'placement_officer', 'student'}:
            return {"summary": ("Placement comparisons require one shared target career role. "
                                "Select a role in placement readiness or Career before comparing students."),
                    "operation": "placement", "items": [],
                    "methodology": "Existing placement readiness depends on role requirements, proficiency and verified evidence.",
                    "limitations": ["No academic attention score or student risk details were queried."]}
        if user.role not in {'admin', 'faculty', 'mentor', 'student'}:
            return {"summary": "Academic attention analytics are unavailable for this role. Use your existing authorized placement or platform workflows.",
                    "items": [], "methodology": METHOD, "limitations": ["No student academic data was queried."], "operation": intent['operation']}
        scope = get_scope(self.db)
        if (not scope or scope.bypass or scope.platform or scope.tenant_id != user.university_id
                or scope.user_id != user.id or scope.role != user.role or not user.is_active):
            raise HTTPException(status_code=403, detail='An authenticated student-data scope is required.')
        university = self.db.query(University).filter(University.id == user.university_id).one()
        modules = university.enabled_modules or []
        if 'student_intelligence' not in modules:
            return {"summary": "Live academic analytics are disabled in this workspace.", "items": [], "methodology": METHOD,
                    "limitations": [], "operation": intent['operation']}
        query = self.db.query(Student).filter(Student.university_id == user.university_id, Student.status == 'Active')
        if user.role == 'student':
            query = query.filter(Student.user_id == user.id)
        if department_id is not None:
            query = query.filter(Student.department_id == department_id)
        if student_ids is not None:
            query = query.filter(Student.id.in_(student_ids))
        students = query.options(
            selectinload(Student.user), selectinload(Student.attendance_records).selectinload(SubjectAttendance.semester),
            selectinload(Student.semester_records), selectinload(Student.assessments).selectinload(StudentAssessment.semester),
            selectinload(Student.assessments).selectinload(StudentAssessment.subject),
            selectinload(Student.subject_results).selectinload(SubjectResult.subject),
            selectinload(Student.subject_results).selectinload(SubjectResult.semester),
        ).order_by(Student.id).all()
        named = []
        tokens = set(re.findall(r"[a-z0-9]+", question.lower()))
        for student in students:
            parts = re.sub(r"\s*\[.*?\]", "", student.user.full_name).lower().split()
            if ((student.usn and student.usn.lower() in tokens)
                    or (len(parts) >= 2 and parts[0] in tokens and parts[-1] in tokens)):
                named.append(student)
        if named:
            students = named
        ids = [student.id for student in students]
        risk_enabled = 'risk_identification' in modules
        rules = self.db.query(RiskRule).filter(RiskRule.is_active.is_(True)).order_by(RiskRule.id).all() if risk_enabled else []
        alerts = defaultdict(list)
        cases = defaultdict(list)
        if risk_enabled:
            for alert in self.db.query(RiskAlert).filter(RiskAlert.student_id.in_(ids), RiskAlert.status.in_(ACTIVE_ALERT_STATUSES)).options(
                selectinload(RiskAlert.rule),
            ).order_by(RiskAlert.id).all():
                alerts[alert.student_id].append(alert)
        if 'interventions' in modules and user.role != 'student':
            for case in self.db.query(Intervention).filter(Intervention.student_id.in_(ids), Intervention.status.in_(
                ['OPEN', 'ASSIGNED', 'IN_PROGRESS'],
            )).order_by(Intervention.id).all():
                cases[case.student_id].append(case)
        now = utcnow()
        rows = [score_student(student, rules, alerts[student.id], cases[student.id], now) for student in students]
        operation = intent['operation']
        try:
            threshold = float((university.academic_structure or {}).get('minimum_attendance_percent'))
            if not 0 <= threshold <= 100:
                threshold = None
        except (TypeError, ValueError):
            threshold = None
        if threshold is None:
            thresholds = [rule.threshold_value for rule in rules if rule.indicator_type == 'attendance_percentage'
                          and rule.operator in {'<', '<='} and 0 <= rule.threshold_value <= 100]
            threshold = max(thresholds) if thresholds else None
        for row in rows:
            pct = row['indicators']['attendance']
            row['indicators']['attendance_flag'] = bool(
                (pct is not None and threshold is not None and pct < threshold)
                or any(item['factor'] == 'attendance_percentage' and item['source'] == 'configured_rule' for item in row['evidence'])
            )
        if operation == 'attendance':
            rows = [row for row in rows if row['indicators']['attendance_flag']]
        elif operation in {'declining', 'improved'}:
            rows = [row for row in rows if row['indicators']['sgpa_change'] is not None
                    and (row['indicators']['sgpa_change'] < 0 if operation == 'declining' else row['indicators']['sgpa_change'] > 0)]
        elif operation == 'alerts':
            rows = [row for row in rows if row['indicators']['open_alerts'] >= 2]
        elif operation == 'risk':
            rows = [row for row in rows if any(item['source'] in {'configured_rule', 'existing_alert'} for item in row['evidence'])]
        counts = {
            'attendance_requiring_review': sum(row['indicators']['attendance_flag'] for row in rows),
            'declining_sgpa': sum(row['indicators']['sgpa_change'] is not None and row['indicators']['sgpa_change'] < 0 for row in rows),
            'multiple_open_alerts': sum(row['indicators']['open_alerts'] >= 2 for row in rows),
            'unscored': sum(row['score'] is None for row in rows),
        }
        for row in rows:
            row['profile_path'] = '/app/academics' if user.role == 'student' else f"/app/students/{row['student_id']}"
        rows.sort(key=lambda row: (row['score'] is None, -(row['score'] or 0), row['student_id']))
        total = len(rows)
        limitations = ['Only active students visible to the authenticated user are included. Missing data never means low risk.',
                       'No student records were sent to an external provider.',
                       'Stored alerts may outlast their original trigger; this read does not resolve or change them.']
        if operation == 'attendance' and threshold is None:
            limitations.append('No institutional attendance threshold is configured; no below-threshold classification was made.')
        if operation == 'attendance' and re.search(r'\b(?:below|under|above)\s+-?\d', question.lower()):
            limitations.append(f'A numeric threshold in the question was not applied; the institutional attendance threshold is {threshold}.')
        if user.role == 'student':
            limitations.append('This analysis includes only your own student record.')
        if not risk_enabled:
            limitations.append('Risk module is disabled; rules and private alerts were not queried.')
        summary = f"{total} authorized students matched across {len(students)} reviewed; showing up to 10."
        if operation in {'declining', 'improved'}:
            summary += ' CGPA history is unavailable; changes use adjacent SGPA records.'
        if 'department' in question.lower() and department_id is None:
            limitations.append('No primary or named department was resolved; these are the authorized cohort results.')
        return {"operation": operation, "summary": summary,
                "items": rows[:10], "matched_count": total, "reviewed_count": len(students), "counts": counts,
                "attention_count": sum(row["score"] is None or row["score"] > 1 for row in rows),
                "open_case_students_count": len(cases),
                "generated_at": timestamp(now), "attendance_threshold": threshold, "methodology": METHOD, "limitations": limitations}
