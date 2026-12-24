# KampPro

KampPro is a multi-tenant university platform for student support, academic early warnings, placement readiness, and an assistant that grounds campus answers in authorized documents.

## Capabilities

- Tenant workspaces for students, faculty, mentors, administrators, and placement staff.
- Student records, attendance recovery planning, rule-based alerts, and intervention workflows.
- Career goals, skills and verification, placement readiness, job feeds, and a local PDF/DOCX resume-skill preview.
- Document ingestion, versioned citations, keyword and vector retrieval, and optional grounded Gemini generation.
- Synthetic research benchmarks and a gated, synthetic-only student risk advisory. The predictive model leaves operational alerts on the existing rules.

## Architecture

React, TypeScript, and Vite power the frontend. FastAPI exposes the API under `/api/v1`. SQLAlchemy and Alembic manage PostgreSQL or local SQLite. PostgreSQL uses full-text search and can use pgvector for compatible embeddings. Nginx serves the frontend in Docker, and the production stack uses Redis for rate limiting.

| Path | Contents |
|---|---|
| `backend/` | API, services, Alembic migrations, tests, and research runners |
| `frontend/` | Web client |
| `database/`, `datasets/` | Database initialization, seed tools, and synthetic import templates |
| `docker/`, `docker-compose*.yml` | Development and production containers |
| `documentation/`, `research/` | Architecture, deployment, and research |
| `KAMPPRO_CONTEXT.md` | Engineering handoff and milestone history |

## Local development

Use Python 3.14 and a supported Node.js LTS. Start with a fresh disposable SQLite file. Keep environment files local.

```sh
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
export DATABASE_URL="sqlite:///$(mktemp -d)/kamppro.db"
alembic upgrade head
cd ..
python database/seeds/seed_all.py --if-empty
cd backend
uvicorn app.main:app --reload --port 8000
```

In a second terminal:

```sh
cd frontend
npm ci
npm run dev
```

The frontend runs locally on port 5173. See [deployment guidance](documentation/DEPLOYMENT_GUIDE.md) for demo access, PostgreSQL configuration, and production setup. Apply schema upgrades with `alembic upgrade head` against the intended database.

## Docker and configuration

Copy `.env.example` to `.env`, supply deployment-specific credentials, and run `docker compose up --build` for local development. For deployment, configure `.env.production.example` in a private environment file and use `docker compose --env-file <private-env-file> -f docker-compose.prod.yml up -d --build`. Configure TLS, explicit CORS origins and SMTP through the deployment guide. Keep generated credentials, uploads and database files outside Git.

The default assistant can run without a provider. Enable Gemini egress and approve particular document versions explicitly before using remote generation. Semantic embeddings and a local reranker require separately provisioned models. Resume preview uses no external service.

## Tests and research

```sh
# From backend/
python -m pytest -q
ruff check .
# From frontend/
npm run typecheck
npm run lint
npm run build
```

The backend tests seed a disposable SQLite database by default. If `TEST_DATABASE_URL` is set, it must point to a disposable database because the harness recreates its schema.

See the [research index](research/README.md) for benchmark commands and measured results. Synthetic workloads do not establish live-model accuracy, production performance, or real student outcomes. Resume preview detects catalogue mentions and requires manual skill declaration. Semantic job matching and personalized roadmaps remain planned.
