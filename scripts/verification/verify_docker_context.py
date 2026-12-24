"""Verify Docker build-context exclusions with synthetic fixtures and a scratch image."""
import shutil
import subprocess
import tempfile
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory(prefix='instella-docker-context-') as temporary:
        directory = Path(temporary)
        context = directory / 'context'
        context.mkdir()
        shutil.copyfile(root / '.dockerignore', context / '.dockerignore')
        private = ['.env', '.env.production', 'backend/.env', 'frontend/.env.local', 'backend/.env.development',
                   'local.sqlite', 'nested/data.sqlite3', 'private.key', '.run/runtime.log']
        public = ['app.py', '.env.example', 'backend/.env.example']
        for name in private + public:
            path = context / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('Synthetic fixture only.\n')
        (context / 'Dockerfile').write_text('FROM scratch\nCOPY . /\n')
        exported = directory / 'exported'
        subprocess.run(['docker', 'build', '--quiet', '--output', f'type=local,dest={exported}', str(context)],
                       check=True, capture_output=True)
        assert all(not (exported / name).exists() for name in private)
        assert all((exported / name).exists() for name in public)
        print('Docker context verification passed: 9 private fixtures excluded and 3 public fixtures retained.')


if __name__ == '__main__':
    main()
