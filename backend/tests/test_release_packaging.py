"""Exercise the current packager against an isolated clone of an existing commit."""
import hashlib
import subprocess
from pathlib import Path


def test_release_packaging_is_portable_and_rejects_path_versions(tmp_path):
    root = Path(__file__).resolve().parents[2]
    clone = tmp_path / 'release-fixture'
    subprocess.run(['git', 'clone', '--quiet', '--shared', str(root), str(clone)], check=True)
    script = root / 'scripts/make_release.sh'
    rejected = subprocess.run(['bash', str(script), '../outside'], cwd=clone, capture_output=True)
    assert rejected.returncode != 0 and not (tmp_path / 'outside').exists()
    result = subprocess.run(['bash', str(script)], cwd=clone, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    tree = next(path for path in (clone / 'release').iterdir() if path.is_dir())
    entries = (tree / 'MANIFEST.txt').read_text().splitlines()
    assert entries[0].startswith('INSTELLA 1.')
    assert (tree / 'backend/app/core/config.py').is_file()
    assert not (tree / 'backend/.env').exists()
    assert not (tree / 'frontend/node_modules').exists()
    assert not (tree / 'documentation/archive_v0.1').exists()
    for line in entries[4:]:
        digest, name = line.split('  ', maxsplit=1)
        assert hashlib.sha256((tree / name).read_bytes()).hexdigest() == digest
    archive = tree.with_name(tree.name + '.tar.gz')
    assert archive.exists()
    assert archive.with_name(archive.name + '.sha256').read_text().startswith(hashlib.sha256(archive.read_bytes()).hexdigest())
    duplicate = subprocess.run(['bash', str(script)], cwd=clone, capture_output=True)
    assert duplicate.returncode != 0
