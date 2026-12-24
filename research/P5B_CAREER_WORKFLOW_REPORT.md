# P5B career workflow evaluation

Run from `backend/` with the existing dependencies:

```sh
PYTHONHASHSEED=0 python -m scripts.benchmark_career_workflow
```

The runner writes [career_workflow_v1.json](results/career_workflow_v1.json). It uses no app database, external provider or trained model. `career-workflow-v1` combines four frozen synthetic saved-skill profiles and eight graded job postings from Task 2 with four labeled DOCX resume texts, explicit required/preferred/unknown labels, and 32 labeled ordered job roadmaps. Resume labels describe mentions independently of saved student evidence. The fixture declarations and canonical digest are recorded in the runner and results. The app's production preview, requirement parser, lexical comparator, optional relationship reranker and roadmap builder are called directly. The ranking harness fixes title fit and eligibility to true to compare both methods on the same candidate pool. The separate API workflow test covers provider/cache selection and authorization.

| Ranking strategy | Precision@5 | Recall@5 | nDCG@5 | p50 ms | p95 ms | Identical responses |
|---|---:|---:|---:|---:|---:|---:|
| Lexical | .600 | 1.000 | .897 | .0008 | .0009 | 400/400 |
| Curated relationships | .600 | 1.000 | .974 | .0354 | .0409 | 400/400 |

Ranking metrics are macro-averaged over the four profiles, using binary relevance for Precision and Recall and linear graded gains for nDCG. Ties retain the lexical order. The reported ranking latency includes the lexical sort plus the optional reranker, on already-extracted candidate data. Task 2 timed the ranking stage after sorting. Task 4 reuses its ranking fixtures and labels, so the same quality metrics are expected. The original [Task 2 results](results/career_ranking_v1.json) remain available.

| Stage | Result | p50 ms | p95 ms | Timing samples |
|---|---:|---:|---:|---:|
| DOCX skill mentions | Precision 1.000, recall 1.000, 8/8 mentions | 2.469 | 2.978 | 400 |
| Required/preferred/unknown classification | 32/32 exact cases across profiles | .0049 | .0076 | 3,200 |
| Roadmap objective groups and order | 32/32 exact cases | .0056 | .0098 | 3,200 |
| Relationship explanations | 32/32 signals and scores reconcile with requirement and evidence labels | | | |

Measurements are from Python 3.14.8 on macOS arm64 with 100 repetitions per case. Latencies exclude database, HTTP, provider, browser, and download costs. DOCX timing includes parsing from bytes and excludes document creation. The fixture digest and all non-timing outputs matched across hash seeds 0 and 17.

This is a curated regression benchmark. The nDCG change shows ordering on these reused examples, while top-five precision and recall tie. Independent job-market relevance, noisy resume layouts, alternative requirements, and live provider behavior remain unmeasured. Relationship scores come from a fixed graph and evidence weights. Roadmap evaluation checks gap selection and ordering. It provides no measurement of learner outcomes or resource quality.
