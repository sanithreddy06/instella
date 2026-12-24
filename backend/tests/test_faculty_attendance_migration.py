"""Exercise the additive revision only on fresh/disposable SQLite copies."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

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
        assert db.execute('SELECT version_num FROM alembic_version').fetchone()[0] == '0006_faculty_attendance'


def test_upgrade_preserves_legacy_attendance(tmp_path):
    # The source is the harness's disposable synthetic database; writes affect only this copy.
    database = tmp_path / 'legacy-copy.sqlite'
    with sqlite3.connect(engine.url.database) as source, sqlite3.connect(database) as copied:
        source.backup(copied)
        copied.execute('DROP TABLE attendance_marks')
        copied.execute('DROP TABLE attendance_sessions')
        before = copied.execute('SELECT * FROM subject_attendance ORDER BY id').fetchall()
        assert before
    alembic(database, 'stamp', '0005_document_full_text')
    alembic(database, 'upgrade', 'head')
    with sqlite3.connect(database) as db:
        assert db.execute('SELECT * FROM subject_attendance ORDER BY id').fetchall() == before
        assert db.execute('SELECT COUNT(*) FROM attendance_sessions').fetchone()[0] == 0
        assert db.execute('SELECT COUNT(*) FROM attendance_marks').fetchone()[0] == 0
