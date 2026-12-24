"""Smart Setup: load a university's departments, subjects, teachers and students from one upload.

* **One place, any order.** Drop CSV files, an Excel workbook (every sheet is read) or a JSON list. Each table is
  recognised from its column headings; nobody has to say which file is which. Work always happens in dependency
  order: departments, then subjects, teachers, students, then mentor allocation.
* **Forgiving department matching.** "CSE", "Computer Science", "Computer Science & Engineering" and "C.S.E." all
  resolve to the same department (code, name, acronym or a unique part of the name). Departments that do not exist
  yet are listed and created on confirmation instead of failing every row.
* **Teachers in bulk.** A ``role`` column (faculty / mentor / both) creates the right profiles in the right
  department and sends invitations.
* **Mentor allocation.** Students get the mentor named in a ``mentor`` column (email or employee ID), otherwise they
  are shared evenly among mentors of their own department, respecting each mentor's maximum caseload.
* **Preview first, safe to repeat.** ``plan()`` writes nothing. Re-uploading updates existing people (matched by USN,
  employee ID or email) rather than creating duplicates.
"""
import csv
import io
import json
import math
import re
import zipfile
from collections import defaultdict
from itertools import islice
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

import openpyxl
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.models.academic import Subject
from app.models.department import Department
from app.models.platform import University
from app.models.profile import Faculty, Mentor, Student
from app.models.user import User, UserRole
from app.repositories.audit_repo import AuditRepository
from app.services.invitation_service import InvitationService

MAX_SETUP_ROWS = 10000

# ------------------------------------------------------------------ reading files
SYNONYMS = {
    "usn": ["usn", "registration_number", "reg_no", "register_number", "university_seat_number"],
    "full_name": ["full_name", "name", "student_name", "faculty_name", "teacher_name", "staff_name"],
    "email": ["email", "email_id", "mail", "email_address"],
    "department": ["department", "department_code", "dept", "dept_code", "branch"],
    "semester": ["semester", "sem", "current_semester"],
    "section": ["section", "sec"],
    "batch_year": ["batch_year", "batch", "year_of_admission", "admission_year"],
    "roll_number": ["roll_number", "roll_no", "roll"],
    "cgpa": ["cgpa", "gpa"],
    "attendance": ["attendance", "attendance_percentage", "attendance_%"],
    "employee_id": ["employee_id", "emp_id", "staff_id", "faculty_id", "employee_code"],
    "role": ["role", "teacher_role", "staff_role"],
    "designation": ["designation", "title", "position"],
    "specialization": ["specialization", "specialisation", "expertise"],
    "qualification": ["qualification", "degree"],
    "mentor": ["mentor", "mentor_email", "mentor_employee_id", "mentor_id"],
    "code": ["code", "dept_code_only", "short_code"],
    "name": ["department_name", "dept_name"],
    "hod": ["hod", "hod_name", "head", "head_of_department"],
    "subject_code": ["subject_code", "course_code"],
    "subject_name": ["subject_name", "course_name"],
    "credits": ["credits", "credit"],
    "subject_type": ["type", "subject_type", "course_type"],
}
ALIAS = {a: k for k, al in SYNONYMS.items() for a in al}


def _key(h: Any) -> str:
    k = re.sub(r"[^a-z0-9%]+", "_", str(h or "").strip().lower()).strip("_")
    return ALIAS.get(k, k)


def _rows_from_table(header: List[Any], body) -> List[Dict[str, Any]]:
    keys = [_key(h) for h in header]
    out = []
    for r in body:
        if not any(v not in (None, "") for v in r):
            continue
        out.append({k: (str(v).strip() if v is not None else "") for k, v in zip(keys, r, strict=False) if k})
    return out


def read_upload(filename: str, content: bytes) -> List[Tuple[str, List[Dict[str, Any]]]]:
    """Returns [(source label, rows)]. Excel workbooks yield one entry per sheet."""
    name = filename or "upload"
    low = name.lower()
    if low.endswith((".xlsx", ".xlsm")):
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if sum(entry.file_size for entry in archive.infolist()) > 100 * 1024 * 1024:
                raise HTTPException(422, 'Expanded workbook exceeds 100 MB.')
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True, read_only=True)
        out = []
        try:
            for ws in wb.worksheets:
                rows = list(islice(ws.iter_rows(values_only=True), MAX_SETUP_ROWS + 2))
                if len(rows) > MAX_SETUP_ROWS + 1:
                    raise HTTPException(422, 'An upload may contain at most 10,000 data rows.')
                if rows:
                    out.append((f"{name} › {ws.title}", _rows_from_table(list(rows[0]), rows[1:])))
        finally:
            wb.close()
        return out
    if low.endswith(".json"):
        data = json.loads(content.decode("utf-8-sig"))
        data = data.get("departments", data) if isinstance(data, dict) else data
        if not isinstance(data, list):
            raise HTTPException(status_code=422, detail=f"{name}: expected a list of records.")
        return [(name, [{_key(k): ("" if v is None else str(v)) for k, v in d.items()} for d in data if isinstance(d, dict)])]
    if not low.endswith('.csv'):
        raise HTTPException(422, 'Smart Setup accepts CSV, XLSX, XLSM or JSON files.')
    text = content.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text))
    rows = list(islice(reader, MAX_SETUP_ROWS + 2))
    if len(rows) > MAX_SETUP_ROWS + 1:
        raise HTTPException(422, "An upload may contain at most 10,000 data rows.")
    if not rows:
        return [(name, [])]
    return [(name, _rows_from_table(rows[0], rows[1:]))]


def detect(rows: List[Dict[str, Any]]) -> Optional[str]:
    cols = set().union(*[r.keys() for r in rows[:5]]) if rows else set()
    if "usn" in cols:
        return "students"
    if "employee_id" in cols:
        return "teachers"
    if "subject_code" in cols:
        return "subjects"
    if (any(pair <= cols for pair in ({"code", "full_name"}, {"department", "full_name"},
                                     {"code", "name"}, {"department", "name"}, {"code", "department"})) or "hod" in cols):
        return "departments"
    return None


# ------------------------------------------------------------------ department matching
STOP = {"and", "of", "the", "in", "department", "dept", "school", "for"}


def _norm(s: str) -> str:
    s = (s or "").lower().replace("&", " and ")
    s = re.sub(r"\b(department|dept)\.?\s+of\b", " ", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _compact(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _acronym(name: str) -> str:
    return "".join(w[0] for w in _norm(name).split() if w not in STOP)


class DeptIndex:
    def __init__(self, depts: List[Department]):
        self.depts = list(depts)

    def add(self, d: Department):
        self.depts.append(d)

    def match(self, value: str) -> Optional[Department]:
        v = (value or "").strip()
        if not v:
            return None
        c, n = _compact(v), _norm(v)
        for d in self.depts:
            if c in {_compact(d.code), _compact(d.name), _acronym(d.name)} or _acronym(v) == _compact(d.code):
                return d
        words = {w for w in n.split() if w not in STOP}
        if words:
            hits = [d for d in self.depts if words <= set(_norm(d.name).split())]
            if len(hits) == 1:
                return hits[0]
        return None


def _new_code(label: str, taken: set) -> str:
    base = (_compact(label).upper() if len(_compact(label)) <= 6 else _acronym(label).upper()) or "DEPT"
    code, i = base[:10], 2
    while code in taken:
        code, i = f"{base[:8]}{i}", i + 1
    return code


# ------------------------------------------------------------------ the service
class SmartSetup:
    def __init__(self, db: Session, admin: User):
        self.db = db
        self.admin = admin
        self.uni = db.query(University).filter(University.id == admin.university_id).first()

    def _domain_ok(self, email: str, role: str) -> bool:
        try:
            InvitationService(self.db).check_domain(self.uni, email, role)
            return True
        except HTTPException:
            return False

    def _collect(self, files: List[Tuple[str, bytes]]) -> Dict[str, Any]:
        tables: Dict[str, List[Tuple[str, int, Dict[str, Any]]]] = defaultdict(list)
        file_info, unknown = [], []
        for fname, content in files:
            try:
                parts = read_upload(fname, content)
            except HTTPException:
                raise
            except Exception as e:
                raise HTTPException(status_code=422, detail=f"Couldn't read {fname}: {e}") from e
            for label, rows in parts:
                kind = detect(rows)
                file_info.append({"source": label, "detected": kind, "rows": len(rows)})
                if not kind:
                    if rows:
                        unknown.append(label)
                    continue
                for i, r in enumerate(rows, start=2):
                    tables[kind].append((label, i, r))
        if sum(len(rows) for rows in tables.values()) > MAX_SETUP_ROWS:
            raise HTTPException(422, 'An upload may contain at most 10,000 data rows in total.')
        return {"tables": tables, "files": file_info, "unknown": unknown}

    def plan(self, files: List[Tuple[str, bytes]], apply: bool = False, create_departments: bool = True,
             allocate_mentors: bool = True) -> Dict[str, Any]:
        """Build the full plan. With ``apply`` it is carried out in one transaction; otherwise nothing is written."""
        if apply:
            preflight = self.plan(files, apply=False, create_departments=create_departments, allocate_mentors=allocate_mentors)
            if preflight['error_count'] or preflight['unrecognised'] or not preflight['ready']:
                raise HTTPException(422, 'Import validation failed. Check the file preview; nothing was saved.')
        if not files:
            raise HTTPException(status_code=422, detail="Add at least one file.")
        got = self._collect(files)
        T = got["tables"]
        emails = sorted({r.get('email', '').lower() for kind in ('teachers', 'students') for _, _, r in T.get(kind, []) if r.get('email')})
        self._incoming_users = {}
        for start in range(0, len(emails), 500):
            users = self.db.query(User).execution_options(acedra_unscoped=True).filter(User.email.in_(emails[start:start + 500])).all()
            self._incoming_users.update({u.email.lower(): u for u in users})
        self._existing_students = {s.usn.upper(): s for s in self.db.query(Student).all()}
        errors: List[Dict[str, Any]] = []
        err = lambda src, row, msg: errors.append({"source": src, "row": row, "message": msg})  # noqa: E731

        idx = DeptIndex(self.db.query(Department).all())
        taken = {d.code.upper() for d in idx.depts}
        to_create: Dict[str, Dict[str, Any]] = {}  # compact label -> {code, name, hod, from}
        matched: Dict[str, str] = {}

        # Departments planned in this upload are matched exactly like existing ones ("civil" -> "Civil Engineering").
        pending = DeptIndex([])

        def plan_dept(entry: Dict[str, Any]) -> Dict[str, Any]:
            pending.add(SimpleNamespace(code=entry["code"], name=entry["name"], entry=entry))
            return entry

        def resolve(value: str, src: str, row: int) -> Optional[Any]:
            d = idx.match(value)
            if d:
                matched[value] = d.name
                return d
            p = pending.match(value)
            if p:
                return p.entry
            key = _compact(value)
            if not key:
                err(src, row, "Department is missing.")
                return None
            if key not in to_create:
                to_create[key] = plan_dept({"code": _new_code(value, taken), "name": value.strip().title() if value.islower() else value.strip(),
                                            "hod": None, "from": src})
                taken.add(to_create[key]["code"])
            return to_create[key]

        # 1. departments file (explicit names/HODs win)
        for src, _row, r in T.get("departments", []):
            # In a departments table a plain "name" column is the department's name (read as full_name).
            label = (r.get("name") or r.get("full_name") or r.get("department") or r.get("code") or "").strip()
            code = (r.get("code") or (r.get("department") if (r.get("name") or r.get("full_name")) else "") or "").strip()
            d = idx.match(code) or idx.match(label)
            if d:
                matched[label or code] = d.name
                if apply and r.get("hod") and not d.hod_name:
                    d.hod_name = r["hod"]
                continue
            key = _compact(label or code)
            to_create[key] = plan_dept({"code": (code.upper() if code and code.upper() not in taken else _new_code(label or code, taken)),
                                        "name": label or code, "hod": r.get("hod") or None, "from": src})
            taken.add(to_create[key]["code"])
            if code:  # let rows that use the code find it
                to_create.setdefault(_compact(code), to_create[key])

        # Resolve department references in other tables (may add more to_create entries)
        refs: Dict[Tuple[str, str, int], Any] = {}
        for kind in ("subjects", "teachers", "students"):
            for src, row, r in T.get(kind, []):
                refs[(kind, src, row)] = resolve(r.get("department") or r.get("name", ""), src, row)

        new_depts = list({id(v): v for v in to_create.values()}.values())
        if new_depts and not create_departments:
            for d in new_depts:
                err(d["from"], 0, f"Department '{d['name']}' doesn't exist. Allow creating departments, or fix the name.")

        created_depts: Dict[int, Department] = {}
        if apply and create_departments:
            for d in new_depts:
                dep = Department(code=d["code"], name=d["name"], hod_name=d["hod"], university_id=self.uni.id)
                self.db.add(dep)
                self.db.flush()
                created_depts[id(d)] = dep
                idx.add(dep)

        def dept_of(ref) -> Optional[Department]:
            if ref is None:
                return None
            if isinstance(ref, Department):
                return ref
            return created_depts.get(id(ref)) if apply else None

        def dept_label(ref) -> Optional[str]:
            if ref is None:
                return None
            return ref.name if isinstance(ref, Department) else ref["name"]

        # 2. subjects
        subj = {"create": 0, "update": 0}
        existing_subjects = {s.code.upper(): s for s in self.db.query(Subject).all()}
        seen_subjects = set()
        for src, row, r in T.get("subjects", []):
            code = (r.get("subject_code") or "").upper()
            name = r.get("subject_name") or ""
            ref = refs[("subjects", src, row)]
            if not code or not name:
                err(src, row, "Subject code and name are required.")
                continue
            if ref is None or (not create_departments and not isinstance(ref, Department)):
                continue
            sem = _int(r.get("semester"))
            if sem is None or not 1 <= sem <= 8:
                err(src, row, "Semester must be a whole number from 1 to 8.")
                continue
            if code in seen_subjects:
                err(src, row, 'Subject code appears twice in the upload.')
                continue
            seen_subjects.add(code)
            s = existing_subjects.get(code)
            subj["update" if s else "create"] += 1
            if apply:
                dep = dept_of(ref)
                if s:
                    s.name, s.department_id, s.semester_number = name, dep.id, sem
                else:
                    s = Subject(code=code, name=name, department_id=dep.id, semester_number=sem,
                                credits=_int(r.get("credits")) or 3, subject_type=(r.get("subject_type") or "Theory").title(),
                                university_id=self.uni.id)
                    self.db.add(s)
                    existing_subjects[code] = s

        # 3. teachers
        teach = {"create": 0, "update": 0, "mentors": 0, "faculty": 0}
        mentors_by_dept: Dict[str, List[Dict[str, Any]]] = defaultdict(list)  # dept label -> mentors (planned)
        seen_emails, seen_emp = set(), set()
        existing_staff = {}
        for model in (Faculty, Mentor):
            for employee_id, user_id in self.db.query(model.employee_id, model.user_id):
                existing_staff[employee_id.upper()] = user_id
        new_teacher_lookup: Dict[str, Any] = {}
        for src, row, r in T.get("teachers", []):
            emp = (r.get("employee_id") or "").upper()
            email = (r.get("email") or "").lower()
            name = r.get("full_name") or ""
            ref = refs[("teachers", src, row)]
            role = (r.get("role") or "faculty").strip().lower()
            if role not in ("faculty", "mentor", "both", "faculty_mentor", "faculty+mentor"):
                err(src, row, f"Role '{r.get('role')}' should be faculty, mentor or both.")
                continue
            role = "both" if role in ("faculty_mentor", "faculty+mentor") else role
            if not emp or not email or not name:
                err(src, row, "Employee ID, full name and email are required.")
                continue
            if "@" not in email:
                err(src, row, f"'{email}' is not an email address.")
                continue
            if email in seen_emails or emp in seen_emp:
                err(src, row, "This teacher appears twice in the upload.")
                continue
            seen_emails.add(email)
            seen_emp.add(emp)
            if ref is None or (not create_departments and not isinstance(ref, Department)):
                continue
            user = self._incoming_users.get(email)
            if user and user.university_id != self.uni.id:
                err(src, row, 'The email address is unavailable.')
                continue
            if emp in existing_staff and (not user or existing_staff[emp] != user.id):
                err(src, row, 'Employee ID belongs to another account.')
                continue
            if not user and not self._domain_ok(email, "faculty"):
                err(src, row, f"{email} is not on an approved email domain for this university.")
                continue
            if user and user.role not in ("faculty", "mentor"):
                err(src, row, f"{email} already belongs to a {user.role} account.")
                continue
            teach["update" if user else "create"] += 1
            if role in ("mentor", "both"):
                teach["mentors"] += 1
            if role in ("faculty", "both"):
                teach["faculty"] += 1
            if role in ("mentor", "both"):
                mentors_by_dept[dept_label(ref)].append({"email": email, "emp": emp, "name": name})
            new_teacher_lookup[email] = new_teacher_lookup[emp] = {"email": email}
            if apply:
                dep = dept_of(ref)
                acct_role = UserRole.MENTOR.value if role in ("mentor", "both") else UserRole.FACULTY.value
                if not user:
                    user, _, _ = InvitationService(self.db).create_user_with_invitation(
                        email=email, full_name=name, role=acct_role, university=self.uni, invited_by=self.admin,
                        department_id=dep.id, title=r.get("designation") or None)
                else:
                    user.department_id = dep.id
                    user.full_name = name
                    if role in ("mentor", "both"):
                        user.role = UserRole.MENTOR.value
                if role in ("faculty", "both"):
                    f = self.db.query(Faculty).filter(Faculty.user_id == user.id).first()
                    if not f:
                        self.db.add(Faculty(user_id=user.id, employee_id=emp, department_id=dep.id,
                                            designation=r.get("designation") or "Assistant Professor",
                                            specialization=r.get("specialization") or None,
                                            qualification=r.get("qualification") or None, university_id=self.uni.id))
                    else:
                        f.department_id, f.employee_id = dep.id, emp
                        f.designation = r.get("designation") or f.designation
                if role in ("mentor", "both"):
                    m = self.db.query(Mentor).filter(Mentor.user_id == user.id).first()
                    if not m:
                        self.db.add(Mentor(user_id=user.id, employee_id=emp, department_id=dep.id,
                                           designation=r.get("designation") or "Faculty Mentor", university_id=self.uni.id))
                    else:
                        m.department_id, m.employee_id = dep.id, emp
                self.db.flush()

        # 4. students
        stud = {"create": 0, "update": 0}
        seen_usn, seen_semail, seen_rolls = set(), set(), set()
        existing_rolls = {s.roll_number.upper(): s.usn.upper() for s in self._existing_students.values()}
        planned_students: List[Dict[str, Any]] = []
        for src, row, r in T.get("students", []):
            usn = (r.get("usn") or "").upper()
            email = (r.get("email") or "").lower()
            name = r.get("full_name") or ""
            ref = refs[("students", src, row)]
            if not usn or not name:
                err(src, row, "USN and full name are required.")
                continue
            if usn in seen_usn or (email and email in seen_semail):
                err(src, row, f"Student {usn} appears twice in the upload.")
                continue
            seen_usn.add(usn)
            if email:
                seen_semail.add(email)
            sem = _int(r.get("semester"))
            if sem is None or not 1 <= sem <= 8:
                err(src, row, "Semester must be a whole number from 1 to 8.")
                continue
            if ref is None or (not create_departments and not isinstance(ref, Department)):
                continue
            roll = (r.get('roll_number') or f'R-{usn}').upper()
            if roll in seen_rolls or (roll in existing_rolls and existing_rolls[roll] != usn):
                err(src, row, 'Roll number belongs to another student or is repeated.')
                continue
            seen_rolls.add(roll)
            existing = self._existing_students.get(usn)
            cg, at = _float(r.get('cgpa')), _float(r.get('attendance'))
            if ((r.get('cgpa') and (cg is None or not math.isfinite(cg) or not 0 <= cg <= 10))
                    or (r.get('attendance') and (at is None or not math.isfinite(at) or not 0 <= at <= 100))):
                err(src, row, 'CGPA must be 0–10 and attendance must be 0–100.')
                continue
            if existing and email and email != existing.user.email.lower():
                err(src, row, 'The supplied email does not match the existing student account.')
                continue
            if not existing:
                if not email or "@" not in email:
                    err(src, row, "A valid email is required for a new student.")
                    continue
                if email in self._incoming_users or email in seen_emails:
                    err(src, row, f"{email} is already used by another account.")
                    continue
                if not self._domain_ok(email, "student"):
                    err(src, row, f"{email} is not on an approved email domain for this university.")
                    continue
            stud["update" if existing else "create"] += 1
            planned_students.append({"usn": usn, "dept": dept_label(ref), "mentor": (r.get("mentor") or "").strip().lower(),
                                     "has_mentor": bool(existing and existing.assigned_mentor_id), "row": (src, row)})
            if apply:
                dep = dept_of(ref)
                cg, at = _float(r.get("cgpa")), _float(r.get("attendance"))
                if existing:
                    existing.department_id, existing.current_semester = dep.id, sem
                    existing.user.full_name = name
                    if r.get("section"):
                        existing.section = r["section"].upper()
                    if cg is not None:
                        existing.cgpa = cg
                    if at is not None:
                        existing.attendance_percentage = at
                else:
                    user, _, _ = InvitationService(self.db).create_user_with_invitation(
                        email=email, full_name=name, role=UserRole.STUDENT.value, university=self.uni,
                        invited_by=self.admin, department_id=dep.id, send=False)
                    batch = _int(r.get("batch_year")) or utcnow().year
                    self.db.add(Student(
                        user_id=user.id, usn=usn, roll_number=(r.get("roll_number") or f"R-{usn}").upper(),
                        srn=f"SRN-{usn}", department_id=dep.id, current_semester=sem, batch_year=batch,
                        admission_year=batch, section=(r.get("section") or "A").upper(), status="Active",
                        cgpa=cg or 0.0, attendance_percentage=at if at is not None else 0.0,
                        placement_status="Eligible" if (cg or 0) >= 7 and (at or 0) >= 75 else "Ineligible",
                        university_id=self.uni.id))
                self.db.flush()

        # 5. mentor allocation
        alloc = (
            self._allocate(planned_students, mentors_by_dept, apply and allocate_mentors)
            if allocate_mentors
            else {"departments": [], "assigned": 0, "unassigned": 0}
        )

        result = {
            "files": got["files"], "unrecognised": got["unknown"],
            "departments": {"matched": sorted({v for v in matched.values()}), "create": [{"code": d["code"], "name": d["name"]} for d in new_depts]},
            "subjects": subj, "teachers": teach, "students": stud, "mentors": alloc,
            "errors": errors[:200], "error_count": len(errors),
            "ready": bool(subj["create"] + subj["update"] + teach["create"] + teach["update"] + stud["create"] + stud["update"] + len(new_depts)),
        }
        result['ready'] = result['ready'] and not errors and not got['unknown']
        if apply and errors:
            self.db.rollback()
            raise HTTPException(422, 'Import validation changed during execution; nothing was saved.')
        if apply:
            AuditRepository(self.db).log(action="SMART_SETUP_IMPORTED", user_id=self.admin.id, resource_type="university",
                                         resource_id=str(self.uni.id), university_id=self.uni.id, commit=False,
                                         details={"departments_created": len(new_depts), "subjects": subj, "teachers": teach,
                                                  "students": stud, "mentors_assigned": alloc.get("assigned", 0)})
            self.db.commit()
        return result

    def _allocate(self, planned: List[Dict[str, Any]], new_mentors: Dict[str, List[Dict[str, Any]]], apply: bool) -> Dict[str, Any]:
        """Explicit mentor column first; otherwise share students evenly among mentors of their department."""
        dept_names = {d.id: d.name for d in self.db.query(Department).all()}
        loads: Dict[str, List[Dict[str, Any]]] = defaultdict(list)  # dept name -> [{key, name, load, max, id?}]
        for m, uname, uemail in (self.db.query(Mentor, User.full_name, User.email).join(User, User.id == Mentor.user_id).all()):
            load = self.db.query(Student).filter(Student.assigned_mentor_id == m.id).count()
            loads[dept_names.get(m.department_id)].append({"key": uemail.lower(), "emp": (m.employee_id or "").upper(),
                                                          "name": uname, "load": load, "max": m.max_mentees if m.max_mentees is not None else 30, "id": m.id})
        for dept, ms in new_mentors.items():
            for nm in ms:
                if not any(x["key"] == nm["email"] for x in loads[dept]):
                    loads[dept].append({"key": nm["email"], "emp": nm["emp"], "name": nm["name"], "load": 0, "max": 30, "id": None})
        by_key = {x["key"]: x for ms in loads.values() for x in ms}
        by_key.update({x["emp"]: x for ms in loads.values() for x in ms if x["emp"]})
        per_dept: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"students": 0, "assigned": 0, "unassigned": 0})
        assigned = unassigned = 0
        for s in planned:
            if s["has_mentor"] and not s["mentor"]:
                continue
            per_dept[s["dept"]]["students"] += 1
            target = by_key.get(s["mentor"].lower()) or by_key.get(s["mentor"].upper()) if s["mentor"] else None
            if s["mentor"] and target and target not in loads.get(s["dept"], []):
                target = None
            if not target and not s["mentor"]:
                pool = sorted([m for m in loads.get(s["dept"], []) if m["load"] < m["max"]], key=lambda x: x["load"])
                target = pool[0] if pool else None
            if not target:
                per_dept[s["dept"]]["unassigned"] += 1
                unassigned += 1
                continue
            target["load"] += 1
            per_dept[s["dept"]]["assigned"] += 1
            assigned += 1
            if apply:
                mid = target["id"] or self.db.query(Mentor.id).join(User, User.id == Mentor.user_id).filter(User.email == target["key"]).scalar()
                target["id"] = mid
                st = self.db.query(Student).filter(Student.usn == s["usn"]).first()
                if st and mid:
                    st.assigned_mentor_id = mid
        summary = []
        for dept, v in per_dept.items():
            ms = loads.get(dept, [])
            summary.append({"department": dept, **v, "mentors": len(ms),
                            "per_mentor": [{"name": m["name"], "mentees": m["load"]} for m in sorted(ms, key=lambda x: -x["load"])][:12]})
        if apply:
            self.db.flush()
        return {"departments": sorted(summary, key=lambda x: x["department"] or ""), "assigned": assigned, "unassigned": unassigned}


def _int(v: Any) -> Optional[int]:
    try:
        number = float(str(v).strip())
        return int(number) if math.isfinite(number) and number.is_integer() else None
    except (TypeError, ValueError, OverflowError):
        return None


def _float(v: Any) -> Optional[float]:
    try:
        s = str(v).strip().rstrip("%")
        return float(s) if s else None
    except (TypeError, ValueError, OverflowError):
        return None


def template_workbook() -> bytes:
    """One workbook with a sheet per table and example rows."""
    wb = openpyxl.Workbook()
    sheets = {
        "Departments": (["code", "department_name", "hod"],
                        [
                            ["CSE", "Computer Science & Engineering", "Dr. Ramesh Kulkarni"],
                            ["ECE", "Electronics & Communication Engineering", "Dr. Padmini Iyengar"],
                        ]),
        "Subjects": (["course_code", "course_name", "department", "semester", "credits", "type"],
                     [["CS501", "Operating Systems", "CSE", 5, 4, "Theory"], ["EC301", "Signals & Systems", "ECE", 3, 4, "Theory"]]),
        "Teachers": (["employee_id", "full_name", "email", "department", "role", "designation"],
                     [["FAC-101", "Dr. Kavya Menon", "kavya.menon@university.edu", "CSE", "faculty", "Associate Professor"],
                      ["FAC-102", "Prof. Suresh Hegde", "suresh.hegde@university.edu", "Computer Science", "both", "Professor"]]),
        "Students": (["usn", "full_name", "email", "department", "semester", "section", "batch_year", "mentor"],
                     [["1RV24CS001", "Aarav Sharma", "aarav.sharma@university.edu", "CSE", 5, "A", 2024, ""],
                      ["1RV24EC002", "Diya Nair", "diya.nair@university.edu", "Electronics", 3, "B", 2025, "FAC-102"]]),
    }
    first = True
    for title, (head, rows) in sheets.items():
        ws = wb.active if first else wb.create_sheet()
        first = False
        ws.title = title
        ws.append(head)
        for r in rows:
            ws.append(r)
        for i, h in enumerate(head, start=1):
            ws.cell(row=1, column=i).font = openpyxl.styles.Font(bold=True)
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = max(14, len(h) + 6)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
