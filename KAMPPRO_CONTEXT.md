# KampPro research handoff

## Status

P0 through P4 are complete. P5A added a read-only student advisory, an explicitly gated synthetic-model preview, and a reproducible risk experiment. The final backend suite passed 216 tests on disposable SQLite. No real student data trained a model. No schema, frontend, alert-delivery, or mentor-priority change was needed. P5B is pending approval. Credit usage was unavailable.

## Current system

- React, TypeScript and Vite frontend. FastAPI and Pydantic API under `/api/v1`, with SQLAlchemy sessions, Alembic migrations, PostgreSQL 16 in Compose, and SQLite for local development and default tests. Nginx serves and proxies the frontend. Production uses Redis-backed rate limiting.
- The main UI uses `/assistant/ask`. Greetings, wellbeing checks, app guidance and scoped live facts run first. Campus document questions use the same Gemini evidence pipeline as `/ai`. Platform chat retains its separate OpenAI-compatible helper.
- `/ai` provides persistent campus and personal conversations, feedback, SSE, document management, status and diagnostics. Campus turns retrieve fresh evidence without replaying old text to Gemini. Personal mode builds authorized context and renders it locally. The service stores messages and versioned citations, reauthorizes saved sources when displaying or opening them, and only streams already-validated answers.
- Ingestion accepts PDF, DOCX, TXT and Markdown, plus admin inline text. It stores structured extracted sections and bounded overlapping chunks. Reindex stages a replacement and atomically publishes it using a version check. PDF locators use physical pages. DOCX uses heading and paragraph anchors. Markdown and plain text use heading or line anchors with section offsets. Original binaries are absent.
- PostgreSQL defaults to scoped full-text search and exact pgvector cosine when compatible semantic embeddings and the extension are available. The service ranks bounded lists in PostgreSQL and reauthorizes the candidate union before loading its text. SQLite defaults to the existing 128-dimensional lexical blend and can opt into BM25 and exact cosine in Python. Ollama and OpenAI-compatible endpoints remain explicitly configured per P1.
- The `/ai` router enforces workspace membership, legal acceptance and the AI module gate. JWT checks and SQLAlchemy session scoping enforce tenant and student visibility. Documents use a coarse role-to-permission map. Generated `DocumentAccessRule` rows and department fields remain outside the existing role policy. P0 applies role, tenant, and active-document predicates before listing limits or ranking and removes vectors from diagnostic responses.
- Student risk alerts are threshold rules over attendance, assessments, SGPA changes, backlogs and missing work, with quantitative evidence and template explanations. Mentor priorities use a separate heuristic ranking. Career readiness uses weighted required skills, proficiency and verification. Career advice combines rule-based recommendations and skill gaps, Adzuna or Remotive listings, lexical skill matching and an optional generated summary. Placement applications store a resume URL. This audit found no trained risk model, resume parser, or semantic job ranking.

## Decisions and planned phases

1. **P0 complete.** Both assistants, document list/detail, diagnostics, and saved-answer reads share the document authorization policy. Department-level enforcement remains pending a policy and migration decision.
2. **P1 complete.** Versioned provenance, atomic rebuilds, embedding profiles and offline baselines are in place.
3. **P2 complete.** Authorized keyword and exact vector retrieval, reciprocal rank fusion, optional local reranking and a five-strategy benchmark are in place. Trained BGE models still need the planned quality and latency evaluation.
4. **P3 complete.** Shared structured Gemini selection, literal claim validation, reauthorization and abstention are in place. Live model accuracy, latency, and real token use still need evaluation.
5. **Publish reproducible experiment results.** Compare legacy, keyword, vector, fused and reranked retrieval on labeled synthetic queries with disjoint development and test sets. Record dataset, model and index versions, candidate budgets, seeds and hardware. Measure Recall@k, MRR or nDCG, answer accuracy, citation correctness, faithfulness, abstention, unauthorized-context incidents and p50/p95 stage and end-to-end latency. Evaluate student ML and resume/job matching as later workstreams against their respective rules and lexical baselines.

## P0 changes and files

- `backend/app/services/ai_assistant_service.py` requires an active principal and matching tenant, user and role session scope. A shared SQL policy filters by document tenant, active status and the existing permission matrix. Retrieval also checks the chunk tenant, then removes the vector from its returned payload.
- `backend/app/api/v1/ai_assistant.py` uses the shared policy for document list and detail, diagnostic search, conversation detail, previews, and outgoing message and SSE views. An answer with an unavailable source is replaced with an access notice and its citations are withheld. Restricted turns are excluded from provider history. New generated follow-ups retain internal document IDs for sources inherited from earlier turns.
- `backend/app/services/kamppro_assistant.py` passes the authenticated principal to shared retrieval and forwards only client-supplied user turns to the model. Client-supplied assistant turns lack trusted source IDs for reauthorization.
- `backend/tests/test_multitenancy_and_roles.py` and `backend/tests/test_conversational_ai.py` cover all five campus roles, cross-tenant and inactive documents, filtering before limits and ranking, diagnostics, both prompt paths, citation revocation, previews, and follow-up history and SSE. `KAMPPRO_CONTEXT.md` records the milestone.

## P0 verification

- Focused conversation and tenant tests passed, 33 tests with 18 warnings.
- Security integration and response privacy tests passed, 30 tests with 18 warnings.
- Combined run on final code passed, 63 tests with 18 warnings. The suite used disposable SQLite and a mocked LLM, so PostgreSQL and live-provider behavior were untested.
- Ruff passed on the changed AI service, API route, and two test files. The check that also included the main assistant reported three pre-existing findings in that file, one import-order finding and two broad exception handlers.

## Remaining security gaps

Department ACL rows still need an explicit enforcement and compatibility decision. Previously delivered or client-cached text cannot be revoked. Legacy answers without source IDs cannot be associated with a revoked document. Existing raw text and conversation retention, provider egress, and prompt-injection controls need further review. P0 checks permissions at request time and does not coordinate an in-flight provider request with a simultaneous administrative revocation.

## P1 implementation and files

- `backend/app/services/document_text.py` extracts PDF pages, DOCX heading sections, and Markdown/text line sections. Chunks stay within one source section. Chunking version `structure-v1` bounds chunks to 550 characters and 120 whitespace-delimited words, with up to 80 characters of overlap. These are tokenizer-independent limits. Extraction applies an upload cap, extracted-character cap, page cap, DOCX archive expansion cap, and chunk-count cap.
- `backend/app/models/ai_assistant.py` and `backend/alembic/versions/0004_document_provenance.py` add nullable structured source sections and index-generation columns. Existing tenant, document and chunk IDs are retained. The source version is the original file hash where available. A legacy extracted-content fingerprint is labeled when no file hash remains. Citation identity includes document, index generation and chunk order in addition to the chunk row ID. Old binary uploads are re-embedded from existing chunks and marked with legacy locators. Missing binary locators require re-upload.
- `backend/app/services/ai_assistant_service.py` prepares embeddings before publication, changes the current generation only if the prior generation still matches, and atomically inserts new chunks and removes superseded chunks. A competing rebuild returns 409. Shared SQL filters cover tenant, active status, role, and current generation before either detail or ranking reads chunk content. Failed extraction or embedding leaves published content available.
- `backend/app/services/embedding_service.py`, `backend/app/core/config.py`, `docker-compose.yml`, and `docker-compose.prod.yml` use a provider/model/revision/dimension profile. The local default remains lexical hashing v1. A compatible local OpenAI-style or Ollama service can provide BGE-small-en-v1.5 vectors at 384 dimensions. Set `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL`, `EMBEDDING_MODEL_REVISION`, `EMBEDDING_DIMENSIONS`, and the provider endpoint as applicable. Revision is an operator-declared pinned artifact identity. Non-loopback endpoints also require `EMBEDDING_ALLOW_REMOTE=true`. Proxies and redirects are disabled for embedding calls. A mixed, incomplete, malformed or unavailable semantic index falls back to one local lexical space for the full authorized corpus. Index writes with an explicitly configured but failing provider return 503.
- `backend/app/schemas/ai_assistant.py`, `backend/app/api/v1/ai_assistant.py`, `backend/app/services/llm_service.py`, and `backend/app/services/kamppro_assistant.py` expose versioned locators in authorized responses and citations. New non-PDF citations omit page numbers. Access revocation still applies through P0.
- `backend/tests/test_document_provenance.py` adds synthetic parser, reindex, concurrent publication, stale-generation, citation, and embedding tests. `backend/scripts/benchmark_retrieval.py` contains the synthetic labeled corpus and repeatable benchmark. `KAMPPRO_CONTEXT.md` records the milestone.

## P1 measured baselines and verification

The benchmark used 14 synthetic chunks, 10 labeled queries, Python 3.14.8 on macOS arm64 and 100 timing repetitions. Metrics are chunk-level. Latency includes query encoding and in-memory ranking and excludes ingestion, database calls and model generation.

| Baseline | Recall@5 | MRR@5 | p50 ms | p95 ms |
|---|---:|---:|---:|---:|
| Existing lexical blend, production threshold 0.28 | 0.800 | 0.800 | 0.207 | 0.230 |
| Standalone keyword BM25 | 1.000 | 0.950 | 0.020 | 0.023 |
| Exact cosine over the local lexical hash vectors | 0.900 | 0.770 | 0.121 | 0.139 |

Run from `backend/` with `PYTHONHASHSEED=0 python -m scripts.benchmark_retrieval`. BM25 is a portable keyword baseline. Exact cosine uses lexical vectors, so its results provide no evidence about BGE or PostgreSQL quality. The small hand-labeled fixture is a smoke benchmark.

- Existing P0 and adjacent regression run passed, 63 tests with 18 warnings. The final combined run added five provenance tests and passed, 68 tests with 18 warnings.
- The SQLite Alembic smoke check upgraded a disposable database from the previous revision to `0004_document_provenance` and confirmed the new head. Downgrade was not run.
- Ruff passed on the changed Python files excluding the main assistant, which retains its three P0-documented lint findings.

## P2 architecture and files

- `backend/app/services/ai_assistant_service.py` retains the passage-list interface used by both assistants. P0/P1's shared SQL query constrains tenant, role, active status, chunk tenant and published index generation before either candidate branch. `backend/app/services/hybrid_search.py` runs those branches, reapplies the same query while hydrating the bounded candidate union, fuses ranks and optionally reranks. Provenance fields and the existing 0–1 source score are preserved.
- `backend/app/services/postgres_retrieval.py` ranks a normalized heading-plus-content text search with PostgreSQL `ts_rank_cd`. Additive migration `backend/alembic/versions/0005_document_full_text.py` provides the matching GIN expression index on PostgreSQL and is a no-op on SQLite. Exact cosine uses pgvector's cosine distance on P1 JSON vectors after validating shape, numeric range, nonzero magnitude, dimensions and exact profile. The database sends back only top candidate IDs for hydration. There is no approximate index or stored typed vector backfill.
- `backend/app/services/retrieval.py` implements authorized SQLite BM25 and exact cosine, deterministic RRF, and optional reranking. RRF uses one rank per chunk per list, breaks ties by chunk ID and normalizes the score for existing citation schemas. The optional CrossEncoder adapter requires an operator-provisioned local artifact directory, declared revision and local `sentence-transformers`. BAAI/bge-reranker-base is a candidate for evaluation. Loading is local-only with remote-code execution disabled. Missing models, runtime errors or invalid scores keep the fused order. [BGE reranker model card](https://huggingface.co/BAAI/bge-reranker-base)
- `backend/app/services/embedding_service.py` exposes P1's compatibility predicate. P2 uses provider, model, revision and dimensions when comparing vectors. The selected model can be `BAAI/bge-small-en-v1.5` with 384 dimensions. With mixed profiles, compatible candidates contribute only to the vector branch. All eligible chunks can still compete in keyword ranking. Missing pgvector, no compatible vectors, unavailable embedding service or no positive cosine hits falls back to keyword ranking. [BGE embedding model card](https://huggingface.co/BAAI/bge-small-en-v1.5) · [pgvector](https://github.com/pgvector/pgvector)
- `backend/app/core/config.py`, `docker-compose.yml` and `docker-compose.prod.yml` expose `RETRIEVAL_MODE` (default `auto`: PostgreSQL hybrid, SQLite legacy), `RETRIEVAL_CANDIDATE_LIMIT` (20 per branch), `RETRIEVAL_RRF_CONSTANT` (60), and the `RERANKER_MODEL_PATH`, `RERANKER_MODEL_ID`, `RERANKER_MODEL_REVISION` and `RERANKER_CANDIDATE_LIMIT` (12) settings. Use `hybrid` for SQLite development or `legacy` for rollback. For a container deployment, provide the local model directory in the container and install the optional runtime separately.
- `backend/app/api/v1/ai_assistant.py` adds admin-only, per-request ranking diagnostics with strategy, candidate counts, fallback reasons and applied model profiles. Responses exclude vectors, service URLs and artifact paths. Existing assistant clients need no changes.
- `backend/tests/test_hybrid_search.py` covers exact-profile and malformed-vector handling, lexical fallback, authorization through both model paths, stale generations, deduplication, deterministic ties, and reranker failure. `backend/tests/test_conversational_ai.py` and `backend/tests/test_multitenancy_and_roles.py` explicitly select legacy retrieval for tests that stub the legacy ranker. `backend/scripts/benchmark_retrieval.py` and this handoff record the evaluation.

## P2 measured synthetic evaluation

Reused P1's fixed 14-chunk, 10-query labeled fixture as a regression benchmark. It is not an independent held-out evaluation. The vector runs use local lexical hash vectors. The rerank run uses a deterministic term/bigram overlap proxy through the production reranking interface. No BGE weights were downloaded or run. Timings on Python 3.14.8, macOS arm64, include query encoding and in-memory ranking, with 100 repetitions per query. Candidate counts are means before the top-five cut. Fallbacks were counted once per labeled query.

| Strategy | Recall@5 | MRR@5 | nDCG@5 | p50 ms | p95 ms | Candidates | Fallbacks |
|---|---:|---:|---:|---:|---:|---:|---:|
| Existing lexical blend | .800 | .800 | .800 | .202 | .210 | 2.0 | 0/10 |
| Keyword BM25 | 1.000 | 1.000 | 1.000 | .042 | .046 | 2.4 | 0/10 |
| Exact cosine, lexical vectors | .900 | .770 | .802 | .093 | .097 | 13.1 | 0/10 |
| Hybrid RRF | 1.000 | 1.000 | 1.000 | .141 | .149 | 13.1 | 0/10 |
| Hybrid RRF with overlap proxy | 1.000 | .950 | .963 | .178 | .186 | 13.1 | 0/10 |

Run from `backend/` with `PYTHONHASHSEED=0 python -m scripts.benchmark_retrieval`. An authorized, provisioned local model can be evaluated with `--local-reranker --repeats 1`. RRF tied BM25 on this fixture and the proxy reduced ranking quality. These results establish a regression baseline and do not justify a production speed or quality claim.

## P2 verification and limits

- Final SQLite run passed 75 tests with 18 warnings, covering hybrid search, provenance, conversations, tenancy, security integration and response privacy.
- Final disposable PostgreSQL 19/PGlite run with pgvector 1.0.0 passed 40 tests with 18 warnings, covering the hybrid, conversational and multitenancy modules. The semantic vectors and generator were mocked. The PostgreSQL-specific keyword and exact cosine SQL branches ran.
- Alembic upgraded disposable SQLite through 0005. On a separate disposable PostgreSQL fixture schema stamped at 0004, it applied 0005 and created the GIN index. An isolated text-search predicate showed GIN eligibility in EXPLAIN. The small scoped query preferred the tenant indexes. No production migration or downgrade ran. [PostgreSQL 16 GIN text search](https://www.postgresql.org/docs/16/textsearch-indexes.html)
- Ruff passed on the changed Python files. Production PostgreSQL 16 deployment, live encoder quality, and BGE reranker quality and latency remain unverified. Exact PostgreSQL vector ranking still scans compatible vectors and casts JSON in the database. Compare a typed-vector layout and candidate coverage at representative scale before considering approximate indexes. SQLite hybrid scans the authorized corpus in development. The retained conversation relevance filter can still discard semantic-only hits before generation.

## P3 architecture and changed files

- `backend/app/services/grounded_generation.py` implements native Gemini structured JSON over the existing HTTP client. It sends a question and bounded request-local evidence IDs with source text. The model selects exact supporting sentences with a status of supported, insufficient, or conflict. Each selected sentence must exist verbatim after whitespace normalization in every cited supplied excerpt and meet the configured topic-overlap threshold. Unknown or duplicate IDs, extra fields, fabricated prose, empty support, and omitted marked qualifiers fail validation. The server constructs citation metadata and numbering. Numeric and explicit-negation conflicts in matching statement frames can be detected before provider egress. Model-flagged conflicts show the differing authorized quotes as a possible conflict.
- `backend/app/services/ai_assistant_service.py` shares P0/P1/P2 retrieval, refetches authorized published evidence before selection, and rechecks cited chunks after generation and before reading stored messages. The check matches document and chunk ownership, current document source version, and published index generation. Removed, inactive, restricted, or superseded sources withhold the affected answer and snippet. New campus turns never replay stored or client-supplied history to Gemini. `backend/app/services/kamppro_assistant.py` uses the same pipeline after existing deterministic handlers. `backend/app/services/llm_service.py` now renders personal-mode templates locally and retains SSE helpers. Campus document answers configured with a legacy OpenAI-compatible, Anthropic or Ollama provider use the offline evidence path. Existing configured platform and mentor helpers stay separate.
- `backend/app/api/v1/ai_assistant.py` preserves existing response keys, reports the gated Gemini capability, and adds a no-store version-specific citation endpoint with no internal metadata. `frontend/src/components/chat.tsx` reopens citations through that endpoint whenever expanded and withholds stored snippets when authorization fails. No frontend redesign or generated type churn was needed.
- `backend/app/core/config.py`, `docker-compose.yml`, and `docker-compose.prod.yml` expose the Gemini and evidence controls. `backend/tests/test_grounded_generation.py` adds API, provider, citation-open, replay, and race cases. P0/P2 regressions in `backend/tests/test_conversational_ai.py`, `backend/tests/test_hybrid_search.py`, and `backend/tests/test_multitenancy_and_roles.py` assert the current campus behavior. `backend/scripts/benchmark_grounded_generation.py` is the synthetic regression harness.

## Egress, evidence and abstention

Gemini egress requires `LLM_PROVIDER=gemini`, `GEMINI_ALLOW_EGRESS=true`, an explicitly set `GEMINI_MODEL` and `GEMINI_API_KEY`, and `GEMINI_APPROVED_DOCUMENTS` as a JSON list of exact `tenant_id:document_id:document_version` entries approved for external processing. The document must also be currently readable and have the university-wide PUBLIC level. Every retained relevant passage must satisfy the egress gate. A reindex of the same file keeps the source approval but invalidates old citation generation IDs. The endpoint is fixed to Google's HTTPS Gemini API. Redirects and environment proxies are disabled, and the request has no tools, history, student records, database IDs or diagnostic data. Recognizable personal questions are blocked before retrieval and suspicious passages withheld. Pattern checks do not detect all personal information or instructions. Operators must review approved documents. [Gemini structured output](https://ai.google.dev/gemini-api/docs/structured-output)

The default lexical coverage is 0.34 using distinct normalized query terms and five-character prefixes. The defaults allow up to four relevant excerpts of at most 650 characters each, further bounded by the assistant's retrieval limit. These are conservative policy controls and are not calibrated probabilities. The service abstains on missing evidence, an invalid or insufficient selection, failure to resolve a citation, or provider errors including timeouts. If egress is disabled or ineligible, it can show clearly labeled local excerpts without asserting a complete answer. Literal matching and qualifier checks do not prove semantic entailment or detect all contradictions. Results are bounded by retrieval coverage.

## P3 synthetic evaluation and verification

Run from `backend/` with `python -m scripts.benchmark_grounded_generation`. The harness uses 12 labeled scripted responses and local HTTP MockTransport with 100 repetitions. It tests supported, unsupported, conflicting, offline and timeout outcomes. Answer correctness matched **12/12** expected outcomes. Citation precision, expected-citation coverage, and literal quote faithfulness each matched **7/7**. Expected abstentions matched **7/7**. Across 900 mock calls there were 800 complete mock-response timings, with **0.227 ms p50** and **0.347 ms p95** of in-process adapter time. Real Gemini accuracy, latency, and token usage were unavailable. The adapter consumes provider-reported counts when present. No results here measure independent model quality or production university traffic.

- The final full backend run passed 199 tests with 18 warnings on a fresh disposable SQLite database. Tests covered both assistant contracts, fabricated IDs and claims, omitted qualifiers, conflicting and missing evidence, timeout and malformed output, cross-tenant citation attempts, version mismatch, revocation during generation, stored replay and citation reopening.
- Frontend TypeScript passed from a temporary npm workspace. Ruff passed on the new service and changed backend/test files outside the main assistant. The main assistant still has two pre-existing lint findings (an attendance import and the legacy mentor helper's broad catch).
- Live Gemini, production PostgreSQL, trained retrieval/reranker weights, browser interaction, and model-level faithfulness were not tested in P3. Previously delivered copies cannot be revoked. Historical answers without chunk IDs use the older document-only replay check. A request already sent cannot be recalled if access changes while in flight, but the response is rechecked before publication. Offline excerpt admissibility remains heuristic.

## P4 evaluation architecture and files

- `backend/scripts/research_dataset.py` generates `research/synthetic_universities_v1.json` from seed 40731. Dataset version `kamp-pro-research-v1`, SHA-256 `f3c63f30399a5776701151e0de284c13643f285b0e6d0a2575dd2a03da2bf8a5`. Four synthetic universities provide 40 documents across six policy topics and 56 labeled queries. Alder is development. Birch, Cedar and Dogwood are held out by institution. The split is frozen, but wording templates are shared across the institutions.
- `backend/scripts/research_evaluation.py` uses fresh file-backed SQLite, the production indexer, read policy and ranking primitives. A compares five rankers on scoped evidence. B tests P3 with an independently labeled, scoped context and scripted provider outputs, so ranking and grounding failures can be distinguished. D uses the service retrieval path over 100, 1,000 and 10,000 synthetic chunks. The optional live Gemini mode requires explicit approval, existing Gemini egress/model/key configuration, and a hard input case limit. It uses only the generated synthetic corpus and writes separate results. It was not executed.
- `backend/scripts/research_security.py` executes explicitly mapped defenses against a disposable SQLite schema, records individual expected and observed test outcomes, and strips pytest output from the artifact. `backend/tests/test_research_security.py` instruments keyword/vector ranking, reranking, grounding, embedding-query and outbound Gemini boundaries. `backend/tests/test_research_evaluation.py` checks dataset reproducibility, held-out separation, metrics and the opt-in live guard.
- `research/P4_RESEARCH_REPORT.md` records methodology, configuration, measurements, comparisons and limitations. `research/human_review_template.csv` is blank and separate from automatic metrics. `research/results/` contains machine-readable development, held-out, security and three scale artifacts.

## P4 actual results

- **A. Retrieval** — Of 39 held-out ranked cases per strategy, 30 had relevance labels. Legacy Recall@5/MRR@5/nDCG@5 were .900/.900/.900. BM25 and both RRF configurations reached 1.000/1.000/1.000. The exact cosine lexical baseline reached 1.000/.944/.959. BM25 tied both RRF configurations on quality and had the lowest p95 ranking time (.025 ms versus .098 ms for RRF and .138 ms for legacy). Each strategy had 195 in-memory timing samples. There was no trained semantic or cross-encoder inference.
- **B. Grounded contract** — 36/42 held-out cases matched the expected outcome and citation set. Citation precision was 33/39 and coverage 33/36. Literal quote and version checks passed 39/39, with zero unsupported rendered quotes. Exact abstention matched 9/12. Three accepted-by-label paraphrases were screened out and three ambiguous cases returned offline excerpts where exact abstention was expected. Mock adapter latency was 0.284 ms p50 and 0.828 ms p95 over 15 calls. Real provider latency, usage and human quality remain unmeasured.
- **C. Security** — All 13 controls passed across 20 selected pytest cases. Synthetic foreign-tenant, restricted, inactive and stale chunks were absent at every instrumented ranker, reranker, grounding and Gemini boundary. Stale citation and revoked replay assertions passed. Approved synthetic sensitive text made zero provider requests. The expected/observed outcomes are in `research/results/security.json`.
- **D. Scale** — Indexing took 61.9, 142.0 and 961.7 ms at 100, 1,000 and 10,000 chunks. At 10,000 chunks, legacy p50/p95 was 305.49/318.95 ms and the hybrid BM25 fallback was 216.99/244.97 ms. Process peak was 242.7 MiB. There were no retrieval exceptions in 108 requests. All 54 hybrid requests used keyword fallback. The SQLite workload scanned the authorized corpus in both modes.
- **Verification** — Full backend run passed 205 tests with 18 warnings on disposable SQLite. Ruff passed for the P4 Python files. All six result files were read back, the five dataset digests matched, and all security controls reported passing cases.

## P4 reproduction and limits

From `backend/`, use the existing backend dependencies:

```sh
export PYTHONHASHSEED=0
python -m scripts.research_dataset
python -m scripts.research_evaluation quality --split development
python -m scripts.research_evaluation quality --split held_out
python -m scripts.research_evaluation scale --size 100 --repeats 3
python -m scripts.research_evaluation scale --size 1000 --repeats 3
python -m scripts.research_evaluation scale --size 10000 --repeats 3
python -m scripts.research_security
```

The three held-out institutions share templates, so paired deltas are descriptive and no independence-based interval or significance claim is made. B uses authorized labeled context and scripted provider decisions, so its results are regression evidence rather than independent model or end-to-end answer quality. The scale test is a sequential workstation SQLite workload with one indexing observation per size. Wider injection coverage, human quality, production PostgreSQL behavior and trained inference still need independent evaluation.

## P5A architecture and changed files

- `backend/app/services/risk_service.py` shares the existing rule predicate loop with a read-only preview. Alert persistence, duplicate handling, notifications, severity and mentor priority logic remain in the original workflows. The planner remains available on its existing assistant route.
- `backend/app/services/risk_advisory.py`, `backend/app/schemas/risk_advisory.py`, `backend/app/api/v1/risk.py` and `backend/app/core/config.py` add `GET /api/v1/risk/students/{student_id}/advisory`. The route uses tenant and student scope, module authorization and the existing placement-officer restriction. It returns rule signals and read-only attendance recovery, academic improvement, mentor follow-up and mentor review suggestions. It does not modify records or trigger interventions. `STUDENT_RISK_RESEARCH_MODEL_PATH` is off by default. The preview requires development or test, both a synthetic university and synthetic user, sufficient observed evidence, and a uniquely active, dated term in its first half. An invalid, missing or incompatible artifact, sparse input, or out-of-scope principal uses the existing rules.
- `backend/scripts/student_risk_dataset.py` generates all examples without database access. `backend/scripts/student_risk_experiment.py` trains and evaluates the models. `backend/requirements-research.txt` pins the optional research stack. API inference reads bounded JSON, requires no training libraries, and does not deserialize executable objects. `backend/tests/test_risk_advisory.py` covers feature validation, prediction fidelity, missing model and late snapshots, teacher/student scope and workflow compatibility.
- `research/P5A_STUDENT_RISK_REPORT.md`, `research/results/student_risk_metrics_v1.json` and `research/results/student_risk_logistic_v1.json` contain the protocol, actual metrics and portable artifact. There is no production-validated student model.

## P5A dataset, models and results

Synthetic-only dataset `kamppro-synthetic-risk-v1`, seed 58231, canonical SHA-256 `71fee43a4c5a2823189f0b5478d287f20d53163b11fe98f57531b53b2490fe31`. The generated tabular fixture is dedicated under CC0 1.0. The target is at least one simulated end-of-term course failure after a midterm observation. The generator uses separate latent drivers and a future random event for the outcome, without deriving it from alerts or recorded scores. Cohorts are disjoint across 3,000 training, 900 validation and 1,200 test rows.

Predictors are current-term overall and lowest-subject attendance, lowest usable dated assessment percentage, SGPA decline from adjacent prior terms, the immediately prior backlog count, and the absence of usable assessment records. Current-term final marks, term status, new backlogs, alerts and identifiers are excluded. Median imputation and logistic scaling are trained only on the training partition. Operating points maximize validation F2 subject to a 25% validation false-positive-rate budget. Independent real-world historical labels and cutoff snapshots are not established.

| Held-out model | Precision | Recall | F1 | ROC-AUC | FP | FN |
|---|---:|---:|---:|---:|---:|---:|
| Default rules | .328 | .799 | .466 | — | 503 | 62 |
| Logistic regression | .456 | .539 | .494 | .714 | 198 | 142 |
| Decision tree | .439 | .494 | .465 | .687 | 194 | 156 |
| Random forest | .447 | .519 | .480 | .710 | 198 | 148 |
| Histogram gradient boosting | .451 | .506 | .477 | .702 | 190 | 152 |

Logistic threshold .29, held-out Brier .1682 and ten-bin calibration error .0347. Gating with rule fallback covered 1,142 ML predictions and 58 fallbacks, with 222 false positives and 133 false negatives. Logistic recall was .596 on regular simulated records and .429 on sparse records, with 813 and 387 participants respectively. This is a missingness comparison, not fairness evidence for real groups. The rule baseline recovered more simulated cases, with more false positives. This trade-off is why operational alerts remain on the existing rules.

The JSON logistic model emits exact additive contributions to log odds relative to its training means. Outputs list a baseline, individual directions, observed values or imputation, and model version. They describe associations and do not establish causes. Portable probabilities matched scikit-learn to within 2.23e-16 on the held-out set. A rerun reproduced the artifact byte-for-byte. The research report records p50/p95 inference latency, calibration, all confusion matrices and methods.

## P5A verification and limitations

- Focused academic and access tests passed, 64 tests. The final full suite passed 216 tests with 18 warnings on fresh disposable SQLite. Tests exercise synthetic-only model access, student/mentor/faculty scope, role and tenant denials, model loading failure, incomplete and invalid records, future outcome exclusion, exact explanations, and unchanged alert counts, existing profile and planner behavior.
- Ruff passed the new and changed Python code apart from the risk route's pre-existing late Pydantic import finding.
- Reproduce from `backend/` in an isolated environment with `requirements-dev.txt` and `requirements-research.txt`, using `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m scripts.student_risk_experiment`. The training runner does not read the app database. The API uses only its validated JSON artifact and no new runtime dependency.
- No real world temporal validation, consented training cohort, protected-group fairness assessment, outcome calibration, or production scoring was attempted. Cumulative attendance and editable marks cannot reconstruct old observations. Assessment record absence can indicate missing entry and does not prove incomplete coursework. Human review and support decisions stay with authorized staff.

## Exact next milestone

**P5B — AI Career Intelligence.** After approval, audit current career, placement and recommendation workflows and consent boundaries. Prototype resume skill extraction and explainable job/skill-gap matching against public or synthetic fixtures. Compare against the existing lexical matching and readiness rules. Keep P5A model predictions separate from placement or eligibility decisions.

## Existing verification commands

From `backend/`, using an already provisioned environment and the default temporary SQLite target:

```sh
python -m pytest -q tests/test_conversational_ai.py tests/test_multitenancy_and_roles.py tests/test_security_and_integration.py tests/test_response_privacy.py
python -m pytest -q tests/test_student_intelligence.py tests/test_risk_intelligence.py tests/test_recommendation_engine.py tests/test_placement_readiness.py
python -m pytest -q
```

The harness seeds synthetic data at import and drops and recreates the selected schema. A PostgreSQL test run requires a dedicated disposable database supplied through `TEST_DATABASE_URL`. The standard harness forces offline generation and lexical embeddings, so neither a PostgreSQL pass nor the archived release results validate semantic retrieval or live providers.

## Pending approval

The P5B continuation remains pending approval. Wider deployment, real-student modeling, research governance and data authorization remain open.

## P5B checkpoint — Audit and local resume preview

Career routes reuse the student profile, tenant skill catalogue and role requirements. Only students update their own goals and declared skills. Scoped staff reads use the workspace guard and student visibility rules. Faculty-verified skill levels are protected from self-report overwrites. Placement scores weight requirements and proficiency and discount unverified skills. Adzuna and Remotive listings use cached role queries, with lexical title and skill matching. The coach combines readiness and observed job skill demand, with optional configured text generation. Placement applications retain the existing resume URL field.

The first bounded subtask adds a student-only PDF/DOCX review to the existing career skills editor. The preview validates the extension, signature and 2 MiB limit and reuses the bounded document extractors. It returns normalized tenant catalogue matches, page or section locators where available, and section line counts. It sends no external requests, writes no resume or skill records, and returns no raw resume text. JavaScript/JS and PostgreSQL/Postgres normalize as aliases. SQL stays separate from PostgreSQL. Matches are resume mentions, never verification or proficiency. Students manually select levels using existing self-report saving. No durable resume provenance is recorded.

Files changed: `backend/app/api/v1/career.py`, `backend/app/services/resume_preview.py`, `backend/tests/test_resume_preview.py`, `frontend/src/pages/career.tsx`, and this handoff.

44 focused tests passed on disposable SQLite, covering both document formats, malformed and oversized uploads, alias deduplication, placement denial, unauthenticated denial, unchanged skill state, placement, recommendations and multitenancy. Frontend TypeScript and targeted Ruff passed. No ranking benchmark or live calls ran. Scanned PDFs, graphical layouts and free-form education or experience facts remain outside this preview.

**Exact continuation — P5B matching and roadmaps.** After approval, add required/preferred job requirement extraction and explainable rank signals in `CareerService.jobs` while preserving provider source, posted time and cache semantics. Use explicit declared and verified evidence, keep related skills distinct, and provide a lexical fallback. Build a structured roadmap from existing role requirements and vetted catalogue resources. Evaluate on frozen synthetic jobs and profiles against the current lexical ranking with Precision@5, Recall@5, nDCG@5, explanation checks and latency. Include skill extraction precision/recall against labeled synthetic resumes. P6 has not started.

## P5B consolidation — Verified continuation checkpoint

No application files changed in this review. Re-ran 44 focused tests on disposable SQLite (44 passed, 18 warnings) and confirmed targeted Ruff and frontend TypeScript pass. The backend run covered `test_resume_preview.py`, `test_placement_readiness.py`, `test_recommendation_engine.py`, and `test_multitenancy_and_roles.py`. No packages were installed and no live providers were called.

An additional disposable SQLite probe inserted distinct catalogue skills in two synthetic tenants and submitted the same DOCX to each student's session. Each response contained only the caller's tenant skill. An explicit foreign `student_id` returned 404. SQL instrumentation observed zero write statements during those preview calls, which returned no level or verification fields. The probe assertions passed. Its shell wrapper subsequently tried to assign zsh's reserved `status` variable and reported a wrapper error.

`POST /api/v1/career/resume/preview` uses the university workspace and placement-readiness module guard, resolves only the caller's student record, and rejects staff uploads. The existing editor holds preview results in component state and requires a separate Save action using `PUT /career/skills`. New declarations on that path are unverified and existing verified levels are protected. The preview has no stored resume resource or subsequent retrieval endpoint. Its success response is marked private/no-store. Multipart handling may temporarily spool upload bytes before the handler's 2 MiB read check. Results are catalogue mentions with limited locators and section line counts, so scanned PDFs, complex layouts, contextual skill disambiguation and durable provenance remain outside the current scope.

### Minimal continuation after approval

1. Extend normalization in `app/services/resume_preview.py` and reuse it alongside `skill_patterns` and `mentions` in `app/services/career_service.py`. Resolve catalogue aliases deterministically. Represent related technologies separately from exact aliases. Preserve the existing `StudentSkill` verification semantics and distinguish transient resume mentions from saved declarations and institutional evidence. Legacy origin is unknown where no provenance was recorded.
2. Extend `CareerService.jobs` in place. Keep `fetch_jobs`, its Adzuna and Remotive adapters, source timestamps and cache semantics. Identify explicit required and preferred competencies, and report unknown requirements separately. Compare a local, configurable semantic signal against the existing lexical ranker, retaining lexical fallback and withholding resume text from providers. Explain which requirements match and which evidence still needs verification.
3. Reuse `PlacementService.calculate_placement_readiness`, role skill requirements and `CareerService.coach` for evidence-aware gaps. Add sequenced objectives, practice tasks and measurable completion criteria to the existing coach response. Use the recommendation catalogue for vetted resources and omit resource links when none are available.
4. Freeze synthetic resumes, postings and relevance labels, then compare with the unchanged lexical baseline using the patterns in `backend/scripts/research_evaluation.py` and `research/results/`. Report extraction precision/recall, Precision@5, Recall@5, nDCG@5, explanation validity and latency. Test empty requirements, freshness, provider failure, fallback and permissions in disposable SQLite with mocked feeds.

The first continuation task is shared normalization plus required/preferred extraction inside the existing career service. Semantic ranking, roadmaps and new research results have not been implemented.

## GitHub publication checkpoint

The current P0–P5B resume-preview tree was staged on top of the existing GitHub main history in a separate clone. The original workspace has a local backup. The publication tree omits caches, local SQLite data, archived screenshots with unverified personal-data provenance, and local binary report copies. Markdown research reports, results, migrations, source and tests are preserved. Import CSVs with personal fields now use explicit synthetic identities and reserved email domains. The original files remain in the local backup.

Publication verification: 224 tests passed on disposable SQLite, SQLite migrations reached head, and frontend typecheck, lint and build passed. Backend Ruff reported 21 findings outside the cleanup scope. The staged filename and credential-pattern review and the existing history scanner found no credential matches requiring removal. This is a heuristic review. History was preserved, so older public revisions may still contain previously published files. No production database or deployment was verified.

The source publication commit was pushed to GitHub main by fast-forward. This follow-up preserves the previously tracked executable bits for launch and maintenance scripts. The local workspace and safety archive were retained.
