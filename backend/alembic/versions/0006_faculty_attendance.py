"""Add dated faculty attendance registers without changing existing attendance."""

import sqlalchemy as sa

from alembic import op

revision = "0006_faculty_attendance"
down_revision = "0005_document_full_text"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "attendance_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("university_id", sa.Integer(), sa.ForeignKey("universities.id", ondelete="CASCADE"), nullable=False),
        sa.Column("subject_id", sa.Integer(), sa.ForeignKey("subjects.id"), nullable=False),
        sa.Column("semester_id", sa.Integer(), sa.ForeignKey("semesters.id"), nullable=False),
        sa.Column("section", sa.String(10), nullable=False),
        sa.Column("class_date", sa.Date(), nullable=False),
        sa.Column("slot", sa.String(32), nullable=False),
        sa.Column("faculty_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "university_id",
            "subject_id",
            "semester_id",
            "section",
            "class_date",
            "slot",
            name="uq_attendance_session_class",
        ),
    )
    op.create_index("ix_attendance_sessions_university_id", "attendance_sessions", ["university_id"])
    op.create_table(
        "attendance_marks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("university_id", sa.Integer(), sa.ForeignKey("universities.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "session_id", sa.Integer(), sa.ForeignKey("attendance_sessions.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("student_id", sa.Integer(), sa.ForeignKey("students.id", ondelete="CASCADE"), nullable=False),
        sa.Column("aggregate_id", sa.Integer(), sa.ForeignKey("subject_attendance.id"), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("session_id", "student_id", name="uq_attendance_mark_student"),
        sa.CheckConstraint("status IN ('PRESENT', 'ABSENT')", name="ck_attendance_mark_status"),
    )
    for field in ("university_id", "session_id", "student_id"):
        op.create_index(f"ix_attendance_marks_{field}", "attendance_marks", [field])


def downgrade():
    op.drop_table("attendance_marks")
    op.drop_table("attendance_sessions")
