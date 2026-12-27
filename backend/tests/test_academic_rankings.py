from types import SimpleNamespace as NS

import pytest
from conftest import REVA

from app.core.access import accessible_student_ids
from app.core.database import SessionLocal
from app.models import Student, User
from app.services.academic_rankings import measure, summarize


def ask(client, auth, question, role="admin", history=()):
    response = client.post(
        "/api/v1/assistant/ask",
        headers=auth(REVA[role]),
        json={"question": question, "history": [{"role": "user", "content": q} for q in history]},
    )
    assert response.status_code == 200
    return response.json()


@pytest.mark.parametrize(
    ("question", "metric"),
    [
        ("Who is the topper?", "cgpa"),
        ("Who is the best student?", "cgpa"),
        ("Who has the highest CGPA?", "cgpa"),
        ("Show the top 10 students.", "cgpa"),
        ("Who improved the most?", "improved"),
        ("Which students have declining performance?", "declining"),
        ("Who has the lowest attendance?", "attendance"),
        ("Which students need academic support?", "cgpa"),
        ("Who scored the highest marks?", "marks"),
        ("Compare student performance.", "cgpa"),
        ("SGPA leaderboard for semester 2", "sgpa"),
        ("Top 5 students by internal assessment", "internal"),
        ("Which students are performing well?", "cgpa"),
        ("Who is falling behind?", "cgpa"),
    ],
)
def test_routing(client, auth, question, metric):
    result = ask(client, auth, question)
    assert result["analytics"]["metric"] == metric
    assert not result["sources"]
    if metric == "cgpa":
        rows = result["analytics"]["items"]
        assert rows
        values = [r["value"] for r in rows]
        assert values == sorted(values, reverse="support" not in question and "behind" not in question)


@pytest.mark.parametrize("role", ["faculty", "mentor", "admin"])
def test_scope(client, auth, role):
    result = ask(client, auth, "Top 100 students", role)
    with SessionLocal() as db:
        user = db.query(User).filter_by(email=REVA[role]).one()
        ids = accessible_student_ids(db, user)
        home = {
            s.id for s in db.query(Student).filter_by(university_id=user.university_id, status="Active") if s.cgpa > 0
        }
        allowed = home if ids is None else home & ids
        returned = {row["student_id"] for row in result["analytics"]["items"]}
        assert returned <= allowed
        assert len(returned) >= min(len(allowed), 100)


def test_followups(client, auth):
    turns = ["Who are the top-performing students?", "What about CSE?", "Show the top 10.", "Who improved the most?"]
    for i in range(1, 4):
        result = ask(client, auth, turns[i], history=turns[:i])
        assert "CSE" in result["answer"]
        assert result["analytics"]["metric"] == ("improved" if i == 3 else "cgpa")
    assert "analytics" not in ask(client, auth, turns[2], "student", turns[:2])
    assert "analytics" not in ask(client, auth, "Top 0 students")
    assert "analytics" not in ask(client, auth, "Top 10 in unknown department")
    assert not ask(client, auth, "Top 5 students in section ZZ")["analytics"]["items"]
    policy = ask(client, auth, "What is the university attendance policy?")
    assert "analytics" not in policy
    assert policy["sources"] and "75%" in policy["answer"]


def test_ties_and_gaps():
    students = [
        NS(id=i, user=NS(full_name=str(i)), cgpa=v, current_semester=3) for i, v in enumerate([9, 9, 0, None, 7])
    ]
    spec = dict(metric="cgpa", limit=1, low=False)
    assert [r["rank"] for r in summarize(students, spec, [])["items"]] == [1, 1]
    assert not summarize([], spec, [])["items"]
    terms = [NS(semester_number=n, sgpa=v, status="Pass") for n, v in [(1, 7), (3, 9)]]
    student = NS(semester_records=terms)
    assert measure(student, "improved") is None
    terms[0].semester_number = 2
    assert measure(student, "improved")[0] == 2
    terms[1].status = "Pending"
    assert measure(student, "improved") is None


def test_subject_and_section(client, auth):
    from app.models import Subject

    with SessionLocal() as db:
        admin = db.query(User).filter_by(email=REVA["admin"]).one()
        code = db.query(Subject).filter_by(university_id=admin.university_id).first().code
    for metric, phrase in [("marks", "marks"), ("internal", "internal assessment"), ("attendance", "attendance")]:
        result = ask(client, auth, f"Bottom 10 students by {phrase} in {code} section A")
        assert code in result["answer"]
        assert result["analytics"]["metric"] == metric
        rows = result["analytics"]["items"]
        assert rows
        assert [r["value"] for r in rows] == sorted(r["value"] for r in rows)


def test_classifier_egress_and_fallback(client, auth, monkeypatch):
    from app.services import student_intent
    from app.services.grounded_generation import gemini_configured

    captured = []

    def select(payload, instruction, choices):
        captured.append(payload)
        return None

    monkeypatch.setattr(student_intent, "general_chat_configured", lambda: True)
    monkeypatch.setattr(student_intent, "_select", select)
    question = "Which students are thriving academically? private_marker 8.9 R24CS001"
    assert ask(client, auth, question)["kind"] == "fallback"
    assert captured == [{"words": ["students", "thriving", "academically"]}]
    assert not gemini_configured()


def test_private_questions_stay_local(auth, client, monkeypatch):
    from app.services import general_chat, grounded_generation
    from app.services.assistant_privacy import private_prompt

    def fail(*args, **kwargs):
        pytest.fail("Unexpected external call")

    monkeypatch.setattr(general_chat, "general_chat_configured", lambda: True)
    monkeypatch.setattr(general_chat, "reply", fail)
    monkeypatch.setattr(grounded_generation, "_request_gemini", fail)
    with SessionLocal() as db:
        user = db.query(User).filter_by(email=REVA["student"]).one()
        assert private_prompt(db, user, f"Write a poem for {user.full_name}")
        assert private_prompt(db, user, "Check R24CS001")
    for question in ["Who is the topper?", "Who has the lowest attendance?", "Top 5 students"]:
        assert ask(client, auth, question, "student")["kind"] == "fallback"


def test_comparison_and_ambiguity(client, auth):
    from app.models import Subject

    with SessionLocal() as db:
        admin = db.query(User).filter_by(email=REVA["admin"]).one()
        codes = [
            row.code
            for row in db.query(Subject).filter_by(university_id=admin.university_id).order_by(Subject.id).limit(2)
        ]
    result = ask(client, auth, f"Compare marks in {codes[0]} and {codes[1]}")
    comparison = result["analytics"]["comparison"]
    assert {r["code"] for r in comparison} == set(codes)
    assert all(r["value"] is not None for r in comparison)
    assert "analytics" not in ask(client, auth, "Who is the best?")
    result = ask(client, auth, "Top 5 students by IA 1")
    assert "IA 1" in result["answer"]
    assert result["analytics"]["items"][0]["name"] in result["answer"]


def test_subject_to_trend_and_denied_followup(client, auth, monkeypatch):
    from app.services import general_chat
    from app.services.ai_assistant_service import AIAssistantService

    history = ["Who scored the highest marks in CS502?", "What about CSE?"]
    reply = ask(client, auth, "Who improved the most?", history=history)
    assert reply["analytics"]["metric"] == "improved" and "CSE" in reply["answer"]
    assert "CS502" not in reply["answer"]
    captured = []
    monkeypatch.setattr(general_chat, "general_chat_configured", lambda: True)
    monkeypatch.setattr(general_chat, "reply", lambda q, h, **kw: captured.append(h) or "Answer")
    prior = ["Who is the topper?", "What about CSE?"]
    denied = ask(client, auth, "Show me the top 10", "student", prior)
    assert "only access" in denied["answer"]
    ask(client, auth, "Explain photosynthesis briefly.", "student", prior)
    assert captured == [[]]

    def fail(*args, **kwargs):
        pytest.fail("Denied follow-ups must stay local")

    monkeypatch.setattr(AIAssistantService, "answer_documents", fail)
    assert "only access" in ask(client, auth, "What about CSE?", "student", prior[:1])["answer"]
