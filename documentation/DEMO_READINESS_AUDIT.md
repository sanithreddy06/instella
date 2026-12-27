# Instella — demo-readiness audit (27 December 2026)

**Decision:** retain the existing application and demonstrate a narrowly scoped, evidence-backed university intelligence workflow. It is a functional local demonstration / release candidate, **not** an independently certified production-ready system. All assertions below refer to the local synthetic demo, not real academic records or an institutional deployment.

## Architecture — what is actually running

| Layer | Technology / responsibility |
|---|---|
| Frontend | React 18, TypeScript, Vite 7, Tailwind CSS, React Router, Recharts; localhost:5173 |
| Backend | Python 3.12 local environment, FastAPI, Uvicorn, SQLAlchemy; localhost:8000, REST under /api/v1; OpenAPI at /docs in development |
| Local database | SQLite, configured in backend/.env; the active file is .run/instella-demo.sqlite (not the separate acedra.db) |
| Production option | PostgreSQL with Alembic migrations; Docker Compose, Redis rate-limit storage, Nginx HTTPS; not freshly deployed or verified in this audit |
| Authentication | Passwords hashed with bcrypt; signed JWT access/refresh tokens, role and tenant-scoped database queries |
| RAG knowledge base | Documents and chunks in SQL tables, uploads of PDF/DOCX/TXT/MD, source versions, access-filtered BM25 keyword retrieval in local SQLite; optional semantic provider/vector retrieval and reranker are implemented but not locally enabled |
| Generative provider | Optional Gemini Developer API with exact document-version approval, citation validation, and local fallback in the unified assistant. Current local mode: LLM_PROVIDER=none, EMBEDDING_PROVIDER=lexical. A key is present but its validity/quota has not been tested. |
| Career | Rule/evidence-based skill-gap calculations, readiness and local roadmaps; Remotive and optional Adzuna job feeds; network-dependent results may be absent |
| Email | Log-only development delivery. SMTP optional for production; no live email delivery verified |
| Data | Three synthetic tenant workspaces; REVA is a generated demonstration, not official REVA data. The separate root acedra.db contains non-synthetic account flags and was **not modified**. |

## Actual user roles and core features

- **Student**: own academic record, subject attendance recovery, grades, alerts, recommendation progress, career goals, readiness, opportunities, assistant and optional Saathi wellbeing companion.
- **Faculty**: assigned cohorts, dated attendance entry/correction, student records, alerts and support cases.
- **Mentor**: assigned mentees, priority/attention heuristic, meeting prep, alerts and support interventions/follow-ups.
- **University administrator**: institutional analytics, students, imports and Smart Setup, academic structure, people/mentor assignment, rules, recommendation catalogue, knowledge base, reports and audit logs.
- **Placement officer**: career roles, skills/evidence, readiness, opportunities and applications. Individual risk/intervention access is restricted.
- **Platform administrator/employee**: institutional onboarding, enquiries, university workspaces, team, and controlled data-access grants. Platform roles do not automatically receive private academic records.

## What's special — policy-backed student intervention intelligence

RAG means retrieval-augmented generation. Upload university-approved documents, extract/index passages, retrieve only relevant passages that the signed-in role and institution can read, optionally have a model select evidence, validate the answer against those passages, and show the actual citations.

A normal campus ERP displays attendance/marks and reports. Instella's demonstrable distinction is the **combined workflow**, rather than claiming that RAG itself is novel:

1. Read the current student's authorized academic records from SQL.
2. Calculate a subject-wise recovery plan based on the current attendance count, configured attendance target and an explicit assumption for remaining classes.
3. Retrieve university policy passages separately; the policy query for a personal support brief contains no name, student identifier, grades or attendance measurements.
4. Present the recovery calculation, cited policy evidence, limitations and an actionable link to academics / student profile. Human staff retain the decision-making responsibility.
5. A mentor can rank their authorized mentees for attention and open a support case to track action. Ranking is an explainable rule-based heuristic, not a trained predictor of success/failure.

### 3-minute presentation demonstration

1. Student demo account (Aarav Sharma): open Instella Assistant and click **Create my attendance recovery brief using university policy**. Show distinct live-record, calculation and policy-evidence sections. Open a cited source.
2. Ask “What are my marks?” and “What is my SGPA?” to demonstrate actual recorded data, not generic advice.
3. Mentor demo account: ask “Rank my mentees by urgency” and “Which mentees have improving performance?” Show review heuristic/evidence and open one student profile. Create a support case only if you wish to modify the synthetic demo.
4. Admin demo account: Settings / Knowledge base, upload a short clearly fictional policy (use the bundled fictional `datasets/instella-demo-lab-booking-policy.txt` and ask “What is the project demonstration equipment booking deadline?”). Ask the assistant a matching document question, show citation, and delete the document through the admin UI afterward. This proves retrieval of newly indexed material. In offline mode call this retrieval-grounded document assistance, not an LLM-generated answer. If verified Gemini is enabled, point out the AI answer label.
5. Faculty account: open Attendance and submit a register on the current date only in the synthetic demo. The end dates of five expired synthetic teaching terms were extended to 10 Jan 2027, with a backup, so the demo is editable.

## Changes made during audit

- Corrected assistant intent routing: factual low-attendance queries no longer become mood chats; explicit marks / SGPA / backlogs return recorded data; named comparisons target the matching authorized students; a short named follow-up uses prior user question only.
- Added a policy-backed attendance support brief with cited policy evidence and deterministic numerical plan; explicit local/connected model status; tenant-neutral suggested prompts.
- Normal assistant falls back to visibly labeled authorized excerpts when configured generation fails or cannot be verified; stored-conversation strict validation behavior remains unchanged.
- Guarded module-specific assistant responses; truncated frontend chat history at the API's per-turn size limit; clear chat storage on sign-out/error; disable reset during send.
- Corrected attendance planner's current-semester selection, invalid/missing attendance handling, and safe-subject details for miss/skip questions.
- Hardened local startup against broken Python environments and stale installation stamps; display actual configured SQLite file; do not claim web readiness without a successful HTTP probe.
- Added isolated, repeatable smoke check, guarded synthetic calendar refresh helper and optional Gemini configuration helper. No real student data was sent to a model.

## Verification

Run from the project root (the smoke check uses SQLite backup to a disposable copy, so writes do not change the real demo):

```bash
backend/.venv/bin/python backend/scripts/demo_release_check.py
cd frontend
npm run typecheck
npm run lint
npm run build
```

The local smoke check verifies six sign-ins; 426 static API GET probes across all six roles (authorized responses and access denials; no HTTP 5xx); 137 explicit API status assertions plus content/permission checks for main dashboards, CSV import, risks, recommendations, skill readiness, career goals/roadmap, faculty submission/idempotency/stale-write prevention, mentor case/notes, both stored assistant modes, live chat, fresh document retrieval/citations/deletion, model integration mocked output and fallback. It also checks role/tenant isolation and document access. **Mocked Gemini is not a live model test.** UI login was visually verified until the draft legal-acceptance screen; completing legal acceptance or mutating the actual demo in the browser was not necessary for isolated backend checks.

Full pytest suite was not executed in this audit because pytest is absent from the repaired local venv and public package downloading is restricted in the execution environment. To run on your Mac:

```bash
cd backend
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
```

## Optional: actual Gemini RAG

The current model identifier is listed by Google, but the operator's key, model access, provider quota and actual generation/JSON behavior still need verification. The existing local API key stays private. The helper checks all six public seed policies against the exact canonical text and SHA-256, confirms all demo accounts are synthetic, and allows only those exact document versions. Dry-run (does not enable or send anything):

```bash
backend/.venv/bin/python backend/scripts/configure_demo_rag.py
```

If you explicitly approve sending policy questions and those six generated sample policy documents to Google (API quota/cost may apply), use:

```bash
backend/.venv/bin/python backend/scripts/configure_demo_rag.py --apply --verify
```

The helper attempts one small structured generation request with invented evidence using the same request and evidence-validation path as the app, reports safe error categories without exposing credentials, and leaves settings unchanged if verification fails. On verified activation it sets the runtime timeout to 30 seconds to match the probe. Successful probe does not guarantee every answer will pass evidence validation: test the cited policy question in the app after restarting. Do not send private information in policy queries. No automated semantic embeddings are enabled; keyword retrieval is still legitimate retrieval for RAG, and no separate vector database is needed for this small corpus. Do not describe the lexical hash vectors as semantic embeddings.

## Remaining priorities / scope decisions

The synthetic demo now also has optional Gemini general conversation (`GEMINI_GENERAL_CHAT_ENABLED=true`; default off in environment examples). It is separate from policy RAG and sends eligible user prompts and filtered prior user prompts only, not database records, assistant history, or retrieved evidence. The UI explains this egress. The eligibility filter is deliberately conservative and is not a guarantee against arbitrary personally identifying text pasted by a user; do not enter private information. General chat has no web search, tools, or current campus authority. Academic target calculations and semester calendar lookups remain local and disclose missing timetable data. The general-chat HTTP contract and access boundaries were exercised with mocks; verify live general chat after restart.

The student assistant additionally lists subjects from that student's current-term attendance, assessment and result records and can answer subject-specific attendance. The class low-attendance count is a fixed, read-only aggregate for the student's own active cohort in the synthetic development demo only: same tenant, department, programme, batch, section and current semester, configured threshold, all synthetic accounts, minimum ten recorded students. No named peer records or arbitrary thresholds are exposed; real/production cohorts remain restricted. These are local database operations, not Gemini-generated claims.

The student conversational router now selects authenticated local academic tools before document retrieval. Clear intents use deterministic local routing; ambiguous academic questions may use a Gemini structured intent classifier, receiving only allowlisted vocabulary and a projected prior user topic (no names, numbers, student data, full user text or assistant answers). The allowed label cannot specify SQL, a student ID or a write. Subject performance compares valid dated current-term assessment percentages and observed attendance separately, rather than inventing a score or inferring personal difficulty. Personal academic questions that cannot be resolved ask for clarification instead of surfacing unrelated policy passages. A model's explicit insufficiency/rejected output is not converted into unverified citations. The regression covers weak-subject paraphrases, contextual follow-ups, strongest/weakest metrics and mock model routing. Live general Gemini chat was verified by the operator; the new intent classifier's live availability remains subject to the provider and has a local fallback.

Academic exam dates were previously missing entirely: `student_assessments` records completed assessment dates/marks, not future appointments, and a semester end date is not an exam date. The new `academic_schedule_events` table (migration `0008_academic_schedule`) is published through Academic structure → Exam schedule by administrators. Students see only their own current-term subjects and matching section in Academics → Exam schedule and the assistant. The isolated demo was backed up and seeded with ten explicitly labelled synthetic example dates (IA3 4–8 January 2027, semester-end exams 11–15 January 2027); these are not official REVA dates. A real workspace without a published event reports that dates are unavailable, optionally distinguishing completed IA record dates. There are no scheduled times or rooms. Regression checks verify date queries, IA follow-ups, publishing/removal, section isolation, student write denial and no-date behavior.

**Before tomorrow:** restart both servers; manually verify the student brief and clickable citation, mentor ranking, faculty register, admin knowledge-base workflow and each role's main navigation; run full tests if network/install permits. Test live model only if explicitly approved. Leave local fallback available.

**Keep (do not rewrite):** six core modules, SQLite demo, source citations, scoped access, import/attendance, core dashboards, rules and interventions. They form the coherent story.

**Defer rather than delete:** public marketing and detailed legal admin/onboarding/CRM work, Saathi, resume review and live job feeds, advanced deployment, ML research artifacts. These are ancillary to the core demo and their external dependencies or institutional validation are separate release gates. The older stored-conversation assistant API/unused chat component is not the active main assistant UI, but still supports tests and document workflows; consolidate after demo, not tonight. Legacy internal identifiers (acedra/KAMPPRO) remain for compatibility.

**Do not delete:** root database (has non-synthetic accounts), active demo database, migrations, seeds, requirements/lock files, security tests, or backend/.env. Generated dist/node_modules/.venv/logs can be recreated; excluding them from release archives is preferable to deleting them on a working demo machine.

**Not certified:** full browser E2E at all device sizes, complete automated regression suite in this environment, actual production PostgreSQL/Redis/HTTPS/SMTP deployment, live job and Gemini provider uptime, security penetration testing, institution-verified policy and student records, legal review. Do not present synthetic research metrics as validated real-world accuracy.
