"""Adjust expired teaching terms in the isolated synthetic demo, with a backup.

Dry run by default. Example:
    backend/.venv/bin/python backend/scripts/refresh_demo_calendar.py --until 2027-01-10 --apply
Never points at acedra.db or a production database.
"""
import argparse
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / ".run/instella-demo.sqlite"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--until", type=date.fromisoformat, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    today = date.today()
    if args.until < today:
        parser.error("--until must not be in the past")
    if not DB.is_file():
        parser.error("Isolated demo database not found")
    # Refuse symlinks and any database containing a non-synthetic account.
    if DB.resolve() != DB:
        parser.error("Refusing a symlinked database")
    with sqlite3.connect(DB, timeout=10) as connection:
        total, real = connection.execute(
            "SELECT count(*), sum(CASE WHEN is_synthetic IS NOT 1 THEN 1 ELSE 0 END) FROM users"
        ).fetchone()
        if not total or real:
            parser.error("Refusing database with no accounts or non-synthetic accounts")
        rows = connection.execute(
            """SELECT DISTINCT s.id, s.university_id, s.name, s.end_date
               FROM semesters s JOIN faculty_course_assignments a ON a.semester_id=s.id
               WHERE s.start_date <= ? AND s.end_date < ?
               AND EXISTS (SELECT 1 FROM users u WHERE u.university_id=s.university_id AND u.is_synthetic=1)
               ORDER BY s.id""", (today.isoformat(), today.isoformat()),
        ).fetchall()
        for row in rows:
            print(f"Tenant {row[1]} · {row[2]}: {row[3]} -> {args.until}")
        if not rows:
            print("No expired teaching terms to refresh.")
            return
        if not args.apply:
            print("Dry run only; use --apply after reviewing the changes.")
            return
        backup = DB.with_name(f"instella-demo-before-calendar-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.sqlite")
        with sqlite3.connect(backup) as destination:
            connection.backup(destination)
        backup.chmod(0o600)
        connection.execute("BEGIN IMMEDIATE")
        # Recheck under the write lock.
        if connection.execute("SELECT count(*) FROM users WHERE is_synthetic IS NOT 1").fetchone()[0]:
            raise RuntimeError("Non-synthetic account detected; no update made.")
        connection.executemany("UPDATE semesters SET end_date=? WHERE id=? AND end_date=?",
                               [(args.until.isoformat(), row[0], row[3]) for row in rows])
        connection.commit()
        print(f"Updated {len(rows)} expired teaching terms. Backup: {backup.name}")


if __name__ == "__main__":
    main()
