"""Install one illustrative exam timetable in the isolated synthetic Instella demo only."""

import sqlite3
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
DB = ROOT / ".run/instella-demo.sqlite"


def main():
    from app.core.config import settings
    from app.core.database import engine
    from app.models.academic import AcademicScheduleEvent

    if (
        settings.ENVIRONMENT != "development"
        or not settings.INSTELLA_DEMO_LOGIN
        or f"sqlite:///{DB}" != settings.DATABASE_URL
    ):
        raise SystemExit("Refusing to seed any database other than the isolated synthetic development demo.")
    with sqlite3.connect(f"file:{DB}?mode=ro", uri=True) as src:
        if src.execute("SELECT count(*) FROM users WHERE is_synthetic IS NOT 1").fetchone()[0]:
            raise SystemExit("Refusing to seed a database containing non-synthetic accounts.")
        matches = src.execute("""SELECT s.id, s.university_id, s.section, t.id, t.end_date FROM students s
            JOIN users u ON u.id=s.user_id AND u.university_id=s.university_id
            JOIN semesters t ON t.university_id=s.university_id AND t.semester_number=s.current_semester AND t.is_current=1
            WHERE u.email='aarav.sharma@reva.example' AND u.is_synthetic=1""").fetchall()
        if len(matches) != 1 or not matches[0][4]:
            raise SystemExit("Could not identify the current demo cohort and term unambiguously.")
        student_id, tenant_id, section, term_id, end = matches[0]
        subjects = src.execute(
            """SELECT DISTINCT q.id, q.code FROM subject_attendance a JOIN subjects q ON q.id=a.subject_id
            WHERE a.student_id=? AND a.semester_id=? AND a.university_id=? AND q.university_id=? ORDER BY q.code""",
            (student_id, term_id, tenant_id, tenant_id),
        ).fetchall()
        if not subjects:
            raise SystemExit("No recorded subjects for demo cohort.")
        has_table = src.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='academic_schedule_events'"
        ).fetchone()[0]
        if (
            has_table
            and src.execute(
                "SELECT count(*) FROM academic_schedule_events WHERE university_id=? AND semester_id=?",
                (tenant_id, term_id),
            ).fetchone()[0]
        ):
            print("Schedule already exists; no published events changed.")
            return
        backup = DB.with_name(f"instella-demo-before-exam-schedule-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.sqlite")
        with sqlite3.connect(backup) as dest:
            src.backup(dest)
    AcademicScheduleEvent.__table__.create(bind=engine, checkfirst=True)
    end_date = date.fromisoformat(end)
    now = datetime.now(timezone.utc).isoformat(sep=" ")
    rows = []
    for i, (subject_id, _) in enumerate(subjects):
        for kind, title, scheduled in (
            ("INTERNAL_ASSESSMENT", "Internal Assessment 3", end_date - timedelta(days=len(subjects) + 1 - i)),
            ("SEMESTER_EXAM", "Semester End Examination", end_date + timedelta(days=i + 1)),
        ):
            rows.append((tenant_id, term_id, subject_id, section, kind, title, scheduled.isoformat(), 1, now, now))
    with sqlite3.connect(DB) as target:
        target.executemany(
            """INSERT INTO academic_schedule_events
          (university_id, semester_id, subject_id, section, kind, title, scheduled_date, is_demo, created_at, updated_at)
          VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            rows,
        )
    print(
        f"Created {len(rows)} explicitly labelled synthetic schedule events, not official dates. Backup: {backup.name}"
    )


if __name__ == "__main__":
    main()
