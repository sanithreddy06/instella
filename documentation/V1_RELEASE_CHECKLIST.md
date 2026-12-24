# Instella v1.0.0 release checklist

**Current version:** 1.0.0-rc.1. **Proposed tag:** `v1.0.0`. Review the remaining gates before creating a commit or tag.

## Release scope

Instella combines tenant-scoped academic records, configurable risk alerts, recommendations and interventions, career and placement workflows, and a cited campus assistant. The React and Vite frontend talks to FastAPI. SQLAlchemy scopes records to the signed-in user and tenant. Alembic manages PostgreSQL. SQLite supports local development and tests. Production Compose adds Redis and an Nginx proxy.

The Career page includes local resume preview, saved skills with verification, live job requirements, optional curated relationship ranking, and evidence-aware role and job roadmaps. Resume preview and roadmap generation perform no model inference. The campus assistant uses authorized document retrieval and citations, with optional gated Gemini. Operational risk alerts remain rule-based. The optional synthetic risk preview and curated career ranking are unvalidated for real-world outcomes. See the [architecture](ARCHITECTURE.md), [deployment guide](DEPLOYMENT_GUIDE.md) and [research index](../research/README.md).

## Verification on this candidate

| Check | Observed result |
|---|---|
| Authenticated browser | Headless Chrome at 1440×900 and 390×844 against the production-built frontend, FastAPI and disposable PostgreSQL. Both widths passed role selection, job selection, exact/related evidence, verified/declared status, gap priorities, criteria, catalogue links, unmapped items, empty data and expired job handling. Loading, HTTP 500/403 rendering and retries were exercised on desktop using controlled network responses. A real placement-officer login saw the student route denial. The optional summary UI disclosed the destination and sent one approval only after the click, using intercepted provider state. |
| PostgreSQL | 16.16 with pgvector 1.0.0. Fresh upgrade reached `0005_document_full_text`, `ix_document_chunks_full_text` GIN index verified (`Bitmap Index Scan` in `EXPLAIN`), `pgvector` cosine distance verified, and `alembic check` passed. Full suite: **241 passed, 0 failed, 18 warnings** (with `pypdf==7.2.0` and PostgreSQL boundary instrumentation in `test_research_security.py`). |
| Demo seed and reset | Two fresh seeding runs each produced 240, 14 and 10 students across the three tenants, and 305 user accounts marked synthetic with reserved email addresses. A second seed on an existing database skipped it. The separate reset database was dropped and the temporary PostgreSQL container was removed. |
| SQLite | Full suite **241 passed, 0 failed, 18 warnings** (with `pypdf==7.2.0`). Fresh migration and drift check passed. |
| Frontend and lint | `npm ci`, `npm audit --audit-level=moderate` (`0` vulnerabilities), TypeScript, ESLint, Vite production build, and repository-wide backend `ruff check .` (`0` errors) all passed. Vite retained its existing mixed static/dynamic assistant import warning. |
| Production Compose, TLS, Redis & backup | Both production Docker images built (`backend` refused insecure default config; `gunicorn 23.0.0`). Disposable Compose stack (`db`, `redis`, `backend`, `frontend`) with self-signed TLS reached `healthy`: HTTP→HTTPS `301`, HSTS/CSP/security headers, `/health` & `/ready` `200`, `/api/v1/openapi.json` `404`, CORS allow/deny enforced, Redis rate limiting verified (`200` → `401` → `429`), and `backup_db.sh`/`restore_db.sh` matched all 69 tables, 305 users, 264 students, and restored password verification. |
| Security & dependency scans | `pip-audit -r backend/requirements.txt` (`pypdf==7.2.0`): `No known vulnerabilities found`. `npm audit --audit-level=moderate`: `0` vulnerabilities. `detect-secrets-hook` passed (exit `0`) against updated `.secrets.baseline` for tracked and untracked files. `gitleaks detect` across 19 commits passed (`no leaks found`) with exact-fingerprint `.gitleaksignore`. |

The first PostgreSQL drift check flagged the manually managed expression index as an unexpected removal. Initial browser-harness attempts stopped at sign-in/first-use acceptance or a faulty locator. The final checks used the normal acceptance flow and passed.

## Checks

- [x] Run authenticated desktop and mobile browser acceptance using disposable demo accounts.
- [x] Start FastAPI on a migrated disposable PostgreSQL 16.16 database with schema auto-creation disabled.
- [x] Run PostgreSQL API regressions for authentication, tenant and document authorization, keyword and exact vector retrieval, career roadmaps, resume-to-career workflow and placement readiness. Mock semantic vectors and job feeds.
- [x] Run the full backend suite on a separate disposable SQLite database and run frontend TypeScript, ESLint, and production build.
- [x] Default the optional career coach to a local summary. Require operator enablement, a disclosed HTTPS origin, and a one-request student approval for egress. Verify the exact outbound fields and failure fallback using a mocked provider.
- [x] Remove the published demo password flow. Use operator-supplied demo credentials and reserved email domains. Separate demo seeding from production and reject synthetic credentials and tokens in production.
- [x] Resolve all 16 backend-wide Ruff findings (`ruff check .` reports `All checks passed!`).
- [x] Build and run both production Compose images with Redis and a TLS test certificate. Verify health, proxy configuration, origin controls, Redis HTTP 429 rate limiting, and backup/restore in that disposable environment.
- [ ] Review published Terms and Privacy text and provider agreements (human legal approval required for `[To be confirmed]` fields in `backend/app/legal_content/{terms,privacy}.md` and sign-off on `cookies.md`). If enabling live providers, give approved sandbox traffic a separate acceptance run.
- [x] Run dependency (`pip-audit`, `npm audit`) and secret scanning (`detect-secrets-hook`, `gitleaks`, `scripts/scan_git_history.py`) on the reconciled release tree and its history. Re-run `gitleaks` after the final release commit to verify no new commit-diff false positives.

Do not load an older demo dump into production. Older fixtures may predate synthetic flags and reserved email domains. Keep current demo data on disposable infrastructure and out of production backups. Source control history was untouched and historical demo values may remain in older revisions. No commit, release archive, or tag was created.

## Current quality-repair branch

The December quality repair passed 247 backend tests on each of SQLite and PostgreSQL, current migrations/drift checks, Ruff, locked frontend install/typecheck/lint/build, dependency audits, browser regression and disposable production-image/Redis/TLS/backup checks. See the quality-repair section of RELEASE_VERIFICATION.md for exact scope and initial failures. The version remains 1.0.0-rc.1. Approval is required before committing, pushing or deploying these changes.

- [x] Correct expired-placement status and application denial without changing stored deadlines.
- [x] Keep mentor preparation local; provider configuration alone grants no student-data egress permission.
- [x] Restore demo test fixture state and verify the full suite across both databases.
- [x] Verify cookie clearance, focus containment, initials, mobile tabs/menu and clickable source revalidation.
- [x] Exclude private local files from Docker contexts and verify portable release checksums.
- [ ] Review concurrent application uniqueness and staged multi-row setup commits before introducing a migration or transaction redesign.
- [ ] Complete WebKit/screen-reader, representative load, target-host deployment and live-provider acceptance where required.
- [ ] Obtain legal/institutional approval and review the final change set before any commit, publication or production deployment.

## Current final-stabilisation checkpoint

The earlier table is historical. Current results are in [FINAL_STABILISATION.md](FINAL_STABILISATION.md).

- [x] Final backend suites: SQLite 312 passed; PostgreSQL 310 passed, 2 SQLite-copy skips.
- [x] Revision 0007, duplicate refusal/row preservation and PostgreSQL/SQLite drift checks.
- [x] Real 2,000-student synthetic import with responsive readiness and duplicate-free re-import.
- [x] Six-role navigation, responsive Chrome checks and actual faculty attendance save/correction.
- [x] Current container builds, production API, TLS/Redis/proxy and backup/restore checks on disposable infrastructure.
- [x] Public build configuration, private Docker context, lint/build and dependency advisory snapshots.
- [ ] Supply production host and DNS; confirm instella.cv resolves to it.
- [ ] Install a real CA certificate, verify SMTP delivery and publish approved legal versions.
- [ ] Bootstrap the real owner, verify institution workflows and rehearse target-host backup/restore.
- [ ] Configure operational monitoring and complete owner release review before any v1.0.0 tag.
