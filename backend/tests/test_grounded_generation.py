import json

import httpx
import pytest
from conftest import REVA

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.ai_assistant import Document
from app.services import grounded_generation as grounded

QUESTION = "What is the prismcove permit deadline?"
FACT = "The prismcove permit deadline is 12 days."


def selection(answer=FACT, ids=None, status="supported"):
    return {"status": status, "claims": [{"answer": answer, "evidence_ids": ids or ["E1"]}]}


@pytest.fixture
def campus(client, auth, monkeypatch):
    admin, student = auth(REVA["admin"]), auth(REVA["student"])
    approvals = []
    docs = []

    def upload(content, permission="PUBLIC", *, headers=admin, approve=True):
        response = client.post("/api/v1/ai/documents/text", headers=headers, json={
            "title": "Synthetic prismcove policy", "content_raw": content, "access_permission": permission,
        })
        assert response.status_code == 200
        doc_id = response.json()["id"]
        docs.append((doc_id, headers))
        if approve:
            with SessionLocal() as db:
                row = db.get(Document, doc_id)
                approvals.append(f"{row.university_id}:{row.id}:{row.file_hash}")
        return doc_id

    for key, value in {
        "LLM_PROVIDER": "gemini",
        "GEMINI_MODEL": "gemini-test-placeholder",
        "GEMINI_API_KEY": "test-only-placeholder",
        "GEMINI_ALLOW_EGRESS": True,
        "GEMINI_APPROVED_DOCUMENTS": approvals,
        "RETRIEVAL_MODE": "hybrid",
    }.items():
        monkeypatch.setattr(settings, key, value)
    yield upload, student, admin
    for doc_id, headers in docs:
        response = client.delete(f"/api/v1/ai/documents/{doc_id}", headers=headers)
        assert response.status_code in (200, 404)


@pytest.fixture
def gemini_transport(monkeypatch):
    real_client = httpx.Client
    payloads = []

    def install(body):
        def handler(request):
            assert request.url.host == "generativelanguage.googleapis.com"
            assert request.url.path == "/v1beta/models/gemini-test-placeholder:generateContent"
            assert not request.url.query
            assert request.headers.get("x-goog-api-key") == "test-only-placeholder"
            payload = json.loads(request.content)
            payloads.append(payload)
            if isinstance(body, Exception):
                raise body
            mock = body(payload) if callable(body) else body
            if isinstance(mock, httpx.Response):
                return mock
            return httpx.Response(200, json={
                "candidates": [{"finishReason": "STOP", "content": {"parts": [
                    {"text": mock if isinstance(mock, str) else json.dumps(mock)},
                ]}}],
                "usageMetadata": {"promptTokenCount": 72, "candidatesTokenCount": 19},
            })

        def configured_client(**kwargs):
            assert kwargs["trust_env"] is False
            assert kwargs["follow_redirects"] is False
            return real_client(transport=httpx.MockTransport(handler), **kwargs)

        monkeypatch.setattr(grounded.httpx, "Client", configured_client)
        return payloads

    return install


def _campus_conversation(client, headers, *, mode="PUBLIC_MODE_A"):
    result = client.post("/api/v1/ai/conversations", headers=headers, json={"mode": mode})
    assert result.status_code == 200
    return f"/api/v1/ai/conversations/{result.json()['id']}"


def _open(client, source, headers, *, doc_id=None):
    return client.get(
        f"/api/v1/ai/documents/{doc_id or source['document_id']}/chunks/{source['chunk_id']}", headers=headers,
        params={"document_version": source["document_version"], "index_version": source["index_version"]},
    )


def test_both_assistants_share_structured_grounding_without_student_or_history_egress(client, auth, campus, gemini_transport):
    upload, student, _ = campus
    doc_id = upload(FACT)
    foreign = upload(f"{QUESTION} marker-foreign.", headers=auth("admin@northfield.example"), approve=True)
    upload(f"{QUESTION} marker-restricted.", permission="ADMIN_ONLY", approve=True)
    payloads = gemini_transport(selection())
    main = client.post("/api/v1/assistant/ask", headers=student, json={
        "question": QUESTION, "history": [{"role": "user", "content": "marker-prior-turn"}],
    })
    assert main.status_code == 200
    assert set(main.json()) == {"answer", "kind", "links", "sources", "took_ms"}
    assert main.json()["kind"] == "ai" and FACT in main.json()["answer"]
    assert [source["document_id"] for source in main.json()["sources"]] == [doc_id]

    conversation = _campus_conversation(client, student)
    reply = client.post(f"{conversation}/messages", headers=student, json={"content": QUESTION})
    assert reply.status_code == 200
    assert reply.json()["generation_mode"] == "llm"
    assert reply.json()["token_count"] == 19
    source, = reply.json()["sources_json"]
    assert source["document_id"] == doc_id
    assert source["document_version"] and source["index_version"]
    assert source["locator"]["kind"] == "line" and source["page"] is None
    assert _open(client, source, student).status_code == 200
    assert _open(client, source, student, doc_id=foreign).status_code == 404
    wrong_version = {**source, "index_version": "fabricated"}
    assert _open(client, wrong_version, student).status_code == 404
    with SessionLocal.begin() as db:
        db.get(Document, doc_id).file_hash = "different-source-version"
    assert _open(client, source, student).status_code == 404

    personal = _campus_conversation(client, student, mode="PERSONAL_MODE_B")
    local = client.post(f"{personal}/messages", headers=student, json={"content": "What is my attendance?"})
    assert local.status_code == 200 and local.json()["generation_mode"] == "offline_fallback"
    assert not local.json()["sources_json"]
    assert len(payloads) == 2
    for payload in payloads:
        assert "tools" not in payload
        assert payload["generationConfig"]["responseMimeType"] == "application/json"
        request_data = json.loads(payload["contents"][0]["parts"][0]["text"])
        assert request_data == {"question": QUESTION, "evidence": [{"id": "E1", "text": FACT}]}


@pytest.mark.parametrize("mock", [
    selection(ids=["E77"]),
    selection(ids=["e1"]),
    selection(ids=["E01"]),
    selection(answer="The prismcove permit deadline is 99 days."),
    {**selection(), "document_id": 99},
    {"status": "insufficient", "claims": []},
    '{"status":"supported","claims":[',
    httpx.ReadTimeout("mock timeout"),
])
def test_bad_or_unavailable_generation_abstains(client, campus, gemini_transport, mock):
    upload, student, _ = campus
    upload(FACT)
    payloads = gemini_transport(mock)
    conversation = _campus_conversation(client, student)
    response = client.post(f"{conversation}/messages", headers=student, json={"content": QUESTION})
    assert response.status_code == 200
    assert response.json()["content"] == grounded.NOT_FOUND
    assert response.json()["sources_json"] == []
    assert response.json()["generation_mode"] == "offline_fallback"
    assert len(payloads) == 1


def test_missing_conflicting_and_unapproved_evidence_do_not_leave_campus(client, campus, gemini_transport):
    upload, student, _ = campus
    upload(FACT, approve=False)
    payloads = gemini_transport(selection())
    path = _campus_conversation(client, student)
    missing = client.post(f"{path}/messages", headers=student, json={"content": "What is the quartzbarge dock code?"})
    assert missing.json()["content"] == grounded.NOT_FOUND
    unapproved = client.post(f"{path}/messages", headers=student, json={"content": QUESTION})
    assert unapproved.json()["generation_mode"] == "offline_fallback" and FACT in unapproved.json()["content"]
    upload("The prismcove permit deadline is 18 days.")
    conflict = client.post(f"{path}/messages", headers=student, json={"content": QUESTION})
    assert conflict.json()["content"].startswith(grounded.CONFLICT)
    assert len(conflict.json()["sources_json"]) == 2
    assert not payloads


def test_citation_reopen_and_replay_fail_after_reindex_revocation_or_delete(client, campus, gemini_transport):
    upload, student, admin = campus
    doc_id = upload(FACT)
    payloads = gemini_transport(selection())
    path = _campus_conversation(client, student)

    def ask():
        return client.post(f"{path}/messages", headers=student, json={"content": QUESTION}).json()

    original = ask()["sources_json"][0]
    assert _open(client, original, student).status_code == 200
    assert client.post(f"/api/v1/ai/documents/{doc_id}/reindex", headers=admin).status_code == 200
    assert _open(client, original, student).status_code == 404
    history = client.get(path, headers=student).json()
    assert FACT not in history["messages"][-1]["content"]
    assert history["messages"][-1]["sources_json"] == []
    current = ask()["sources_json"][0]
    assert current["index_version"] != original["index_version"]
    with SessionLocal.begin() as db:
        db.get(Document, doc_id).access_permission = "ADMIN_ONLY"
    assert _open(client, current, student).status_code == 404
    assert _open(client, current, admin).status_code == 200
    assert ask()["sources_json"] == []
    assert client.delete(f"/api/v1/ai/documents/{doc_id}", headers=admin).status_code == 200
    assert _open(client, current, admin).status_code == 404
    assert FACT not in client.get(path, headers=student).text
    assert len(payloads) == 2


def test_egress_switch_and_personal_input_block_provider(client, campus, gemini_transport, monkeypatch):
    upload, student, _ = campus
    upload(FACT)
    payloads = gemini_transport(selection())
    with monkeypatch.context() as disabled:
        disabled.setattr(settings, "GEMINI_ALLOW_EGRESS", False)
        result = client.post("/api/v1/assistant/ask", headers=student, json={"question": QUESTION})
        assert result.json()["kind"] == "documents"
    result = client.post("/api/v1/assistant/ask", headers=student, json={"question": f"{QUESTION} My student ID is synthetic."})
    assert result.json()["kind"] == "fallback"
    assert "personal information" in result.json()["answer"]
    assert not payloads


def test_permission_revoked_during_provider_call_blocks_answer_publication(client, campus, gemini_transport):
    upload, student, _ = campus
    doc_id = upload(FACT)

    def revoke(_payload):
        with SessionLocal.begin() as db:
            db.get(Document, doc_id).access_permission = "ADMIN_ONLY"
        return selection()

    payloads = gemini_transport(revoke)
    conversation = _campus_conversation(client, student)
    reply = client.post(f"{conversation}/messages", headers=student, json={"content": QUESTION})
    assert reply.status_code == 200
    assert reply.json()["content"] == grounded.NOT_FOUND
    assert reply.json()["sources_json"] == []
    assert FACT not in client.get(conversation, headers=student).text
    assert len(payloads) == 1


def test_grounded_selection_cannot_drop_a_qualifying_condition(client, campus, gemini_transport):
    upload, student, _ = campus
    upload(f"{FACT} This deadline only applies to the spring permit cohort.")
    payloads = gemini_transport(selection())
    path = _campus_conversation(client, student)
    reply = client.post(f"{path}/messages", headers=student, json={"content": QUESTION})
    assert reply.status_code == 200
    assert reply.json()["content"] == grounded.NOT_FOUND
    assert reply.json()["sources_json"] == []
    assert len(payloads) == 1


@pytest.mark.parametrize("status_code", [400, 429, 500])
def test_provider_http_errors_abstain_and_log_safely(client, campus, gemini_transport, caplog, status_code):
    upload, student, _ = campus
    upload(FACT)
    sentinel = f"sensitive-error-body-{status_code}"
    payloads = gemini_transport(httpx.Response(status_code, json={"error": {"message": sentinel}}))
    path = _campus_conversation(client, student)
    with caplog.at_level("WARNING", logger=grounded.logger.name):
        reply = client.post(f"{path}/messages", headers=student, json={"content": QUESTION})
    assert reply.status_code == 200
    assert reply.json()["content"] == grounded.NOT_FOUND
    assert reply.json()["sources_json"] == []
    assert reply.json()["generation_mode"] == "offline_fallback"
    assert len(payloads) == 1
    assert f"category=http_status http_status={status_code}" in caplog.text
    for secret in ("test-only-placeholder", QUESTION, FACT, sentinel):
        assert secret not in caplog.text


def test_timeout_and_schema_error_logs_exclude_sensitive_data(client, campus, gemini_transport, caplog):
    upload, student, _ = campus
    upload(FACT)
    path = _campus_conversation(client, student)

    gemini_transport(httpx.ReadTimeout(f"timeout {QUESTION} test-only-placeholder"))
    with caplog.at_level("WARNING", logger=grounded.logger.name):
        reply = client.post(f"{path}/messages", headers=student, json={"content": QUESTION})
    assert reply.status_code == 200 and reply.json()["content"] == grounded.NOT_FOUND
    assert "category=timeout" in caplog.text

    caplog.clear()
    gemini_transport({**selection(), "extra_marker": "leak-check-value"})
    with caplog.at_level("WARNING", logger=grounded.logger.name):
        reply = client.post(f"{path}/messages", headers=student, json={"content": QUESTION})
    assert reply.status_code == 200 and reply.json()["content"] == grounded.NOT_FOUND
    assert "category=invalid_json_schema" in caplog.text
    for secret in ("test-only-placeholder", QUESTION, FACT, "leak-check-value"):
        assert secret not in caplog.text


def test_ai_status_reports_gemini_configuration_without_secrets(client, campus, monkeypatch):
    upload, student, _ = campus
    upload(FACT)

    enabled = client.get("/api/v1/ai/status", headers=student)
    assert enabled.status_code == 200
    body = enabled.json()
    assert body["llm_provider"] == "gemini"
    assert body["llm_model"] == "gemini-test-placeholder"
    assert body["llm_configured"] is True
    assert "test-only-placeholder" not in enabled.text
    assert "GEMINI_APPROVED_DOCUMENTS" not in enabled.text
    assert "approved" not in body

    with monkeypatch.context() as disabled_ctx:
        disabled_ctx.setattr(settings, "GEMINI_ALLOW_EGRESS", False)
        disabled = client.get("/api/v1/ai/status", headers=student)
    assert disabled.status_code == 200
    assert disabled.json()["llm_provider"] == "none"
    assert disabled.json()["llm_model"] is None
    assert disabled.json()["llm_configured"] is False


def test_placement_officer_cannot_upload_unreadable_access_level(client, auth):
    po = auth(REVA["placement"])
    admin = auth(REVA["admin"])
    for permission in ("FACULTY_ONLY", "ADMIN_ONLY"):
        denied = client.post(
            "/api/v1/ai/documents/upload",
            headers=po,
            files={"file": ("policy.txt", b"Placement policy synthetic text.", "text/plain")},
            data={"title": "Restricted upload test", "access_permission": permission},
        )
        assert denied.status_code == 403
    allowed = client.post(
        "/api/v1/ai/documents/upload",
        headers=po,
        files={"file": ("policy.txt", b"Placement policy synthetic text.", "text/plain")},
        data={"title": "Public placement upload test", "access_permission": "PUBLIC"},
    )
    assert allowed.status_code == 200
    doc_id = allowed.json()["id"]
    assert client.delete(f"/api/v1/ai/documents/{doc_id}", headers=admin).status_code == 200


def test_suggested_campus_questions_are_tenant_neutral(client, auth):
    response = client.get("/api/v1/ai/suggested-questions", headers=auth(REVA["student"]), params={"mode": "PUBLIC_MODE_A"})
    assert response.status_code == 200
    assert all("REVA University" not in item["prompt"] for item in response.json())


def test_main_chat_rechecks_local_sources_after_invalid_claim(client, campus, gemini_transport):
    upload, student, _ = campus
    doc_id = upload(FACT)
    calls = gemini_transport(selection(answer="The prismcove permit deadline is 99 days."))
    response = client.post("/api/v1/assistant/ask", headers=student, json={"question": QUESTION}).json()
    assert len(calls) == 1
    assert response["kind"] == "documents"
    assert FACT in response["answer"] and "99 days" not in response["answer"]
    assert response["sources"][0]["document_id"] == doc_id
