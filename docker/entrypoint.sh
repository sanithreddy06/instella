#!/bin/sh
# INSTELLA backend container entrypoint: apply migrations, optionally seed sample data (never in production),
# start the API.
set -e
cd /app
if [ "${INSTELLA_RENDER:-}" = true ]; then
    export ENVIRONMENT=production SEED_DEMO_DATA=false INSTELLA_DEMO_LOGIN=false
    export PUBLIC_APP_URL="${PUBLIC_APP_URL%/}"
    export CORS_ORIGINS="${PUBLIC_APP_URL:?Set your Cloudflare Pages HTTPS origin}"
    if [ "$PUBLIC_APP_URL" = https://instella-6p1.pages.dev ]; then
        export PUBLIC_APP_URL=https://instella.cv
        export CORS_ORIGINS="$CORS_ORIGINS,$PUBLIC_APP_URL"
    fi
    case "${DATABASE_URL:-}" in
        postgresql://*) export DATABASE_URL="postgresql+psycopg://${DATABASE_URL#postgresql://}" ;;
        postgresql+psycopg://*) ;;
        *) echo "Missing PostgreSQL connection URI" >&2; exit 1 ;;
    esac
    case "$DATABASE_URL" in
        *sslmode=require*|*sslmode=verify-full*) ;;
        *) echo "Use the Neon TLS connection string" >&2; exit 1 ;;
    esac
    set -- uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1 --no-access-log
fi
# Fail before touching the database if the configuration is not acceptable for this environment.
python -c "import app.core.config" || { echo "[acedra] Invalid configuration; not starting." >&2; exit 1; }
echo "[acedra] Applying database migrations"
alembic upgrade head
if [ "${SEED_DEMO_DATA:-false}" = "true" ]; then
  echo "[acedra] SEED_DEMO_DATA=true - loading sample universities if the database is empty"
  python database/seeds/seed_all.py --if-empty
fi
if [ "${INSTELLA_RENDER:-}" = true ] && [ -n "${INITIAL_ADMIN_EMAIL:-}" ]; then
    python -m app.bootstrap_admin
fi
exec "$@"
