# Deployment guide

## 1. Local development (no Docker)

Requirements: Python 3.10–3.14 (CI and production Docker images use Python 3.12) and Node 20.19 or newer.

```bash
# backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt          # runtime + pytest + ruff
cp .env.example .env                      # SQLite by default
cd ..
# Set DATABASE_URL explicitly to a fresh, disposable demo database.
# Set KAMPPRO_DEMO_PASSWORD privately before seeding.
python database/seeds/seed_all.py --if-empty
cd backend && uvicorn app.main:app --reload --port 8000

# frontend (new terminal)
cd frontend
npm install
npm run dev                                # http://localhost:5173 (proxies /api to :8000)
```

API docs are at http://localhost:8000/docs (disabled in production). In development, emails are not sent. Super
administrators can read invitation and reset links in **Platform → Email outbox**.

## 2. Docker (local stack with PostgreSQL)

```bash
docker compose up --build
# frontend http://localhost:3000 · API http://localhost:8000
```

The backend entrypoint runs `alembic upgrade head`. Local Compose starts empty by default and binds its published ports to loopback. On a dedicated demo stack, provide a private `KAMPPRO_DEMO_PASSWORD` and set `SEED_DEMO_DATA=true` to seed only when there are no universities. The demo password must be at least 16 characters. Production leaves demo seeding disabled and rejects synthetic logins and tokens. Keep demo database snapshots separate from production backup and restore.

## 3. Production

1. `cp .env.production.example .env.production` and fill in every value. In production the API checks its
   configuration before it touches the database and **refuses to start** with any of the following, so a
   development setting cannot reach a live system:

   | Refused in production | Why |
   |---|---|
   | `SECRET_KEY` missing, shorter than 32 characters, the built-in development value, or trivially repetitive | Tokens could be forged |
   | `DATABASE_URL` pointing at SQLite, or containing a development password | Not a production database |
   | `CORS_ORIGINS` of `*`, or any origin or `PUBLIC_APP_URL` on `localhost` / `127.0.0.1` | Development origins |
   | `PUBLIC_APP_URL` not starting with `https://` | Invitation and reset links would be sent over plain HTTP |
   | `EMAIL_PROVIDER` other than `smtp`, or no `SMTP_HOST` | With `log`, invitations and resets are never delivered |
   | `EMAIL_FROM` left at the built-in `acedra.local` or `kamppro.local` address | Mail would be rejected or misattributed |
   | `SEED_DEMO_DATA=true` | Sample data belongs in a separate demo environment |
   | `ALLOW_INSECURE_DEV_SECRET=true` | Development-only switch |

   The seed script itself also refuses to run with `ENVIRONMENT=production`. The API documentation pages
   (`/docs`, `/redoc`) and the OpenAPI schema are not served in production. Use a database password made of
   letters and digits: the compose file places it inside a connection URL.
2. **TLS certificate.** Nginx terminates HTTPS itself and will not start without a certificate. Put
   `fullchain.pem` and `privkey.pem` for your hostname in `TLS_CERT_DIR` (default `./docker/certs`, git-ignored):
   * from your certificate authority, or
   * from Let's Encrypt: port 80 serves `/.well-known/acme-challenge/` from `ACME_WEBROOT` (default
     `./docker/acme`), so `certbot certonly --webroot -w ./docker/acme -d your.host` works once the stack is up
     with a temporary certificate; copy the issued files into `TLS_CERT_DIR` and run
     `docker compose -f docker-compose.prod.yml exec frontend nginx -s reload`. Renew the same way.
   * for a local smoke test only: `./docker/make-selfsigned-cert.sh localhost`.
   If a load balancer already terminates TLS in front of this stack, it must forward to port 443 and you
   should restrict who can reach the stack directly: the API trusts the address Nginx reports.
3. `docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build`
4. Migrations run on start. Demo data is never loaded in production (`SEED_DEMO_DATA=false`). The stack also
   starts Redis, which holds the rate-limit counters shared by the API workers.
5. Create the first INSTELLA super administrator once. There is no sign-up, by design:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.production exec -T backend python - <<'PY'
from app.core.database import SessionLocal
from app.core.tenancy import TenantScope, set_session_scope
from app.models import EmployeeProfile, Role
from app.services.invitation_service import InvitationService
db = SessionLocal(); set_session_scope(db, TenantScope(bypass=True))
for n, d in [("platform_admin", "INSTELLA Super Administrator"), ("platform_employee", "INSTELLA Employee"),
             ("student", "Student"), ("faculty", "Faculty"), ("mentor", "Mentor"),
             ("admin", "University Administrator"), ("placement_officer", "Placement Officer")]:
    db.query(Role).filter_by(name=n).first() or db.add(Role(name=n, display_name=d, permissions=[]))
db.flush()
u, _, _ = InvitationService(db).create_user_with_invitation(
    email="you@your-company.example", full_name="Your Name", role="platform_admin", university=None, invited_by=None)
db.add(EmployeeProfile(user_id=u.id, employee_code="ACD-0001")); db.commit()
print("Invitation emailed to", u.email)
PY
```

6. Set public `VITE_*` values in the root `.env.production` before building. Compose passes only the six
   documented public organisation/contact fields as frontend build arguments. Private frontend `.env` files
   are deliberately excluded from Docker and are not a production configuration mechanism. Contact defaults
   are contact@instella.cv, 9066869919 and Bengaluru; an unset legal operator name is not invented.
   Keep `LEGAL_ACCEPTANCE_ENFORCED=true`. Rebuild the frontend after changing a public build argument.
7. Have the bundled legal drafts reviewed, then publish approved versions from **Platform → Legal documents**
   (draft → approve with a recorded note → publish with an effective date). Users are asked to accept new Terms and
   Privacy versions the next time they use INSTELLA.
8. Set `PUBLIC_APP_URL` to the public HTTPS origin so invitation and reset links are correct.

> **Image build and Compose verification.** Both production images (`docker/Dockerfile.backend.prod` and `docker/Dockerfile.frontend.prod`) were built and verified against a disposable PostgreSQL 16 + pgvector, Redis, and self-signed TLS Compose stack. The backend refused insecure default production settings, ran under Gunicorn 23.0.0, served `GET /health` and `GET /ready` with HTTP 200, disabled `/api/v1/openapi.json` (404), enforced CORS allow/deny headers, and enforced Redis-backed login rate limiting (HTTP 429 after exhausting `AUTH_RATE_LIMIT`). Nginx redirected HTTP to HTTPS (301) and returned HSTS, CSP, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, and `Permissions-Policy`. Backup and restore (`database/backup_db.sh` and `database/restore_db.sh`) were rehearsed against disposable PostgreSQL 16. Replace the self-signed certificate with a CA/Let's Encrypt certificate and repeat the restore rehearsal on your target infrastructure before going live.

### Optional providers

| Setting | Values | Notes |
|---|---|---|
| `LLM_PROVIDER` | `none`, `openai_compatible`, `anthropic`, `ollama`, `gemini` | With `none`, answers are extractive and labelled as offline. `gemini` also requires `GEMINI_ALLOW_EGRESS=true`, `GEMINI_MODEL`, `GEMINI_API_KEY`, and `GEMINI_APPROVED_DOCUMENTS` |
| `EMBEDDING_PROVIDER` | `lexical`, `openai_compatible`, `ollama` | Reindex documents after changing |
| `EMAIL_PROVIDER` | `log`, `smtp` | `log` never sends mail |
| `LEGAL_ACCEPTANCE_ENFORCED` | `false`, `true` | `true`: workspace API requests return 428 until the current Terms and Privacy versions are accepted |
| `CONTACT_RATE_LIMIT` | e.g. `5/hour` | Public contact form, per client address |
| `RATE_LIMIT_STORAGE_URI` | `memory://`, `redis://host:6379/0` | Must be a shared store when more than one worker or instance runs (the production compose file sets Redis) |
| `LOGIN_MAX_FAILED_ATTEMPTS`, `LOGIN_LOCKOUT_MINUTES` | default `5`, `15` | Consecutive failed sign-ins before an account is locked, and for how long. A password reset unlocks it |
| `EMAIL_MAX_ATTEMPTS`, `EMAIL_RETRY_INTERVAL_SECONDS` | default `5`, `60` | Retry policy for queued email |

### Optional career summary

`GET /api/v1/career/coach` always returns a local summary. With `CAREER_COACH_ALLOW_EGRESS=true`, an HTTPS OpenAI-compatible endpoint, configured model and key, a signed-in student may approve a single request through `POST /api/v1/career/coach`. The confirmation binds to the destination origin shown in the UI. It sends the selected role, saved skill names for that role, a rounded readiness percentage, listing count and up to three learning suggestions. It sends no resume bytes or raw resume text, student IDs, email addresses, location field or authentication tokens to the provider. Provider authentication uses the operator's key. Redirects and environment proxies are disabled. Declining, missing configuration, an origin mismatch, or a provider failure leaves the local summary. Approval is not stored. Provider retention and downstream processing depend on the operator's provider terms. Preview and roadmap processing do not use the summary provider. Public listing search continues to use public role/skill and optional location filters.

## 4. Database migrations

```bash
cd backend
alembic upgrade head        # apply
alembic check               # verify models and migrations match
alembic revision --autogenerate -m "describe change"   # after changing models
```

| Revision | Adds |
|---|---|
| `0001_rio_baseline` | The multi-tenant schema |
| `0002_legal_contact` | `legal_documents`, `legal_acceptances`, `contact_messages` (new tables only; no existing data is changed) |
| `0003_lockout_email_queue` | Sign-in lockout and email retry metadata |
| `0004_document_provenance` | Structured source sections and published index generations |
| `0005_document_full_text` | PostgreSQL GIN expression index for document keywords |
| `0006_faculty_attendance` | Dated attendance sessions, student marks and duplicate protection |
| `0007_application_uniqueness` | Unique student/opportunity application pairs; aborts on existing duplicates without deleting them |

A local development database created with `AUTO_CREATE_SCHEMA=true` may have no `alembic_version` table.
Startup can add new tables and selected columns, but **does not add constraints to existing tables**.
Do not blindly stamp such a database at revision 0001 or at head: its actual schema must first be compared
on a backup copy. Adopt the revision that matches the inspected schema, then rehearse the remaining upgrades
and run `alembic check` on that copy. Never reset a working database to adopt Alembic.

Fresh production databases use `alembic upgrade head` through the container entrypoint; existing
Alembic-managed databases upgrade normally. Revision 0007 refuses duplicate application pairs before
changing the table. Back up and review those records; it never chooses which application to delete.
SQLite implements this constraint with Alembic's batch-table operation; rehearse on a copy first.
The current regression suite checks row preservation and duplicate refusal on disposable copies.
The first request that needs a legal document publishes the bundled provisional version `0.1-draft`.

`0001_rio_baseline` replaces the prototype's migrations, which were incomplete (modules 1 and 6 created no
tables). Existing v0.1 databases are not upgraded in place: re-seed for the prototype, or export and import real
data through the import centre.

## 5. Backup and restore

Both scripts need the PostgreSQL client tools (`pg_dump`, `psql`) of the same major version as the server (16).

**Back up**

```bash
DATABASE_URL=postgresql://user:pass@host:5432/acedra ./database/backup_db.sh /secure/backups
```

This writes `acedra_pg_<timestamp>.sql.gz` (a plain SQL dump without ownership or privilege statements, readable
only by its owner), verifies that the archive can be read back, records its SHA-256 in a `.sha256` file beside
it, and removes INSTELLA backups in that directory older than `BACKUP_RETENTION_DAYS` (default 14). If `pg_dump`
fails, nothing is written and the script exits with an error.

With the production compose stack the database publishes no port, so run the dump inside the database container
and compress it on the host:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.production exec -T db \
  pg_dump --no-owner --no-privileges -U acedra acedra | gzip -9 > /secure/backups/acedra_pg_$(date +%Y%m%d_%H%M%S).sql.gz
```

Schedule it daily (cron or a systemd timer), copy the files off the server, and keep them encrypted: a backup
contains every student record.

**Restore** (always into a new, empty database first)

```bash
createdb -O acedra acedra_restored
DATABASE_URL=postgresql://user:pass@host:5432/acedra_restored ./database/restore_db.sh /secure/backups/acedra_pg_<timestamp>.sql.gz
```

The restore checks the archive and its checksum, refuses a target that already has tables (unless `--force`),
runs in a single transaction and stops at the first error, so a failed restore leaves the target unchanged.
Check the result (`alembic current` should report the head revision; sign in), then point `DATABASE_URL` at the
restored database and restart the API. Inside the compose stack:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.production stop backend
docker compose -f docker-compose.prod.yml --env-file .env.production exec -T db createdb -U acedra acedra_restored
gunzip -c /secure/backups/acedra_pg_<timestamp>.sql.gz | docker compose -f docker-compose.prod.yml --env-file .env.production \
  exec -T db psql -U acedra -d acedra_restored --set ON_ERROR_STOP=1 --single-transaction
# then set POSTGRES_DB=acedra_restored in .env.production and start the backend again
```

`scripts/verification/compare_postgres_databases.py <source-url> <restored-url>` compares two databases table by
table (row counts and content hashes) and their sequences. A restore test with it is part of the release
verification (`documentation/RELEASE_VERIFICATION.md`). **Repeat a restore test on your own infrastructure
before going live, and at least quarterly.**

For SQLite (development only) the scripts copy `acedra.db` (or `$SQLITE_PATH`); a restore first keeps the
existing file as `acedra.db.before-restore-<timestamp>`.

## 6. Health

* `GET /health`: process is up
* `GET /ready`: database reachable; reports the configured AI and email providers

## 7. Tests and security checks

```bash
cd backend && python -m pytest -q --ignore=tests/benchmark_performance.py
# Set TEST_DATABASE_URL privately to a dedicated disposable database.
# The test harness drops and recreates its schema. Never use an app, staging-demo or production database.
python -m pytest -q --ignore=tests/benchmark_performance.py
cd frontend && npm run lint && npm run typecheck && npm run build

# dependency vulnerabilities
pip install pip-audit && pip-audit -r backend/requirements.txt
cd frontend && npm audit

# secrets: working tree against the reviewed baseline, then every commit in the history
pip install detect-secrets==1.5.0
git ls-files -z -- . ':!documentation/archive_v0.1' ':!frontend/package-lock.json' ':!frontend/src/types/openapi.ts' \
  | xargs -0 detect-secrets-hook --baseline .secrets.baseline
python scripts/scan_git_history.py
```

`.secrets.baseline` lists the known development placeholders (the built-in development secret, historical test fixture values and example connection strings); each entry has been reviewed. A new finding fails the
check: remove the secret (and rotate it if it was ever real), or, for a new placeholder, regenerate the baseline
with `detect-secrets scan` using the same exclusions and review the difference.

`.github/workflows/ci.yml` runs all of this on every push and pull request: Ruff, `alembic check`, the tests on
SQLite and on PostgreSQL 16, the frontend lint, typecheck and build, `pip-audit`, `npm audit`, detect-secrets,
the history scanner, gitleaks, and a build of both production images.

### Disposable PostgreSQL acceptance

Use a dedicated `pgvector/pgvector:pg16` container with a random password, loopback-only port and a new database. In that database, install the `vector` extension and run `alembic upgrade head`, `alembic current` and `alembic check`. Verify that `pg_indexes` contains `ix_document_chunks_full_text` on `document_chunks`. Revision 0005 owns that expression index and ORM drift checking excludes it. Start the API with schema auto-creation disabled, sign in with isolated demo credentials, and run the checklist. Use a separate database in the same disposable container for pytest if needed. After testing, stop the temporary API and remove only the named disposable container and its private working files. See [current release evidence](V1_RELEASE_CHECKLIST.md).

## 8. Building a release

```bash
./scripts/make_release.sh            # version from backend/app/core/config.py
```

The script builds `release/instella-<version>/` and `release/instella-<version>.tar.gz` from the current commit. Only
tracked files are included, so no Git metadata, database, backup, recovery archive, cache, `.env` file or TLS
material can be in it; the v0.1 documentation archive is left out too. It refuses to run with uncommitted
changes, re-checks the output for forbidden files, and writes `MANIFEST.txt` with the SHA-256 of every file.

## 9. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Backend container exits at once with `Invalid INSTELLA configuration: …` | The message lists every refused setting (see the table in section 3). Fix `.env.production` and start again; nothing was changed in the database |
| `required variable … is missing a value` from `docker compose` | A mandatory value in `.env.production` is empty (`SECRET_KEY`, `POSTGRES_PASSWORD`, `CORS_ORIGINS`, `PUBLIC_APP_URL`, `EMAIL_FROM`, `SMTP_HOST`), or `--env-file .env.production` was left off the command |
| Frontend container restarts; log shows `cannot load certificate "/etc/nginx/certs/fullchain.pem"` | No certificate in `TLS_CERT_DIR`. Add `fullchain.pem` and `privkey.pem`, or run `./docker/make-selfsigned-cert.sh` for a smoke test |
| Backend unhealthy; log shows a database authentication or connection error | `POSTGRES_PASSWORD` differs from the one the database volume was first created with, or it contains characters that break the URL (`@ : / ? #`). Use letters and digits |
| Invitation or reset email never arrives | Platform → Email outbox shows each message as `queued`, `sent` or `failed` with the relay's error and the number of attempts. Failed messages are retried up to `EMAIL_MAX_ATTEMPTS`; fix the SMTP settings and they go out on the next pass |
| Sign-in answers 429 "Too many failed sign-in attempts" | The account is locked for `LOGIN_LOCKOUT_MINUTES` after `LOGIN_MAX_FAILED_ATTEMPTS` wrong passwords. Wait, or use "Forgot password": a reset unlocks it |
| Any request answers 429 with a rate-limit message | More than the allowed requests from one address (sign-in 20/minute, everything else 240/minute). If every user shares one limit, the API is not seeing real visitor addresses: it must be reached only through the bundled Nginx |
| API answers 428 after signing in | A newer Terms or Privacy version has been published and `LEGAL_ACCEPTANCE_ENFORCED=true`. The web app shows the acceptance screen; API clients call `GET /auth/legal-status` then `POST /auth/legal-acceptances` with the current version of **both** documents |
| 409 "This conflicts with an existing record" | A unique value is already in use (USN, employee ID, department or subject code, email) |
| `alembic check` reports differences after an upgrade | Run `alembic upgrade head`. A development database created by the app itself has no `alembic_version`; see section 4 |
| Sample data does not load in Docker | It loads only when `SEED_DEMO_DATA=true`, the environment is not production, and the database has no universities yet |
| Sign-in page shows no demo accounts | The selector requires a responding local development API with `INSTELLA_DEMO_LOGIN=true`, an operator-provided demo password and synthetic accounts. Check `/api/v1/auth/demo`; production always disables it |
| Restore refuses with "the target database already has N table(s)" | By design. Restore into a new, empty database, or pass `--force` |

Each run creates and seeds its own isolated database.

## Quality repair deployment notes

Keep the ignored backend/.env, runtime databases, key material and logs outside release artifacts. Docker context exclusions now cover nested local environment files and SQLite data, with a synthetic scratch-build verification script at scripts/verification/verify_docker_context.py.

The release script uses Python SHA-256 generation for Linux and macOS compatibility, reads the configured version without importing application settings, rejects path-like version arguments and refuses an existing output directory. It still requires a clean reviewed commit. The regression builds only from an isolated clone of an existing commit and creates no tag or public release.

Mentor meeting preparation uses local templates. Only the optional career summary and separately approved campus document generation have their documented student-data/document egress paths. Apply provider configuration only after institutional and legal approval.

## 10. Deploying instella.cv

The supported arrangement is one Linux Docker host running the existing Nginx, FastAPI/Gunicorn,
PostgreSQL 16/pgvector and Redis stack. Only ports 80/443 are public; do not publish PostgreSQL, Redis or
backend port 8000. The frontend calls the same-origin `/api/v1` proxy. Internal loopback health URLs are
intentional and are not public API configuration.

1. Point the `instella.cv` DNS A record at the host's public IPv4 address. Add AAAA only when IPv6 routing
   works. Configure `www` only if you also obtain its certificate and include its origin as needed.
2. Install Docker Engine/Compose on that host, clone the reviewed Instella commit, and copy
   `.env.production.example` to a private root `.env.production` (`chmod 600`). Generate separate random
   database/JWT secrets locally; set a real SMTP relay, sender and credentials. Never copy the local demo
   database, demo password or backend development `.env` to production. The template already uses
   `PUBLIC_APP_URL=https://instella.cv` and the matching explicit CORS origin.
3. Obtain a CA certificate before starting Nginx. With host Certbot installed and port 80 available:

   ```bash
   sudo certbot certonly --standalone -d instella.cv
   sudo install -d -m 700 /etc/instella/certs
   sudo install -m 644 /etc/letsencrypt/live/instella.cv/fullchain.pem /etc/instella/certs/fullchain.pem
   sudo install -m 600 /etc/letsencrypt/live/instella.cv/privkey.pem /etc/instella/certs/privkey.pem
   ```

   Set `TLS_CERT_DIR=/etc/instella/certs`. Copy the resolved files: mounting only a Let's Encrypt `live`
   directory leaves its relative symlinks pointing outside the container mount. Configure the Certbot
   renewal deploy hook to repeat these copies and run `docker compose ... exec -T frontend nginx -s reload`.
   After the stack starts, switch renewal from standalone (which cannot bind occupied port 80) to the
   existing ACME webroot, using the absolute path to your checkout's `docker/acme` directory:

   ```bash
   mkdir -p docker/acme
   sudo certbot reconfigure --cert-name instella.cv --webroot --webroot-path "$PWD/docker/acme"
   sudo certbot renew --dry-run
   ```

   If `ACME_WEBROOT` is customised, use that absolute host path instead. Install/test the certificate-copy
   and Nginx-reload deploy hook as well; a successful challenge alone does not update the mounted copies.
   See [Certbot's renewal documentation](https://eff-certbot.readthedocs.io/en/stable/using.html#renewing-certificates).
4. Build/start from the checkout, supplying the private root environment file:

   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build --wait
   docker compose -f docker-compose.prod.yml --env-file .env.production exec -T backend alembic current
   docker compose -f docker-compose.prod.yml --env-file .env.production exec -T backend alembic check
   curl --fail https://instella.cv/health
   curl --fail https://instella.cv/ready
   ```

   Current head is `0007_application_uniqueness`. The entrypoint applies migrations before workers start.
   Back up an existing managed database before an upgrade; use a fresh database for a new installation.
5. Bootstrap the owner invitation using section 3 with your real owner mailbox, accept it via delivered
   SMTP, publish reviewed legal versions, then onboard the institution through the existing workflow.
   Verify a real invitation and reset email, tenant isolation, current teaching assignments/term dates,
   attendance and the offline assistant before enabling an optional provider.
6. Schedule the section 5 PostgreSQL backup and rehearse restoration to a new empty database. Keep encrypted
   off-host copies and establish uptime/error alerts and an operator contact.

Gemini is already optional through the existing fixed HTTPS REST adapter. Default `LLM_PROVIDER=none`
keeps grounded offline passages and local live-data answers. An operator may set `GEMINI_API_KEY`,
`GEMINI_MODEL`, `GEMINI_ALLOW_EGRESS=true` and exact approved document versions only after reviewing the
provider/data policy. No live Gemini call or new SDK dependency was introduced in final stabilisation.

Smart Setup accepts up to ten files and 10,000 combined rows, bounds workbook expansion, validates the whole
plan before execution and runs off the API event loop. Nginx permits up to 30 minutes for authenticated
import responses; the overall request body cap remains 12 MB. Standard CSV/XLSX row imports deliberately
retain their existing per-row savepoints and explicit partial-completion reports. Legacy binary `.xls`
files must be exported as `.xlsx`. Large imports remain request-bound, not durable background jobs.
Attendance corrections use `FACULTY_ATTENDANCE_EDIT_WINDOW_HOURS` (24 by default, measured from UTC midnight).

The local disposable staging checks do not establish that this domain is deployed. Final DNS resolution,
server credentials, CA issuance, real SMTP delivery and target-host backup/monitoring checks are owner actions.

For step-by-step local key/model and approved-document configuration, see [GEMINI_SETUP.md](GEMINI_SETUP.md).

### Feature activation on the production host

Core authentication, tenant workflows, academics/attendance, rule-based risk, mentorship, recommendations,
placement applications and deterministic roadmaps use the application database, roles and institutional
configuration. They do not need a Gemini key. Bootstrap a real owner and invite real institutional accounts:
production deliberately rejects all synthetic/demo accounts and disables the six-account selector.

- SMTP must be real and its sender domain verified before invitation/reset delivery can be accepted as working.
- Gemini requires private production settings and explicit PUBLIC document-version approvals, as described in
  GEMINI_SETUP.md. A local Mac key is not transferred by Git. Without complete approval/configuration the
  assistant keeps the existing offline/local behaviour.
- Optional Adzuna India listings use `ADZUNA_APP_ID`/`ADZUNA_APP_KEY`; production Compose forwards both to the
  backend. Remotive remains the existing fallback without those keys. Actual external feed availability must
  be checked from the production host.
- `CAREER_RELATIONSHIP_RANKING` exposes the existing optional deterministic related-skill signal; it is not a
  trained semantic model and does not change exact skill requirements or placement eligibility.
- True semantic document retrieval/reranking requires an operator-provisioned compatible embedding/reranker
  service/model and reindexing. Default lexical/keyword retrieval works without it; do not claim that merely
  adding a Gemini generation key installs or validates a semantic model.
- Before real student use, exercise every role's permitted workflows on a separate synthetic staging tenant,
  confirm current terms/assignments and document access, then perform backup/restore and mail delivery checks.

Deployment access and live secrets were not provided for these instructions; no server was provisioned,
public domain activated, real provider called or production certificate issued by this setup update.
