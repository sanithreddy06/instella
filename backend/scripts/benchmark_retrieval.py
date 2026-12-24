"""Compare five offline rankings on a fixed, entirely synthetic corpus.

Run from backend with python -m scripts.benchmark_retrieval.
"""
import argparse
import math
import platform
import re
from dataclasses import asdict
from statistics import mean, median
from time import perf_counter_ns

from app.core.config import settings
from app.services.document_text import chunk_sections, extract_sections
from app.services.embedding_service import LEXICAL_PROFILE, EmbeddingService
from app.services.retrieval import (
    Reranker,
    fuse_candidates,
    keyword_candidates,
    local_cross_encoder,
    query_terms,
    rerank_candidates,
    vector_candidates,
)

# Each judgment identifies a document and its zero-based chunk order.
DOCUMENTS = {
    "orchard": "## Orchard access\nVisitor orchard badges are collected at the east kiosk. Return badges before sunset.",
    "greenhouse": "## Greenhouse access\nCollect greenhouse visitor cards from the laboratory desk and leave before sunset.",
    "library": "## Equipment loans\nLibrary loan laptops may be borrowed for seven days. Renew a laptop at the media desk.",
    "library_hours": "## Desk hours\nThe library media desk closes at six on weekdays and five on weekends.",
    "travel": "## Shuttle schedule\nThe Lakeside shuttle leaves the north gate every twenty minutes. The final shuttle leaves at nine.",
    "travel_refunds": "## Ticket refunds\nRequest a shuttle ticket refund within two working days at the north gate kiosk.",
    "health": "## First aid\nThe first aid cabinet is inside the recreation office. Alert the duty steward after use.",
    "health_training": "## Certification\nVolunteer stewards renew first aid certification every two years through the recreation office.",
    "exam": "## Deferred exam\nSubmit the deferred examination form to the assessment office within five calendar days.",
    "exam_food": "## Food policy\nExamination rooms allow only water and approved dietary accommodations.",
    "parking": "## Parking permits\nElectric vehicle charging permits are issued by the transport office. Day permits expire at midnight.",
    "funding": "## Maker grants\nReplace worn equipment with a maker grant. The grant committee reviews funding applications monthly.",
    "workshop": "## Shared tools\nBorrow a drill or soldering iron from the maker desk. Safety goggles are required.",
    "harbor": "## Lab transport\nBoard the Lakeside shuttle at the north gate to reach the harbor laboratory.",
}
QUESTIONS = [
    ("Where are orchard visitor badges collected?", {("orchard", 0)}),
    ("How long can I borrow a library laptop?", {("library", 0)}),
    ("When does the library electronics desk shut?", {("library_hours", 0)}),
    ("Where do I board the Lakeside shuttle?", {("travel", 0), ("harbor", 0)}),
    ("Can I get my shuttle ticket money back?", {("travel_refunds", 0)}),
    ("How often do stewards renew first aid certification?", {("health_training", 0)}),
    ("Where is the first aid cabinet?", {("health", 0)}),
    ("What is the deadline for a deferred exam form?", {("exam", 0)}),
    ("How do I obtain a charging authorization for my car?", {("parking", 0)}),
    ("What covers replacement equipment in the workshop?", {("funding", 0)}),
]


def terms(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def corpus():
    items = []
    for name, source in DOCUMENTS.items():
        for chunk in chunk_sections(extract_sections(source.encode(), "md")):
            text = f"{chunk['section_heading']} {chunk['content']}"
            items.append({
                **chunk, "id": len(items), "label": (name, chunk["chunk_index"]),
                "embedding_profile": asdict(LEXICAL_PROFILE),
                "embedding_vector": EmbeddingService.generate_embedding(text, LEXICAL_PROFILE),
            })
    return items


def overlap_proxy(query, items):
    """Development-only stand-in. Uses no relevance labels or model weights."""
    query_words = terms(query)
    query_pairs = set(zip(query_words, query_words[1:], strict=False))
    scores = []
    for item in items:
        words = terms(item["content"])
        phrase_overlap = len(query_pairs.intersection(zip(words, words[1:], strict=False)))
        term_overlap = len(set(query_terms(query)).intersection(words))
        scores.append(2 * phrase_overlap + term_overlap)
    return scores


def benchmark(repeats: int, reranker: Reranker, reranker_name: str):
    # The baseline uses local lexical vectors only, even with a provider configured.
    settings.EMBEDDING_PROVIDER = "lexical"
    items = corpus()
    limit, k, rrf_constant, rerank_limit = 20, 5, 60, 12

    def legacy(query):
        ranked = EmbeddingService.rank_chunks(query, items, top_k=limit, min_threshold=0.28)
        return [item for item, _ in ranked], len(ranked), False

    def keyword(query):
        hits = keyword_candidates(query, items, limit)
        return hits, len(hits), False

    def vector(query):
        encoded = EmbeddingService.generate_embedding(query, LEXICAL_PROFILE)
        hits = vector_candidates(items, encoded, limit)
        return hits, len(hits), False

    def hybrid(query, use_reranker=False):
        keyword_hits, _, _ = keyword(query)
        vector_hits, _, _ = vector(query)
        fused = fuse_candidates(keyword_hits, vector_hits, constant=rrf_constant)
        fallback = not vector_hits
        if use_reranker:
            fused, applied = rerank_candidates(query, fused, reranker, rerank_limit)
            fallback = fallback or not applied
        return [item for item, _ in fused], len(fused), fallback

    print(f"{len(items)} chunks, {len(QUESTIONS)} queries | Python {platform.python_version()} {platform.system()} {platform.machine()}")
    print(f"Top {k}; candidate cap per branch {limit}; RRF constant {rrf_constant}; rerank cap {rerank_limit}.")
    print(f"Latency in ms (query encoding and in-memory ranking, {repeats} repeats).")
    for label, rank in (
        ("Legacy lexical blend", legacy),
        ("Keyword BM25", keyword),
        ("Exact cosine (lexical vectors)", vector),
        ("Hybrid RRF", hybrid),
        (f"Hybrid RRF + {reranker_name}", lambda query: hybrid(query, use_reranker=True)),
    ):
        recalls, reciprocal_ranks, ndcgs, counts, fallbacks, latency = [], [], [], [], [], []
        for query, relevant in QUESTIONS:
            hits, count, fallback = rank(query)
            returned = [item["label"] for item in hits[:k]]
            recalls.append(len(set(returned) & relevant) / len(relevant))
            reciprocal_ranks.append(next((1 / i for i, hit in enumerate(returned, 1) if hit in relevant), 0))
            dcg = sum(1 / math.log2(i + 1) for i, hit in enumerate(returned, 1) if hit in relevant)
            ideal = sum(1 / math.log2(i + 1) for i in range(1, min(k, len(relevant)) + 1))
            ndcgs.append(dcg / ideal)
            counts.append(count)
            fallbacks.append(fallback)
        for _ in range(repeats):
            for query, _ in QUESTIONS:
                before = perf_counter_ns()
                rank(query)
                latency.append((perf_counter_ns() - before) / 1e6)
        p95 = sorted(latency)[math.ceil(0.95 * len(latency)) - 1]
        print(f"{label:36} Recall@5={mean(recalls):.3f} MRR@5={mean(reciprocal_ranks):.3f} "
              f"nDCG@5={mean(ndcgs):.3f} p50={median(latency):.3f} p95={p95:.3f} "
              f"candidates_mean={mean(counts):.1f} fallbacks={sum(fallbacks)}/{len(QUESTIONS)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=100, help="Timing repetitions per query")
    parser.add_argument("--local-reranker", action="store_true", help="Use the configured local cross-encoder")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    if args.local_reranker and not (settings.RERANKER_MODEL_PATH and settings.RERANKER_MODEL_REVISION):
        parser.error("Set a local reranker path and a pinned revision first")
    benchmark(
        args.repeats, local_cross_encoder if args.local_reranker else overlap_proxy,
        "local cross-encoder" if args.local_reranker else "synthetic overlap proxy",
    )
