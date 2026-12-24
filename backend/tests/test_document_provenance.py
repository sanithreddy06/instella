from dataclasses import asdict, replace
from io import BytesIO

import docx
import pytest
from conftest import REVA
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.ai_assistant import Document, DocumentChunk
from app.services.ai_assistant_service import AIAssistantService
from app.services.document_text import CHUNKING, chunk_sections, extract_sections
from app.services.embedding_service import BGE_SMALL_MODEL, LEXICAL_PROFILE, EmbeddingService, EmbeddingUnavailable


def pdf_with_pages() -> bytes:
    writer = PdfWriter()
    for content in ("Orchard reference", None, "Meadow reference"):
        page = writer.add_blank_page(width=200, height=200)
        if content:
            font = DictionaryObject({
                NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            })
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
            })
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 20 100 Td ({content}) Tj ET".encode())
            page[NameObject("/Contents")] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_section_locators_and_bounded_chunking():
    doc = docx.Document()
    doc.add_heading("Travel logistics", 1)
    doc.add_paragraph("Synthetic logistics paragraph.")
    doc.add_heading("Catering", 2)
    doc.add_paragraph("Synthetic catering paragraph.")
    output = BytesIO()
    doc.save(output)
    sections = extract_sections(output.getvalue(), "docx")
    assert [(s["section"], s["locator"]["position"], s["page_number"]) for s in sections] == [
        ("Travel logistics", 1, None), ("Catering", 3, None),
    ]
    text = "x" * 1750
    chunks = chunk_sections(extract_sections(f"Overview\n\n## Long section\n{text}".encode(), "md"))
    assert chunks[0]["locator"] == {"kind": "line", "position": 1, "start_char": 0, "end_char": 8}
    for position, chunk in enumerate(chunks[1:], 1):
        loc = chunk["locator"]
        assert loc["position"] == 3 and chunk["page_number"] is None
        assert len(chunk["content"]) <= CHUNKING["max_chars"]
        assert chunk["content"] == text[loc["start_char"]:loc["end_char"]]
        assert chunk["chunk_index"] == position
    assert chunks[-1]["locator"]["end_char"] == len(text)


def test_pdf_reindex_preserves_pages_and_publishes_only_current_generation(client, auth, monkeypatch):
    admin = auth(REVA["admin"])
    student = auth(REVA["student"])
    uploaded = client.post("/api/v1/ai/documents/upload", headers=admin, data={"title": "P1 PDF Orchard"},
                           files={"file": ("p1.pdf", pdf_with_pages(), "application/pdf")})
    assert uploaded.status_code == 200
    path = f"/api/v1/ai/documents/{uploaded.json()['id']}"
    try:
        before = client.get(path, headers=student).json()["chunks"]
        assert [chunk["page_number"] for chunk in before] == [1, 3]
        assert [chunk["metadata_json"]["locator"]["position"] for chunk in before] == [1, 3]
        assert all(chunk["metadata_json"]["embedding_profile"] == asdict(LEXICAL_PROFILE) for chunk in before)

        with monkeypatch.context() as patch:
            def unavailable(text, profile):
                raise EmbeddingUnavailable("test failure")

            patch.setattr(EmbeddingService, "generate_embedding", unavailable)
            assert client.post(f"{path}/reindex", headers=admin).status_code == 503
        assert client.get(path, headers=student).json()["chunks"] == before

        updated = client.post(f"{path}/reindex", headers=admin)
        assert updated.status_code == 200
        after = client.get(path, headers=student).json()["chunks"]
        assert {chunk["index_version"] for chunk in after} == {updated.json()["index_version"]}
        assert updated.json()["index_version"] != uploaded.json()["index_version"]
        assert {chunk["id"] for chunk in before}.isdisjoint(chunk["id"] for chunk in after)
        assert [chunk["metadata_json"] for chunk in after] == [chunk["metadata_json"] for chunk in before]
        assert [chunk["page_number"] for chunk in after] == [1, 3]

        with SessionLocal.begin() as db:
            doc = db.get(Document, uploaded.json()["id"])
            assert len(doc.chunks) == 2
            # Simulate a stale generation to verify the read predicate as well as the normal cleanup.
            db.add(DocumentChunk(document_id=doc.id, university_id=doc.university_id,
                                 index_version=uploaded.json()["index_version"], chunk_index=0,
                                 content="Orchard stale-generation marker"))
        assert len(client.get(path, headers=student).json()["chunks"]) == 2
        search = client.get("/api/v1/ai/rag/search", headers=student, params={"q": "Orchard reference"})
        assert search.status_code == 200
        assert "stale-generation" not in search.text
        assert any(hit["chunk"]["page_number"] == 1 and hit["chunk"]["index_version"] == updated.json()["index_version"]
                   for hit in search.json()["results"])

        conversation = client.post("/api/v1/ai/conversations", headers=student, json={}).json()
        try:
            answer = client.post(f"/api/v1/ai/conversations/{conversation['id']}/messages", headers=student,
                                 json={"content": "Describe the meadow reference"})
            assert answer.status_code == 200
            citation = next(source for source in answer.json()["sources_json"] if source["document_id"] == uploaded.json()["id"])
            assert citation["page"] == 3 and citation["index_version"] == updated.json()["index_version"]
            assert citation["locator"]["kind"] == "page"
        finally:
            client.delete(f"/api/v1/ai/conversations/{conversation['id']}", headers=student)
    finally:
        assert client.delete(path, headers=admin).status_code == 200


def test_legacy_binary_reindex_preserves_existing_locators(client, auth):
    admin = auth(REVA["admin"])
    uploaded = client.post("/api/v1/ai/documents/upload", headers=admin, data={"title": "P1 legacy PDF"},
                           files={"file": ("p1.pdf", pdf_with_pages(), "application/pdf")})
    assert uploaded.status_code == 200
    doc_id = uploaded.json()["id"]
    path = f"/api/v1/ai/documents/{doc_id}"
    try:
        with SessionLocal.begin() as db:
            doc = db.get(Document, doc_id)
            doc.source_sections = None
            doc.index_version = None
            doc.file_hash = None
            for chunk in doc.chunks:
                chunk.index_version = None
                chunk.metadata_json = {}
        for _ in range(2):
            assert client.post(f"{path}/reindex", headers=admin).status_code == 200
            chunks = client.get(path, headers=admin).json()["chunks"]
            assert [chunk["page_number"] for chunk in chunks] == [1, 3]
            assert all(chunk["metadata_json"]["locator"]["kind"] == "legacy_page" for chunk in chunks)
            assert all(chunk["metadata_json"]["chunking"]["version"] == "legacy-preserved" for chunk in chunks)
    finally:
        assert client.delete(path, headers=admin).status_code == 200


def test_concurrent_reindex_cannot_overwrite_new_generation(client, auth, monkeypatch):
    admin = auth(REVA["admin"])
    response = client.post("/api/v1/ai/documents/text", headers=admin,
                           json={"title": "P1 concurrent rebuild", "content_raw": "Synthetic access policy."})
    assert response.status_code == 200
    doc_id = response.json()["id"]
    path = f"/api/v1/ai/documents/{doc_id}"
    embed = AIAssistantService._embed_chunks
    winning_version = None

    def publish_competing_index(chunks):
        nonlocal winning_version
        with monkeypatch.context() as inner:
            inner.setattr(AIAssistantService, "_embed_chunks", staticmethod(embed))
            with SessionLocal() as competing:
                winning_version = AIAssistantService.reindex_document(competing, doc_id).index_version
        return embed(chunks)

    try:
        monkeypatch.setattr(AIAssistantService, "_embed_chunks", staticmethod(publish_competing_index))
        assert client.post(f"{path}/reindex", headers=admin).status_code == 409
        assert winning_version is not None
        with SessionLocal() as db:
            assert db.get(Document, doc_id).index_version == winning_version
            assert [chunk.index_version for chunk in db.get(Document, doc_id).chunks] == [winning_version]
    finally:
        assert client.delete(path, headers=admin).status_code == 200


def test_embedding_compatibility_and_lexical_fallback(monkeypatch):
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "openai_compatible")
    monkeypatch.setattr(settings, "EMBEDDING_MODEL", BGE_SMALL_MODEL)
    monkeypatch.setattr(settings, "EMBEDDING_MODEL_REVISION", "synthetic-revision")
    monkeypatch.setattr(settings, "EMBEDDING_DIMENSIONS", 384)
    profile = EmbeddingService.profile()
    vector = [1.0] + [0.0] * 383
    items = [
        {"id": item_id, "content": "orchard reference", "embedding_profile": asdict(item_profile),
         "embedding_vector": item_vector}
        for item_id, item_profile, item_vector in [
            (1, profile, vector), (2, replace(profile, revision="old"), vector),
            (3, profile, [1.0]), (4, profile, None), (5, profile, [float("nan")] * 384),
            (6, profile, ["bad"] * 384), (7, replace(profile, model="other"), vector),
        ]
    ]
    with monkeypatch.context() as patch:
        patch.setattr(EmbeddingService, "_remote_embedding", lambda text, spec: vector)
        assert [item["id"] for item, _ in EmbeddingService.rank_chunks("orchard", [items[0]])] == [1]
        # An incomplete or mixed corpus is ranked entirely in the lexical space.
        assert [item["id"] for item, _ in EmbeddingService.rank_chunks("orchard", items)] == [1, 2, 3, 4]
    # No explicit endpoint or remote authorization. Query-time retrieval can use local lexical ranking.
    monkeypatch.setattr(settings, "EMBEDDING_BASE_URL", "https://embedding.example")
    monkeypatch.setattr(settings, "EMBEDDING_ALLOW_REMOTE", False)
    with pytest.raises(EmbeddingUnavailable):
        EmbeddingService.generate_embedding("synthetic text", profile)
    assert [item["id"] for item, _ in EmbeddingService.rank_chunks("orchard", [items[0]])] == [1]
    monkeypatch.setattr(settings, "EMBEDDING_DIMENSIONS", 383)
    with pytest.raises(EmbeddingUnavailable, match="384 dimensions"):
        EmbeddingService.profile()
