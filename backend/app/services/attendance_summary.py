"""Keep the stored dashboard/placement snapshot aligned with recorded class counts."""
from sqlalchemy import func

from app.models.academic import SubjectAttendance
from app.models.profile import Student


def refresh_attendance_snapshots(db, student_ids):
    db.flush()
    # Use the same weighted totals as student analytics and the risk engine, never an average of percentages.
    rows = db.query(SubjectAttendance.student_id, func.sum(SubjectAttendance.attended_classes),
                    func.sum(SubjectAttendance.total_classes)).filter(SubjectAttendance.student_id.in_(student_ids))
    for student_id, attended, total in rows.group_by(SubjectAttendance.student_id):
        if total and total > 0:
            db.query(Student).filter(Student.id == student_id).update(
                {'attendance_percentage': round(100 * attended / total, 2)}, synchronize_session=False)
