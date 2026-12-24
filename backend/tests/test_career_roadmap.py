from types import SimpleNamespace

from conftest import REVA

from app.services import career_service
from app.services.career_roadmap import build_roadmap, catalogue_resources


def requirement(skill, evidence=None, skill_id=1):
    return {"name": skill, "skill_id": skill_id, "evidence": evidence}


def test_complete_and_preferred_only_profiles():
    required = [requirement("Python", "institution_verified")]
    preferred = [requirement("SQL", "student_declared", 2)]
    plan = build_roadmap({"required": required, "preferred": preferred, "unknown": []}, [], [], {})
    assert not plan["objectives"]
    assert [item["evidence"] for item in plan["skills"]] == ["institution_verified", "student_declared"]
    plan = build_roadmap({"required": required, "preferred": [requirement("SQL", skill_id=2)], "unknown": []}, [], [], {})
    assert [item["group"] for item in plan["objectives"]] == ["preferred"]


def test_related_skill_and_required_gaps_precede_preferred():
    requirements = {"required": [requirement("PostgreSQL"), requirement("Python", "student_declared", 2)],
                    "preferred": [requirement("Docker", skill_id=3)], "unknown": [{"text": "UnmappedTool"}]}
    role = [{"skill_id": 2, "required": "Advanced", "meets": False}]
    args = (requirements, [("SQL", "institution_verified")], role, {})
    plan = build_roadmap(*args)
    assert plan == build_roadmap(*args)
    assert [s["signal"] for s in plan["skills"]] == ["related", "exact", "missing"]
    assert plan["skills"][1]["level_gap"]
    assert [o["skill"] for o in plan["objectives"]] == ["PostgreSQL", "Python", "Docker"]
    assert plan["unknown"] == requirements["unknown"]
    assert all(o["completion_criteria"] and not o["resources"] for o in plan["objectives"])
    assert not build_roadmap({"required": [], "preferred": [], "unknown": []}, [], [], {})["objectives"]


def test_catalogue_links_are_exact_and_unrestricted():
    rows = [
        SimpleNamespace(required_skill="JS", resource_url="https://example.invalid/practice", title="Practice",
                        eligibility_conditions=None),
        SimpleNamespace(required_skill="SQL", resource_url="javascript:invalid", title="Invalid",
                        eligibility_conditions=None),
        SimpleNamespace(required_skill="Docker", resource_url="https://example.invalid/restricted", title="Restricted",
                        eligibility_conditions={"career_goals": ["specific"]}),
    ]
    resources = catalogue_resources(rows)
    plan = build_roadmap({"required": [requirement("JavaScript"), requirement("Java", skill_id=2)],
                          "preferred": [], "unknown": []}, [], [], resources)
    assert plan["objectives"][0]["resources"] == [resources["javascript"]]
    assert not plan["objectives"][1]["resources"]
    assert set(resources) == {"javascript"}


def test_roadmap_endpoint_is_scoped_and_role_plan_skips_feed(client, auth, monkeypatch):
    student = auth(REVA["student"])
    foreign = auth("student@northfield.example")
    foreign_id = client.get("/api/v1/auth/me", headers=foreign).json()["student_id"]
    role_id = client.get("/api/v1/career/options", headers=student).json()["roles"][0]["id"]
    endpoint = f"/api/v1/career/coach/roadmap?role_id={role_id}"

    def fail(*args):
        raise AssertionError("Role roadmap must not call a provider")

    monkeypatch.setattr(career_service, "fetch_jobs", fail)
    response = client.get(endpoint, headers=student)
    assert response.status_code == 200 and response.json()["target"]["type"] == "role"
    assert response.headers["cache-control"] == "private, no-store"
    assert client.get(endpoint + f"&student_id={foreign_id}", headers=student).status_code == 404
    assert client.get(endpoint, headers=foreign).status_code == 404
    assert client.get(endpoint).status_code == 401

    job = {"id": "synthetic", "title": "Synthetic role", "source": "Mock", "posted": None,
           "requirements": {"required": [requirement("Python")], "preferred": [], "unknown": [{"text": "Unmapped"}]}}
    monkeypatch.setattr(career_service.CareerService, "jobs", lambda *args: {"jobs": [job]})
    response = client.get(endpoint + "&job_id=synthetic", headers=student)
    assert response.status_code == 200
    assert response.json()["target"]["source"] == "Mock"
    assert response.json()["skills"][0]["signal"] == "missing"
    assert response.json()["unknown"] == job["requirements"]["unknown"]
    assert client.get(endpoint + "&job_id=absent", headers=student).status_code == 404
