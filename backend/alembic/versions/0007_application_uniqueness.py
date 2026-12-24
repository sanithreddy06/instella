"""Prevent concurrent duplicate applications without deleting existing records."""
import sqlalchemy as sa

from alembic import op

revision = '0007_application_uniqueness'
down_revision = '0006_faculty_attendance'
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    duplicates = connection.execute(sa.text(
        'SELECT 1 FROM student_applications GROUP BY student_id, opportunity_id HAVING COUNT(*) > 1 LIMIT 1'
    )).first()
    if duplicates:
        raise RuntimeError('Duplicate placement applications exist. Back up and reconcile them before applying revision 0007; no records were deleted.')
    with op.batch_alter_table('student_applications') as batch:
        batch.create_unique_constraint('uq_student_application_opportunity', ['student_id', 'opportunity_id'])


def downgrade():
    with op.batch_alter_table('student_applications') as batch:
        batch.drop_constraint('uq_student_application_opportunity', type_='unique')
