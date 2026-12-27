# Instella Assistant audit and verification

## Findings

The old analytics classifier required both an analytical phrase and a live topic. It missed common superlatives, and its default operation prioritized interventions. The student tools focus on one person. Neither path implemented a cohort leaderboard. Unmatched requests could reach document retrieval. Prior context supported a person or subject but could lose a cohort filter on the next turn.

The main assistant uses the shared document service. The separate stored personal conversation uses local templates in LLMService. Gemini requests for documents, conversation and intent selection live in separate services. General chat was coupled to a nonempty document approval list and its switch was missing from Compose. The document path already had extraction, chunking, versioned embeddings, scoped retrieval, evidence validation and citation reopening. The local configuration uses automatic retrieval and lexical vectors. On SQLite this selects legacy lexical ranking. Hybrid retrieval includes keyword search, compatible vector candidates, fusion and optional reranking.

## Behavior and access

The assistant handles cohort performance before the general analytics and document fallbacks. The local parser determines the requested operation and filters. Optional Gemini classification only sees words from a fixed vocabulary and returns a validated label. The server builds ORM queries from fixed operations. Every turn requires an active matching request scope. Existing tenant and student filters apply to students and related records. Faculty see teaching assignments and explicit grants, mentors see assigned students, and administrators see their university. Students retain self-service tools and cannot use the leaderboard. Placement and platform roles cannot use it either.

The default metric is current CGPA. A semester filter on CGPA selects the current cohort. SGPA uses the specified or latest recorded term. Trends require two adjacent valid semester records. Consistency means an absolute change of at most 0.10. Support requests show the lowest CGPAs for review. This is a heuristic, not an institutional intervention threshold. Zero GPA defaults, missing data and ambiguous duplicates are excluded. Marks use available recorded totals out of 100. Internal assessments use the mean of individual percentages for dated assessments through today. Attendance uses class counts. Two-subject comparisons use students with both records. Results include coverage, term detail, explanations and cutoff ties at two-decimal precision.

The frontend submits up to five prior user questions and omits analytics responses from session storage. A typical sequence is “Who are the top-performing students?”, “What about CSE?”, “Show the top 10.” and “Who improved the most?”. For two subjects, use “Compare marks in CS501 and CS502” with codes from the current university.

## Files changed in this pass

| Area | Paths |
| --- | --- |
| Ranking, dispatch and privacy | `backend/app/services/academic_rankings.py`, `assistant_privacy.py`, `kamppro_assistant.py`, `student_intent.py` |
| Provider and retrieval | `backend/app/services/general_chat.py`, `grounded_generation.py`, `ai_assistant_service.py`, `backend/app/api/v1/assistant.py` |
| Interface | `frontend/src/components/assistant.tsx`, `frontend/src/components/assistant-analytics.tsx` |
| Configuration and guidance | `.env.example`, `backend/.env.example`, `docker-compose.yml`, `docker-compose.prod.yml`, `documentation/GEMINI_SETUP.md`, this report |
| Tests and demo verification | `backend/tests/test_academic_rankings.py`, `backend/tests/test_grounded_generation.py`, `backend/scripts/demo_release_check.py` |
| Import, export or lint cleanup in existing work | `backend/app/api/v1/academics.py`, `backend/app/models/__init__.py`, `backend/app/services/academic_schedule.py`, `student_academic_queries.py`, `backend/scripts/configure_demo_rag.py`, `seed_demo_exam_schedule.py` |

The checkout had pre-existing edits and untracked files. No new schema change was needed. The existing 0008 academic schedule migration was already present. The demo check now calculates attendance extrema from its isolated copy because attendance changed after the earlier hardcoded expectation was recorded.

## Verification

- The final complete backend run passed 344 tests with 19 dependency deprecation warnings. Ruff passed. No standalone backend type checker was configured.
- A fresh temporary SQLite database upgraded to 0008_academic_schedule. Alembic check reported no new upgrade operations.
- Frontend typecheck, ESLint and production build passed. Both Compose configurations validated with sample settings and placeholder production parameters.
- The offline demo check passed 190 explicit API status assertions and exercised 432 static GET probes without a server error. This included document upload, access boundaries, citation opening, model fallback and deletion.
- A synthetic request to the configured gemini-3.5-flash-lite endpoint returned HTTP 200 with a candidate. Synthetic structured selection, general chat and projected intent probes succeeded. The configured timeout was 30 seconds, with an eight-second classifier cap. Timeout, rejected output and HTTP 429 handling were tested with mocks.
- On an isolated copy of the configured demo, “What is the university attendance policy?” produced a validated Gemini answer with two citations. Four faculty turns returned 5, 5, 10 and 1 results with no grounding calls. Tests covered scoped membership, tenant isolation, student denial, tied ranks, unavailable terms, ambiguous requests, approved document versions and revocation.

## Local browser verification

The local demo was exercised through the chat launcher using four separate sign-ins. The following counts describe the synthetic database used during verification.

| Role | Browser result |
| --- | --- |
| University administrator | 240 eligible records, including 56 in ECE. CSE subject marks covered 32 of 80. Switching to SGPA improvement retained CSE and cleared the subject. |
| Faculty | 16 eligible students. The top ten remained sorted after filtering to CSE. Section B returned no students. |
| Mentor | 27 ranked students matched the dashboard count. ECE returned no students. |
| Student | Personal SGPA was available. Both the topper request and its CSE follow-up were denied. A subsequent Gemini science answer stayed on topic. |

A rejected evidence selection originally produced an empty response despite available sources. Main chat now retries through the permission-checked local excerpt path. Both the fallback and Gemini citations opened successfully. Normalizing a generic university qualifier for lexical lookup produced the same minimum attendance section for both phrasings of the attendance policy question. The final browser check showed a Gemini quote about the 75% requirement matching the reopened source.

## Limits

The live check used SQLite and approved demo evidence. PostgreSQL, a real semantic embedding service, an external reranker, high-load behavior and production browser deployments were not verified live. Available assessment records can be partial. The schema has no historical cumulative GPA series. Large cohorts are measured in application memory. A tie can extend a requested result count. Short context can expire and the parser may need a precise department or subject code. Free-form personal information detection is heuristic. Keep general chat disabled where arbitrary typed text must stay local, and disable Gemini egress for a fully local deployment.

## Run on this Mac

From the existing configured workspace run

```sh
./start.command
```

Open http://localhost:5173 and use Control+C in the launcher terminal to stop both servers. The API listens on port 8000. See [Gemini setup](GEMINI_SETUP.md) for optional server-side configuration.

To repeat the main checks from the repository root run

```sh
(cd backend && .venv/bin/python -m pytest -q && .venv/bin/ruff check .)
(cd backend && export DATABASE_URL="sqlite:///$(mktemp -d)/check.sqlite" && .venv/bin/alembic upgrade head && .venv/bin/alembic check)
backend/.venv/bin/python backend/scripts/demo_release_check.py
(cd frontend && npm run typecheck && npm run lint && npm run build)
```
