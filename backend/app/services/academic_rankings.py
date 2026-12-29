"""Scoped academic comparisons. Conversation turns can supply filters, never authority."""

import re
from datetime import date
from statistics import mean
from types import SimpleNamespace

from sqlalchemy.orm import selectinload

from app.core.tenancy import get_scope
from app.models.academic import StudentAssessment, Subject, SubjectAttendance, SubjectResult
from app.models.profile import Student
from app.services.academic_phrasing import COMPARISONS, condition, normalize
from app.services.assistant_analytics import DOCUMENT

LABELS = {
    "backlogs": "Recorded backlogs",
    "cgpa": "Current CGPA",
    "sgpa": "SGPA",
    "marks": "Mean subject marks / 100",
    "internal": "Mean internal assessment %",
    "attendance": "Attendance % by class count",
    "improved": "SGPA increase",
    "declining": "SGPA decline",
    "consistent": "Stable SGPA",
}
TRENDS = {"improved", "declining", "consistent"}
EXCLUDE = re.compile(
    r"\b(?:placement|readiness|urgent|urgency|risk|alerts?|interventions?|contact|documents?|circulars?|scholarships?)\b"
)
ORDER = re.compile(
    r"\b(?:top|bottom|toppers?|highest|lowest|best|worst|leaderboard|rank(?:ing|ings)?|performing well|academically weak|"
    r"falling behind|academic support|improved|declining|consistent(?:ly)?|excel\w*)\b"
)
GROUP = re.compile(r"\b(?:who|students?|mentees?|class|cohort|leaderboard|toppers?)\b")
LIMIT = re.compile(r"\b(?:top|bottom|first|last)\s+(\d+)\b")
FOLLOW = re.compile(r"^(?:and |what about |how about |only |in |for |section |sem(?:ester)? |subject |department )")
METRICS = {
    "improved": r"improv(?:ed|ement|ing)|gained",
    "declining": r"declin\w*|dropp\w*|worsened",
    "consistent": r"consistent\w*|stable",
    "internal": r"internal\w*|ia\d*",
    "attendance": r"attendance",
    "sgpa": "sgpa",
    "cgpa": "cgpa",
    "marks": r"marks?|scores?|grades?",
}


SLOW_CUTOFF = 6.0
ADVANCED_CUTOFF = 8.5


def learner_group(text):
    if not re.search(r"\b(?:slow|advanced)[\s-]+(?:learners?|learning\s+(?:students?|mentees?))\b", text):
        return None
    if re.search(r"\bslow\b", text) and re.search(r"\badvanced\b", text):
        return "both"
    return "slow" if "slow" in text else "advanced"


def operation(q, allow_model=False):
    q = normalize(q)
    if DOCUMENT.search(q) or EXCLUDE.search(q):
        return None
    cohort = GROUP.search(q) or re.search(r"\b(?:list|roster|everyone|anyone|those|people|learners?)\b", q)
    short_filter = re.match(r"^(?:show (?:me )?)?(?:cgpa|sgpa|attendance|backlogs|marks)\b", q)
    if (cohort or short_filter or FOLLOW.match(q)) and not re.search(r"\bmy (?:backlogs|attendance|cgpa|sgpa|marks)\b", q):
        predicate = condition(q)
        if predicate:
            if predicate == "clarify" or learner_group(q) or re.search(r"\b(?:active|pending|uncleared) backlogs", q):
                return "clarify_filter"
            return predicate[0]
        if "backlogs" in q and ORDER.search(q):
            return "backlogs"
    if learner_group(q):
        return "cgpa"
    group = GROUP.search(q)
    explicit = next((key for key, pattern in METRICS.items() if re.search(rf"\b(?:{pattern})\b", q)), None)
    if re.fullmatch(r"who (?:is|was) (?:the )?(?:best|worst|first)[?.!]*", q):
        return "clarify"
    if "compare" in q and "my " not in q and ("subjects" in q or len(re.findall(r"\b[a-z]{2,}\d{3,}\b", q)) == 2):
        return explicit or "marks"
    if (
        not explicit
        and not re.search(
            r"\b(?:students?|mentees?|class|cohort|leaderboard|toppers?|performance|performing|academically|falling behind)\b",
            q,
        )
        and not re.match(
            r"^(?:show (?:me )?)?(?:the )?(?:top|bottom) \d+(?:[.!?]*$| (?:in|for|from|section|semester) )", q
        )
    ):
        return None
    if (
        not group
        and not LIMIT.search(q)
        and not (explicit and re.search(r"\b(?:rank\w*|top|bottom|highest|lowest)\b", q))
    ):
        return None
    if not group and re.search(r"\b(?:my|which subject|what subject)\b", q):
        return None
    if re.search(r"\bmy (?:own |best |highest |lowest )?(?:subjects?|marks|grades|scores|attendance|sgpa|cgpa)\b", q):
        return None
    if ORDER.search(q) or re.search(r"compare (?:academic |the )?students?[’']? (?:academic )?performance", q):
        return explicit or "cgpa"
    if group and explicit in TRENDS and "performance" in q:
        return explicit
    if (
        allow_model
        and group
        and re.search(r"\b(?:shine|shining|standout|outperform\w*|lagging|thriving|struggling academically)\b", q)
    ):
        from app.services.student_intent import ranking_choice

        return ranking_choice(q) or "clarify"
    return None


def matches(q, records):
    return [
        r for r in records if any(v and re.search(rf"(?<!\w){re.escape(v.lower())}(?!\w)", q) for v in (r.code, r.name))
    ]


def ranking_context(history):
    """Trace only contiguous ranking turns, without consulting the model or roster."""
    for turn in reversed((history or [])[-12:]):
        if turn.get("role") != "user":
            continue
        text = turn.get("content", "").lower().strip()
        if operation(text):
            return True
        if not FOLLOW.match(text) or DOCUMENT.search(text) or EXCLUDE.search(text):
            break
    return False


def parse(assistant, q, history):
    if DOCUMENT.search(q) or EXCLUDE.search(q):
        return None
    current = operation(q, assistant.role in {"admin", "mentor", "faculty"} and "ai_assistant" in assistant.modules())
    if not current and (not FOLLOW.match(q) or not history):
        return None
    turns = [normalize(t["content"]) for t in (history or []) if t["role"] == "user"][-5:] + [q]
    state = {}
    subjects_catalog = assistant.db.query(Subject.id, Subject.name, Subject.code).all()
    departments = [SimpleNamespace(**d) for d in assistant.depts().values()]
    for position, text in enumerate(turns):
        op = current if position == len(turns) - 1 else operation(text)
        if not op and (not state or not FOLLOW.match(text) or DOCUMENT.search(text) or EXCLUDE.search(text)):
            state = {}
            continue
        if state.get("learners") and re.fullmatch(r"(?:and |what about |how about )?(?:advanced|slow)[?.!]*", text):
            text = text.rstrip("?.!") + " learners"
            op = "cgpa"
        if op:
            if op == "clarify_filter":
                state = {"error": (
                    "Please specify one metric and one cutoff. Backlog totals include past semesters. "
                    "For example, list students with at least 5 recorded backlogs."
                )}
                continue
            if state.get("error"):
                state = {}
            state["metric"] = (
                ("cgpa" if op == "low" else op)
                if not (
                    LIMIT.search(text)
                    and not GROUP.search(text)
                    and not re.search(r"cgpa|sgpa|marks|attendance|internal", text)
                )
                else state.get("metric", op)
            )
            state["low"] = op == "low" or bool(re.search(r"\b(bottom|lowest|worst|weak|behind|support)\b", text))
            state["support"] = bool(
                re.search(
                    r"academic support|academically weak|"
                    r"falling behind",
                    text,
                )
            )
            state["explicit_limit"] = False
            state["limit"] = 1 if re.search(r"\bwho (?:is|has|scored|improved)|\btopper\b", text) else 5
            if not (LIMIT.search(text) and not GROUP.search(text) and state.get("predicate", [None])[0] == state["metric"]):
                state.pop("predicate", None)
            predicate = condition(text)
            if isinstance(predicate, tuple) and predicate[0] == op:
                state["predicate"] = predicate
                state["low"] = predicate[1].startswith("<")
                state["metric"] = op
            if not (LIMIT.search(text) and not GROUP.search(text) and state["metric"] == "cgpa" and state.get("learners")):
                state["learners"] = learner_group(text) if op != "backlogs" else None
            if state["learners"]:
                state["metric"] = "cgpa"
                state["low"] = state["learners"] == "slow"
            if op != "internal":
                state.pop("assessment", None)
        if number := re.search(r"\b(?:ia|internal(?: assessment)?)\s*(\d+)\b", text):
            state["assessment"] = number[1]
        if re.search(r"\b(?:top|bottom)\s+\d+\.\d|\bsection [\w-]+ (?:and|or) (?:section )?[a-z]\b", text):
            state["error"] = "Choose one section and a whole number of students."
        if n := LIMIT.search(text):
            state["limit"] = int(n[1])
            state["explicit_limit"] = True
        if (
            not 1 <= state["limit"] <= 100
            or op == "clarify"
            or re.search(r"\b(?:top|bottom)\s+-|\b(?:cgpa and sgpa|sgpa and cgpa)\b", text)
        ):
            state["error"] = "Choose one metric and a list size from 1 to 100."
        depts = matches(text, departments)
        if "my department" in text and assistant.user.department_id:
            state["dept"] = assistant.user.department_id
        elif len(depts) == 1:
            state["dept"] = depts[0].id
        elif depts or "department" in text:
            state["error"] = "Specify one recognized department code."
        sec = re.search(r"\bsection\s+([\w-]+)", text)
        if sec:
            state["section"] = sec[1].upper()
        elif "section" in text:
            state["error"] = "Specify one section."

        sem = re.search(r"\bsem(?:ester)?\s*(\d+)\b|\b(\d+)(?:st|nd|rd|th)?\s+sem(?:ester)?\b", text)
        if sem:
            state["semester"] = int(sem[1] or sem[2])
            if not 1 <= state["semester"] <= 99:
                state["error"] = "Specify a valid semester number."
        elif re.search(r"\bsem(?:ester)?\b", text) and "semester-over-semester" not in text:
            state["error"] = "Specify a semester number."
        subjects = matches(text, subjects_catalog)
        if (
            len(subjects) == 2
            and "compare" in text
            and subjects[0].code.lower() in text
            and subjects[1].code.lower() in text
        ):
            state.pop("subject", None)
            state["pair"] = subjects
        elif len(subjects) == 1:
            state.pop("pair", None)
            state["subject"] = subjects[0]
            if state["metric"] == "cgpa" and "cgpa" not in text:
                state["metric"] = "marks"
        elif subjects or "compare subjects" in text or re.search(r"\bsubject\s+(?!marks)|\b[a-z]{2,}\d{3,}\b", text):
            state["error"] = "Specify one recognized subject code."
        if not op and re.search(r"\b(?:sgpa|cgpa|attendance|marks|internals?)\b", text):
            state.pop("predicate", None)
            state.pop("learners", None)
            state["metric"] = next(k for k, v in METRICS.items() if re.search(rf"\b(?:{v})\b", text))
            if state["metric"] in {"sgpa", "cgpa"} and not subjects:
                state.pop("pair", None)
                state.pop("subject", None)
            continue
        if state["metric"] in TRENDS | {"sgpa", "cgpa", "backlogs"} and not subjects:
            state.pop("pair", None)
            state.pop("subject", None)
        if (
            not op or re.search(r"\b(?:in|from|for)\s+(?!cgpa|sgpa|attendance|marks|internal)\w+[?.!]*$", text)
        ) and not (depts or sec or sem or subjects or "my department" in text):
            state["error"] = "Which department, section, semester or subject do you mean?"
    return state or None


def measure(student, metric, semester=None, subject=None, assessment=None):
    if metric == "backlogs":
        records = [r for r in student.semester_records if semester is None or r.semester_number == semester]
        if not records or len({r.semester_number for r in records}) != len(records):
            return None
        if any(r.backlogs_count is None or r.backlogs_count < 0 for r in records):
            return None
        return sum(r.backlogs_count for r in records), f"Semester {semester}" if semester else "Recorded backlogs"
    if metric == "cgpa":
        if student.cgpa and 0 < student.cgpa <= 10:
            return student.cgpa, f"Current · semester {student.current_semester}"
        return None
    if metric in TRENDS or metric == "sgpa":
        records = {}
        for row in student.semester_records:
            records.setdefault(row.semester_number, []).append(row)
        end = semester if semester is not None else max(records, default=0)
        values = []
        for number in [end - 1, end] if metric in TRENDS else [end]:
            rows = records.get(number, [])
            if (
                len(rows) != 1
                or rows[0].status.lower() not in {"pass", "fail", "backlog"}
                or not 0 < rows[0].sgpa <= 10
            ):
                return None
            values.append(rows[0].sgpa)
        if metric == "sgpa":
            return values[0], f"Semester {end}"
        return round(values[1] - values[0], 2), f"Semesters {end - 1}–{end} · {values[0]} → {values[1]}"
    term = semester if semester is not None else student.current_semester
    relation = {"marks": "subject_results", "internal": "assessments", "attendance": "attendance_records"}[metric]
    rows = [
        r
        for r in getattr(student, relation)
        if r.semester and r.semester.semester_number == term and (not subject or r.subject_id == subject.id)
    ]
    if len({r.semester_id for r in rows}) > 1 or (
        metric != "internal" and len({r.subject_id for r in rows}) != len(rows)
    ):
        return None
    if metric == "attendance":
        rows = [r for r in rows if 0 <= r.attended_classes <= r.total_classes and r.total_classes > 0]
        if rows:
            return 100 * sum(r.attended_classes for r in rows) / sum(
                r.total_classes for r in rows
            ), f"Semester {term} · {len(rows)} subjects"
        return None
    if metric == "internal":
        values = [
            100 * r.marks_obtained / r.max_marks
            for r in rows
            if r.max_marks > 0
            and r.assessment_date
            and r.assessment_date <= date.today()
            and (
                not assessment
                or re.search(rf"\b(?:ia|internal(?: assessment)?)\s*{assessment}\b", r.assessment_type, re.I)
            )
            and 0 <= r.marks_obtained <= r.max_marks
            and re.search(r"\b(?:internal|ia\d*)\b", r.assessment_type, re.I)
        ]
    else:
        values = [r.total_marks for r in rows if 0 <= r.total_marks <= 100]
    if values:
        return mean(values), f"Semester {term} · {len(values)} record{'s' if len(values) != 1 else ''}"
    return None


def answer(assistant, q, history):
    q = normalize(q)
    db, user = assistant.db, assistant.user
    scope = get_scope(db)
    if DOCUMENT.search(q) or EXCLUDE.search(q) or not (operation(q) or FOLLOW.match(q) or GROUP.search(q)):
        return None
    if user.role not in {"admin", "faculty", "mentor"}:
        if operation(q) or (FOLLOW.match(q) and ranking_context(history)):
            return {
                "summary": "I can only access your own academic records."
                if user.role == "student"
                else "Student rankings are unavailable for this role."
            }
        return None
    if (
        not scope
        or scope.bypass
        or scope.platform
        or not user.is_active
        or scope.tenant_id != user.university_id
        or scope.user_id != user.id
        or scope.role != user.role
        or (user.role != "admin" and scope.student_ids is None)
    ):
        return {"summary": "An authenticated academic scope is required."}
    spec = parse(assistant, q, history)
    if not spec:
        return None
    if "student_intelligence" not in assistant.modules():
        return {"summary": "Live academic analytics are disabled in this workspace."}
    if "error" in spec:
        return {"summary": spec["error"]}
    metric = spec["metric"]
    if spec.get("learners") and metric != "cgpa":
        return {"summary": "Learner groups use current CGPA. Please request a CGPA list."}
    semester = spec.get("semester")
    subject = spec.get("subject")
    if (subject or spec.get("pair")) and metric not in {"marks", "internal", "attendance"}:
        return {"summary": "For a subject choose marks, internal assessment or attendance."}
    query = (
        db.query(Student)
        .filter(Student.status == "Active", Student.university_id == user.university_id)
        .options(selectinload(Student.user))
    )
    labels = []
    if dept := spec.get("dept"):
        query = query.filter(Student.department_id == dept)
        labels.append(assistant.depts()[dept]["code"])
    if section := spec.get("section"):
        query = query.filter(Student.section == section)
        labels.append("Section " + section)
    if semester is not None:
        labels.append(f"Semester {semester}")
        if metric == "cgpa":
            query = query.filter(Student.current_semester == semester)
    if subject:
        labels.append(subject.code)
    if spec.get("assessment") and metric == "internal":
        labels.append("IA " + spec["assessment"])
    if metric in TRENDS or metric in {"sgpa", "backlogs"}:
        query = query.options(selectinload(Student.semester_records))
    elif metric != "cgpa":
        relation, model = {
            "marks": (Student.subject_results, SubjectResult),
            "internal": (Student.assessments, StudentAssessment),
            "attendance": (Student.attendance_records, SubjectAttendance),
        }[metric]
        query = query.options(selectinload(relation).selectinload(model.semester))
    students = query.order_by(Student.id).all()
    if pair := spec.get("pair"):
        # Compare the same students across both subjects. Never fill a missing score with zero.
        pairs = [[measure(s, metric, semester, subject, spec.get("assessment")) for subject in pair] for s in students]
        complete = [values for values in pairs if all(values)]
        comparison = [
            {
                "code": subject.code,
                "name": subject.name,
                "value": round(mean(values[i][0] for values in complete), 2) if complete else None,
            }
            for i, subject in enumerate(pair)
        ]
        title = " · ".join([LABELS[metric], *labels])
        return dict(
            operation="subjects",
            metric=metric,
            items=[],
            comparison=comparison,
            limitations=[],
            summary=f"{title} · {len(complete)} of {len(students)} authorized students with both subjects.",
            methodology="Mean per subject for students with both records in the requested or current semester.",
        )
    return summarize(students, spec, labels)


def summarize(students, spec, labels):
    metric = spec["metric"]
    low = spec["low"] or metric == "declining"
    rows = []
    group = spec.get("learners")
    predicate = spec.get("predicate")
    covered = 0
    for student in students:
        result = measure(student, metric, spec.get("semester"), spec.get("subject"), spec.get("assessment"))
        if not result:
            continue
        covered += 1
        value, detail = result
        if predicate:
            _, symbol, cutoff = predicate
            if not COMPARISONS[symbol][0](value, cutoff):
                continue
        if group:
            if value < SLOW_CUTOFF:
                band = "slow"
            elif value >= ADVANCED_CUTOFF:
                band = "advanced"
            else:
                continue
            if group not in (band, "both"):
                continue
            detail = f"{band.title()} learner · {detail}"
        if (
            (metric == "improved" and value <= 0)
            or (metric == "declining" and value >= 0)
            or (metric == "consistent" and abs(value) > 0.1)
        ):
            continue
        rows.append(
            dict(
                student_id=student.id,
                name=student.user.full_name,
                profile_path=f"/app/students/{student.id}",
                value=round(value, 2),
                indicators={"sgpa_change": value if metric in TRENDS else None},
                detail=detail,
            )
        )

    def key(row):
        return abs(row["value"]) if metric == "consistent" else row["value"]

    rows.sort(key=key, reverse=not low and metric != "consistent")
    items = []
    for index, row in enumerate(rows, 1):
        if index == 1 or key(row) != key(items[-1]):
            rank = index
        if (spec.get("explicit_limit") or not (group or predicate)) and rank > spec["limit"]:
            break
        items.append(dict(row, rank=rank))
    method = (
        ("Lowest first. " if low else "Highest first. ")
        if metric != "consistent"
        else "Smallest absolute change first. "
    )
    method += "Ties share rank, including cutoff ties. "
    if metric in TRENDS:
        method += "Adjacent recorded SGPA only, ending at the requested or latest recorded semester. No historical CGPA inferred."
        if metric == "consistent":
            method += " Stable means an absolute change of at most 0.10."
    elif metric == "cgpa":
        method += "Current cumulative value. Semester filters the current cohort."
    elif metric == "sgpa":
        method += "Requested or latest recorded semester per student."
    else:
        method += "Requested or current semester per student. Available records only, possibly partial."
    if spec.get("support"):
        method += " Lowest values for review only. They do not establish a need for intervention."
    if metric == "internal":
        method += " Equal weight per dated internal assessment through today."
    title = " · ".join([LABELS[metric], *labels])
    summary = f"{title} · {covered} of {len(students)} authorized students with usable data."
    if group:
        criteria = {
            "slow": f"Slow learners (CGPA below {SLOW_CUTOFF})",
            "advanced": f"Advanced learners (CGPA at least {ADVANCED_CUTOFF})",
        }
        title = " · ".join([v for k, v in criteria.items() if group in (k, "both")] + labels)
        summary = f"{title} · {len(items)} matches among {covered} authorized students with valid CGPA."
        method = "Demo criteria based on current CGPA only. " + method
    if metric == "backlogs":
        method = ("Requested semester only." if spec.get("semester") else
                  "Total across recorded semesters. This can include past backlogs.")
        method += " Lowest count first." if low else " Highest count first."
    if predicate:
        _, symbol, cutoff = predicate
        unit = "%" if metric in {"attendance", "internal"} else ""
        title = " · ".join([f"{LABELS[metric]} {symbol} {cutoff:g}{unit}", *labels])
        summary = f"{title} · {len(items)} matches among {covered} authorized students with valid records."
    if len(rows) > len(items) and (group or predicate):
        summary = summary.replace(f"{len(items)} matches", f"showing {len(items)} of {len(rows)} matches")
    if not items:
        summary += " No matching results."
    return dict(
        summary=summary,
        operation="ranking",
        metric=metric,
        methodology=method,
        items=items,
        limitations=["Missing, duplicate or invalid semester records are excluded." if metric == "backlogs"
                     else "Missing or ambiguous records and zero GPA values are excluded."],
    )
