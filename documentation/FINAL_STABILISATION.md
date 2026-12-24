# Instella final stabilisation — 25 December 2026

Status: **verified local release candidate, not a deployed production service**. Application version remains
`1.0.0-rc.1`; no release tag was created. Engineering commit: `d1cff27`. This record supersedes older
verification counts; historical research measurements have not been rewritten.

## Repairs delivered

- Smart Setup parses/hashes/writes in a worker thread instead of blocking the API event loop. All rows are
  preflighted before execution; invalid, unrecognised or empty plans cannot commit a valid subset. Late
  exceptions roll back the transaction. Multi-sheet department `name` headers are recognised after alias
  normalisation. Duplicate subjects, conflicting employee/roll identities, foreign-tenant email conflicts,
  mismatched student identity, invalid semesters and non-finite/out-of-range metrics are rejected.
- Uploads are bounded: ten Smart Setup files, 10,000 combined rows, 10 MB per file and 100 MB workbook
  expansion; the existing Nginx request-body cap is 12 MB. CSV/XLSX row imports bound reads and rows, preserve
  blank Excel header positions and reject unreadable workbooks/duplicate headers. Binary `.xls` was advertised
  but unsupported by the installed parser; the UI/API now require `.xlsx` instead of failing ambiguously.
- Automatic mentor assignment respects existing capacity and departmental boundaries. An unresolved explicit
  mentor is reported as unassigned rather than silently assigned to a different department's mentor.
- Faculty attendance and standard attendance imports refresh the weighted stored attendance percentage used by
  dashboards/placement eligibility in the same transaction. Existing count baselines and correction/audit rules
  remain intact. Risk evaluation remains an explicit workflow; no scoring weights or verified-skill rules changed.
- Revision `0007_application_uniqueness` enforces one application per student/opportunity. It aborts before
  changing a database that already has duplicate pairs and deletes nothing. Racing duplicate submissions return
  the existing business error; a missing eligibility match cannot silently permit an application.
- CI explicitly creates pgvector, provides an ephemeral test-only signing key and checks PostgreSQL migrations.
  SQLite-only file-copy migration regressions are skipped on PostgreSQL; PostgreSQL migrations are checked on a
  real dedicated PostgreSQL database, not a SQLite substitute.
- Production frontend configuration uses explicit public Docker build arguments; private `.env` files stay out
  of the context. Root production examples target `https://instella.cv`. Nginx gives authenticated imports a
  bounded 30-minute response window while keeping normal API timeouts. The production verifier uses UTC dates.

## Actual verification

| Check | Result |
|---|---|
| Baseline before this mission | 290 SQLite tests passed |
| Final full SQLite suite | **312 passed, 0 failed, 19 warnings**, 47.63 s |
| Final full PostgreSQL 16/pgvector suite | **310 passed, 0 failed, 2 skipped, 19 warnings**, 57.49 s; skips are SQLite file-copy tests |
| Migrations | Fresh SQLite/PostgreSQL reach **0007**; Alembic drift checks pass; disposable upgrade copies preserve attendance rows; duplicate applications abort the upgrade without deletion |
| Backend lint | Full backend Ruff plus new bulk verifier passed |
| Frontend | TypeScript, full ESLint and production Docker/Vite build passed |
| Six-role Chrome navigation | All six demo roles signed in; **36 navigation route visits** without page/API errors |
| Responsive Chrome regression | **54 assertions** at 320, 375, 390, 768, 1024 and 1440 px, including consent clearance, focus/Escape, mobile navigation and citation denial |
| Faculty attendance Chrome workflow | Actual assigned-class selection, roster, bulk/individual marks, confirmation, save and reasoned correction to version 2 passed; mobile overflow check passed |
| Production images | Both current source images built; disposable Gunicorn/PostgreSQL/Redis/SMTP/Nginx stack healthy; final backend settings/readiness and migration drift rechecked |
| Production API | **37/37** checks: SMTP invitation/reset delivery to a local sink, legal acceptance/versioning, single-use tokens, logout/replay revocation, account lockout, Redis per-visitor limits and protected outbox |
| TLS/proxy/configuration | **43 checks**: HTTPS/redirects, security headers, disabled OpenAPI/demo access, protected attendance, CORS allow/deny, Redis and resistance to client-supplied forwarded-IP rate-limit bypass |
| Public build configuration | A separate synthetic Docker build-argument override was verified in compiled assets; the normal image retains confirmed Instella contact defaults |
| Backup/restore | Existing scripts backed up the 2,000-student import database and restored to a fresh disposable PostgreSQL database; user/student/invitation/attendance counts matched; a second restore over the nonempty target was refused |
| Dependency advisory snapshots | `npm audit`: **0 vulnerabilities**; `pip-audit -r backend/requirements.txt`: **no known vulnerabilities found** |
| Privacy checks | Docker-context regression excluded 9 private fixtures and retained 3 public fixtures; built-in history scanner found 0 findings across the 26 commits before this mission's commits |

Career public feed/summary responses were synthetic browser fixtures. Grounded-generation/security tests used
mocked providers and synthetic vectors; PostgreSQL keyword/vector SQL branches ran with pgvector enabled. The
attendance browser fixture alone had semester end dates extended to exercise today's workflow. No personal
or production database, private backend environment file or demo credential was reset or overwritten.

## Real synthetic import measurement

Dedicated PostgreSQL database, 2,000 newly generated students, actual bcrypt cost 12, no mocked password
hashing, email logged only, all external AI providers disabled:

| Measurement | Actual result |
|---|---:|
| Preview | 0.642 s |
| First execution | 359.528 s |
| Repeated execution | 0 created, 2,000 updated |
| Concurrent readiness probes | 356/356 successful |
| Slowest readiness probe | 16.45 ms |

This was a local synthetic correctness/responsiveness experiment, with other verification work on the same
machine. It is not a production capacity estimate, independent model evaluation or a multi-user load test.
`scripts/verification/verify_bulk_setup.py` provides a reusable loopback/disposable-only check using an
administrator token from `INSTELLA_VERIFY_TOKEN`. Its standalone one-row smoke also passed (one created,
then zero created/one updated). The 2,000-row measurements came from the isolated same-workflow harness.

Example, after preparing an isolated offline API and setting a private administrator token:

```bash
python scripts/verification/verify_bulk_setup.py \
  --base-url http://127.0.0.1:18019 --domain your-synthetic-domain.example \
  --department CSE --semester 5 --count 2000 --disposable
```

Use an approved synthetic email domain from that fixture and a dedicated test database. The verifier never
resets a database; its explicit disposal flag/port/provider guards reduce accidental misuse.

## Failures diagnosed rather than hidden

The first new multi-sheet test failed because department-name aliases broke sheet detection; the code was
fixed. The first PostgreSQL run reported one failure and skipped vector cases because the extension was
absent; enabling it and fixing CI produced the passing final run. Initial SMTP staging inherited the API
image's HTTP health check; the test sink now probes its SMTP port. The original production verifier also
used local dates for UTC-effective legal text and assumed client-supplied IP headers survive Nginx. UTC was
corrected, trusted-proxy API behaviour was tested directly on a loopback-only test port, and Nginx header
rewriting was tested separately. An initial TLS harness used a reserved invalid email rejected by schema
validation; it was corrected to a syntactically valid synthetic example address. Validation was not weakened.

## Deployment gates and limits

The simplest supported deployment remains the existing single Linux host/Compose stack. Follow
[Deployment guide, section 10](DEPLOYMENT_GUIDE.md#10-deploying-instellacv).

The live domain did not resolve from this environment (`curl` exit 6); no hosting/SSH/DNS access or real SMTP
credentials were supplied. Consequently no public deployment, CA certificate, real mail delivery or target-host
restore was claimed. The owner must provide a host, set DNS, supply private production secrets/SMTP, obtain a
CA certificate, bootstrap the owner account and complete legal/institutional approval before real student use.

Gemini remains the existing optional fixed-HTTPS REST adapter with environment controls, approved document
versions, source validation and offline fallback. No new SDK/model dependency, paid request, live Gemini
quality test or model download was introduced. The research model remains a gated synthetic experiment;
production risk indicators are rules and calculations.

Imports still occupy a request/worker until completion; there is no durable asynchronous job queue. Per-row
CSV/XLSX imports intentionally retain their explicit partial-completion semantics, while Smart Setup is
all-or-nothing. Schema adoption for an unversioned local auto-created database needs review on a backup copy;
this mission did not stamp or migrate the personal demo database. PostgreSQL concurrency stress, WebKit,
systematic screen-reader/penetration testing, monitoring setup and real-provider SLA testing remain unverified.
These are limitations, not claims that every possible defect has been ruled out.

Verification-only processes/containers were stopped after testing; synthetic volumes, backups and private logs were retained. The normal local app was restarted from the verified source and left running with demo sign-in enabled.

## Release-readiness follow-up — Gemini diagnostics and audit fixes

Uncommitted working-tree follow-up on top of `db9e52d` (no commit, tag, push or deployment). Historical
verification counts above remain unchanged.

### Changes

- `backend/app/services/grounded_generation.py`: added structured, leak-free warning logging
  (`grounded_generation_fallback category=...`) on Gemini fallback paths (`timeout`, `http_status` with
  integer code, `transport_error`, `malformed_response`, `invalid_json_schema`, allowlisted validation
  reasons). Prompts, evidence, quotes, keys, document/tenant IDs and raw exception messages are never logged.
  Authoritative Google `responseJsonSchema` docs confirm `$defs`/`$ref`, `additionalProperties: false`,
  `enum`, `minItems` and `maxItems` are supported; `minLength`/`maxLength` (and `pattern` on
  `responseJsonSchema`) are ignored server-side rather than rejected and remain enforced client-side by
  Pydantic `EvidenceSelection.model_validate_json()`.
- `backend/tests/test_grounded_generation.py`: added 7 new tests covering HTTP 400/429/500 fallback logging,
  timeout/schema-error leak prevention, `GET /api/v1/ai/status` (configured and disabled without secret
  exposure), placement-officer upload permission restriction, and tenant-neutral suggested prompts.
- `backend/app/api/v1/ai_assistant.py`: `upload_document` rejects access levels outside the uploader role's
  `allowed_permissions` (HTTP 403).
- `backend/app/services/ai_assistant_service.py`: replaced hardcoded `"REVA University"` in the generic
  campus suggested question with `"university"`.
- `backend/app/services/kamppro_assistant.py` and `backend/app/services/wellbeing.py`: added
  `trust_env=False, follow_redirects=False` to optional OpenAI-compatible `httpx.post` calls carrying
  `LLM_API_KEY`.
- `documentation/DEPLOYMENT_GUIDE.md`: updated `EMAIL_FROM` refusal note to list both `acedra.local` and
  `kamppro.local` placeholders, matching `backend/app/core/config.py`.

Left unchanged by design: `LLM_PROVIDER=none` and `GEMINI_ALLOW_EGRESS=false` defaults; `EMAIL_FROM`
compatibility default (refused in production); lazy default seeding on `GET /placement/roles`,
`GET /risk/rules` and `GET /recommendations/catalogue`; and public job-feed `httpx.get` redirect defaults.

### Actual follow-up verification

| Check | Result |
|---|---|
| Backend Ruff (`ruff check backend/`) | All checks passed |
| SQLite Alembic (`upgrade head` → `0007_application_uniqueness` + `alembic check`) | Passed (run during baseline audit before follow-up edits) |
| PostgreSQL 16 + `pgvector` Alembic (`upgrade head` + `alembic check`) | Passed on disposable container (cleaned up after testing) |
| Full SQLite `pytest -q` | **319 passed, 0 failed, 9 warnings**, 235.18 s |
| Full PostgreSQL 16 + `pgvector` `pytest -q` | **317 passed, 0 failed, 2 skipped, 9 warnings**, 230.70 s |
| Grounded generation mock benchmark | **12/12** correctness, **7/7** precision/coverage/faithfulness, **7/7** abstentions (mock p50 1.354 ms, p95 1.836 ms) |
| Frontend `typecheck` / `lint` / `build` | Passed (pre-existing Vite `assistant.tsx` chunk warning) |
| Security & config | `npm audit`: 0 vulnerabilities; `scan_git_history.py`: 29 commits, 0 findings; `verify_docker_context.py`: passed; prod config fail-closed check: OK |
| Live Gemini API | **Not run / unverified** (no `GEMINI_API_KEY` or live authorization provided) |
| `instella.cv` DNS | Does not resolve (`Errno -5`) — **not deployed** |
