# Instella

**One intelligence. An entire institution.**

Instella is a configurable university intelligence platform that connects student academic analytics, early-warning
systems, personalised recommendations, skill-gap analysis, AI assistance and intervention tracking into one
institutional workspace.

One shared application serves many universities, and each has its own isolated, configurable workspace. Inside a workspace, five roles (student, faculty, mentor, university
administrator, placement officer) each get a dedicated experience across six connected modules:

1. **Student intelligence & analytics**: records, faculty subject-wise dated attendance, assessments, trends, CSV/XLSX import with column mapping and atomic multi-sheet Smart Setup
2. **Early-warning risk identification**: configurable, explainable rules (no predictive-model claims)
3. **Personalised recommendations**: suggestions that state why, what gap, expected outcome and time, with progress and feedback
4. **Skill gap & placement readiness**: explainable readiness, eligibility-checked opportunities and applications, and evidence-aware learning roadmaps for selected career roles or live jobs
5. **AI assistant**: university mode (cited documents) and personal mode (authorised records only)
6. **Dashboards & interventions**: mentor cases, follow-ups, notes, outcomes, notifications and reports

The Instella team runs a separate **platform workspace** for enquiries, onboarding, tenants, the dedicated employee
assigned to each university, and audited student-data access grants. A public website introduces Instella and
collects institutional enquiries. There is no public sign-up.

> All bundled data is **generated sample data**. The REVA University workspace is a demonstration client: its people,
> records and policy documents were written for this prototype, are not real REVA data, and imply no partnership.

## Local demonstration readiness

For the latest local audit, tested workflows, architecture summary, known limitations and suggested presentation,
see [Demo readiness audit](documentation/DEMO_READINESS_AUDIT.md). The active assistant includes a policy-backed
attendance support brief that combines authorized current records, a calculated recovery plan and cited university
policy evidence. Model generation is optional; local answers are explicitly labeled.

## Quick start

On macOS, double-click **`start.command`** (or run `./start.command` in a terminal). It installs what is
missing on the first run, starts the API and the web app, and opens http://localhost:5173/login. It needs
Python 3.10–3.14 and Node.js 20.19 or newer (CI and production Docker images run Python 3.12 and Node 20). Press Ctrl+C in its window to stop. The manual steps are:

```bash
# backend
cd backend && python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt && cp .env.example .env
cd ..
# Use a fresh, dedicated demo database. Enter a fresh password and keep it private.
export DATABASE_URL="sqlite:///${PWD}/instella-demo.db"
read -s KAMPPRO_DEMO_PASSWORD
export KAMPPRO_DEMO_PASSWORD
python database/seeds/seed_all.py --if-empty
unset KAMPPRO_DEMO_PASSWORD
cd backend && uvicorn app.main:app --reload --port 8000

# frontend (second terminal)
cd frontend && npm install && npm run dev          # open http://localhost:5173
```

Or with Docker (PostgreSQL included): `docker compose up --build`, then open http://localhost:3000.

## Isolated demo

Choose an operator-controlled password of at least 16 characters when seeding a disposable demo. The examples below are generated identities on reserved domains. Keep the password outside source and share it privately with demo operators. Production disables sample seeding and rejects synthetic accounts. Start production with an empty database or an authorized production backup.

| Example sign-in | Walkthrough |
|---|---|
| `aarav.sharma@reva.example` | Open Career, choose a path, review skills and the Roadmap tab, then open a job roadmap when listings are available. |
| `suresh.hegde@reva.example` | Review assigned mentees and their early warnings. |
| `anitha.rao@reva.example` | Review the university workspace, students and alerts. |
| `superadmin@acedra.example` | Open the separate platform workspace for university onboarding. |

For one-click local demo sign-in, save `INSTELLA_DEMO_LOGIN=true` and the same private `KAMPPRO_DEMO_PASSWORD` used to seed the demo in the ignored `backend/.env` file. The backend loads these settings automatically on restart. The login page then offers all six synthetic accounts. Selection uses the server-held password through normal authentication. The adapter accepts loopback requests only and is disabled in production. Keep the password out of frontend settings and source control. Normal accounts use the existing email/password and invitation flows.

The career summary is local by default. An optional HTTPS provider requires operator enablement and a student's approval for each request. The UI discloses the provider and fields before sending. Resume review and roadmaps run locally. [Deployment and data egress](documentation/DEPLOYMENT_GUIDE.md) · [Research index](research/README.md)

## Repository

```
instella/
├── backend/          FastAPI · SQLAlchemy · Alembic
│   ├── app/          api/ · core/ (tenancy.py, access.py, config.py) · models/ · schemas/ · services/ · repositories/
│   │                 legal_content/ (bundled draft Terms, Privacy and Cookie policies)
│   ├── alembic/      migrations (0001 baseline, 0002 legal & contact, 0003 lockout & email queue, 0004 provenance, 0005 GIN full-text)
│   ├── scripts/      export_openapi.py · retrieval, grounding, risk & career evaluation harnesses
│   └── tests/        isolation, roles, workflows, business rules, response privacy, assistant grounding, career & risk
├── frontend/         React · TypeScript · Vite · Tailwind · Recharts · Lucide
│   ├── public/       favicon, touch icon, share image (PNG + SVG source)
│   └── src/          types/ · lib/ (incl. consent, site) · components/ (brand, ui, shell, access, charts, chat, career-roadmap, legal) · pages/
├── database/         seeds/ (sample universities; refused in production), backup_db.sh, restore_db.sh
├── datasets/         sanitized sample CSV/JSON files for trying the import centre
├── docker/           Dockerfiles, entrypoint (migrate → optional seed), nginx
├── documentation/    ARCHITECTURE · SECURITY_AND_RBAC · DEPLOYMENT_GUIDE · KNOWN_LIMITATIONS ·
│                     V1_RELEASE_CHECKLIST · INSTELLA_REBRANDING · RELEASE_VERIFICATION · archive_v0.1/
├── research/         reproducible P4, P5A and P5B research reports, datasets and JSON results
├── scripts/          make_release.sh · scan_git_history.py · verification/
├── .github/workflows/ci.yml   lint, tests on SQLite and PostgreSQL, audits, secret scanning, image builds
├── docker-compose.yml · docker-compose.prod.yml
└── .env.example · .env.production.example · .secrets.baseline · .gitleaksignore
```

## Tests and checks

```bash
# backend (from backend/)
python -m pytest -q                                          # 241 tests (SQLite by default)
TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/acedra_test python -m pytest -q   # same, on PostgreSQL
ruff check .                                                  # lint (config in backend/ruff.toml)
pip-audit -r requirements.txt                                 # dependency vulnerabilities (pip install pip-audit)

# frontend (from frontend/)
npm run typecheck      # TypeScript
npm run lint           # ESLint
npm run build          # production build
npm audit              # dependency vulnerabilities (0 at this release)

# repository (from the root)
python scripts/scan_git_history.py     # credentials in any commit
./scripts/make_release.sh              # clean release directory and archive in release/
npm run gen:api        # regenerate src/types/openapi.ts after changing backend schemas (backend venv active)
```

The backend suite covers cross-tenant attacks, role escalation, scope checks for every role, the enquiry →
activation workflow, invitations, password reset, token revocation, assistant grounding, the risk, readiness and
recommendation rules, and checks that no response exposes internal fields. It runs on SQLite and PostgreSQL 16.

See `documentation/ARCHITECTURE.md` for how the code is organised (request layers, module map, conventions).

## Public website and legal pages

Public routes: `/`, `/about`, `/solutions`, `/security`, `/faq`, `/contact`, `/enquire`, `/accessibility` and
`/legal/terms|privacy|cookies` (with version history). There is no public registration and no public chatbot.
Legal links appear in the public footer, on sign-in and invitation pages and at the foot of every workspace.
Users accept the current Terms and Privacy versions when activating an invitation, or when prompted after signing
in; each acceptance stores user, university, document, version, context and time. Instella super administrators
manage versions under **Platform → Legal documents**; the website's contact messages arrive under
**Platform → Contact messages**. The bundled legal text is a draft for legal review.

## Upgrading a database seeded before the rename

Databases seeded while the product was called RIO keep working. To update the synthetic demo logins
(`@rio-platform.example` → `@acedra.example`) and demo codes without touching anything else:

```bash
python database/seeds/rebrand_demo_data.py           # dry run
python database/seeds/rebrand_demo_data.py --apply
```

## Name history

Instella began as the "Smart Campus Intelligence" prototype (v0.1) and was developed under the names "RIO", "ACEDRA" and "KampPro" before being renamed to Instella.
A few internal identifiers keep legacy names for compatibility (see `documentation/KNOWN_LIMITATIONS.md` and `documentation/INSTELLA_REBRANDING.md`).

## Status

**Version 1.0.0-rc.1 — release candidate.** The proposed final tag is `v1.0.0`. See the [release checklist](documentation/V1_RELEASE_CHECKLIST.md) for current staging evidence and open release gates, and the [architecture guide](documentation/ARCHITECTURE.md) for the workspace and service layout.

## Quality verification

Final stabilisation has disposable SQLite/PostgreSQL regression coverage, a real 2,000-student synthetic import, six-role navigation, browser checks at 320–1440 px, and production-container/TLS/Redis/SMTP/backup verification. See [verification evidence](documentation/RELEASE_VERIFICATION.md) for exact results and limits. Production approval still depends on the target environment and legal/institutional sign-off.

## Live assistant analytics

The authenticated assistant handles attention rankings, attendance concerns, adjacent-term SGPA changes, multiple unresolved alerts, comparisons and department problem summaries using permitted live records. Ask “Rank my mentees by urgency” or “Show students whose performance has improved.” Result cards include evidence, score contributions, data limitations, update times and student-profile links. The existing mentor priority panel shares the same calculation.

Attention scores are a disclosed 1–10 review heuristic using configured institutional rules and stored review state. They do not predict outcomes or make support decisions. Missing evidence can produce an unscored result. CGPA history is unavailable, so performance-change answers explicitly use SGPA. Placement comparisons request a common target role through existing readiness workflows.

Policy questions retain document retrieval. Mixed questions retrieve authorized policy evidence separately using public topic terms; student records and names are excluded from that document-generation query. No additional model or provider is required.

## Final stabilisation and production handoff

See [final verification](documentation/FINAL_STABILISATION.md) for current counts, scope and limitations.
Deployment uses the existing single-host Docker/Compose arrangement in the
[instella.cv instructions](documentation/DEPLOYMENT_GUIDE.md#10-deploying-instellacv), with PostgreSQL,
Redis, HTTPS Nginx and same-origin `/api/v1`. Production refuses demo/synthetic sign-in. Secrets are runtime
settings; only public contact settings are frontend build arguments. Gemini remains optional and offline
answers continue without a key. No live domain deployment is claimed by repository verification.
