import pytest

from app.services.career_ranking import explain_match, rank_jobs


def posting(skill, evidence=None):
    return {"requirements": {"required": [{"name": skill, "evidence": evidence}], "preferred": [], "unknown": []}}


@pytest.mark.parametrize("enabled, owned, scorer", [
    (False, [("Java", "institution_verified")], None),
    (True, [], None),
    (True, [("Java", "institution_verified")], None),
    (True, [("Java", "institution_verified")], lambda *args: {"score": float("nan")}),
    (True, [("Java", "institution_verified")], lambda *args: 1 / 0),
])
def test_lexical_fallback(enabled, owned, scorer):
    jobs = [posting("SQL"), posting("PostgreSQL")]
    assert rank_jobs(jobs, owned, enabled, **({"scorer": scorer} if scorer else {})) == (jobs, "lexical")


def test_exact_related_missing_and_evidence_weights():
    job = posting("SQL", "student_declared")
    job["requirements"]["preferred"] = [{"name": "Docker", "evidence": None}, {"name": "JavaScript", "evidence": None}]
    job["requirements"]["unknown"] = [{"text": "Unknown tool"}]
    result = explain_match(job["requirements"], [("Kubernetes", "institution_verified"), ("Java", "institution_verified")])
    assert [(s["signal"], s["points"]) for s in result["signals"]] == [("exact", 1), ("related", .25), ("missing", 0)]
    assert result["score"] == 1.25 / 4
    verified = posting("SQL", "institution_verified")
    ranked, strategy = rank_jobs([job, verified], [("SQL", "institution_verified")], True)
    assert strategy == "skill_relationships"
    assert ranked[0]["requirements"] == verified["requirements"]
    assert ranked[1]["requirements"]["unknown"] == job["requirements"]["unknown"]
    assert "matching" not in job
