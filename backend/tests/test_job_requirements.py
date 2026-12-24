from types import SimpleNamespace

from app.core.database import SessionLocal
from app.models.placement import CareerRole
from app.models.platform import University
from app.models.student_intelligence import Skill, StudentSkill
from app.services import career_service
from app.services.job_requirements import description_text, extract_requirements
from app.services.skill_normalization import catalogue_patterns


def test_explicit_requirements_keep_distinct_identities_and_unknowns():
    catalogue = catalogue_patterns([SimpleNamespace(id=i, name=name) for i, name in enumerate(
        ("JS", "JavaScript", "Java", "SQL", "PostgreSQL", "Node.js", "C", "C++"),
    )])
    parsed = extract_requirements(description_text(
        "<h2>Required skills</h2><ul><li>JS and JavaScript</li><li>Java, Postgres, Nebula</li>"
        "<li>Node.js and C++</li></ul><h2>Preferred</h2><p>SQL, JS</p>"
        "<h2>Responsibilities</h2><p>Maintain databases</p>",
    ), catalogue, {1: SimpleNamespace(is_verified=True), 2: SimpleNamespace(is_verified=False)})
    assert [x["skill_id"] for x in parsed["required"]] == [1, 2, 4, 5, 7]
    assert [x["evidence"] for x in parsed["required"]][:2] == ["institution_verified", "student_declared"]
    assert [x["name"] for x in parsed["preferred"]] == ["SQL"]
    assert {"text": "Nebula", "classification": "required"} in parsed["unknown"]


def test_empty_and_ambiguous_requirements():
    catalogue = catalogue_patterns([SimpleNamespace(id=1, name="Java")])
    assert extract_requirements("", catalogue, {}) == {"required": [], "preferred": [], "unknown": []}
    parsed = extract_requirements("We use Java.\nRequired: Java or Kotlin\nJava preferred", catalogue, {})
    assert not parsed["required"]
    assert parsed["preferred"][0]["name"] == "Java"
    assert [item["classification"] for item in parsed["unknown"]] == ["unspecified", "required"]


def test_trailing_qualifier_overrides_only_its_own_list_item():
    catalogue = catalogue_patterns([SimpleNamespace(id=1, name="Python"), SimpleNamespace(id=2, name="Docker")])
    parsed = extract_requirements("Required: Python, Docker preferred", catalogue, {})
    assert [item["name"] for item in parsed["required"]] == ["Python"]
    assert [item["name"] for item in parsed["preferred"]] == ["Docker"]

def test_jobs_uses_tenant_catalogue_and_preserves_fallback_cache(client, auth, monkeypatch):
    def fail(*args):
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(career_service, "_adzuna", fail)
    monkeypatch.setattr(career_service, "_CACHE", {})
    with SessionLocal.begin() as db:
        tenants = {row.slug: row.id for row in db.query(University).all()}
        role = db.query(CareerRole).filter_by(university_id=tenants["reva"], is_active=True).first()
        role_id, title = role.id, role.title
        db.add_all([Skill(name=name, university_id=tenants[tenant]) for name, tenant in (
            ("LocalSkill", "reva"), ("ForeignSkill", "northfield"),
        )])
    def remote(query):
        return [dict(id="mock", title=title, company="Synthetic", location="Remote", salary=None,
                     posted="2025-01-01", url=None, source="Remotive", text=title,
                     description="Required: LocalSkill, ForeignSkill")] if query == title else []

    monkeypatch.setattr(career_service, "_remotive", remote)
    from conftest import REVA
    headers = auth(REVA["student"])
    student_id = client.get("/api/v1/auth/me", headers=headers).json()["student_id"]
    with SessionLocal.begin() as db:
        local = db.query(Skill).filter_by(name="LocalSkill").one()
        foreign = db.query(Skill).filter_by(name="ForeignSkill").one()
        local_id, foreign_id = local.id, foreign.id
        db.add(StudentSkill(student_id=student_id, university_id=local.university_id, skill_id=local_id,
                            proficiency_level="Advanced", is_verified=True))
    response = client.put("/api/v1/career/skills", headers=headers, json={"items": [
        {"skill_id": local_id, "level": "Beginner"}, {"skill_id": foreign_id, "level": "Beginner"},
    ]})
    assert response.status_code == 200
    with SessionLocal() as db:
        original = db.query(StudentSkill).filter_by(student_id=student_id, skill_id=local_id).one()
        assert original.is_verified and original.proficiency_level == "Advanced"
        assert not db.query(StudentSkill).filter_by(student_id=student_id, skill_id=foreign_id).count()
    path = f"/api/v1/career/jobs?role_id={role_id}"
    response = client.get(path, headers=headers)
    assert response.status_code == 200
    first = response.json()
    assert not first["cached"] and first["source"] == "Remotive"
    job = first["jobs"][0]
    assert job["posted"] == "2025-01-01" and job["match"] is None
    assert [item["name"] for item in job["requirements"]["required"]] == ["LocalSkill"]
    assert job["requirements"]["required"][0]["evidence"] == "institution_verified"
    assert job["requirements"]["unknown"] == [{"text": "ForeignSkill", "classification": "required"}]
    monkeypatch.setattr(career_service, "_remotive", fail)
    second = client.get(path, headers=headers).json()
    assert second["cached"] and second["jobs"] == first["jobs"]

    from app.core.config import settings
    monkeypatch.setattr(settings, "CAREER_RELATIONSHIP_RANKING", True)
    enabled = client.get(path, headers=headers).json()
    assert enabled["cached"] and enabled["ranking"] == "skill_relationships"
    matched = enabled["jobs"][0]
    assert matched["requirements"] == job["requirements"]
    assert matched["matching"]["signals"][0]["evidence"] == "institution_verified"
