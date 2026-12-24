# Instella rebranding inventory

Historical pre-edit inventory from the rename checkpoint. Instella is now a tracked standalone repository at github.com/sanithreddy06/instella. The entries below preserve that historical inventory; compatibility identifiers and historical records are intentionally retained. See FINAL_STABILISATION.md for current verification.

- `start.command` — Compatibility or historical provenance requiring individual review.
- `README.md` — Compatibility or historical provenance requiring individual review.
- `docker-compose.yml` — Compatibility or historical provenance requiring individual review.
- `.env.example` — Compatibility or historical provenance requiring individual review.
- `research/P5A_STUDENT_RISK_REPORT.md` — Compatibility or historical provenance requiring individual review.
- `documentation/DEPLOYMENT_GUIDE.md` — Compatibility or historical provenance requiring individual review.
- `scripts/verification/verify_isolation_and_roles.py` — Compatibility or historical provenance requiring individual review.
- `backend/tests/conftest.py` — Compatibility or historical provenance requiring individual review.
- `backend/scripts/research_evaluation.py` — Compatibility or historical provenance requiring individual review.
- `backend/scripts/research_security.py` — Compatibility or historical provenance requiring individual review.
- `backend/app/core/config.py` — Compatibility or historical provenance requiring individual review.
- `backend/app/schemas/risk_advisory.py` — Compatibility or historical provenance requiring individual review.
- `backend/app/services/app_guide.py` — Compatibility or historical provenance requiring individual review.
- `backend/app/services/risk_advisory.py` — Compatibility or historical provenance requiring individual review.
- `backend/app/api/v1/assistant.py` — Compatibility or historical provenance requiring individual review.
- `backend/app/api/v1/imports.py` — Compatibility or historical provenance requiring individual review.
- `frontend/src/pages/setup.tsx` — Compatibility or historical provenance requiring individual review.
- `database/seeds/set_demo_password.py` — Compatibility or historical provenance requiring individual review.
- `database/seeds/demo_accounts.py` — Compatibility or historical provenance requiring individual review.
- `research/results/student_risk_logistic_v1.json` — Frozen research or generated metadata requiring individual review.
- `research/results/student_risk_metrics_v1.json` — Frozen research or generated metadata requiring individual review.

The remaining Acedra/RIO identifiers also require consumer review. Binary PNG assets and archived screenshots require visual inspection before complete rebranding can be claimed.

Changed files in this pass

- `INSTELLA_CONTEXT.md`
- `README.md`
- `research/P4_RESEARCH_REPORT.md`
- `research/P5A_STUDENT_RISK_REPORT.md`
- `research/README.md`
- `documentation/V1_RELEASE_CHECKLIST.md`
- `frontend/index.html`
- `backend/app/main.py`
- `backend/tests/test_final_demonstration_workflow.py`
- `backend/tests/test_conversational_ai.py`
- `backend/tests/test_auth.py`
- `backend/tests/test_platform_workflow.py`
- `backend/tests/test_security_and_integration.py`
- `backend/tests/test_legal_and_contact.py`
- `backend/tests/test_production_hardening.py`
- `backend/app/core/config.py`
- `backend/app/core/tenancy.py`
- `backend/app/models/legal.py`
- `backend/app/models/user.py`
- `backend/app/models/platform.py`
- `backend/app/api/deps.py`
- `backend/app/legal_content/privacy.md`
- `backend/app/legal_content/cookies.md`
- `backend/app/legal_content/terms.md`
- `backend/app/services/auth_service.py`
- `backend/app/services/app_guide.py`
- `backend/app/services/platform_service.py`
- `backend/app/services/grounded_generation.py`
- `backend/app/services/invitation_service.py`
- `backend/app/services/career_service.py`
- `backend/app/services/legal_service.py`
- `backend/app/services/email_service.py`
- `backend/app/services/student_service.py`
- `backend/app/services/ai_assistant_service.py`
- `backend/app/services/wellbeing.py`
- `backend/app/services/kamppro_assistant.py`
- `backend/app/services/attendance_planner.py`
- `backend/app/api/v1/public.py`
- `backend/app/api/v1/tenant.py`
- `backend/app/api/v1/assistant.py`
- `backend/app/api/v1/__init__.py`
- `backend/app/api/v1/platform.py`
- `frontend/src/App.tsx`
- `frontend/src/index.css`
- `frontend/src/types/api.ts`
- `frontend/src/types/openapi.ts`
- `frontend/src/components/shell.tsx`
- `frontend/src/components/access.tsx`
- `frontend/src/components/assistant.tsx`
- `frontend/src/components/brand.tsx`
- `frontend/src/components/legal.tsx`
- `frontend/src/lib/consent.ts`
- `frontend/src/lib/api.ts`
- `frontend/src/lib/format.ts`
- `frontend/src/pages/roles.tsx`
- `frontend/src/pages/legalAdmin.tsx`
- `frontend/src/pages/public.tsx`
- `frontend/src/pages/platform.tsx`
- `frontend/src/pages/setup.tsx`
- `frontend/src/pages/onboarding.tsx`
- `frontend/src/pages/site.tsx`
- `frontend/src/pages/common.tsx`
- `frontend/src/pages/admin.tsx`
- `frontend/src/pages/career.tsx`
- `frontend/package.json`
- `frontend/package-lock.json`

## Final bounded review

Active PNGs were visually reviewed and replaced from vector branding. frontend/public/og-instella.svg preserves editable social artwork. Active uppercase ACEDRA/RIO copy in frontend/backend and current architecture/deployment documentation was updated. Download filenames use instella.

Remaining references are classified as follows.
- backend/app/core/config.py, backend/app/core/tenancy.py, backend/app/api/v1/tenant.py and frontend/src/lib/* retain compatibility database, environment, session, scope and response identifiers.
- frontend/src/components/brand.tsx retains component aliases. frontend/src/pages/public.tsx retains the reserved seeded platform email for login compatibility.
- research/results/* and risk model loaders retain frozen experiment/artifact identities and digests.
- documentation/RELEASE_VERIFICATION.md and documentation/archive_v0.1/* retain historical release observations and screenshots. These are outside active frontend assets.
- INSTELLA_CONTEXT.md and this inventory retain historical names when describing the transition.
- Product clone `/tmp/kamppro-publication.DRYJys/repo` was formerly `https://github.com/sanithreddy06/kamppro.git` (HTTP 301 redirect verified) and its `origin` remote is now `https://github.com/sanithreddy06/instella.git` (HTTP 200, matching `721f17c`). Historical checkpoint notes in `INSTELLA_CONTEXT.md` preserve the former URL as recorded at the time.

Focused startup returned 200 for health, readiness and OpenAPI on disposable SQLite. TypeScript, ESLint and targeted import-route Ruff passed. No full suite was rerun.
