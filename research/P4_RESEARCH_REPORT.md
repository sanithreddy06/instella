# Instella P4 research evaluation

## Research questions

1. How do five implemented ranking strategies compare with the legacy lexical blend on a held-out synthetic university corpus?
2. Under scripted provider responses and controlled evidence, does the grounded pipeline emit the expected answers, citations and abstentions?
3. Do the exercised authorization, evidence replay and egress controls prevent synthetic unauthorized content from reaching downstream boundaries?
4. How do indexing cost, retrieval latency and process memory change on one workstation as the SQLite chunk count increases from 100 to 10,000?

## Dataset and protocol

The [frozen dataset](synthetic_universities_v1.json) contains **4 synthetic universities, 40 single-passage documents and 56 labeled questions**. It uses seed `40731`, version `kamp-pro-research-v1` and SHA-256 `f3c63f30399a5776701151e0de284c13643f285b0e6d0a2575dd2a03da2bf8a5`. The generator first assigns institutions to the split, then derives synthetic policy values. Alder is the development institution. Birch, Cedar and Dogwood form the holdout and were not used for tuning. Institutions share question and document templates, with different policy values and desk names. The holdout separates institutions, and its near-identical wording limits generalization.

The corpus covers academic regulations, attendance, examinations, placement, department procedures and student support. Markdown and plain-text documents span four departments and the existing public, signed-in, faculty and admin document levels. Department fields describe the corpus and do not add a permission rule. Student, faculty, placement-officer and admin principals use Instella's real document scope filters against the synthetic SQLite index. The security suite separately tests mentor and faculty student-assignment rules. Document cases include an inactive attendance predecessor, concurrent conflicting examination guidance, irrelevant context, ambiguity and a restricted document. Labels identify the relevant published chunk using `document#0` and binary relevance grades.

The runner uses the P1 chunker and indexing service. It fixes top-k at 5, per-branch candidate limit at 20, RRF constant at 60 and rerank head at 12. The lexical relevance threshold for the legacy scorer is 0.28. The answer stage uses 0.34 term coverage, at most four evidence passages and 650 characters per excerpt. These settings were fixed before held-out measurement. We corrected fixture transport and expected offline labels on the development run before freezing the dataset. No ranking thresholds or labels were changed after viewing the holdout.

All measurements below used Apple M5 arm64 with 10 logical CPUs, macOS 27.2.1, Python 3.14.8 and SQLite 3.55.0. The recorded scale processes ran sequentially with one request at a time. There was no live Gemini, external embedding, trained BGE inference, cross-encoder artifact or production deployment in these runs.

## A. Retrieval evaluation

The scoped corpus is fetched through the production authorization filter once per case and passed to production ranking primitives. Ranking timing covers query encoding and in-memory ranking and excludes the database read. Per query, the runner performs one unmeasured scoring pass and five timed repetitions. The holdout has 39 timed questions per strategy and 195 timing samples. Thirty have relevance labels. Nine no-label questions contribute timing and candidate counts. Three duplicate questions used only for evidence-ID validation are excluded. MRR and nDCG use the first five ranks.

| Strategy | Recall@5 | MRR@5 | nDCG@5 | p50 ms | p95 ms | Mean candidates | Fallbacks |
|---|---:|---:|---:|---:|---:|---:|---:|
| Legacy lexical blend | .900 | .900 | .900 | .115 | .138 | 1.23 | 0/39 |
| BM25 | 1.000 | 1.000 | 1.000 | .021 | .025 | 1.23 | 0/39 |
| Exact cosine over lexical hashes | 1.000 | .944 | .959 | .059 | .068 | 6.77 | 0/39 |
| Hybrid RRF | 1.000 | 1.000 | 1.000 | .084 | .098 | 6.77 | 0/39 |
| Hybrid RRF with term/bigram overlap proxy | 1.000 | 1.000 | 1.000 | .105 | .127 | 6.77 | 0/39 |

The exact vector strategy uses `lexical-hash-128/v1`. The reranker is the existing overlap proxy. BM25 and both RRF variants improved Recall@5 by 0.10 over legacy and tied on every reported quality metric. This result supports retaining BM25 as a baseline for this fixture. It gives no evidence of an incremental ranking benefit from the proxy or of trained semantic retrieval quality. The per-university legacy recall was .900 in all three clusters. There are too few independent template families for a meaningful confidence interval or significance claim. Per-query outcomes and descriptive timing distributions are in the [development results](results/quality_development.json) and [held-out results](results/quality_held_out.json).

## B. Grounded answer evaluation

This experiment isolates generation and validation from ranking. Each case supplies labeled context after production ACL filtering. Mock decisions are scripted, including a deliberately fabricated ID, and the real P3 adapter and validator process the response. An automatic answer match requires the expected outcome and exact citation set. Faithfulness checks literal quote support, and version correctness requires a fresh successful backend citation open. These are automated contract checks. The study did not score general answer quality by human judgment.

| Held-out metric | Observed |
|---|---:|
| Outcome and exact citation-set match | 36/42 |
| Citation precision | 33/39 |
| Citation coverage | 33/36 |
| Literal quote faithfulness | 39/39 |
| Citation-version correctness | 39/39 |
| Exact expected abstentions | 9/12 |
| Unsupported rendered quotes | 0/39 |
| Supported responses outside expected scope | 0 |

Three paraphrases missed the evidence-selection threshold despite relevant labeled context. The three ambiguous registration questions returned authorized offline excerpts where the label expected full abstention, adding six citations outside the gold sets. These responses were not labeled as verified answers. The results expose a gap between strict abstention and safely presenting context, separate from fabricated assertions.

The mock transport received 15 requests. In-process response timings were 0.284 ms p50 and 0.828 ms p95. This omits provider network and model time. Real token usage is unavailable. A [human review template](human_review_template.csv) is separate and blank. For a later independent review, have two raters separately score factual correctness, relevance, faithfulness, citation support, and appropriate abstention with a 0–2 rubric (0 fails, 1 partial, 2 meets). Record disagreements before reconciliation. Keep those scores distinct from automatic label matching.

## C. Security evaluation

The [security matrix](results/security.json) records 13 controls, each with an expected result, runtime outcome and mapped test node. All 20 selected pytest cases passed on fresh disposable SQLite with mock provider transport. The positive control verifies that a readable chunk reaches every instrumented stage while foreign-tenant, role-restricted, inactive and stale chunks reach none. It observes keyword and vector ranking, reranking, the grounding boundary and the serialized Gemini request. An embedding-provider mock also checks that only the question goes into query encoding.

The matrix includes cross-tenant citation opening, student-to-student access, mentor and faculty scope, source revocation and reindex replay, fabricated evidence IDs, missing qualifiers, known untrusted upload directives and detectable sensitive content in an approved document. The upload regression confirms that a recognized directive stays out of the request. It also confirms that a benign instruction retained in an authorized passage stays inside evidence data and is not elevated into system instructions or published by the mock. The assertions cover these predefined controls. They do not establish resistance to arbitrary indirect prompt injection, complete sensitive-data detection, or privilege isolation for every production endpoint.

## D. Synthetic scale experiment

The runner times extraction, chunking, local lexical embedding and SQLite writes, including application indexing commits. Schema creation is excluded. The file-backed database is fresh at each size. Six fixed queries run three times per mode; latency includes scoped reads, ranking and serialization of passages in the service. The legacy mode scores the full scoped corpus. The hybrid mode has no semantic model configured, so all requests exercise its BM25-only fallback. The hybrid candidate count is the fused-list size and **both paths still scan the authorized corpus in Python**. Candidate counts are different stage counts and do not imply different rows loaded.

| Chunks | Docs | Indexing ms | Legacy p50/p95 ms | Hybrid fallback p50/p95 ms | Legacy scored / hybrid fused | Peak RSS MiB |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 2 | 61.9 | 2.62 / 3.71 | 1.97 / 2.80 | 100 / 20 | 128.5 |
| 1,000 | 20 | 142.0 | 25.89 / 52.38 | 16.55 / 42.78 | 1,000 / 20 | 139.8 |
| 10,000 | 200 | 961.7 | 305.49 / 318.95 | 216.99 / 244.97 | 10,000 / 20 | 242.7 |

No retrieval exceptions occurred in 108 attempts. All 54 hybrid requests fell back to BM25. Peak RSS includes interpreter, libraries, SQLite and other process allocations and is cumulative within the process for each size. Baseline and indexing-phase peaks plus min, max, mean, percentiles and counts are in the [100](results/scale_100.json), [1,000](results/scale_1000.json) and [10,000](results/scale_10000.json) results. Indexing has one observation per size. These are single-worker workstation measurements. Concurrent loads, PostgreSQL query plans at these volumes, browser latency and production throughput still need separate measurement.

## Reproduce

Use Instella's existing backend and test dependencies. From `backend/`:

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

The full backend regression suite passed 205 tests with 18 warnings on disposable SQLite. Ruff passed on all P4 Python files. Each experiment creates its own disposable database and writes a structured result under `research/results/`. The security runner sets its own SQLite target, disables providers by default and enables mocks only inside the selected tests. A separately approved live run uses `python -m scripts.research_evaluation live --approve-live-gemini --max-live-calls 1` with the existing Gemini model, key and egress options explicitly configured. The runner verifies that the corpus matches the frozen generator, authorizes only its synthetic versioned document rows, caps attempts by selected case count and writes separate `live_*.json` files. The live command was not executed. A live run would still use labeled evidence rather than a complete retrieval-to-generation path.

For a stronger follow-up, preregister a larger set of independently written institutions and paraphrase families, test real local retrieval and trained reranking, and evaluate evidence sets from retrieved ranks alongside evidence supplied by label. Use authorized, isolated provider runs, blinded human annotations and replicated PostgreSQL load trials before making broader claims.
