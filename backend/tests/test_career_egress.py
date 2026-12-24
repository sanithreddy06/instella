import json

import httpx
from conftest import REVA

from app.core.config import settings
from app.services import career_service


def test_career_egress_requires_current_provider_and_student_approval(client, auth, monkeypatch):
    student = auth(REVA["student"])
    staff = auth(REVA["placement"])
    role_id = client.get("/api/v1/career/options", headers=student).json()["roles"][0]["id"]
    origin = "https://career-provider.example"
    path = "/api/v1/career/coach"
    body = {"role_id": role_id, "approve_external": True, "provider_origin": origin}
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai_compatible")
    monkeypatch.setattr(settings, "LLM_API_KEY", "synthetic-test-placeholder")
    monkeypatch.setattr(settings, "LLM_BASE_URL", origin + "/v1")
    monkeypatch.setattr(settings, "ASSISTANT_LLM_MODELS", "test-model")
    monkeypatch.setattr(settings, "CAREER_COACH_ALLOW_EGRESS", False)
    monkeypatch.setattr(career_service, "fetch_jobs", lambda *args: ([], "synthetic", False))
    outbound = []
    failures = set()

    def send(url, *, json, follow_redirects, trust_env, **kwargs):
        assert url == origin + "/v1/chat/completions"
        assert not follow_redirects and not trust_env
        outbound.append(json)
        if failures:
            raise httpx.ReadTimeout("synthetic timeout")
        return httpx.Response(200, json={"choices": [{"message": {"content": "Synthetic summary."}}]})

    monkeypatch.setattr(career_service.httpx, "post", send)
    assert client.post(path, headers=student, json=body).json()["kind"] == "template"
    monkeypatch.setattr(settings, "CAREER_COACH_ALLOW_EGRESS", True)
    get = client.get(path, headers=student, params={"role_id": role_id, "approve_external": True})
    assert get.json()["external_provider"] == origin and get.json()["kind"] == "template"
    assert get.headers["cache-control"] == "private, no-store"
    assert client.post(path, headers=student, json=body | {"approve_external": False}).json()["kind"] == "template"
    assert client.post(path, headers=student, json=body | {"provider_origin": "https://old.example"}).json()["kind"] == "template"
    assert client.post(path, headers=student, json=body | {"approve_external": "true"}).status_code == 422
    assert client.post(path, headers=staff, json=body).status_code == 403
    assert not outbound

    response = client.post(path, headers=student, json=body)
    assert response.json()["kind"] == "ai" and response.headers["cache-control"] == "private, no-store"
    assert len(outbound) == 1
    facts = json.loads(outbound[0]["messages"][0]["content"].split("\n\n", maxsplit=1)[1])
    assert set(facts) == {"role", "readiness_percent", "skills_you_have", "jobs_found", "learn_next"}
    assert all(set(step) == {"skill", "share", "unlocks", "why"} for step in facts["learn_next"])

    failures.add("timeout")
    assert client.post(path, headers=student, json=body).json()["kind"] == "template"
    assert len(outbound) == 2
    monkeypatch.setattr(settings, "LLM_BASE_URL", "http://career-provider.example")
    assert client.post(path, headers=student, json=body).json()["kind"] == "template"
    assert len(outbound) == 2


def test_production_rejects_synthetic_login_and_existing_session(client, auth, monkeypatch):
    email = "student@northfield.example"
    headers = auth(email)
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    from conftest import PASSWORDS

    response = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORDS["student"]})
    assert response.status_code == 200
    refresh = response.json()["refresh_token"]
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORDS["student"]}).status_code == 401
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": refresh}).status_code == 401
