from conftest import REVA
from sqlalchemy import event

from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.models.placement import CareerRole, RoleSkill
from app.models.profile import Student
from app.models.student_intelligence import Skill, StudentSkill
from app.services import career_service
from tests.test_resume_preview import resume


def test_preview_to_ranked_job_roadmap_is_scoped_and_read_only(client, auth, monkeypatch):
    headers = auth(REVA["student"])
    student = client.get("/api/v1/auth/me", headers=headers).json()
    student_id = student["student_id"]
    with SessionLocal.begin() as db:
        university_id = db.get(Student, student_id).university_id
        sql = db.query(Skill).filter_by(name="SQL", university_id=university_id).first()
        if sql is None:
            sql = Skill(name="SQL", university_id=university_id)
            db.add(sql)
            db.flush()
        pg = db.query(Skill).filter_by(name="PostgreSQL", university_id=university_id).first()
        if pg is None:
            pg = Skill(name="PostgreSQL", university_id=university_id)
            db.add(pg)
        practice = Skill(name="Synthetic Practice", university_id=university_id)
        role = CareerRole(code="SYNTHETIC_WORKFLOW", title="Synthetic Workflow Role", university_id=university_id)
        db.add_all([role, practice])
        db.flush()
        db.query(StudentSkill).filter_by(student_id=student_id, skill_id=pg.id).delete()
        db.add(RoleSkill(role_id=role.id, skill_id=practice.id, university_id=university_id))
        verified = db.query(StudentSkill).filter_by(student_id=student_id, skill_id=sql.id).first()
        if verified is None:
            verified = StudentSkill(student_id=student_id, skill_id=sql.id, university_id=university_id)
            db.add(verified)
        verified.proficiency_level = "Advanced"
        verified.is_verified = True
        role_id, pg_id, practice_id, sql_id = role.id, pg.id, practice.id, sql.id

    monkeypatch.setattr(settings, "CAREER_RELATIONSHIP_RANKING", True)
    monkeypatch.setattr(career_service, "_CACHE", {})
    public_query = "Synthetic Workflow Role"
    queries = []
    clock = [1000]
    monkeypatch.setattr(career_service, "time", type("Clock", (), {
        "time": staticmethod(lambda: clock[0]), "perf_counter": career_service.time.perf_counter,
    }))

    def fail(*args):
        queries.append(args)
        raise RuntimeError("Synthetic provider failure")

    def remote(query):
        queries.append((query,))
        if query != public_query:
            return []
        return [dict(id="workflow", title=public_query, company="Synthetic", location="Remote", salary=None,
                     posted="2025-01-01", url="https://example.invalid/job", source="Remotive", text=public_query,
                     description="Required: PostgreSQL, Synthetic Practice\nPreferred: Nebula")]

    monkeypatch.setattr(career_service, "_adzuna", fail)
    monkeypatch.setattr(career_service, "_remotive", remote)

    def read(path, caller=headers):
        response = client.get(path, headers=caller)
        assert response.status_code == 200, response.text
        return response.json()

    def readiness():
        result = read(readiness_url)
        result.pop("calculated_at")
        return result

    query = f"?role_id={role_id}"
    jobs_url = "/api/v1/career/jobs" + query
    roadmap_url = "/api/v1/career/coach/roadmap" + query + "&job_id=workflow"
    preview_url = "/api/v1/career/resume/preview"
    readiness_url = f"/api/v1/placement/readiness/{student_id}?role={role_id}"
    file = {"file": ("synthetic.docx", resume("Postgres and Synthetic Practice PRIVATE_WORKFLOW_MARKER"))}
    writes = []

    def observe(connection, cursor, statement, parameters, context, executemany):
        if statement.lstrip().split(maxsplit=1)[0].upper() in {"INSERT", "UPDATE", "DELETE", "REPLACE"}:
            writes.append(statement)

    event.listen(engine, "before_cursor_execute", observe)
    try:
        baseline = readiness()
        assert baseline["readiness_score"] == 0
        preview = client.post(preview_url, headers=headers, files=file)
        assert preview.status_code == 200
        assert {skill["skill_id"] for skill in preview.json()["skills"]} == {pg_id, practice_id}
        assert "PRIVATE_WORKFLOW_MARKER" not in preview.text and not queries
        first = read(jobs_url)
        assert first["ranking"] == "skill_relationships" and not first["cached"]
        assert first["jobs"][0]["posted"] == "2025-01-01"
        before = read(roadmap_url)
        assert [(skill["signal"], skill["evidence"]) for skill in before["skills"]] == [
            ("related", "institution_verified"), ("missing", None),
        ]
        assert before["unknown"] == [{"text": "Nebula", "classification": "preferred"}]
        assert readiness() == baseline
        assert not writes
        assert queries == [(public_query, None), (public_query,), ("Synthetic Practice",)]
    finally:
        event.remove(engine, "before_cursor_execute", observe)

    saved = client.put("/api/v1/career/skills", headers=headers, json={"items": [
        {"skill_id": pg_id, "level": "Intermediate"}, {"skill_id": sql_id, "level": "Beginner"},
    ]})
    assert saved.status_code == 200
    with SessionLocal() as db:
        assert not db.query(StudentSkill).filter_by(student_id=student_id, skill_id=pg_id).one().is_verified
        verified = db.query(StudentSkill).filter_by(student_id=student_id, skill_id=sql_id).one()
        assert verified.is_verified and verified.proficiency_level == "Advanced"
    event.listen(engine, "before_cursor_execute", observe)
    try:
        monkeypatch.setattr(career_service, "_remotive", fail)
        cached = read(jobs_url)
        assert cached["cached"] and cached["source"] == "Remotive"
        assert cached["jobs"][0]["matching"]["signals"][0]["signal"] == "exact"
        after = read(roadmap_url)
        assert after["skills"][0]["evidence"] == "student_declared"
        assert [item["skill"] for item in after["objectives"]] == ["Synthetic Practice"]
        assert readiness() == baseline
        clock[0] += career_service.CACHE_SECONDS
        unavailable = read(jobs_url)
        assert unavailable["jobs"] == [] and unavailable["source"] == "unavailable" and not unavailable["cached"]
        assert client.get(roadmap_url, headers=headers).status_code == 404
        assert not writes
    finally:
        event.remove(engine, "before_cursor_execute", observe)

    foreign = auth("student@northfield.example")
    foreign_id = read("/api/v1/auth/me", foreign)["student_id"]
    assert client.get(jobs_url, headers=foreign).status_code == 404
    for role_name in ("mentor", "faculty", "placement"):
        staff = auth(REVA[role_name])
        assert client.get(roadmap_url + f"&student_id={foreign_id}", headers=staff).status_code == 404
        assert client.post(preview_url, headers=staff, files=file).status_code == 403
        assert client.put("/api/v1/career/skills", headers=staff, json={"items": []}).status_code == 403
