"""Ranking primitives shared by authorized retrieval and the offline benchmark."""
import math
import re
from collections import Counter
from collections.abc import Callable, Sequence
from functools import lru_cache
from pathlib import Path

from app.core.config import settings

Candidate = dict
Reranker = Callable[[str, Sequence[Candidate]], Sequence[float]]

_STOPWORDS = {
    "a", "an", "and", "are", "at", "by", "can", "do", "does", "for", "from", "get", "how", "i", "in", "is", "it",
    "me", "my", "of", "on", "or", "the", "to", "was", "what", "when", "where", "which", "who", "will", "with", "would",
}


def query_terms(query: str) -> list[str]:
    return sorted(set(re.findall(r"[^\W_]+", query.lower())) - _STOPWORDS)


def keyword_candidates(query: str, items: list[Candidate], limit: int) -> list[Candidate]:
    """SQLite fallback: exact lexical BM25 over the already-authorized corpus."""
    terms = query_terms(query)
    if not terms or not items:
        return []
    counts = [
        Counter(re.findall(r"[^\W_]+", f"{item.get('section_heading') or ''} {item['content']}".lower()))
        for item in items
    ]
    frequency = {term: sum(term in row for row in counts) for term in terms}
    avg_length = sum(map(Counter.total, counts)) / len(items) or 1
    scored = []
    for item, row in zip(items, counts, strict=True):
        length_norm = 1.2 * (0.25 + 0.75 * row.total() / avg_length)
        score = sum(
            math.log1p((len(items) - frequency[term] + 0.5) / (frequency[term] + 0.5))
            * row[term] * 2.2 / (row[term] + length_norm)
            for term in terms if row[term]
        )
        if score:
            scored.append((score, item))
    scored.sort(key=lambda hit: (-hit[0], hit[1]["id"]))
    return [item for _, item in scored[:limit]]


def vector_candidates(items: list[Candidate], query_vector: list[float], limit: int) -> list[Candidate]:
    """Exact cosine on compatible vectors already validated by the caller."""
    query_norm = math.sqrt(sum(value * value for value in query_vector))
    if not query_norm:
        return []
    scored = []
    for item in items:
        vector = item["embedding_vector"]
        norm = math.sqrt(sum(value * value for value in vector))
        dot = sum(a * b for a, b in zip(query_vector, vector, strict=True))
        if norm and dot > 0:
            scored.append((dot / (query_norm * norm), item))
    scored.sort(key=lambda hit: (-hit[0], hit[1]["id"]))
    return [item for _, item in scored[:limit]]


def fuse_candidates(*rankings: Sequence[Candidate], constant: int) -> list[tuple[Candidate, float]]:
    """Sum reciprocal ranks once per chunk per list. Ties resolve by chunk ID."""
    scores: Counter[int] = Counter()
    candidates = {}
    channels = 0
    for ranking in rankings:
        if not ranking:
            continue
        channels += 1
        seen = set()
        for item in ranking:
            chunk_id = item["id"]
            if chunk_id in seen:
                continue
            seen.add(chunk_id)
            candidates.setdefault(chunk_id, item)
            scores[chunk_id] += 1 / (constant + len(seen))
    # Use an upper bound for normalization so the existing citation score stays in [0, 1].
    return [
        (candidates[chunk_id], min(1.0, score * (constant + 1) / channels))
        for chunk_id, score in sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))
    ]


def rerank_candidates(
    query: str, ranking: list[tuple[Candidate, float]], reranker: Reranker, limit: int,
) -> tuple[list[tuple[Candidate, float]], bool]:
    head = ranking[:limit]
    if not head:
        return ranking, False
    try:
        scores = [float(score) for score in reranker(query, [item for item, _ in head])]
        if len(scores) != len(head) or not all(math.isfinite(score) for score in scores):
            return ranking, False
    except Exception:  # noqa: BLE001 — a local model failure must preserve the fused ranking
        return ranking, False
    ordered = sorted(zip(scores, head, strict=True), key=lambda pair: -pair[0])
    return [hit for _, hit in ordered] + ranking[limit:], True


@lru_cache(maxsize=1)
def _load_cross_encoder(path: str, revision: str):
    from sentence_transformers import CrossEncoder

    return CrossEncoder(path, max_length=512, local_files_only=True, trust_remote_code=False)


def local_cross_encoder(query: str, items: Sequence[Candidate]) -> Sequence[float]:
    """Score authorized query/passage pairs with a provisioned local artifact."""
    path = settings.RERANKER_MODEL_PATH
    if not path or not Path(path).is_dir() or not settings.RERANKER_MODEL_REVISION:
        raise ValueError("A local reranker directory and revision are required.")
    model = _load_cross_encoder(path, settings.RERANKER_MODEL_REVISION)
    return model.predict([
        (query[:2000], f"{item.get('section_heading') or ''} {item['content']}"[:2000])
        for item in items
    ], batch_size=8, show_progress_bar=False)
