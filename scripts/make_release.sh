#!/bin/bash
# ==============================================================================
# Build a clean INSTELLA release directory and archive from the committed state of the repository.
#
#   ./scripts/make_release.sh [version]        (default: the VERSION in backend/app/core/config.py)
#
# Output (in ./release, which is git-ignored):
#   release/instella-<version>/            the release tree
#   release/instella-<version>/MANIFEST.txt   every file with its SHA-256
#   release/instella-<version>.tar.gz      the same tree as one archive, plus its .sha256
#
# Only files tracked by Git are included, so nothing ignored can leak in: no .git, databases, backups,
# recovery archives, caches, node_modules, .env files, TLS material or .DS_Store. The v0.1 documentation
# archive is left out as well. The script refuses to run with uncommitted changes and re-checks the result.
# ==============================================================================
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

VERSION="${1:-$(python3 - <<'PYVERSION'
import pathlib
import re
text = pathlib.Path("backend/app/core/config.py").read_text()
print(re.search(r'^ *VERSION: str = "([^"\n]+)"', text, re.M)[1])
PYVERSION
)}"

if [[ ! "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+(-[A-Za-z0-9.-]+)?$ ]]; then
    echo "Error: use a semantic version without paths or shell characters." >&2
    exit 1
fi

if [ -n "$(git status --porcelain)" ]; then
    echo "Error: uncommitted changes. Commit or stash them; a release is built from a commit." >&2
    exit 1
fi

NAME="instella-$VERSION"
OUT="release/$NAME"
mkdir -p release
if [ -e "$OUT" ] || [ -e "release/$NAME.tar.gz" ]; then
    echo "Error: release/$NAME already exists. Move it away or choose another version." >&2
    exit 1
fi
mkdir "$OUT"
git archive --format=tar HEAD -- . ':(exclude)documentation/archive_v0.1' | tar -x -C "$OUT"

# Belt and braces: fail if anything that must never ship is present.
FORBIDDEN=$(cd "$OUT" && find . \( -name '.git' -o -name '*.db' -o -name '*.sqlite3' -o -name '*.gz' -o -name '*.tgz' \
    -o -name '.DS_Store' -o -name '__pycache__' -o -name '*.pyc' -o -name 'node_modules' -o -name '.ruff_cache' \
    -o -name '.pytest_cache' -o -name '_recovery' -o -name 'backups' -o -name '*.pem' -o -name '*.log' -o -name '*.tmp' \
    -o -name '*.sqlite' -o -name '*.db-*' -o -name '*.sqlite-*' -o -name '*.key' -o -name '*.p12' -o -name '*.pfx' -o -name 'credentials.json' -o -type l -o -name '.venv' -o -name 'venv' -o -name '.env' -o -name '.env.production' -o \( -name '.env.*' ! -name '.env.example' ! -name '.env.production.example' \) -o -name 'dist' \) -print)
if [ -n "$FORBIDDEN" ]; then
    echo "Error: files that must not be released were found:" >&2; echo "$FORBIDDEN" >&2
    exit 1
fi

{
    echo "INSTELLA $VERSION"
    echo "Commit: $(git rev-parse HEAD)"
    echo "Built:  $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo
    python3 - "$OUT" <<'PYHASH'
import hashlib
import pathlib
import sys
root = pathlib.Path(sys.argv[1])
for path in sorted(root.rglob("*")):
    if path.is_file() and path.name != "MANIFEST.txt":
        print(hashlib.sha256(path.read_bytes()).hexdigest(), " " + path.relative_to(root).as_posix())
PYHASH
} > "$OUT/MANIFEST.txt"

tar -czf "release/$NAME.tar.gz" -C release "$NAME"
python3 - "release/$NAME.tar.gz" <<'PYHASH'
import hashlib
import pathlib
import sys
path = pathlib.Path(sys.argv[1])
path.with_name(path.name + ".sha256").write_text(hashlib.sha256(path.read_bytes()).hexdigest() + "  " + path.name + "\n")
PYHASH

echo "Release directory: $OUT ($(find "$OUT" -type f | wc -l) files, $(du -sh "$OUT" | cut -f1))"
echo "Release archive:   release/$NAME.tar.gz ($(du -h "release/$NAME.tar.gz" | cut -f1))"
