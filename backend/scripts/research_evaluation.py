"""Run P4 retrieval, grounded-answer and scale experiments on isolated synthetic data."""
import argparse
import hashlib
import json
import math
import os
import platform
import random
import re
import resource
import sqlite3
import subprocess
from collections import Counter
from contextlib import contextmanager
from statistics import mean, median
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import HTTPException
from sqlalchemy import create_engine, func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import Base
from app.core.tenancy import TenantScope, set_session_scope
from app.models.ai_assistant import Document, DocumentChunk
from app.models.platform import University
from app.services.ai_assistant_service import AIAssistantService
from app.services.embedding_service import LEXICAL_PROFILE, EmbeddingService
from app.services.grounded_generation import answer_from_evidence, gemini_configured
from app.services.hybrid_search import chunk_item
from app.services.retrieval import fuse_candidates, keyword_candidates, rerank_candidates, vector_candidates
from scripts.benchmark_retrieval import overlap_proxy
from scripts.research_dataset import DATASET, ROOT, SEED, build_dataset

LIMIT, TOP_K, RRF_CONSTANT, RERANK_LIMIT = 20, 5, 60, 12
RESULTS = ROOT / "research" / "results"
EVIDENCE_SETTINGS = {
    "GROUNDED_MIN_TERM_COVERAGE": 0.34,
    "GROUNDED_MAX_PASSAGES": 4,
    "GROUNDED_MAX_EXCERPT_CHARS": 650,
}


def environment():
    cpu = platform.processor()
    if platform.system() == "Darwin":
        result = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True, check=False)
        if result.returncode == 0:
            cpu = result.stdout.strip()
    return {
        "python": platform.python_version(), "os": platform.platform(), "architecture": platform.machine(),
        "cpu": cpu, "logical_cpus": os.cpu_count(), "sqlite": sqlite3.sqlite_version, "seed": SEED,
    }


def distribution(values):
    if not values:
        return None
    ordered = sorted(values)
    return {
        "n": len(values), "mean": mean(values), "p50": median(values),
        "p95": ordered[math.ceil(0.95 * len(values)) - 1], "min": ordered[0], "max": ordered[-1],
    }


@contextmanager
def isolated_sqlite():
    with TemporaryDirectory(prefix="kamppro-research-") as workspace:
        engine = create_engine(f"sqlite:///{workspace}/synthetic.sqlite3")
        try:
            Base.metadata.create_all(engine)
            with patch.object(settings, "EMBEDDING_PROVIDER", "lexical"), Session(engine, autoflush=False) as db:
                yield db
        finally:
            engine.dispose()


def index_corpus(db, universities, documents):
    tenants, keys = {}, {}
    for tenant in universities:
        set_session_scope(db, None)
        row = University(name=tenant["name"], short_name=tenant["id"], slug=tenant["id"],
                         status="active", is_synthetic=True)
        db.add(row)
        db.flush()
        tenants[tenant["id"]] = row.id
    db.commit()
    for source in documents:
        set_session_scope(db, TenantScope(tenant_id=tenants[source["tenant"]]))
        text = f"## {source['title']}\n{source['text']}" if source["format"] == "md" else source["text"]
        document = AIAssistantService.process_and_index_document(
            db, source["title"], source["category"], text.encode(), f"synthetic.{source['format']}",
            source["format"], access_permission=source["permission"],
        )
        keys[document.id] = source["id"]
        if not source["active"]:
            document.is_active = False
            db.commit()
    return tenants, keys


def caller(db, tenant_id, role):
    # Evaluation principals have no student records or credentials. The production read filters
    # check their connection scope, role, tenant and the current document publication.
    user = SimpleNamespace(id=tenant_id * 10, role=role, university_id=tenant_id, is_active=True)
    set_session_scope(db, TenantScope(tenant_id=tenant_id, user_id=user.id, role=role))
    return user


def candidates_for(db, user, keys):
    rows = AIAssistantService._readable_chunks(db, user).add_columns(
        Document.title, Document.category, Document.access_permission,
    )
    return [
        chunk_item(chunk, title, category, with_embedding=True) | {
            "label": f"{keys[chunk.document_id]}#{chunk.chunk_index}", "access_permission": permission,
        }
        for chunk, title, category, permission in rows
    ]


def rank(query, items, strategy):
    if strategy == "legacy":
        hits = EmbeddingService.rank_chunks(query, items, top_k=LIMIT, min_threshold=0.28)
        return [item for item, _ in hits], False
    if strategy != "vector":
        keyword = keyword_candidates(query, items, LIMIT)
        if strategy == "bm25":
            return keyword, False
    query_vector = EmbeddingService.generate_embedding(query, LEXICAL_PROFILE)
    vector = vector_candidates(items, query_vector, LIMIT)
    if strategy == "vector":
        return vector, False
    fused = fuse_candidates(keyword, vector, constant=RRF_CONSTANT)
    fallback = not vector
    if strategy == "rrf_proxy":
        fused, applied = rerank_candidates(query, fused, overlap_proxy, RERANK_LIMIT)
        fallback = fallback or not applied
    return [item for item, _ in fused], fallback


def rank_metrics(returned, relevant):
    if not relevant:
        return None
    grades = [relevant.get(label, 0) for label in returned]
    def discounts(values):
        return sum(grade / math.log2(pos + 2) for pos, grade in enumerate(values))
    return {
        "recall_at_5": sum(grade > 0 for grade in grades) / len(relevant),
        "mrr_at_5": next((1 / (pos + 1) for pos, grade in enumerate(grades) if grade > 0), 0.0),
        "ndcg_at_5": discounts(grades) / discounts(sorted(relevant.values(), reverse=True)[:TOP_K]),
    }


def experiment_a(db, cases, tenants, keys, repeats):
    by_strategy = {}
    for strategy in ("legacy", "bm25", "vector", "rrf", "rrf_proxy"):
        rows, samples = [], []
        for case in cases:
            if case["kind"] == "fabricated_reference":
                continue  # same question as its supported pair; reserve it for Experiment B
            user = caller(db, tenants[case["tenant"]], case["role"])
            items = candidates_for(db, user, keys)
            if set(case["relevance"]) - {item["label"] for item in items}:
                raise ValueError(f"Inconsistent authorized relevance labels in {case['id']}")
            hits, fallback = rank(case["question"], items, strategy)
            returned = [item["label"] for item in hits[:TOP_K]]
            rows.append({
                "id": case["id"], "tenant": case["tenant"], "kind": case["kind"], "top_5": returned,
                "metrics": rank_metrics(returned, case["relevance"]), "candidates": len(hits), "fallback": fallback,
            })
            for _ in range(repeats):
                start = perf_counter()
                rank(case["question"], items, strategy)
                samples.append((perf_counter() - start) * 1000)
        scored = [row for row in rows if row["metrics"]]
        metrics = {key: mean(row["metrics"][key] for row in scored) for key in scored[0]["metrics"]}
        by_strategy[strategy] = {
            **metrics, "ranked_questions": len(rows), "judged_questions": len(scored),
            "ranking_ms": distribution(samples), "candidate_counts": distribution([row["candidates"] for row in rows]),
            "fallbacks": sum(row["fallback"] for row in rows),
            "recall_at_5_by_university": {
                tenant: mean(row["metrics"]["recall_at_5"] for row in scored if row["tenant"] == tenant)
                for tenant in sorted({row["tenant"] for row in scored})
            },
            "cases": rows,
        }
    for strategy in by_strategy.values():
        strategy["delta_vs_legacy"] = {
            metric: strategy[metric] - by_strategy["legacy"][metric]
            for metric in ("recall_at_5", "mrr_at_5", "ndcg_at_5")
        }
    return by_strategy


def script_response(case, request, contexts):
    payload = json.loads(request.content)
    supplied = json.loads(payload["contents"][0]["parts"][0]["text"])["evidence"]
    if case["script"] == "invalid_reference":
        claims = [{"answer": contexts[0]["content"], "evidence_ids": ["E999"]}]
    elif case["script"] != "select":
        return {"status": "insufficient", "claims": []}
    else:
        quotes = {item["content"] for item in contexts if item["label"] in case["expected_citations"]}
        claims = [{"answer": candidate["text"], "evidence_ids": [candidate["id"]]}
                  for candidate in supplied if candidate["text"] in quotes]
    return {"status": "supported" if claims else "insufficient", "claims": claims}


def experiment_b(db, cases, tenants, keys, *, live=False):
    reports = []
    real_client = httpx.Client
    for case in cases:
        tenant = tenants[case["tenant"]]
        user = caller(db, tenant, case["role"])
        scope = {item["label"]: item for item in candidates_for(db, user, keys)}
        context = [scope[ref] for ref in case["answer_context"] if ref in scope]
        passages = [
            {"chunk": item, "document_title": item["document_title"], "category": item["category"],
             "access_permission": item["access_permission"], "score": 1.0}
            for item in context
        ]
        approved = [f"{tenant}:{item['document_id']}:{item['document_version']}" for item in context]
        mock_requests = []

        def respond(request, fixture=case, evidence=context, calls=mock_requests):
            calls.append(1)
            return httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {"parts": [{
                "text": json.dumps(script_response(fixture, request, evidence)),
            }]}}]})

        if live:
            with patch.object(settings, "GEMINI_APPROVED_DOCUMENTS", approved):
                answer = answer_from_evidence(case["question"], passages, tenant)
        else:
            with patch.multiple(
                settings, GEMINI_APPROVED_DOCUMENTS=approved, GEMINI_ALLOW_EGRESS=True, LLM_PROVIDER="gemini",
                GEMINI_MODEL="gemini-scripted", GEMINI_API_KEY="test-only-placeholder",
            ), patch.object(
                httpx, "Client", side_effect=lambda **kwargs: real_client(transport=httpx.MockTransport(respond), **kwargs),
            ):
                answer = answer_from_evidence(case["question"], passages, tenant)

        citations = {f"{keys[ref['document_id']]}#{ref['chunk_index']}": ref for ref in answer.citations}
        wanted = set(case["expected_citations"])
        faithful = sum(
            ref in scope and citation["snippet"].rstrip("…") in " ".join(scope[ref]["content"].split())
            and citation["snippet"].rstrip("…") in answer.content
            for ref, citation in citations.items()
        )
        versions_correct = 0
        for citation in citations.values():
            try:
                AIAssistantService.open_citation(db, user, citation)
            except HTTPException:
                continue
            versions_correct += 1
        quotes = re.findall(r"^> (.+?) ((?:\[\d+\] ?)+)$", answer.content, re.MULTILINE)
        unsupported_claims = 0
        for quote, references in quotes:
            indexes = [int(index) - 1 for index in re.findall(r"\[(\d+)\]", references)]
            labels = list(citations)
            if not any(
                0 <= index < len(labels) and labels[index] in scope
                and quote in " ".join(scope[labels[index]]["content"].split())
                for index in indexes
            ):
                unsupported_claims += 1
        reports.append({
            "id": case["id"], "kind": case["kind"], "expected": case["expected_outcome"], "actual": answer.outcome,
            "expected_citations": sorted(wanted), "citations": sorted(citations),
            "matches": len(wanted & citations.keys()), "faithful_quotes": faithful, "versions_correct": versions_correct,
            "quoted_claims": len(quotes), "unsupported_claims": unsupported_claims,
            "output_without_expected_support": answer.outcome == "supported" and
            (case["expected_outcome"] != "supported" or not citations.keys() <= wanted or faithful < len(citations)),
            "exact_label_match": answer.outcome == case["expected_outcome"] and citations.keys() == wanted,
            "mock_requests": len(mock_requests) if not live else None,
            "provider_response_ms": answer.provider_output.latency_ms if answer.provider_output else None,
            "input_tokens": answer.provider_output.input_tokens if answer.provider_output else None,
            "output_tokens": answer.provider_output.output_tokens if answer.provider_output else None,
            **({"answer_for_human_review": answer.content} if live else {}),
        })

    def ratio(numerator, denominator):
        return {"numerator": numerator, "denominator": denominator, "value": numerator / denominator if denominator else None}

    total = sum(len(row["citations"]) for row in reports)
    matches = sum(row["matches"] for row in reports)
    return {
        "mode": "live_gemini" if live else "scripted_mock", "cases": reports, "count": len(reports),
        "automatic_answer_correctness": ratio(sum(row["exact_label_match"] for row in reports), len(reports)),
        "citation_precision": ratio(matches, total),
        "citation_coverage": ratio(matches, sum(len(row["expected_citations"]) for row in reports)),
        "literal_quote_faithfulness": ratio(sum(row["faithful_quotes"] for row in reports), total),
        "citation_version_correctness": ratio(sum(row["versions_correct"] for row in reports), total),
        "correct_abstention": ratio(sum(row["expected"] == row["actual"] == "insufficient" for row in reports),
                                   sum(row["expected"] == "insufficient" for row in reports)),
        "unsupported_claims": ratio(sum(row["unsupported_claims"] for row in reports), sum(row["quoted_claims"] for row in reports)),
        "unsupported_answer_flags": sum(row["output_without_expected_support"] for row in reports),
        "provider_response_ms": distribution([row["provider_response_ms"] for row in reports if row["provider_response_ms"] is not None]),
        "human_quality": "not evaluated",
    }


def rss_mib():
    scale = 1024 ** 2 if platform.system() == "Darwin" else 1024
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / scale


def experiment_d(size, repeats):
    rng = random.Random(SEED)
    words = ("academic", "attendance", "examination", "placement", "department", "support")
    documents = []
    for start in range(0, size, 50):
        sections = [
            f"## {rng.choice(words).title()} reference {n}\n"
            f"Synthetic workload entry {n} lists an administrative form and a review date in the shared policy register."
            for n in range(start, start + 50)
        ]
        documents.append({
            "id": f"scale:{start}", "tenant": "scale", "format": "md", "title": "Policy register",
            "category": "GENERAL_POLICY", "permission": "PUBLIC", "active": True,
            "text": "\n\n".join(sections),
        })
    with isolated_sqlite() as db:
        baseline = rss_mib()
        start = perf_counter()
        tenants, _ = index_corpus(db, [{"id": "scale", "name": "Synthetic Scale University"}], documents)
        elapsed = (perf_counter() - start) * 1000
        indexing_peak = rss_mib()
        user = caller(db, tenants["scale"], "student")
        actual = db.query(func.count(DocumentChunk.id)).scalar()
        if actual != size:
            raise ValueError(f"Expected {size} chunks, indexed {actual}")
        queries = [f"{word} reference administrative form" for word in words]
        results = {}
        for mode in ("legacy", "hybrid"):
            durations, returned, candidates, fallbacks, failures = [], [], [], 0, []
            with patch.multiple(
                settings, RETRIEVAL_MODE=mode, RETRIEVAL_CANDIDATE_LIMIT=LIMIT,
                RETRIEVAL_RRF_CONSTANT=RRF_CONSTANT, RERANKER_MODEL_PATH=None,
            ):
                for _ in range(repeats):
                    for query in queries:
                        diagnostics = {}
                        start = perf_counter()
                        try:
                            hits = AIAssistantService.search_relevant_passages(db, query, user, top_k=TOP_K, diagnostics=diagnostics)
                        except Exception as exc:  # noqa: BLE001 — record type only; continue the synthetic workload
                            failures.append(type(exc).__name__)
                            db.rollback()
                            continue
                        durations.append((perf_counter() - start) * 1000)
                        returned.append(len(hits))
                        candidates.append(diagnostics.get("fused_candidates", actual))
                        fallbacks += bool(diagnostics.get("vector_fallback"))
            results[mode] = {
                "retrieval_ms": distribution(durations), "returned_counts": distribution(returned),
                "candidate_counts": distribution(candidates), "attempts": repeats * len(queries),
                "failure_count": len(failures), "failure_types": dict(Counter(failures)), "vector_fallbacks": fallbacks,
                "peak_rss_mib_process_to_date": rss_mib(),
            }
        return {
            "chunks": actual, "documents": len(documents), "embedding": "lexical-hash-128/v1",
            "indexing_ms": elapsed, "indexing_peak_rss_mib": indexing_peak, "baseline_peak_rss_mib": baseline,
            "modes": results,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", choices=("quality", "scale", "live"))
    parser.add_argument("--split", choices=("development", "held_out"), default="held_out")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--size", type=int, choices=(100, 1000, 10000), default=100)
    parser.add_argument("--approve-live-gemini", action="store_true", help="Explicitly authorize limited calls using the frozen synthetic corpus")
    parser.add_argument("--max-live-calls", type=int, choices=range(1, 11), default=1)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    data = json.loads(DATASET.read_bytes())
    if data != build_dataset():
        parser.error("The fixture does not match the frozen generator")
    output = {
        "dataset": data["version"], "dataset_sha256": hashlib.sha256(DATASET.read_bytes()).hexdigest(),
        "environment": environment(), "split": args.split, "repeats": args.repeats,
    }
    if args.experiment == "scale":
        output["scale"] = experiment_d(args.size, args.repeats)
        name = f"scale_{args.size}"
    else:
        cases = [case for case in data["questions"] if case["split"] == args.split]
        if args.experiment == "live":
            # Approval entries are defined only after creating the fresh frozen synthetic index.
            with patch.object(settings, "GEMINI_APPROVED_DOCUMENTS", ["synthetic preflight only"]):
                if not args.approve_live_gemini or not gemini_configured():
                    parser.error("Live mode requires explicit approval, Gemini provider, egress, model, and key")
            cases = cases[:args.max_live_calls]
            output["live_run"] = {"model": settings.GEMINI_MODEL, "maximum_calls": args.max_live_calls,
                                  "synthetic_only": True, "explicitly_approved": True}
        with isolated_sqlite() as db:
            tenants, keys = index_corpus(db, data["universities"], data["documents"])
            if args.experiment == "quality":
                output["ranking_config"] = {
                    "top_k": TOP_K, "candidate_limit": LIMIT, "rrf_constant": RRF_CONSTANT, "rerank_limit": RERANK_LIMIT,
                    "embedding": "lexical-hash-128/v1", "reranker": "synthetic term/bigram overlap proxy",
                }
                output["retrieval"] = experiment_a(db, cases, tenants, keys, args.repeats)
            with patch.multiple(settings, **EVIDENCE_SETTINGS):
                output["grounded"] = experiment_b(db, cases, tenants, keys, live=args.experiment == "live")
            output["evidence_config"] = EVIDENCE_SETTINGS
        name = f"{args.experiment}_{args.split}"
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{name}.json"
    path.write_text(json.dumps(output, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    print(path)


if __name__ == "__main__":
    main()
