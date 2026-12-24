# Instella quality repair handoff

Current branch is repair/quality-security-review, based on 8e9d113. Changes are uncommitted and unpushed. Existing app data, private backend/.env, migrations and research results were preserved. No product version or release tag changed.

## Fixed and verified

- Expired OPEN opportunities serialize as CLOSED after their UTC deadline day, disappear from open filters and matching, and reject new applications. No stored deadline or status was rewritten.
- Empty opportunity GET results no longer seed records.
- Mentor preparation uses the local template even with a configured provider; a regression fails any outbound call. Existing explicit career consent and campus document approval remain separate.
- The demo-login test restores shared accounts after its mutations. Production-secret tests explicitly supply the default value instead of inheriting shell configuration.
- Avatar initials omit common honorifics. Career tabs stay bounded and scroll without shrinking labels.
- Dialogs and drawers contain Tab/Shift+Tab and restore focus on close. Cookie height reserves page and scroll space. Assistant controls account for banner height and are hidden during mobile navigation; page-end spacing keeps footer links clear.
- Main assistant source rows are interactive and fetch the exact cited chunk through existing authorization on every expansion; denial clears the previous preview.
- Docker contexts exclude local environment, SQLite, runtime, log and key files. A synthetic scratch build verifies exclusions. Release hashes are portable, version strings reject paths, and forbidden-file checks cover more private material.

## Verification actually executed

- Full backend SQLite: 247 passed, 0 failed, 19 warnings.
- Full backend PostgreSQL 16.16 with pgvector 1.0.0: 247 passed, 0 failed, 19 warnings.
- Fresh SQLite/PostgreSQL migration upgrade to 0005 and drift checks passed.
- Backend Ruff and new verifier lint passed. No existing Ruff findings remain.
- npm ci, TypeScript, ESLint and production build passed in an isolated frontend checkout. Existing Vite mixed-import warning remains.
- pip-audit runtime requirements and npm audit found 0 known vulnerabilities at execution time.
- Chrome: 54 regression assertions at 320, 375, 390, 768, 1024 and 1440 px, plus six-role login/redirect and error/password-alternative checks. Synthetic job/citation responses were intercepted. No live model inference was tested.
- Both production images built and ran with isolated PostgreSQL, Redis and self-signed TLS. HTTP redirect, HTTPS health/readiness, security headers, OpenAPI hiding, CORS allow/deny, rate limiting and disabled production demos passed. Insecure defaults were refused.
- Synthetic PostgreSQL backup/restore verified checksums, row counts and refusal of a nonempty restore target.
- Release packaging regression uses only a temporary clone of an existing commit, with no new commit/tag/publication. Docker-context verifier excludes 9 private fixtures and retains 3 public fixtures.
- Built-in history scanner examined 22 commits and found 0 matches. External history scanners were not rerun. Private local env/database files remain untracked.

The first full SQLite run had a fixture-induced cascade (47 failed, 188 passed, 7 errors), fixed by restoration. PostgreSQL then exposed an environment-dependent test (1 failed, 245 passed), fixed by explicit input. The new deadline fixture initially lacked its required stipend field. Browser harness configuration and timing errors were fixed before the final passing runs. Detailed observations are in documentation/RELEASE_VERIFICATION.md.

## Existing and working

Full regression modules exercise authentication and refresh/logout, tenant and student scopes, six roles, onboarding/invitations, imports, academics/risk, recommendations, interventions, career/placement, legal acceptance, document ingestion/provenance/reindexing, both assistants, citation revocation and security boundaries. These are automated synthetic tests and do not establish exhaustive manual acceptance or penetration-test coverage.

## Not implemented by design / external requirements

SSO/MFA, a distributed job queue, approximate vector indexes and production-trained risk or career models remain outside current scope. Live Gemini/BGE/provider quality, real SMTP delivery and public CA certificates require configured services and separate acceptance. WebKit binaries were unavailable; screen-reader and representative concurrent/load testing remain pending.

## Deferred due to risk

StudentApplication lacks a student/opportunity uniqueness constraint, so concurrent duplicates still need a reviewed migration and existing-data handling. Some multi-row setup helpers commit in stages; failure atomicity needs a transaction review. Original research artifacts remain unchanged. JSON-vector exact scans and SQLite authorized-corpus scans still need scale evidence before architectural changes. This pass does not claim an exhaustive review of every branch or full accessibility/security conformance.

## Requires human/legal approval

Legal drafts, operating entity/contact details, institutional policies, provider retention/consent terms and target production deployment require owner review. No commits, pushes, tags or external deployment are authorized by this mission.

## Exact next steps

1. Review this uncommitted repair branch and its regression evidence. Approve a commit only after reviewing the final diff.
2. Plan application uniqueness and setup transaction fixes separately, including any necessary migration approval.
3. Run WebKit/screen-reader and representative load checks on the intended staging host, then complete legal/institutional approvals before production.

## Files changed

- .dockerignore
- README.md
- backend/app/api/v1/placement.py
- backend/app/services/kamppro_assistant.py
- backend/app/services/placement_service.py
- backend/tests/test_demo_login.py
- backend/tests/test_production_hardening.py
- backend/tests/test_quality_regressions.py
- backend/tests/test_release_packaging.py
- documentation/ARCHITECTURE.md
- documentation/DEPLOYMENT_GUIDE.md
- documentation/KNOWN_LIMITATIONS.md
- documentation/RELEASE_VERIFICATION.md
- documentation/SECURITY_AND_RBAC.md
- documentation/V1_RELEASE_CHECKLIST.md
- frontend/src/components/assistant.tsx
- frontend/src/components/legal.tsx
- frontend/src/components/shell.tsx
- frontend/src/components/ui.tsx
- frontend/src/lib/format.ts
- research/README.md
- scripts/make_release.sh
- scripts/verification/quality_browser.mjs
- scripts/verification/verify_docker_context.py

Additional handoff files changed: INSTELLA_CONTEXT.md and INSTELLA_REPAIR_HANDOFF.md. Disposable validation containers, network and browser-test servers were stopped; temporary validation credentials were removed. The existing local demo app, its credentials and its database were preserved.

Publication follow-up: the owner approved committing and pushing this verified change set to main and aligning the existing local Instella folder. Prior no-publication statements above describe the pre-approval repair mission. Private local settings, data and temporary artifacts remain excluded.
