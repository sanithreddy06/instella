from dataclasses import asdict

import pytest
from conftest import REVA

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.ai_assistant import Document, DocumentChunk
from app.services import hybrid_search
from app.services.embedding_service import BGE_SMALL_MODEL, EmbeddingProfile, EmbeddingService, EmbeddingUnavailable
from app.services.postgres_retrieval import vector_available
from app.services.retrieval import fuse_candidates, rerank_candidates

PROFILE = EmbeddingProfile("ollama", BGE_SMALL_MODEL, "synthetic-r1", 384)
QUERY = "heliosandwich"
VECTOR = [1.0] + [0.0] * 383


def test_rrf_eliminates_duplicates_and_breaks_ties_by_chunk_id():
    first, second, shared = [{"id": chunk_id} for chunk_id in (1, 2, 3)]
    result = fuse_candidates([first, first, shared], [second, shared, shared], constant=60)
    assert [item["id"] for item, _ in result] == [3, 1, 2]
    assert result[1][1] == result[2][1]
    assert result[0][1] > result[1][1]


@pytest.mark.parametrize("scores", [[float("nan"), 2], [2], []])
def test_invalid_reranker_output_keeps_fused_order(scores):
    fused = [({"id": 1}, 0.9), ({"id": 2}, 0.8)]
    assert rerank_candidates(QUERY, fused, lambda query, items: scores, 2) == (fused, False)


@pytest.fixture
def hybrid_corpus(client, auth):
    admin = auth(REVA["admin"])
    other_admin = auth("admin@northfield.example")
    docs = {}
    cases = {
        "both": (admin, "PUBLIC", QUERY + " accepts the cobalt form."),
        "semantic": (admin, "PUBLIC", "Apply with a form at the violet desk."),
        "missing": (admin, "PUBLIC", QUERY + " accepts magnesium forms."),
        "old_profile": (admin, "PUBLIC", QUERY + " accepts sodium forms."),
        "malformed": (admin, "PUBLIC", QUERY + " accepts copper forms."),
        "private": (admin, "ADMIN_ONLY", QUERY + " marker-private"),
        "inactive": (admin, "PUBLIC", QUERY + " marker-inactive"),
        "foreign": (other_admin, "PUBLIC", QUERY + " marker-foreign"),
    }
    try:
        for name, (headers, permission, text) in cases.items():
            response = client.post("/api/v1/ai/documents/text", headers=headers, json={
                "title": f"P2 test {name}", "access_permission": permission, "content_raw": text,
            })
            assert response.status_code == 200
            docs[name] = response.json()["id"]
        with SessionLocal.begin() as db:
            for name, doc_id in docs.items():
                doc = db.get(Document, doc_id)
                chunk = doc.chunks[0]
                chunk.metadata_json = {**chunk.metadata_json, "embedding_profile": asdict(PROFILE)}
                chunk.embedding_vector = VECTOR
                if name == "semantic":
                    chunk.embedding_vector = [0.9, 0.1] + [0.0] * 382
                elif name == "missing":
                    chunk.embedding_vector = None
                elif name == "malformed":
                    chunk.embedding_vector = ["malformed"] + [0.0] * 383
                elif name == "old_profile":
                    chunk.metadata_json["embedding_profile"]["revision"] = "different-revision"
                elif name == "inactive":
                    doc.is_active = False
            doc = db.get(Document, docs["both"])
            db.add(DocumentChunk(
                university_id=doc.university_id, document_id=doc.id, index_version="stale-generation", chunk_index=0,
                content=QUERY + " marker-stale", embedding_vector=VECTOR, metadata_json={"embedding_profile": asdict(PROFILE)},
            ))
        yield docs
    finally:
        for name, doc_id in docs.items():
            response = client.delete(f"/api/v1/ai/documents/{doc_id}", headers=cases[name][0])
            assert response.status_code == 200


@pytest.fixture
def hybrid_settings(monkeypatch):
    for key, value in {
        "RETRIEVAL_MODE": "hybrid",
        "EMBEDDING_PROVIDER": PROFILE.provider,
        "EMBEDDING_MODEL": PROFILE.model,
        "EMBEDDING_MODEL_REVISION": PROFILE.revision,
        "EMBEDDING_DIMENSIONS": PROFILE.dimensions,
    }.items():
        monkeypatch.setattr(settings, key, value)
    monkeypatch.setattr(EmbeddingService, "_remote_embedding", lambda text, profile: VECTOR)


@pytest.fixture
def exact_vectors():
    with SessionLocal() as db:
        if db.get_bind().dialect.name == "postgresql" and not vector_available(db):
            pytest.skip("Exact vector tests require pgvector on PostgreSQL.")


def test_hybrid_authorizes_before_reranking_and_both_assistant_paths(
    client, auth, exact_vectors, hybrid_corpus, hybrid_settings, monkeypatch,
):
    candidates_seen = []
    forbidden = ("marker-private", "marker-inactive", "marker-foreign", "marker-stale")

    def rerank(query, candidates):
        candidates_seen.append(candidates)
        return [1 if item["document_id"] == hybrid_corpus["semantic"] else 0 for item in candidates]

    monkeypatch.setattr(settings, "RERANKER_MODEL_PATH", "/configured-local-artifact")
    monkeypatch.setattr(settings, "RERANKER_MODEL_REVISION", "synthetic-reranker-r1")
    monkeypatch.setattr(hybrid_search, "local_cross_encoder", rerank)
    headers = auth(REVA["student"])
    diagnostic = client.get("/api/v1/ai/rag/search", headers=headers, params={"q": QUERY, "top_k": 10})
    assert diagnostic.status_code == 200
    hits = diagnostic.json()["results"]
    ids = [hit["chunk"]["document_id"] for hit in hits]
    assert ids[0] == hybrid_corpus["semantic"]
    assert set(ids) == {hybrid_corpus[name] for name in ("both", "semantic", "missing", "old_profile", "malformed")}
    assert len(ids) == len(set(ids))
    assert all(hit["chunk"]["index_version"] and hit["chunk"]["locator"] for hit in hits)
    assert "ranking" not in diagnostic.json()
    assert "embedding_vector" not in diagnostic.text and "embedding_profile" not in diagnostic.text

    ask = client.post("/api/v1/assistant/ask", headers=headers, json={"question": QUERY})
    assert ask.status_code == 200 and ask.json()["kind"] == "documents"
    conversation = client.post("/api/v1/ai/conversations", headers=headers, json={}).json()
    answer = client.post(f"/api/v1/ai/conversations/{conversation['id']}/messages", headers=headers, json={"content": QUERY})
    assert answer.status_code == 200 and answer.json()["generation_mode"] == "offline_fallback"
    assert len(candidates_seen) == 3
    assert all("cobalt form" in response.text for response in (ask, answer))
    assert all(marker not in response.text for response in (ask, answer) for marker in forbidden)
    assert all(marker not in item["content"] for batch in candidates_seen for item in batch for marker in forbidden)
    assert all("embedding_vector" not in item for batch in candidates_seen for item in batch)


def test_hybrid_reports_compatible_candidates_and_falls_back(
    client, auth, exact_vectors, hybrid_corpus, hybrid_settings, monkeypatch,
):
    headers = auth(REVA["admin"])

    def search():
        response = client.get("/api/v1/ai/rag/search", headers=headers, params={"q": QUERY, "top_k": 10})
        assert response.status_code == 200
        return response.json()

    base = search()
    assert base["ranking"]["strategy"] == "hybrid_rrf"
    assert base["ranking"]["embedding_profile"] == asdict(PROFILE)
    assert base["ranking"]["keyword_candidates"] == 5
    assert base["ranking"]["vector_candidates"] == 3
    assert base["ranking"]["fused_candidates"] == 6

    def broken_reranker(query, candidates):
        raise RuntimeError("unavailable")

    monkeypatch.setattr(settings, "RERANKER_MODEL_PATH", "/configured-local-artifact")
    monkeypatch.setattr(hybrid_search, "local_cross_encoder", broken_reranker)
    reranked = search()
    assert reranked["results"] == base["results"]
    assert reranked["ranking"]["reranker"] == "fallback"

    def broken_encoder(text, profile):
        raise EmbeddingUnavailable("unavailable")

    monkeypatch.setattr(EmbeddingService, "_remote_embedding", broken_encoder)
    fallback = search()
    assert fallback["ranking"]["strategy"] == "keyword_only"
    assert fallback["ranking"]["vector_fallback"] == "embedding_unavailable"
    assert fallback["ranking"]["vector_candidates"] == 0
    assert hybrid_corpus["missing"] in {hit["chunk"]["document_id"] for hit in fallback["results"]}

    def unexpected_encoder(text, profile):
        pytest.fail("A profile without compatible chunks must not call the encoder")

    monkeypatch.setattr(EmbeddingService, "_remote_embedding", unexpected_encoder)
    monkeypatch.setattr(settings, "EMBEDDING_MODEL_REVISION", "synthetic-not-published")
    assert search()["ranking"]["vector_fallback"] == "no_compatible_vectors"


def test_keyword_only_uses_scoped_database_fallback(client, auth, hybrid_corpus, hybrid_settings, monkeypatch):
    with SessionLocal() as db:
        postgres = db.get_bind().dialect.name == "postgresql"
    if postgres:
        monkeypatch.setattr(settings, "RETRIEVAL_MODE", "auto")
        monkeypatch.setattr(hybrid_search.postgres_retrieval, "vector_available", lambda db: False)
    else:
        monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "lexical")

    def unexpected_encoder(text, profile):
        pytest.fail("Keyword-only fallback must not call an encoder")

    monkeypatch.setattr(EmbeddingService, "_remote_embedding", unexpected_encoder)
    response = client.get("/api/v1/ai/rag/search", headers=auth(REVA["admin"]), params={"q": QUERY, "top_k": 10})
    assert response.status_code == 200
    assert response.json()["ranking"]["keyword_backend"] == ("postgres_fts" if postgres else "bm25")
    assert response.json()["ranking"]["vector_fallback"] == ("pgvector_unavailable" if postgres else "semantic_not_configured")
    hits = {hit["chunk"]["document_id"] for hit in response.json()["results"]}
    assert hits == {hybrid_corpus[name] for name in ("both", "missing", "old_profile", "malformed", "private")}
