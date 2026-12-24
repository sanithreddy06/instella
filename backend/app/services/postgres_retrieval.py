"""PostgreSQL candidate ranking. Callers supply the authorized, current-generation query."""
import json
from dataclasses import asdict

from sqlalchemy import String, case, cast, func, literal, literal_column, text
from sqlalchemy.dialects.postgresql import JSONB, JSONPATH
from sqlalchemy.types import UserDefinedType

from app.models.ai_assistant import DocumentChunk
from app.services.embedding_service import EmbeddingProfile
from app.services.retrieval import query_terms


class PgVector(UserDefinedType):
    cache_ok = True

    def get_col_spec(self, **kwargs):
        return "vector"


def keyword_ids(readable, query: str, limit: int) -> list[int]:
    terms = query_terms(query)
    if not terms:
        return []
    # Keep the document expression identical to migration 0005's GIN expression.
    config = literal_column("'simple'::regconfig")
    document = func.to_tsvector(
        config, func.coalesce(DocumentChunk.section_heading, literal_column("''")) + literal_column("' '")
        + DocumentChunk.content,
    )
    match = func.to_tsquery(config, " | ".join(terms))
    rank = func.ts_rank_cd(document, match)
    return [
        chunk_id for (chunk_id,) in readable.with_entities(DocumentChunk.id).filter(document.op("@@")(match))
        .order_by(rank.desc(), DocumentChunk.id).limit(limit)
    ]


def vector_available(db) -> bool:
    # The migration works on servers without pgvector. Require a visible vector type for this branch.
    return bool(db.execute(text(
        "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') AND to_regtype('vector') IS NOT NULL"
    )).scalar())


def compatible_vectors(readable, profile: EmbeddingProfile):
    metadata = cast(DocumentChunk.metadata_json, JSONB)
    data = cast(DocumentChunk.embedding_vector, JSONB)
    invalid = func.jsonb_path_exists(data, cast(
        '$[*] ? (@.type() != "number" || @ > 1e20 || @ < -1e20 || (@ != 0 && @ > -1e-37 && @ < 1e-37))',
        JSONPATH,
    ))
    nonzero = func.jsonb_path_exists(data, cast('$[*] ? (@ != 0)', JSONPATH))
    # CASE prevents malformed legacy rows from reaching vector's input parser even if the optimizer
    # reorders WHERE predicates. Exact profile equality includes dimensions, model and revision.
    vector = case((func.jsonb_typeof(data) == "array", case((
        (func.jsonb_array_length(data) == profile.dimensions) & ~invalid & nonzero,
        cast(cast(data, String), PgVector()),
    ))))
    candidates = readable.filter(
        metadata["embedding_profile"] == cast(literal(json.dumps(asdict(profile)), String), JSONB),
        vector.is_not(None),
    )
    return candidates, vector


def vector_ids(candidates, vector, query_vector: list[float], limit: int) -> list[int]:
    distance = vector.op("<=>")(cast(json.dumps(query_vector), PgVector()))
    return [
        chunk_id for (chunk_id,) in candidates.with_entities(DocumentChunk.id).filter(distance < 1.0)
        .order_by(distance, DocumentChunk.id).limit(limit)
    ]
