"""Exercise the additive revision only on fresh/disposable SQLite copies."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory

from app.core.database import engine

BACKEND = Path(__file__).resolve().parents[1]


def alembic(database, *arguments):
    env = {**os.environ, 'DATABASE_URL': f'sqlite:///{database}', 'ENVIRONMENT': 'test', 'LLM_PROVIDER': 'none'}
    result = subprocess.run([sys.executable, '-m', 'alembic', *arguments], cwd=BACKEND, env=env,
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr


def test_fresh_migration_head_and_drift(tmp_path):
    database = tmp_path / 'fresh.sqlite'
    alembic(database, 'upgrade', 'head')
    alembic(database, 'check')
    with sqlite3.connect(database) as db:
        head = ScriptDirectory.from_config(Config(str(BACKEND / 'alembic.ini'))).get_current_head()
        assert db.execute('SELECT version_num FROM alembic_version').fetchone()[0] == head


@pytest.mark.skipif(engine.dialect.name != 'sqlite', reason='SQLite file-copy regression; PostgreSQL migrations are verified separately.')
def test_upgrade_preserves_legacy_attendance(tmp_path):
    # The source is the harness's disposable synthetic database; writes affect only this copy.
    database = tmp_path / 'legacy-copy.sqlite'
    with sqlite3.connect(engine.url.database) as source, sqlite3.connect(database) as copied:
        source.backup(copied)
        before = copied.execute('SELECT * FROM subject_attendance ORDER BY id').fetchall()
        assert before
    alembic(database, 'stamp', 'head')
    alembic(database, 'downgrade', '0005_document_full_text')
    alembic(database, 'upgrade', 'head')
    with sqlite3.connect(database) as db:
        assert db.execute('SELECT * FROM subject_attendance ORDER BY id').fetchall() == before
        assert db.execute('SELECT COUNT(*) FROM attendance_sessions').fetchone()[0] == 0
        assert db.execute('SELECT COUNT(*) FROM attendance_marks').fetchone()[0] == 0


@pytest.mark.skipif(engine.dialect.name != 'sqlite', reason='SQLite file-copy upgrade guard; PostgreSQL migrations verified separately.')
def test_application_migration_refuses_existing_duplicates_without_deleting_rows(tmp_path):
    database = tmp_path / 'duplicate-application-copy.sqlite'
    with sqlite3.connect(engine.url.database) as source, sqlite3.connect(database) as copied:
        source.backup(copied)
    alembic(database, 'stamp', 'head')
    alembic(database, 'downgrade', '0006_faculty_attendance')
    with sqlite3.connect(database) as db:
        columns = [r[1] for r in db.execute('PRAGMA table_info(student_applications)') if r[1] != 'id']
        names = ','.join(columns)
        db.execute(f'INSERT INTO student_applications ({names}) SELECT {names} FROM student_applications LIMIT 1')
        before = db.execute('SELECT COUNT(*) FROM student_applications').fetchone()[0]
        assert before > 1
    result = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'], cwd=BACKEND,
        env={**os.environ, 'DATABASE_URL': f'sqlite:///{database}', 'ENVIRONMENT': 'test'},
        capture_output=True, text=True, timeout=60)
    assert result.returncode != 0 and 'Duplicate placement applications exist' in result.stderr
    with sqlite3.connect(database) as db:
        assert db.execute('SELECT COUNT(*) FROM student_applications').fetchone()[0] == before
        assert db.execute('SELECT version_num FROM alembic_version').fetchone()[0] == '0006_faculty_attendance'
