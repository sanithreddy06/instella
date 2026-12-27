"""Published academic exam timetable, separate from completed assessment scores."""
import sqlalchemy as sa
from alembic import op

revision = "0008_academic_schedule"
down_revision = "0007_application_uniqueness"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "academic_schedule_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("university_id", sa.Integer(), sa.ForeignKey("universities.id", ondelete="CASCADE"), nullable=True),
        sa.Column("semester_id", sa.Integer(), sa.ForeignKey("semesters.id", ondelete="CASCADE"), nullable=False),
        sa.Column("subject_id", sa.Integer(), sa.ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("section", sa.String(10), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("scheduled_date", sa.Date(), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("university_id", "semester_id", "subject_id", "section", "kind", "title", "scheduled_date", name="uq_academic_schedule_event"),
    )
    for column in ("id", "university_id", "semester_id", "subject_id", "scheduled_date"):
        op.create_index(f"ix_academic_schedule_events_{column}", "academic_schedule_events", [column])


def downgrade():
    op.drop_table("academic_schedule_events")
