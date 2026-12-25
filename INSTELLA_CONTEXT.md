# Instella research handoff

## Status

Current code is a verified **v1.0.0-rc.1 release candidate**, not a live production deployment. Final
stabilisation passed 312 SQLite tests and 310 PostgreSQL tests with two SQLite-only skips. The existing
career/resume/roadmap, grounded retrieval, live analytics and faculty attendance workflows are implemented;
P0–P5 entries below are historical checkpoints. See the final mission entry and
`documentation/FINAL_STABILISATION.md` for current evidence, limitations and exact deployment steps.

## Current system

- React, TypeScript and Vite frontend. FastAPI and Pydantic API under `/api/v1`, with SQLAlchemy sessions, Alembic migrations, PostgreSQL 16 in Compose, and SQLite for local development and default tests. Nginx serves and proxies the frontend. Production uses Redis-backed rate limiting.
- The main UI uses `/assistant/ask`. Greetings, wellbeing checks, app guidance and scoped live facts run first. Campus document questions use the same Gemini evidence pipeline as `/ai`. Platform chat retains its separate OpenAI-compatible helper.
- `/ai` provides persistent campus and personal conversations, feedback, SSE, document management, status and diagnostics. Campus turns retrieve fresh evidence without replaying old text to Gemini. Personal mode builds authorized context and renders it locally. The service stores messages and versioned citations, reauthorizes saved sources when displaying or opening them, and only streams already-validated answers.
- Ingestion accepts PDF, DOCX, TXT and Markdown, plus admin inline text. It stores structured extracted sections and bounded overlapping chunks. Reindex stages a replacement and atomically publishes it using a version check. PDF locators use physical pages. DOCX uses heading and paragraph anchors. Markdown and plain text use heading or line anchors with section offsets. Original binaries are absent.
- PostgreSQL defaults to scoped full-text search and exact pgvector cosine when compatible semantic embeddings and the extension are available. The service ranks bounded lists in PostgreSQL and reauthorizes the candidate union before loading its text. SQLite defaults to the existing 128-dimensional lexical blend and can opt into BM25 and exact cosine in Python. Ollama and OpenAI-compatible endpoints remain explicitly configured per P1.
- The `/ai` router enforces workspace membership, legal acceptance and the AI module gate. JWT checks and SQLAlchemy session scoping enforce tenant and student visibility. Documents use a coarse role-to-permission map. Generated `DocumentAccessRule` rows and department fields remain outside the existing role policy. P0 applies role, tenant, and active-document predicates before listing limits or ranking and removes vectors from diagnostic responses.
- Student risk alerts are threshold rules over attendance, assessments, SGPA changes, backlogs and missing work, with quantitative evidence and template explanations. Mentor priorities use a separate heuristic ranking. Career readiness uses weighted required skills, proficiency and verification. Career advice combines rule-based recommendations and skill gaps, Adzuna or Remotive listings, lexical skill matching and an optional generated summary. Placement applications store a resume URL. Operational scoring remains rule-based. A separate gated synthetic research model is not validated for real decisions. Career workflows now include transient local resume previews, shared skill aliases, requirement extraction, deterministic relationship reranking with lexical fallback and evidence-aware roadmaps; no genuine semantic-model improvement is claimed.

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
- `backend/tests/test_multitenancy_and_roles.py` and `backend/tests/test_conversational_ai.py` cover all five campus roles, cross-tenant and inactive documents, filtering before limits and ranking, diagnostics, both prompt paths, citation revocation, previews, and follow-up history and SSE. `INSTELLA_CONTEXT.md` records the milestone.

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
- `backend/tests/test_document_provenance.py` adds synthetic parser, reindex, concurrent publication, stale-generation, citation, and embedding tests. `backend/scripts/benchmark_retrieval.py` contains the synthetic labeled corpus and repeatable benchmark. `INSTELLA_CONTEXT.md` records the milestone.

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

Verified GitHub main at 721f17c0abf035ece2b9009b263386265856f2c1 against both the remote ref and the fetched tree.

## P5B Task 1 — Shared skill normalization and structured job requirements

`backend/app/services/skill_normalization.py` now owns exact alias and tenant catalogue matching. `resume_preview.py` reuses it, retaining transient `resume_preview` provenance. `job_requirements.py` classifies explicit requirement headings and qualifiers, deduplicates mapped IDs, and returns unclassified or unmatched fragments under `unknown`. Required wins when the same ID appears in both groups. `career_service.py` adds the structured `requirements` field to job results and labels evidence from the student's exact catalogue ID as declared, institutionally verified, or absent. It retains the existing broad lexical ranker separately, provider source and posting timestamps, and feed cache behavior. No new writes, resume egress, schema changes or frontend changes were introduced.

Limits: the parser uses English lexical cues and provider-supplied descriptions. Plain text without cues, ambiguous clauses, and unmapped fragments need review. It neither resolves alternatives as satisfied requirements nor transfers verification between catalogue IDs. The existing ranking continues to use its legacy lexical heuristics. No semantic ranking or roadmap was implemented.

Verification and regression cases live in `backend/tests/test_job_requirements.py`, alongside the existing resume, placement, recommendation, multitenancy and production-hardening suites. The next task is a separately configurable semantic ranking experiment in the existing career service with lexical fallback, fixed labeled synthetic job fixtures and explainable evidence-based scoring.

Final focused run on disposable SQLite: 67 passed, 0 failed, 18 warnings. Targeted Ruff passed for the new extraction, normalization and test files and the updated resume preview. The existing career service still reports five pre-existing Ruff findings in its lexical loop and broad exception handlers. No live providers were called. No commit or push was made.

## P5B Task 2 — Explainable job reranking

`backend/app/core/config.py` adds `CAREER_RELATIONSHIP_RANKING`, off by default. `backend/app/services/career_ranking.py` reranks the existing eligible pool with a small curated local skill-relationship graph. It uses Task 1 catalogue identities and the saved student's evidence. Each required skill has two possible points and each preferred skill has one. Verified exact evidence earns full credit and unverified exact evidence earns half. Related evidence earns one quarter of the equivalent exact credit, marked as related and never treated as requirement satisfaction. Unknown text stays in `requirements.unknown`. The score is a normalized heuristic. It does not affect eligibility or placement readiness.

`backend/app/services/career_service.py` retains provider queries, cache, source fields and legacy relevance filtering. Disabled, empty, failed, unusable or entirely zero-score ranking preserves the lexical order. Equal scores preserve lexical order and unscorable listings keep their slots. No learned model, external requests for ranking, resume egress, schema or frontend changes were introduced.

Offline benchmark: run `python -m scripts.benchmark_career_ranking` from `backend/`. The runner contains four frozen synthetic profiles and eight postings with graded labels. `research/results/career_ranking_v1.json` reports lexical versus relationship Precision@5 .600/.600, Recall@5 1.000/1.000, nDCG@5 .897/.974. Each strategy repeated 400 identical orders, and 32 relationship explanations reconciled with their scores. Incremental reranking p50/p95 was about .035/.038 ms, excluding extraction, baseline ranking, database and providers. This is a small curated smoke test, with no learned semantic model inference or evidence of generalization.

Next P5B task: implement a structured, evidence-aware career roadmap in the existing coach workflow, using role requirements and vetted catalogue resources, with measurable milestones and regression coverage. Roadmaps have not started.

Verification: 53 tests passed, 0 failed, 18 warnings on disposable SQLite across career ranking, requirements, resume preview, placement, recommendations and tenancy. Targeted Ruff passed for the ranking module, config, two career test files and benchmark. Existing career service lint findings were left as-is. No frontend files were changed. No commit or push was made.

## P5B Task 3 — Evidence-aware career roadmaps

`GET /api/v1/career/coach/roadmap` extends the existing coach API using the same tenant, module, role and student guards. It accepts the selected `role_id` (or the student's existing default) and optionally `job_id` from that role's current jobs response. Role roadmaps require no provider calls. Job roadmaps reuse the existing public listing query and cache, with no resume or student records sent. The roadmap never uses an LLM or writes a plan, progress, or skills.

`backend/app/api/v1/career.py` exposes the route. `backend/app/services/career_service.py` uses the same role skills, saved skill evidence, tenant catalogue normalization and job requirements as existing workflows. `backend/app/services/career_roadmap.py` uses the relationship matcher to separate exact, related and missing skills and show verification status. Ordered objectives cover required gaps before preferred gaps, including exact role matches below the required level. They give a work sample and measurable checks. Unknown requirements remain visible and produce no objectives. Links come from active, exact-skill, same-tenant catalogue entries with no eligibility conditions, and missing links leave the work sample usable on its own. Existing coach response, placement readiness and recommendation persistence remain unchanged.

`backend/tests/test_career_roadmap.py` covers complete and sparse profiles, mandatory and optional gaps, related versus exact matches, verified and declared evidence, safe resource selection, deterministic ordering, job selection and tenant isolation. Existing resume-preview tests verify that mentions are not saved. No frontend files changed. The current Career page does not display roadmaps.

Limitations: job roadmaps only accept jobs currently returned by the role feed (including its existing cache and result limits). The parser may leave requirements unclassified. Work samples use generic, skill-specific instructions, and catalogue links are checked structurally but not fetched or independently verified. There is no progress tracking. Exact next task: P5B evaluation of extraction, ranking and roadmap quality on frozen synthetic fixtures. No evaluation or release preparation started.

Verification: disposable SQLite focused run 57 passed, 0 failed, 18 warnings. Full backend run 237 passed, 0 failed, 18 warnings. Targeted Ruff passed for the roadmap module, route and tests. The career service retains five pre-existing lint findings. No frontend files changed, so TypeScript was not rerun. No commit or push was made.

## P5B Task 4 — Career workflow integration, evaluation and security review

The student-only Career page at `/app/career` now has a **Roadmap** tab. The active saved role supplies the role target, and **View job roadmap** selects a listing directly from **Live jobs** using the current role and location. The page calls the existing authenticated roadmap endpoint and renders required and preferred skills, exact and related matches, verification and declaration status, ordered objectives, exercises, completion criteria, catalogue links and unmapped requirements. Shared async UI handles loading and retries. The component remounts on target changes to clear stale data. Choosing another role resets the job target. The route still requires the placement-readiness module.

The roadmap API retains the existing workspace and student scope, adds `Cache-Control: private, no-store`, and stays read-only. The mixed qualifier case `Required: Python, Docker preferred` now preserves Python as required. The career service lexical-loop cleanup preserves its matching behavior. Its four broad catches remain deliberate provider or readiness fallbacks, with local Ruff justifications.

The integration test exercises saved profile → local resume preview → explicit declaration → requirements and ranked results → roadmap. It verifies the transient preview, absence of SQL writes during read operations, saved skill ownership, relationship evidence without exact credit, verified level protection, unknown requirements, unchanged placement readiness, provider failure and Remotive fallback, cache expiry, posted timestamps, and tenant/staff denials. Provider spies receive only role, public catalogue fallback skill and requested location fields. Existing suites cover tenant-wide authentication, assistant authorization and citations, document ingestion, academic risk, recommendations and placement. No live provider or production database was used.

The existing optional AI career-coach summary can send saved skill names and readiness facts to its configured OpenAI-compatible endpoint. The roadmap and resume preview use no such endpoint. A deployment that prohibits this data egress should keep that coach configuration disabled until the egress is explicitly approved or removed. The README still contains demo account references whose ownership and public suitability were outside this review. Confirm synthetic demo accounts use reserved addresses and that bundled demo credentials cannot authenticate in staging or production.

### Research and verification

`career-workflow-v1` reuses Task 2’s four profiles, eight postings and graded relevance labels. It adds four labeled synthetic DOCX resumes, known/unknown classification labels and 32 labeled roadmap sequences. Resume mention precision and recall were 1.000 (8/8 mentions), requirement classifications and roadmap priority were each 32/32, and explanations were valid in 32/32 checked cases. Lexical versus curated relationships scored .600/.600 Precision@5, 1.000/1.000 Recall@5 and .897/.974 nDCG@5. Both reproduced all 400 repeated responses. Ranking p50/p95 was .0008/.0009 ms lexical and .0354/.0409 ms with relationships. JSON metrics excluding latency reproduced across hash seeds 0 and 17. The original Task 2 JSON is unchanged. This is descriptive synthetic regression evidence using the same ranking labels. The curated graph uses fixed relations and evidence weights.

Focused verification passed 37 tests with 18 warnings before the cache-header change. The expanded final integration/security verification passed 92 tests with 18 warnings, and the final full suite passed 239 tests with 18 warnings. Both used fresh disposable SQLite databases, with 0 failures. The first focused run had 35 passes and one test assertion failure because it compared the regenerated readiness timestamp. The final assertions compare readiness values and exclude that timestamp. Frontend typecheck, ESLint and Vite production build passed in a temporary locked dependency checkout. The build warned about pre-existing mixed static/dynamic assistant imports. No interactive desktop or mobile browser session was run. Targeted Ruff passed. Backend-wide Ruff reported 16 outstanding findings outside the changed career files. No schema changes, migrations, commit or push.

### Files changed

- `frontend/src/pages/career.tsx` and `frontend/src/components/career-roadmap.tsx` implement the UI integration.
- `backend/app/api/v1/career.py`, `backend/app/services/job_requirements.py` and `backend/app/services/career_service.py` handle cache privacy, qualifier scope and lint cleanup.
- `backend/tests/test_career_workflow.py`, `backend/tests/test_career_roadmap.py` and `backend/tests/test_job_requirements.py` cover the workflow, cache privacy and classification regression.
- `backend/scripts/benchmark_career_workflow.py`, `backend/scripts/benchmark_career_ranking.py`, `research/P5B_CAREER_WORKFLOW_REPORT.md` and `research/results/career_workflow_v1.json` record the experiment. The Task 2 runner change only fixes import order.
- `README.md` lists the roadmap capability. This handoff records Task 4.

### Release blockers and next task

Task 5 starts with authenticated browser acceptance at desktop and mobile widths for role selection, live job selection, evidence display, unknowns, errors and expired jobs. Use synthetic accounts in isolated staging. Then validate the release build against the intended PostgreSQL configuration and approved mocked or sandbox feeds, confirm provider egress and public demo account policies, and review the remaining Ruff findings against the release gate. Independent job-market labels, scan-heavy resumes, learned ranking quality, live provider behavior, production latency and learner outcomes remain outside this evaluation. Final release packaging has not started.

## Task 5 — v1.0.0 release candidate verification

The proposed tag is `v1.0.0`. Current package version remains `1.0.0-rc.1`. No commit, tag, release archive or publication was created. The application remains a release candidate. This workspace sits in an enclosing Git checkout with no tracked Instella files. Use the intended release clone for tracked-tree review and packaging.

- Authenticated headless Chrome acceptance passed against the production-built frontend and a disposable PostgreSQL-backed API at 1440×900 and 390×844. Role and job targets, required/preferred gaps, exact/related, verified/declared, exercises and criteria, catalogue links, unmapped items, empty and expired listings all rendered. Desktop used injected delay and HTTP 500/403 responses for loading, error and retry. A real placement-officer session saw the protected student page denial. The single-click provider approval and local fallback were exercised with intercepted provider state. Job listings were synthetic. Initial harness attempts hit first-use consent and locator errors. The final run passed using the normal legal acceptance flow.
- Disposable PostgreSQL 16.16 with pgvector 1.0.0 reached Alembic head `0005_document_full_text`. FastAPI started with schema auto-creation disabled. The migration-owned GIN index was verified explicitly. The initial drift check proposed removing it, so `backend/alembic/env.py` now excludes only that reflected index from autogenerate when it has no model counterpart. Fresh PostgreSQL and SQLite migration checks passed. PostgreSQL API regression run passed 85 tests with 18 warnings, including authorization, provisioned full-text and exact vector paths, provenance, grounding, career and placement. Synthetic vectors and mocked providers were used. The PostgreSQL test database was separate from the migrated browser database.
- Fresh seeding reproduced 240, 14 and 10 students across the three tenants. All 305 seeded users in each isolated demo database were marked synthetic and used reserved email domains. Seeding an existing database with `--if-empty` skipped it. The isolated reset database was dropped. The temporary API, frontend and PostgreSQL container were stopped and the container and temporary credentials removed.
- Demo hardening touched `database/seeds/demo_accounts.py`, `seed_all.py`, `seed_reva.py`, and the retired `set_demo_password.py` under `database/seeds/`, plus `start.command`, local Compose, frontend login/configuration, the live isolation probe, and test setup. Fresh development demo seeding requires an operator-supplied password. Email-only shortcuts are development opt-in. Local Compose defaults to no demo and binds to loopback. `backend/app/api/deps.py` and `backend/app/services/auth_service.py` reject synthetic production logins and session tokens. Legacy seed snapshots may have missing synthetic markers and must stay outside production.
- `GET /career/coach` now always generates the local summary. An optional POST accepts strict per-request approval only from the signed-in student and binds it to the disclosed HTTPS origin. `CAREER_COACH_ALLOW_EGRESS` defaults false. Only selected role, matching saved skill names, rounded readiness, job count and bounded learning suggestions are sent on approval. Resume content and account identifiers are excluded. There is no durable approval. Missing or stale approval, disabled configuration and provider failures leave the local summary. Backend API/config/service, the Career page and Compose/env examples were updated. `backend/tests/test_career_egress.py` verifies request payload, fallback, privacy headers and production synthetic-session rejection.
- Final full backend suite on disposable SQLite: 241 passed, 0 failed, 18 warnings. Final focused PostgreSQL suite: 85 passed, 0 failed, 18 warnings. Frontend typecheck, ESLint and Vite production build passed. Vite retained its mixed static/dynamic assistant import warning. Targeted Ruff passed. Backend-wide Ruff still reports 16 findings outside the changed release paths. Local and production Compose configuration interpolation passed with disposable settings. No production stack or live external provider was exercised.
- Updated README, deployment, architecture and security docs, and added `research/README.md` and `documentation/V1_RELEASE_CHECKLIST.md`. Remaining release gates are the production-image/TLS/Redis and backup/restore rehearsal, approved legal/provider configuration, repository-wide lint, and dependency/secret and tracked artifact checks in the intended release clone. No further development milestone was started.

## Instella rename checkpoint

Official product identity is Instella, University Intelligence Platform, with tagline “One intelligence. An entire institution.” Target release is Instella v1.0.0. This pass updated application copy, API descriptions, documentation, seed labels, component names, package metadata, wordmark and SVG favicon. The complete previous handoff was renamed to INSTELLA_CONTEXT.md and filename references were updated.

Existing storage keys, environment variable prefixes, database paths, Docker volumes and frozen research artifacts retain compatibility identifiers. Migration revisions and ancestry were preserved. documentation/INSTELLA_REBRANDING.md records the pre-edit inventory, changed file list and remaining paths requiring review. PNG icons, social images and archived screenshots still require visual review. Generated API metadata and Acedra/RIO text need a further classification pass. Rebranding is incomplete at this checkpoint.

Targeted Ruff, frontend TypeScript, frontend ESLint, production build, disposable SQLite migrations and Alembic drift checks passed. Docker Compose configuration validated. Full backend verification passed 241 tests, 0 failed, with 18 warnings on disposable SQLite. No new authenticated browser or live startup check was performed.

Git discovery found this source folder untracked inside a parent repository on master with remote github.com/sanithreddy06/tech.git. Identify the intended product release clone before proposing its kamppro-to-instella GitHub rename. Update clone links, badges, Actions references, project URLs and release tooling in that clone after the repository is identified. No remote, commit, push or tag changed. Finish asset and identifier review, classify remaining matches individually, run startup verification, and complete release checks before declaring the rename complete.

## Final bounded branding verification

Reviewed both active PNG assets. The ACEDRA social card and apple icon were replaced with deterministic browser renders of the Instella vector identity. The social vector source is frontend/public/og-instella.svg. Current frontend/backend uppercase ACEDRA/RIO copy was updated, along with active architecture/deployment text, Docker descriptions and release manifest title. Import template download names now use instella. Existing database names, environment variables, session keys, API fields such as acedra_contact, component aliases and logger namespaces remain compatibility identifiers.

Focused application lifespan verification passed on fresh disposable SQLite: /health, /ready and /api/v1/openapi.json each returned 200, OpenAPI title contained Instella, and shutdown completed. Frontend TypeScript and ESLint passed. Targeted Ruff passed for the changed import route. No full suite was repeated.

Located the clean product clone at /tmp/kamppro-publication.DRYJys/repo, main branch, origin https://github.com/sanithreddy06/kamppro.git, commit 721f17c. It has no local modifications. It remains at the earlier publication checkpoint and does not contain the latest workspace changes. The parent tech.git repository is unrelated to release packaging. No repository or remote was renamed.

Remaining blockers: reconcile the latest workspace into the product clone under review, perform tracked artifact/secret and dependency checks there, and complete the previously recorded production container/TLS/Redis and backup rehearsal. Historical archived screenshots and RELEASE_VERIFICATION.md retain old branding as evidence. Frozen research IDs and digests remain unchanged. No commit, push or tag was made.

## Final bounded reconciliation inspection

Only this handoff was updated. No project files were copied or overwritten. No fetch, tests, builds, cleanup or Git mutations ran.

Current workspace is untracked inside /Users/sanith/Documents/Projects, on unborn master with no commits. Parent origin is https://github.com/sanithreddy06/tech.git. Product clone /tmp/kamppro-publication.DRYJys/repo is clean main at 721f17c0abf035ece2b9009b263386265856f2c1, origin https://github.com/sanithreddy06/kamppro.git. Remote freshness was not checked. The clone still shows KampPro in its wordmark, browser metadata, README and KAMPPRO_CONTEXT.md. It lacks the current Instella identity.

Clone index contains 280 entries, including a tracked frontend/node_modules symlink to /tmp/kamppro-p3-ui.skiWET/node_modules. Among 279 regular files, 112 differ, 166 match byte-for-byte, and KAMPPRO_CONTEXT.md has been replaced by INSTELLA_CONTEXT.md in the workspace. Without a tracked workspace merge base, automatic merge safety cannot be established.

### New current files missing from publication clone

- backend/app/services/skill_normalization.py
- backend/app/services/job_requirements.py
- backend/app/services/career_ranking.py
- backend/app/services/career_roadmap.py
- backend/tests/test_job_requirements.py
- backend/tests/test_career_ranking.py
- backend/tests/test_career_roadmap.py
- backend/tests/test_career_workflow.py
- backend/tests/test_career_egress.py
- backend/scripts/benchmark_career_ranking.py
- backend/scripts/benchmark_career_workflow.py
- database/seeds/demo_accounts.py
- frontend/src/components/career-roadmap.tsx
- frontend/public/og-instella.svg
- research/results/career_ranking_v1.json
- research/results/career_workflow_v1.json
- research/P5B_CAREER_WORKFLOW_REPORT.md
- documentation/V1_RELEASE_CHECKLIST.md
- documentation/INSTELLA_REBRANDING.md
- INSTELLA_CONTEXT.md

### Changed tracked files requiring individual review

- .env.example
- .env.production.example
- .gitignore
- README.md
- backend/alembic/env.py
- backend/app/api/deps.py
- backend/app/api/v1/__init__.py
- backend/app/api/v1/assistant.py
- backend/app/api/v1/career.py
- backend/app/api/v1/imports.py
- backend/app/api/v1/platform.py
- backend/app/api/v1/public.py
- backend/app/api/v1/tenant.py
- backend/app/core/config.py
- backend/app/core/tenancy.py
- backend/app/legal_content/cookies.md
- backend/app/legal_content/privacy.md
- backend/app/legal_content/terms.md
- backend/app/main.py
- backend/app/models/legal.py
- backend/app/models/platform.py
- backend/app/models/user.py
- backend/app/services/ai_assistant_service.py
- backend/app/services/app_guide.py
- backend/app/services/attendance_planner.py
- backend/app/services/auth_service.py
- backend/app/services/career_service.py
- backend/app/services/email_service.py
- backend/app/services/grounded_generation.py
- backend/app/services/invitation_service.py
- backend/app/services/kamppro_assistant.py
- backend/app/services/legal_service.py
- backend/app/services/platform_service.py
- backend/app/services/resume_preview.py
- backend/app/services/student_service.py
- backend/app/services/wellbeing.py
- backend/tests/conftest.py
- backend/tests/test_auth.py
- backend/tests/test_conversational_ai.py
- backend/tests/test_final_demonstration_workflow.py
- backend/tests/test_legal_and_contact.py
- backend/tests/test_platform_workflow.py
- backend/tests/test_production_hardening.py
- backend/tests/test_security_and_integration.py
- database/seeds/seed_all.py
- database/seeds/seed_reva.py
- database/seeds/set_demo_password.py
- datasets/faculty.csv
- datasets/smart-setup-demo/staff.csv
- datasets/smart-setup-demo/students.csv
- datasets/students.csv
- docker-compose.prod.yml
- docker-compose.yml
- docker/Dockerfile.backend
- docker/Dockerfile.backend.prod
- docker/Dockerfile.frontend.prod
- docker/entrypoint.sh
- docker/nginx.conf
- documentation/ARCHITECTURE.md
- documentation/DEPLOYMENT_GUIDE.md
- documentation/KNOWN_LIMITATIONS.md
- documentation/SECURITY_AND_RBAC.md
- documentation/archive_v0.1/API_REFERENCE.md
- documentation/archive_v0.1/API_SPECIFICATION.md
- documentation/archive_v0.1/DATABASE_ER_DIAGRAM.md
- documentation/archive_v0.1/ER_DIAGRAM.md
- documentation/archive_v0.1/MODULE_1_STUDENT_INTELLIGENCE.md
- documentation/archive_v0.1/MODULE_2_RISK_IDENTIFICATION.md
- documentation/archive_v0.1/MODULE_3_RECOMMENDATIONS.md
- documentation/archive_v0.1/MODULE_4_SKILL_GAP_PLACEMENT.md
- documentation/archive_v0.1/MODULE_5_CONVERSATIONAL_AI.md
- documentation/archive_v0.1/MODULE_6_ROLE_DASHBOARDS_INTERVENTIONS.md
- documentation/archive_v0.1/PROJECT_DEMONSTRATION_GUIDE.md
- documentation/archive_v0.1/QA_SECURITY_TEST_REPORT.md
- documentation/archive_v0.1/README.md
- documentation/archive_v0.1/SYSTEM_ARCHITECTURE.md
- documentation/archive_v0.1/USER_GUIDE.md
- frontend/.env.example
- frontend/index.html
- frontend/package-lock.json
- frontend/package.json
- frontend/public/apple-touch-icon.png
- frontend/public/favicon.svg
- frontend/public/og-image.png
- frontend/src/App.tsx
- frontend/src/components/access.tsx
- frontend/src/components/assistant.tsx
- frontend/src/components/brand.tsx
- frontend/src/components/legal.tsx
- frontend/src/components/shell.tsx
- frontend/src/index.css
- frontend/src/lib/api.ts
- frontend/src/lib/consent.ts
- frontend/src/lib/format.ts
- frontend/src/pages/admin.tsx
- frontend/src/pages/career.tsx
- frontend/src/pages/common.tsx
- frontend/src/pages/legalAdmin.tsx
- frontend/src/pages/onboarding.tsx
- frontend/src/pages/platform.tsx
- frontend/src/pages/public.tsx
- frontend/src/pages/roles.tsx
- frontend/src/pages/setup.tsx
- frontend/src/pages/site.tsx
- frontend/src/types/api.ts
- frontend/src/types/openapi.ts
- research/P4_RESEARCH_REPORT.md
- research/P5A_STUDENT_RISK_REPORT.md
- research/README.md
- scripts/make_release.sh
- scripts/verification/verify_isolation_and_roles.py
- start.command

### Reconciliation checklist and preservation rules

1. Use the clean product clone as the Git-history baseline. Review the listed source/configuration changes and new files as a coherent patch, including career services, tests, API, privacy, seeds, UI, research artifacts and branding.
2. Preserve the clone's sanitized datasets/faculty.csv, datasets/students.csv, datasets/smart-setup-demo/staff.csv and datasets/smart-setup-demo/students.csv. Clone email cells use reserved domains. Workspace email cells do not. No personal values were printed. Avoid wholesale replacement of these fixtures.
3. Reconcile .gitignore individually and preserve executable permissions. start.command and scripts/make_release.sh are tracked as 100755. Review the tracked frontend/node_modules temporary symlink before packaging. Do not transfer dependency folders or temporary symlinks.
4. Exclude acedra.db, database/backups/, docs/report/ binaries and Office lock files, .vscode settings, caches, environments and build folders. Preserve the publication exclusion of archived screenshots pending personal-data provenance review.
5. Rename the handoff explicitly while preserving history. Keep original research measurements, model identities, digests, migration IDs/ancestry and compatibility environment/storage/database identifiers. Review archival wording separately from active product branding.
6. Once reconciliation is separately authorized, verify the resulting tracked tree and any resolved conflicts, then resume outstanding release gates. The clone is behind the workspace in functionality and branding but contains sanitization that must be retained. No repository rename, commit, push or tag is authorized by this inspection.

## Focused six-account demo selector

The login Accounts dropdown now lists Platform Administrator, University Administrator, Faculty, Mentor, Placement Officer and Student with icons, display names and descriptions. Selection signs in immediately and uses the existing role dashboard redirect. Loading, errors, keyboard arrows/Home/End/Escape, mouse and mobile touch are supported. Email/password remains available.

The prior selector only filled an email, so a minimal /auth/demo adapter was added. It is explicitly enabled by INSTELLA_DEMO_LOGIN=true on a development backend with the server-held KAMPPRO_DEMO_PASSWORD used for seeding. It accepts loopback clients/hosts and fixed synthetic accounts only, checks role identity, uses existing password authentication, lockout, auditing and token issuance, and rejects production and nonlocal origins. No password is returned to or embedded in the frontend. The UI asks the backend whether demo sign-in is available. Existing running servers require a restart with those exported variables to enable it.

Verification on disposable SQLite: 7 focused auth/demo tests passed, 0 failed, 19 warnings. Targeted Ruff, TypeScript, ESLint and production build passed. Headless Chrome tested all six account selections and redirects, keyboard navigation and Escape, mobile Student touch, and simulated authentication errors with the password alternative still visible. Synthetic demo servers and a temporary frontend copy were used. No existing application database was reset. Vite retains the existing mixed static/dynamic assistant import warning.

Changed files: frontend/src/pages/public.tsx, backend/app/api/v1/auth.py, backend/tests/test_demo_login.py, README.md and this handoff. User authorized a focused commit and push to the current Instella GitHub main branch. This supersedes earlier no-commit restrictions for this change only.

## Persistent local demo settings

Demo enablement and its private password are now typed backend settings loaded automatically from the ignored backend/.env on normal startup. The password uses SecretStr and is excluded from settings dumps. The development, loopback and synthetic-account guards remain active. Restarted the local backend without exported demo variables and verified all six accounts authenticated successfully using saved settings. Focused disposable-SQLite demo regression passed 1 test with 19 warnings; targeted Ruff passed. The local app continues to use its separate synthetic demo database; original data is preserved. README updated. Persistent demo settings follow-up is approved for commit and push. Private backend/.env and local demo data are excluded.

## Quality/security repair mission checkpoint

Working branch repair/quality-security-review from 8e9d113 contains uncommitted fixes and verification. See INSTELLA_REPAIR_HANDOFF.md for exact changes, file list, initial failures and next steps. Full final SQLite and PostgreSQL 16/pgvector suites each passed 247 tests with 19 warnings. Backend Ruff, frontend locked install/typecheck/lint/build, both database migration drift checks, Python/npm dependency audits, Chrome six-viewport regression, six-role login, Docker-context and release-packaging tests passed. Current production images built and passed disposable TLS/Redis/configuration/backup smoke checks. Historical research results and existing data were preserved.

Verified fixes cover expired-placement eligibility/status, unintended GET seeding, silent mentor student-data egress, demo test isolation, avatar initials, focus containment, mobile spacing/launcher behavior, click-to-open authorized citations, Docker context privacy and portable release generation. WebKit, full screen-reader/concurrency/load evaluation, concurrent application uniqueness and staged setup transaction review remain open. Legal/institutional/provider approvals and final owner review are required. No commit, push, version bump, release tag or external deployment was made for this mission.

## Repair publication approval

The owner authorized committing the verified repair changes and pushing them to GitHub main, with the current local Instella checkout aligned to main. Private backend/.env, demo credentials, local databases and temporary artifacts remain excluded. The earlier uncommitted repair notes describe the verification checkpoint before this approval.

## Live Data Intelligence upgrade

Uncommitted work on feature/live-assistant-analytics from 8d5e2cf adds a shared read-only analytics service before generic mentee lists and document fallback. Reusable intents cover priority, attendance, SGPA decline/improvement, multiple unresolved alerts, comparisons, academic risk and department summaries. Placement comparisons ask for a shared target role through existing workflows. Department aggregation and ranking use only active, authorized students. Students receive only their own record; placement/platform roles receive no academic ranking. The legacy assistant additionally withholds individual alert counts and intervention details from placement officers.

The 1–10 review heuristic starts at 1, uses maximum configured severity points per indicator channel (moderate 1, high 2, critical 3), merges existing alerts into those channels without duplicating them, adds capped review-state factors, and applies a disclosed critical minimum of 8 and overall cap of 10. Categories are urgent 8–10, high 6–7, moderate 3–5 and low 1–2. Insufficient observations produce null scores. No model was trained, no accuracy claim was made and no support decision is automatic. The same engine now feeds /assistant/priorities while preserving its outer keys. Missing observations remain null.

Mixed document questions project to public topic terms before the existing authorized grounded pipeline. Names, student identifiers and live measurements are excluded. Missing document evidence does not replace valid live results with the document-not-found answer. Institutional-only questions retain RAG. New frontend cards show ranked students, indicators, contributions, recommended actions, scope, limitations and timestamps. The mentor panel label now describes live priorities.

Modified files: backend/app/services/kamppro_assistant.py, frontend/src/components/assistant.tsx, frontend/src/pages/roles.tsx, README.md, documentation/ARCHITECTURE.md, documentation/KNOWN_LIMITATIONS.md and this context. New files: backend/app/services/assistant_analytics.py, backend/tests/test_assistant_analytics.py and frontend/src/components/assistant-analytics.tsx.

Verification: final full disposable SQLite suite passed 269 tests, 0 failed, 19 warnings; full disposable PostgreSQL 16/pgvector suite passed 269 tests, 0 failed, 19 warnings. Backend-wide Ruff and frontend TypeScript, ESLint and production build passed. Chrome exercised real synthetic mentor ranking at 1440px and student-only analysis at 390px, including result cards, evidence, methodology and overflow checks. Earlier focused failures were a test visibility set using the default 50-row pagination and ES2020 replaceAll support; the test now requests the full authorized list and the UI uses compatible replacement. No production or personal database was reset.

Limitations: only SGPA history exists, attendance snapshots are cumulative, backlog flags and open alerts may be historical, and mixed policy retrieval uses a bounded public topic vocabulary. Placement ranking requires selecting a common role and is not replaced by academic scores. The English router and heuristic need representative user evaluation; large-cohort performance remains unbenchmarked. No schema/migration/configuration change or external provider dependency was introduced. No commit or push was authorized for this task.

Final follow-up verification: the last placement privacy guard also covers generic case-count questions while retaining authorized institutional-policy retrieval. The final focused analytics/conversation/tenancy run passed 55 tests with 19 warnings after that guard. Final frontend typecheck, ESLint and production build passed. Full SQLite and PostgreSQL suite runs each passed 269 tests; model and schema files were unchanged. Current local backend restart is authorized within this implementation task; private settings and saved demo records remain preserved.

## Live assistant publication approval

The owner approved committing the verified live-data assistant upgrade, pushing it to GitHub main and aligning the current local Instella checkout with main. Earlier uncommitted/no-push notes above describe the verification checkpoint before this approval. Private backend/.env, demo credentials, local databases and temporary verification artifacts remain excluded.

## Faculty subject-wise attendance — implementation checkpoint

Implemented on `feature/faculty-attendance`; no commit or push. Faculty navigation now exposes `/app/attendance`. The page loads only the signed-in faculty member's teaching assignments, selects a class/date/session, displays its active roster, supports searchable individual marks and Present All/Absent All, requires review, and loads previously submitted sessions (latest 100). Loading, empty, saved, permission and API-error states are included.

Authorization is enforced again on every read/write: active university authentication, faculty role, current assignment ownership, tenant, subject/semester agreement and academic year. Enrollment follows the existing curriculum rule: subject department, current semester and section; general student-access grants do not confer attendance write permission. Submissions must contain the complete eligible roster exactly once. A session submitted by another faculty member cannot be read or corrected through this workflow. Removing the assignment revokes access.

The additive Alembic revision `0006_faculty_attendance` adds `attendance_sessions` and `attendance_marks`; it does not alter legacy tables or backfill fictional history. Database uniqueness protects tenant/class/date/session and student/session pairs. Canonical session labels are trimmed and uppercase. New marks increment existing `SubjectAttendance` counts once; corrections change attended counts only. Legacy baseline totals are preserved. Optimistic session versions prevent stale corrections; retries with identical marks are idempotent. Summary updates, marks and per-student AuditLog entries commit atomically. Audit entries include actor/time, student/session/class/date, previous/new status and correction reason. New models participate in tenant/confidential/student scoping.

No existing attendance-status policy or edit-window setting was found. Supported statuses are Present/Absent, consistent with the existing count representation. `FACULTY_ATTENDANCE_EDIT_WINDOW_HOURS` defaults to 24, configurable from 1–168 hours, measured from the class date's UTC midnight. Future dates and dates outside the assigned semester are rejected. Changed saved marks require a reason of at least five characters. Expired edits require administrator approval; an approval-request workflow is not implemented. All initial submissions also obey the window. There is no automatic risk-alert recalculation or alteration of existing stored student snapshot fields.

Files changed/added:
- `backend/app/api/v1/academics.py`
- `backend/app/core/config.py`, `backend/app/core/tenancy.py`
- `backend/app/models/__init__.py`, `backend/app/models/faculty_attendance.py`
- `backend/app/schemas/faculty_attendance.py`, `backend/app/services/faculty_attendance.py`
- `backend/alembic/versions/0006_faculty_attendance.py`
- `backend/tests/test_faculty_attendance.py`, `backend/tests/test_faculty_attendance_migration.py`
- `frontend/src/App.tsx`, `frontend/src/components/shell.tsx`, `frontend/src/pages/faculty-attendance.tsx`
- `INSTELLA_CONTEXT.md`

Verification actually executed:
- Initial focused attendance run: 16 passed, 0 failed.
- Expanded first regression run: 48 passed, 1 failed (test-only detached ORM object); fixed by retaining the scalar ID before session close.
- Final focused attendance/migration/student-intelligence/multitenancy run: **51 passed, 0 failed, 19 warnings**. Includes 21 new attendance/migration tests.
- Full backend suite on a fresh disposable SQLite database: **290 passed, 0 failed, 19 warnings**, 41.46 seconds. Providers disabled. Existing administrator attendance import execution and faculty denial are covered.
- Fresh SQLite Alembic upgrade to head and `alembic check` passed. Upgrading a disposable copy from revision 0005 preserved all legacy attendance rows unchanged.
- Targeted Ruff across all changed backend files, frontend TypeScript, full ESLint, production build and `git diff --check`: passed.
- Authenticated headless Chrome smoke passed against a separate synthetic SQLite database/backend on port 8016, with requests routed from the existing Vite frontend. Verified class/roster selection, bulk and individual marking, review, save, reasoned correction to version 2 and saved-session reopening. Desktop 1440px and mobile 390px had no horizontal overflow or page errors. Temporary browser selectors were corrected after initial harness failures. Screenshots/logs are outside the repository under `/tmp/instella-attendance-browser/`.

Limitations/operation: PostgreSQL migration execution, locking/concurrency stress, WebKit and screen-reader testing were not performed for this feature. Cross-listing, elective enrollment and frozen historical rosters are not modeled; the existing cohort rule is used. Enrollment changes can require administrator intervention; no approval UI exists. Existing administrator imports retain their prior cumulative-count semantics and should not re-import totals that already include these dated sessions. Local backend/settings/databases were not restarted, migrated or overwritten. For Alembic-managed deployments apply `alembic upgrade head`; local AUTO_CREATE_SCHEMA startup can create the two new tables. Ensure teaching assignments and semester dates are current before marking today's classes. Only the disposable browser copy had its synthetic semester end dates extended for testing. Private `.env`, demo credentials and personal data remain unchanged.

Next action: owner review and local acceptance of this bounded feature. No additional milestone, publication or release task has started.

### Attendance publication approval

The owner authorized publishing the verified attendance feature and synchronizing the local checkout with GitHub main. The requested commit message is `Initial commit`; this creates a new commit and preserves prior history. The earlier no-commit/no-push checkpoint above predates this approval. Only the listed feature files and this handoff are included. Private environment settings, credentials, local databases and temporary browser artifacts are excluded. No application restart or personal database migration is part of this publication.

## Public contact details and legal-page presentation

Owner-approved publication updates the shared public contact defaults and frontend example template to contact@instella.cv, 9066869919 and Bengaluru, retaining deployment overrides. The footer uses Instella and “All rights reserved.” Public legal pages omit editorial confirmation/draft callouts and replace inline placeholders with brand or deployment-specific wording. Security/accessibility pages fall back to the general contact email. Unset legal operator names are not presented as registered entities. Stored legal documents, versions, acceptance records and administrator previews are unchanged.

Files: frontend/.env.example, frontend/src/lib/site.ts, frontend/src/pages/public.tsx, frontend/src/pages/site.tsx, frontend/src/components/legal.tsx and this context. TypeScript, targeted ESLint, production build and whitespace checks passed. Chrome checked Terms, Privacy, Cookies, Security, Accessibility, About and Contact for placeholder removal; a renderer regression verified ordinary quotations and original administrator notes remain available. This is a public presentation change, not evidence of legal review or approval.

A later unresponsive local backend hid the demo selector; restarting restored it. All six demo role sign-ins and the visible six-option dropdown were verified. No demo authentication policy or private settings were changed. The owner authorized committing/pushing these public-page changes to main; private environment files, credentials, databases and temporary artifacts are excluded.

## Final product stabilisation mission — 25 December 2026

Completed a repository/CI/deployment review and repaired reproducible correctness/reliability issues rather
than replacing modules. Engineering commit `d1cff27` is on `repair/final-stabilisation`; a separate deployment
and documentation commit accompanies it. No public deployment, push, release tag or history rewrite is part
of this checkpoint. The latest local backend was restarted from the verified source; readiness returned 200
and the existing six-account demo selector remains enabled. Private settings/credentials were unchanged.

### Delivered changes

- Smart Setup runs off the event loop, preflights the full plan, rejects invalid/unrecognised rows, and rolls
  back late errors. Header alias detection, global email conflicts, duplicate identities/subjects, numeric
  validity and mentor department/capacity handling are checked. Preview/execution and repeat import agree.
- CSV/XLSX parsing bounds reads/rows and archive expansion, keeps blank-header positions, reports malformed
  workbooks and rejects unsupported binary .xls. Existing per-row partial import reporting remains deliberate.
- Faculty/administrator attendance writes update the weighted stored snapshot atomically with class counts;
  existing editing/audit/ownership restrictions remain. Risk reevaluation is still an explicit operation.
- Revision 0007 prevents duplicate student/opportunity applications and refuses existing duplicates without
  deletion. Unknown eligibility cannot permit an application. No personal database was stamped or migrated.
- CI now enables pgvector and checks PostgreSQL migrations with an ephemeral test key. Public website values
  are explicit Docker build arguments; root production defaults target instella.cv. Nginx permits long
  authenticated imports without changing normal request timeouts. Production verifier dates use UTC.

### Files

Backend: `app/api/v1/imports.py`, `app/models/placement.py`, services `smart_setup.py`, `student_service.py`,
`faculty_attendance.py`, `attendance_summary.py`, `placement_service.py`; migration
`alembic/versions/0007_application_uniqueness.py`; tests `test_final_stabilisation.py`,
`test_faculty_attendance.py`, `test_faculty_attendance_migration.py`.
Frontend: `src/pages/admin.tsx`, `src/pages/setup.tsx`.
Deployment/verification: `.github/workflows/ci.yml`, `.env.production.example`, `docker-compose.prod.yml`,
`docker/Dockerfile.frontend.prod`, `docker/nginx.conf`, `scripts/verification/verify_bulk_setup.py`,
`scripts/verification/verify_production_api.py`.
Documentation: README, this context, `research/README.md`, architecture/deployment/known-limitations/release
verification/checklist documents and new `documentation/FINAL_STABILISATION.md`.

### Actual evidence

- Full final SQLite: **312 passed, 0 failed, 19 warnings**, 47.63 s.
- Full final PostgreSQL 16/pgvector: **310 passed, 0 failed, 2 SQLite-copy skips, 19 warnings**, 57.49 s.
- Fresh PostgreSQL/SQLite migrations reach 0007; drift checks pass. Disposable-copy upgrade and duplicate
  refusal tests preserve rows. Final production-container migration head/drift also passed.
- Real bcrypt cost-12 import of 2,000 synthetic students on disposable PostgreSQL: preview 0.642 s, execution
  359.528 s, repeat 0 created/2,000 updated, 356 successful readiness probes, max 16.45 ms. This is not a
  production load estimate. The portable verification utility separately passed its one-row smoke.
- Full backend Ruff, new bulk-verifier Ruff, TypeScript, full ESLint and production image builds passed.
- Chrome: six roles/36 navigation visits, 54 assertions over six widths, and actual faculty attendance
  submission/correction to version 2 passed. External career feed/summary responses were synthetic fixtures.
- Production API 37/37 and TLS/proxy/configuration 43 checks passed, including SMTP sink, single-use/reset and
  logout/replay, acceptance, lockout, Redis limits, CORS, disabled demo/schema access and forwarded-IP spoofing
  resistance. Self-signed TLS, local SMTP and disposable infrastructure only. A public build override was
  verified in compiled assets. Final image settings/readiness were rechecked after the last parser changes.
- Existing backup/restore scripts preserved user/student/invitation/attendance counts on the imported synthetic
  database; refusing a second nonempty-target restore was verified. Private Docker-context regression passed.
- npm audit: 0 vulnerabilities; pip-audit: no known runtime requirement vulnerabilities. Built-in history
  scanner passed; independent penetration testing and external history scanners were not rerun.

Initial failures and their exact causes are recorded in FINAL_STABILISATION.md, including the real sheet
alias bug and test-environment/UTC/proxy assumptions. No validation or authorization assertion was weakened.
Original synthetic research quality results remain unchanged. No live Gemini/model download/paid call ran.

### Remaining gates / exact next action

Deploy the reviewed candidate using DEPLOYMENT_GUIDE section 10 after supplying a Linux Docker host, DNS,
private secrets and SMTP. instella.cv did not resolve here (curl exit 6); no server credentials were provided.
Obtain a real CA certificate, bootstrap the real owner, confirm mail delivery, publish reviewed legal text,
verify target-host workflows/backup/monitoring and complete owner review before a final v1.0.0 tag. Do not
start another feature milestone. Local unversioned databases need reviewed migration adoption on a copy;
current personal demo data was preserved. WebKit, systematic screen-reader/penetration/concurrency stress,
real-provider quality/latency and target infrastructure remain unverified. Imports remain request-bound;
standard row imports intentionally report partial completion. See FINAL_STABILISATION.md for full limits.

Verification-only servers and Docker containers were stopped after testing. Their synthetic databases, backups and logs were retained under `/tmp/instella-final-verification/` with private directory permissions. The normal local frontend and restarted backend both returned HTTP 200.

### Final stabilisation publication approval

The owner authorized publishing the verified stabilisation commits to GitHub main and aligning the local Instella checkout with main. Earlier no-push statements describe the verification checkpoint before this approval. Publish the two verified engineering/deployment commits without rewriting history. Private environment settings, demo credentials, local databases and temporary verification artifacts remain excluded; the public production example template is included. This approval does not create a release tag or claim that instella.cv is deployed.

## Gemini key setup clarification

Verified that the existing grounded campus-document pipeline already supports Gemini through the fixed backend REST adapter and provider abstraction. Added missing Gemini fields to backend/.env.example and the root development Compose .env.example, plus documentation/GEMINI_SETUP.md and a deployment-guide link. Added only missing empty/default Gemini fields to the ignored private backend/.env; existing values were preserved and no key was printed, enabled or copied. Users set their own key/model, explicitly enable egress and approve exact PUBLIC document versions; an empty approval list retains offline behaviour. No authorization or egress policy was relaxed, dependencies installed, application code replaced, provider called or local servers started.

Verification: test_grounded_generation.py passed 21 tests, 0 failed, 19 warnings on disposable SQLite with mocked Gemini; git diff --check passed and git check-ignore confirmed backend/.env remains excluded. Live key/model behaviour is untested until the owner configures credentials and approvals. This setup clarification is uncommitted; no push was requested.

## Production deployment guidance follow-up

Reviewed the existing Compose stack for the owner's instella.cv deployment question. Added production forwarding for the existing ADZUNA_APP_ID, ADZUNA_APP_KEY and CAREER_RELATIONSHIP_RANKING settings, preserving empty/false defaults and Remotive fallback. Added matching blank/default fields to the public production example. Corrected deployment guidance to switch certificate renewal from initial standalone issuance to the existing ACME webroot once Nginx owns port 80, and documented feature activation, real account bootstrap, SMTP, Gemini approvals and optional semantic-model requirements.

Validated rendered production Compose with ephemeral synthetic settings without displaying them: career settings were forwarded and production/demo isolation remained in force. git diff --check passed. No live provider, host provisioning, certificate issuance, DNS change, dependency installation or production deployment occurred. This follow-up and the preceding Gemini setup documentation are local/uncommitted; publishing them is required before using a fresh GitHub clone with these exact setup additions.

### Gemini/deployment setup publication approval

The owner authorized committing and pushing the Gemini setup templates/documentation and production configuration follow-up to GitHub main, then synchronizing the local checkout. Earlier uncommitted statements describe the checkpoint before this approval. Only public examples, Compose configuration and documentation are included. The ignored backend/.env, API keys, demo credentials, databases and temporary artifacts remain local. No provider request, deployment or release tag is part of this publication.
