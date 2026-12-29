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


@pytest.mark.parametrize("role", ["admin", "faculty", "mentor"])
@pytest.mark.parametrize("group", ["slow", "advanced", "slow learners and advanced"])
def test_complete_learner_lists(client, auth, group, role):
    result = ask(client, auth, f"List all {group} learners", role)["analytics"]
    with SessionLocal() as db:
        user = db.query(User).filter_by(email=REVA[role]).one()
        ids = accessible_student_ids(db, user)
        expected = {
            s.id for s in db.query(Student).filter_by(university_id=user.university_id, status="Active")
            if (ids is None or s.id in ids) and s.cgpa
            and (("slow" in group and 0 < s.cgpa < 6) or ("advanced" in group and 8.5 <= s.cgpa <= 10))
        }
    assert {r["student_id"] for r in result["items"]} == expected


def test_learner_cutoffs():
    students = [NS(id=i, cgpa=v, current_semester=2, user=NS(full_name=str(i)))
                for i, v in enumerate([None, 0, 5.99, 6, 8.49, 8.5, 10, 11])]
    for group, expected in [("slow", [5.99]), ("advanced", [10, 8.5])]:
        spec = dict(metric="cgpa", low=False, learners=group, limit=1)
        assert [r["value"] for r in summarize(students, spec, [])["items"]] == expected


def test_student_cannot_list_learners(client, auth):
    assert not ask(client, auth, "List all advanced learners", "student").get("analytics")


BACKLOG_QUERY = "List all students having more than 5 backlogs"


def test_backlogs_strict_boundary_and_full_list():
    def student(i, counts):
        records = [NS(semester_number=n, backlogs_count=c) for n, c in enumerate(counts, 1)]
        return NS(id=i, user=NS(full_name=str(i)), semester_records=records)

    students = [student(0, []), student(1, [2, 3]), student(2, [3, 3]), student(3, [-1, 10])]
    students.extend(student(i, [i]) for i in range(7, 115))
    result = summarize(students, dict(metric="backlogs", low=False, limit=5, predicate=("backlogs", ">", 5)), [])
    assert [row["value"] for row in result["items"]] == list(range(114, 5, -1))


@pytest.mark.parametrize("role", ["admin", "faculty", "mentor"])
def test_backlog_scope(client, auth, role):
    for threshold in (5, 0):
        query = BACKLOG_QUERY.replace("5", str(threshold))
        result = ask(client, auth, query, role)["analytics"]
        assert result["metric"] == "backlogs"
        with SessionLocal() as db:
            user = db.query(User).filter_by(email=REVA[role]).one()
            ids = accessible_student_ids(db, user)
            expected = {
                s.id for s in db.query(Student).filter_by(university_id=user.university_id, status="Active")
                if (ids is None or s.id in ids) and sum(r.backlogs_count for r in s.semester_records) > threshold
            }
            assert {r["student_id"] for r in result["items"]} == expected


def test_backlog_access(client, auth):
    assert not ask(client, auth, BACKLOG_QUERY, "student").get("analytics")
    assert not ask(client, auth, "What about CSE?", "student", [BACKLOG_QUERY]).get("analytics")


@pytest.mark.parametrize("group", ["slow", "advanced"])
@pytest.mark.parametrize("role", ["admin", "faculty", "mentor", "student"])
def test_learning_students_synonym(client, auth, group, role):
    question = f"List all the {group} learning students"
    result = ask(client, auth, question, role)
    if role == "student":
        assert not result.get("analytics")
        assert "own academic records" in result["answer"]
    else:
        expected = ask(client, auth, f"List all {group} learners", role)
        assert result["analytics"]["metric"] == "cgpa"
        assert result["analytics"]["items"] == expected["analytics"]["items"]


GROUP_CASES = {
    "slow": ["Can you show my slow learners?", "List all the slow learning students", "Who are the low-performing students?"],
    "advanced": ["List advanced learners", "Which students learn quickly?", "Show me the high achieving students"],
    "backlogs": ["Who has more than five arrears?", "List students with 6+ backlogs", "Students having backlogs > 5"],
    "attendance": ["Who has attendance below 75%?", "Students with less than 75% attendence"],
}


@pytest.mark.parametrize("role", ["admin", "faculty", "mentor"])
def test_early_alert_filters_match_chat(client, auth, role):
    for group, questions in GROUP_CASES.items():
        response = client.get("/api/v1/assistant/student-groups", params={"group": group}, headers=auth(REVA[role]))
        assert response.status_code == 200
        expected = response.json()
        for question in questions:
            result = ask(client, auth, question, role)
            assert result.get("analytics"), question
            assert result["analytics"]["items"] == expected["items"], question


@pytest.mark.parametrize("email", [REVA["student"], REVA["placement"], "superadmin@acedra.example"])
def test_groups_restricted(client, auth, email):
    for group, questions in GROUP_CASES.items():
        headers = auth(email)
        assert client.get("/api/v1/assistant/student-groups", params={"group": group}, headers=headers).status_code == 403
        for question in questions:
            response = client.post("/api/v1/assistant/ask", headers=headers, json={"question": question})
            assert response.status_code == 200
            assert not response.json().get("analytics")
            assert "only access" in response.json()["answer"] or "unavailable" in response.json()["answer"]


@pytest.mark.parametrize("question,expected", [
    ("Who has at least five backlogs?", [6, 5]), ("Students with fewer than 5 arrears", [4, 0]),
    ("Students with exactly five backlogs", [5]), ("Who has 5 or more backlogs?", [6, 5]),
    ("Show students with no backlogs", [0]), ("students with more than five back logs", [6]),
])
def test_backlog_comparisons(question, expected):
    from app.services.academic_phrasing import condition, normalize
    students = [NS(id=i, user=NS(full_name=str(i)), semester_records=[NS(semester_number=1, backlogs_count=i)])
                for i in (0, 4, 5, 6)]
    pred = condition(normalize(question))
    spec = dict(metric="backlogs", low=pred[1].startswith("<"), predicate=pred)
    assert [r["value"] for r in summarize(students, spec, [])["items"]] == sorted(expected, reverse=not spec["low"])


@pytest.mark.parametrize("email", [*REVA.values(), "superadmin@acedra.example"])
def test_factorial_questions(client, auth, email):
    for question, answer in [("What is the factorial of 5?", "5! = 120"), ("0!", "0! = 1")]:
        result = client.post("/api/v1/assistant/ask", headers=auth(email), json={"question": question})
        assert result.json()["answer"] == answer


def test_group_followup(client, auth):
    result = ask(client, auth, "What about advanced?", history=["list slow learners"])
    assert result["analytics"]["items"] == ask(client, auth, "list advanced learners")["analytics"]["items"]
    result = ask(client, auth, "What about CSE?", history=["students with at least one arrear"])
    assert "CSE" in result["analytics"]["summary"]
    assert all(row["value"] >= 1 for row in result["analytics"]["items"])
