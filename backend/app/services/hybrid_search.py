"""Run keyword, exact vector, fusion and optional reranking on scoped chunks."""
from dataclasses import asdict
from typing import Any

from sqlalchemy.orm import defer

from app.core.config import settings
from app.models.ai_assistant import Document, DocumentChunk
from app.services import postgres_retrieval
from app.services.embedding_service import LEXICAL_PROFILE, EmbeddingService, EmbeddingUnavailable
from app.services.retrieval import (
    Candidate,
    fuse_candidates,
    keyword_candidates,
    local_cross_encoder,
    rerank_candidates,
    vector_candidates,
)


def chunk_item(chunk: DocumentChunk, title: str, category: str, *, with_embedding: bool) -> Candidate:
    metadata = chunk.metadata_json or {}
    item = {
        "id": chunk.id,
        "document_id": chunk.document_id,
        "document_title": title,
        "category": category,
        "content": chunk.content,
        "section_heading": chunk.section_heading,
        "page_number": chunk.page_number,
        "chunk_index": chunk.chunk_index,
        "index_version": chunk.index_version,
        "document_version": metadata.get("document_version"),
        "locator": metadata.get("locator"),
    }
    if with_embedding:
        item["embedding_profile"] = metadata.get("embedding_profile")
        item["embedding_vector"] = chunk.embedding_vector
    return item


def _semantic_candidates(readable, items, query: str, limit: int, diagnostics: dict) -> list:
    """Return IDs for one compatible semantic profile. Keyword search always covers the full scope."""
    try:
        profile = EmbeddingService.profile()
    except EmbeddingUnavailable:
        diagnostics["vector_fallback"] = "invalid_embedding_configuration"
        return []
    if profile == LEXICAL_PROFILE:
        diagnostics["vector_fallback"] = "semantic_not_configured"
        return []

    if items is None:
        if not postgres_retrieval.vector_available(readable.session):
            diagnostics["vector_fallback"] = "pgvector_unavailable"
            return []
        if profile.dimensions > 16_000:
            diagnostics["vector_fallback"] = "unsupported_vector_dimensions"
            return []
        compatible, vector = postgres_retrieval.compatible_vectors(readable, profile)
        has_candidates = compatible.with_entities(DocumentChunk.id).limit(1).first() is not None
    else:
        compatible = [item for item in items if EmbeddingService.matches_profile(item, profile)]
        has_candidates = bool(compatible)

    if not has_candidates:
        diagnostics["vector_fallback"] = "no_compatible_vectors"
        return []
    try:
        query_vector = EmbeddingService.generate_embedding(query, profile)
    except EmbeddingUnavailable:
        diagnostics["vector_fallback"] = "embedding_unavailable"
        return []

    diagnostics["embedding_profile"] = asdict(profile)
    if items is None:
        if any(0 < abs(value) < 1e-37 for value in query_vector):
            diagnostics["vector_fallback"] = "unsupported_vector_values"
            return []
        return postgres_retrieval.vector_ids(compatible, vector, query_vector, limit)
    return [item["id"] for item in vector_candidates(compatible, query_vector, limit)]


def hybrid_search(readable, query: str, top_k: int, diagnostics: dict[str, Any]):
    """The caller supplies the P0/P1 authorization query and no unscoped API exists here."""
    postgres = readable.session.get_bind().dialect.name == "postgresql"
    limit = settings.RETRIEVAL_CANDIDATE_LIMIT
    diagnostics.update(
        keyword_backend="postgres_fts" if postgres else "bm25", embedding_profile=None,
        candidate_limit=limit, rrf_constant=settings.RETRIEVAL_RRF_CONSTANT,
    )
    rows = readable.add_columns(Document.title, Document.category)
    if postgres:
        keyword_ids = postgres_retrieval.keyword_ids(readable, query, limit)
        vector_ids = _semantic_candidates(readable, None, query, limit, diagnostics)
    else:
        items = [chunk_item(*row, with_embedding=True) for row in rows]
        keyword_ids = [item["id"] for item in keyword_candidates(query, items, limit)]
        vector_ids = _semantic_candidates(readable, items, query, limit, diagnostics)
    # Reapply authorization and generation when hydrating the bounded union for the reranker and LLM.
    ids = set(keyword_ids) | set(vector_ids)
    items = [
        chunk_item(*row, with_embedding=False)
        for row in rows.filter(DocumentChunk.id.in_(ids)).options(defer(DocumentChunk.embedding_vector))
    ] if ids else []
    by_id = {item["id"]: item for item in items}
    keyword = [by_id[chunk_id] for chunk_id in keyword_ids if chunk_id in by_id]
    vector = [by_id[chunk_id] for chunk_id in vector_ids if chunk_id in by_id]
    fused = fuse_candidates(keyword, vector, constant=settings.RETRIEVAL_RRF_CONSTANT)
    diagnostics.update(
        strategy="hybrid_rrf" if keyword and vector else "vector_only" if vector else "keyword_only",
        keyword_candidates=len(keyword), vector_candidates=len(vector), fused_candidates=len(fused),
        reranker="disabled",
    )
    if not vector:
        diagnostics.setdefault("vector_fallback", "no_vector_hits")
    if settings.RERANKER_MODEL_PATH and fused:
        # The reranker sees the authorized, hydrated union only.
        fused, applied = rerank_candidates(query, fused, local_cross_encoder, settings.RERANKER_CANDIDATE_LIMIT)
        diagnostics["reranker"] = "local_cross_encoder" if applied else "fallback"
        if applied:
            diagnostics["reranker_profile"] = {
                "model": settings.RERANKER_MODEL_ID, "revision": settings.RERANKER_MODEL_REVISION,
            }
    return fused[:top_k]
