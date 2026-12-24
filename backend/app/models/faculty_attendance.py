"""Dated faculty registers supplement the existing cumulative attendance records."""

from sqlalchemy import CheckConstraint, Column, Date, ForeignKey, Integer, String, UniqueConstraint

from app.core.database import Base
from app.core.tenancy import TenantMixin
from app.models.base import TimestampMixin


class AttendanceSession(Base, TimestampMixin, TenantMixin):
    __tablename__ = "attendance_sessions"
    __table_args__ = (
        UniqueConstraint(
            "university_id",
            "subject_id",
            "semester_id",
            "section",
            "class_date",
            "slot",
            name="uq_attendance_session_class",
        ),
    )
    university_id = Column(Integer, ForeignKey("universities.id", ondelete="CASCADE"), nullable=False, index=True)
    id = Column(Integer, primary_key=True)
    subject_id = Column(Integer, ForeignKey("subjects.id"), nullable=False)
    semester_id = Column(Integer, ForeignKey("semesters.id"), nullable=False)
    section = Column(String(10), nullable=False)
    class_date = Column(Date, nullable=False)
    slot = Column(String(32), nullable=False)
    faculty_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    version = Column(Integer, nullable=False, default=1)


class AttendanceMark(Base, TimestampMixin, TenantMixin):
    __tablename__ = "attendance_marks"
    __table_args__ = (
        UniqueConstraint("session_id", "student_id", name="uq_attendance_mark_student"),
        CheckConstraint("status IN ('PRESENT', 'ABSENT')", name="ck_attendance_mark_status"),
    )
    university_id = Column(Integer, ForeignKey("universities.id", ondelete="CASCADE"), nullable=False, index=True)
    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("attendance_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    aggregate_id = Column(Integer, ForeignKey("subject_attendance.id"), nullable=False)
    status = Column(String(10), nullable=False)
