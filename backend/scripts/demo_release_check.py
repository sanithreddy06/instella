"""Repeatable offline check of the local synthetic demo, without changing its database.

Run from the repository root: backend/.venv/bin/python backend/scripts/demo_release_check.py
Optionally supply a different seeded SQLite file as the first argument.
This supplements, not replaces, the pytest suite and browser testing.
"""
import collections
import logging
import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / ".run/instella-demo.sqlite"
if not SOURCE.is_file():
    raise SystemExit(f"Demo database not found: {SOURCE}")
os.chdir(ROOT / "backend")
sys.path.insert(0, str(ROOT / "backend"))

ROLES = ("student", "mentor", "faculty", "admin", "placement_officer", "platform_admin")


def check():
    with tempfile.TemporaryDirectory(prefix="instella-release-check-") as directory:
        target = Path(directory) / "demo.sqlite"
        with sqlite3.connect(f"file:{SOURCE}?mode=ro", uri=True) as source, sqlite3.connect(target) as dest:
            source.backup(dest)
        os.environ.update(DATABASE_URL=f"sqlite:///{target}", ENVIRONMENT="development",
                          LLM_PROVIDER="none", GEMINI_GENERAL_CHAT_ENABLED="false", EMBEDDING_PROVIDER="lexical", EMAIL_PROVIDER="log",
                          INSTELLA_DEMO_LOGIN="true", LEGAL_ACCEPTANCE_ENFORCED="false")
        import httpx
        from fastapi.testclient import TestClient

        from app.main import app

        logging.disable(logging.CRITICAL)
        # Simulate unavailable third-party services; no private data or test information leaves this process.
        with patch("httpx.get", side_effect=httpx.ConnectError("offline smoke check")), TestClient(
            app, base_url="http://localhost", client=("127.0.0.1", 12345), raise_server_exceptions=False,
        ) as client:
            logging.disable(logging.CRITICAL)
            checks = []
            headers = {}

            def call(method, path, role=None, expected=(200,), **kwargs):
                response = client.request(method, "/api/v1" + path, headers=headers.get(role), **kwargs)
                if response.status_code not in expected:
                    raise AssertionError(f"{role}: {method} {path}: {response.status_code}, expected {expected}: {response.text[:350]}")
                checks.append((method, path, role))
                return response

            for role in ROLES:
                token = call("POST", "/auth/demo", json={"role": role}).json()["access_token"]
                headers[role] = {"Authorization": "Bearer " + token}
            print("PASS: six demo roles sign in")
            paths = [p for p, ops in app.openapi()["paths"].items()
                     if "get" in ops and "{" not in p and p.startswith("/api/v1/")
                     and not any(x.get("required", False) for x in ops["get"].get("parameters", []))]
            aggregate = collections.Counter()
            for role in ROLES:
                counts = collections.Counter()
                for path in paths:
                    r = client.get(path, headers=headers[role])
                    counts[r.status_code] += 1
                    assert r.status_code < 500, f"{role}: GET {path}: {r.status_code}"
                aggregate.update(counts)
                print(f"GET {role}: {dict(sorted(counts.items()))}")
            print(f"PASS: {len(paths)*len(ROLES)} static GET probes, no HTTP 5xx; {dict(sorted(aggregate.items()))}")

            # Assert success for the expected primary workflows, rather than treating every 403/404 as success.
            required = {
                "student": ["/dashboards/student", "/students/", "/career/options", "/career/skills",
                            "/career/coach", "/career/coach/roadmap", "/recommendations/", "/wellbeing/exercises",
                            "/assistant/attendance-plan"],
                "mentor": ["/dashboards/mentor", "/students/", "/risk/alerts", "/interventions", "/assistant/priorities"],
                "faculty": ["/dashboards/faculty", "/academics/attendance/assignments", "/students/", "/risk/alerts"],
                "admin": ["/dashboards/admin", "/students/", "/tenant/profile", "/risk/rules", "/ai/documents", "/reports"],
                "placement_officer": ["/dashboards/placement", "/placement/roles", "/placement/opportunities", "/placement/applications"],
                "platform_admin": ["/platform/overview", "/platform/universities", "/platform/onboarding", "/platform/employees"],
            }
            for role, endpoints in required.items():
                for endpoint in endpoints:
                    call("GET", endpoint, role)
                status = call("GET", "/assistant/status", role).json()
                assert status["mode"] == "local"
                for q in call("GET", "/assistant/suggestions", role).json():
                    result = call("POST", "/assistant/ask", role, json={"question": q}).json()
                    assert result["answer"] and result["kind"] != "fallback", (role, q, result["kind"])
            print("PASS: main dashboards, module reads, and suggested assistant prompts")

            def ask(role, question, history=None):
                return call("POST", "/assistant/ask", role, json={"question": question, "history": history or []}).json()

            own = call("GET", "/students/", "student").json()
            assert len(own) == 1
            sid = own[0]["id"]
            students = call("GET", "/students/?limit=250", "admin").json()
            mentees = call("GET", "/students/?limit=250", "mentor").json()
            mentor_ids = {s["id"] for s in mentees}
            other = next(s for s in students if s["id"] != sid)
            restricted = next(s for s in students if s["id"] not in mentor_ids)
            assert ask("student", "I have low attendance")["kind"] == "data"
            assert "assessment" in ask("student", "What are my marks?")["answer"].lower()
            assert "sgpa" in ask("student", "What is my SGPA?")["answer"].lower()
            assert ask("student", "What can you do?")["kind"] == "guide"
            weather = ask("student", "What is the weather in Hyderabad?")
            assert weather["kind"] == "fallback" and not weather["sources"] and "live weather" in weather["answer"]
            unrelated = ask("student", "Who won the intergalactic zephyrball championship?")
            assert unrelated["kind"] == "fallback" and not unrelated["sources"] and "don’t browse the web" in unrelated["answer"]
            assert ask("student", "Thank you!")["kind"] == "greeting"
            assert "Instella Assistant" in ask("student", "Who are you?")["answer"]
            identity = ask("student", "Who am I?")
            assert identity["kind"] == "data" and own[0]["full_name"].split()[0] in identity["answer"]
            assert "avoid inventing" in ask("student", "Try to guess, I don't mind hearing wrong answers from you")["answer"]
            assert "predefined" in ask("student", "Is it a automatic answer you're just trying to paste every time I ask irrelevant questions?")["answer"]
            for question in ("Whose attendance is highest in my class?", "What is the average attendance in my class?",
                             "Compare my marks with my classmates", "What are my friend's grades?"):
                peer = ask("student", question)
                assert peer["kind"] == "fallback" and "only access your own academic records" in peer["answer"]
                assert not peer.get("analytics") and not peer["sources"] and "Open alerts:" not in peer["answer"]
            for question in ("How many subjects do I have, list them", "Why can't you list my subjects?"):
                subject_list = ask("student", question)
                assert subject_list["kind"] == "data" and "**5 subjects**" in subject_list["answer"]
                for code in ("CS501", "CS502", "CS503", "CS504", "CS505"):
                    assert code in subject_list["answer"]
            followup_subjects = ask("student", "List them", [{"role": "user", "content": "How many subjects do I have?"}])
            assert followup_subjects["kind"] == "data" and "**5 subjects**" in followup_subjects["answer"]
            own_subject = ask("student", "What is my attendance in Operating Systems?")
            assert (
                own_subject["kind"] == "data"
                and "Operating Systems" in own_subject["answer"]
                and "CS502" in own_subject["answer"]
                and "CS501" not in own_subject["answer"]
            )
            # Exercise semantic paraphrases and referential follow-ups, not only exact prompt wording.
            weak_questions = ("Which is the subject I am struggling with?", "Which course is my weakest?",
                              "Which subject should I focus on?", "Where am I underperforming in my subjects?")
            # Attendance changes when demo sessions are recorded. Check against the isolated snapshot.
            with sqlite3.connect(target) as snapshot:
                lowest, highest = snapshot.execute("""
                    SELECT min(100.0*a.attended_classes/a.total_classes), max(100.0*a.attended_classes/a.total_classes)
                    FROM subject_attendance a JOIN semesters t ON t.id=a.semester_id
                    JOIN students s ON s.id=a.student_id
                    WHERE a.student_id=? AND t.semester_number=s.current_semester AND a.total_classes>0
                """, (sid,)).fetchone()
            for wording in weak_questions:
                weak = ask("student", wording)
                assert weak["kind"] == "data" and not weak["sources"], weak
                assert "Advanced Data Structures & Algorithms" in weak["answer"] and "67.5%" in weak["answer"], weak
                assert "Computer Networks" in weak["answer"] and f"{lowest:.1f}%" in weak["answer"], weak
            for follow in ("Which one am I struggling with?", "Why is that?", "What should I focus on?"):
                follow_answer = ask("student", follow, [{"role": "user", "content": weak_questions[0]}])
                assert follow_answer["kind"] == "data" and not follow_answer["sources"] and "67.5%" in follow_answer["answer"], follow_answer
            weakest_marks = ask("student", "Which subject has my lowest marks?")
            assert weakest_marks["kind"] == "data" and "67.5%" in weakest_marks["answer"] and "CS501" in weakest_marks["answer"]
            strongest_attendance = ask("student", "Which subject has the highest attendance?")
            assert (
                strongest_attendance["kind"] == "data"
                and "Highest attendance" in strongest_attendance["answer"]
                and f"{highest:.1f}%" in strongest_attendance["answer"]
            )
            assert not ask("student", "Which one am I struggling with?")["sources"]
            class_question = "How many in my class including me have low attendance?"
            cohort = ask("student", class_question)
            assert cohort["kind"] == "data" and "**5 of 16 students" in cohort["answer"] and "anonymous" in cohort["answer"]
            assert not cohort["sources"] and not cohort.get("analytics") and other["full_name"] not in cohort["answer"]
            arbitrary_cutoff = ask("student", "How many in my class have attendance below 90%?")
            assert arbitrary_cutoff["kind"] == "fallback" and "not arbitrary cutoffs" in arbitrary_cutoff["answer"]
            from app.core.config import settings
            with patch.object(settings, "INSTELLA_DEMO_LOGIN", False):
                disabled_aggregate = ask("student", class_question)
                assert disabled_aggregate["kind"] == "fallback" and "not available" in disabled_aggregate["answer"]
            assert len(call("GET", "/students/", "student").json()) == 1
            assert ask("student", "What is the attendance policy?")["sources"]
            # Scheduling questions must use published dates, never scores or inferred exam dates.
            schedule_rows = call("GET", "/academics/schedule", "student").json()
            assert len(schedule_rows) == 10 and all(event["is_demo"] for event in schedule_rows)
            for wording in ("When are my exams?", "When do I have IA?", "When is my assessment?", "Show my exam timetable"):
                scheduled = ask("student", wording)
                assert (
                    scheduled["kind"] == "data"
                    and "published schedule" in scheduled["answer"]
                    and "Synthetic demo timetable" in scheduled["answer"]
                ), scheduled
                assert not scheduled["sources"] and "assessment average" not in scheduled["answer"]
            ia_follow = ask("student", "Internal Assessment?", [{"role": "user", "content": "When do I have IA?"}])
            assert "Internal Assessment 3" in ia_follow["answer"] and "Semester End Examination" not in ia_follow["answer"]
            past_ia = ask("student", "When did I have IA 2?")
            assert "Completed assessment record dates" in past_ia["answer"] and "Internal Assessment 2" in past_ia["answer"]
            event = schedule_rows[0]
            body = {
                "semester_id": event["semester_id"],
                "subject_id": event["subject_id"],
                "section": "Z",
                "kind": "PRACTICAL",
                "title": "Synthetic schedule scope test",
                "scheduled_date": event["scheduled_date"],
            }
            call("POST", "/academics/schedule", "student", expected=(403,), json=body)
            hidden_event = call("POST", "/academics/schedule", "admin", expected=(201,), json=body).json()
            assert not any(r["id"] == hidden_event["id"] for r in call("GET", "/academics/schedule", "student").json())
            call("DELETE", f"/academics/schedule/{hidden_event['id']}", "student", expected=(403,))
            call("DELETE", f"/academics/schedule/{hidden_event['id']}", "admin", expected=(204,))
            body["section"] = event["section"]
            new_event = call("POST", "/academics/schedule", "admin", expected=(201,), json=body).json()
            assert "Synthetic schedule scope test" in ask("student", "When is my practical exam?")["answer"]
            call("POST", "/academics/schedule", "admin", expected=(409,), json=body)
            call("DELETE", f"/academics/schedule/{new_event['id']}", "admin", expected=(204,))
            no_practical = ask("student", "When is my practical exam?")
            assert "No upcoming practical exam dates" in no_practical["answer"] and "Synthetic schedule scope test" not in no_practical["answer"]
            target_answer = ask("student", "Is it possible to increase my attendance by the end of this semester to 90%?")
            assert (
                target_answer["kind"] == "data"
                and "90%" in target_answer["answer"]
                and "illustration only" in target_answer["answer"]
                and "classes attended consecutively" in target_answer["answer"]
            )
            calendar_answer = ask("student", "How many more days are there to end this semester, or how many more hours of classes are left?")
            assert (
                calendar_answer["kind"] == "data"
                and "calendar days" in calendar_answer["answer"].lower()
                and "future class timetable" in calendar_answer["answer"]
            )
            brief = ask("student", "Create my attendance recovery brief using university policy")
            assert "Recovery calculation" in brief["answer"] and "University policy evidence" in brief["answer"]
            assert brief["sources"]
            for source in brief["sources"]:
                chunk = call("GET", f"/ai/documents/{source['document_id']}/chunks/{source['chunk_id']}", "student",
                             params={"index_version": source["index_version"], "document_version": source["document_version"]}).json()
                assert chunk["content"]
            # Real upload/retrieval test: the answer must change only after an unseen document is indexed.
            novel_question = "What is the prismorchard lab permit deadline?"
            novel_fact = "The prismorchard lab permit deadline is 13 days."
            assert "13 days" not in ask("student", novel_question)["answer"]
            doc = call("POST", "/ai/documents/text", "admin",
                       json={"title": "Synthetic retrieval proof", "content_raw": novel_fact, "access_permission": "PUBLIC"}).json()
            result = ask("student", novel_question)
            assert novel_fact in result["answer"] and result["kind"] == "documents"
            citation = next(source for source in result["sources"] if source["document_id"] == doc["id"])
            call("GET", f"/ai/documents/{doc['id']}/chunks/{citation['chunk_id']}", "student",
                 params={"index_version": citation["index_version"], "document_version": citation["document_version"]})
            # Exercise the real generation integration with a controlled response (no live provider call).
            import json

            from app.core.config import settings
            from app.services.grounded_generation import ProviderOutput
            with (patch.object(settings, "LLM_PROVIDER", "gemini"), patch.object(settings, "GEMINI_MODEL", "gemini-test"),
                  patch.object(settings, "GEMINI_API_KEY", "mock-only"), patch.object(settings, "GEMINI_ALLOW_EGRESS", True),
                  patch.object(settings, "GEMINI_APPROVED_DOCUMENTS", [f"1:{doc['id']}:{citation['document_version']}"])):
                def valid_model(question, evidence):
                    assert question == novel_question
                    ref = next(key for key, value in evidence.items() if novel_fact in value)
                    return ProviderOutput(json.dumps({"status": "supported", "claims": [{"answer": novel_fact, "evidence_ids": [ref]}]}), 1)
                with patch("app.services.grounded_generation._request_gemini", side_effect=valid_model):
                    model = ask("student", novel_question)
                    assert model["kind"] == "ai" and novel_fact in model["answer"] and model["sources"]
                    weather = ask("student", "What is the weather in Hyderabad?")
                    assert weather["kind"] == "fallback" and "live weather" in weather["answer"] and not weather["sources"]
                # The general LLM uses only eligible user text, never local data or assistant history.
                from app.services import general_chat, student_intent
                with patch.object(settings, "GEMINI_GENERAL_CHAT_ENABLED", True):
                    with patch.object(student_intent, "model_choice", return_value="subject_performance") as route:
                        routed = ask("student", "What is holding me back in my academics?")
                        assert routed["kind"] == "data" and "67.5%" in routed["answer"] and not routed["sources"]
                        assert route.called
                    with patch.object(general_chat, "reply", return_value="The femur is the longest and largest bone.") as general:
                        general_answer = ask("student", "Which is the biggest bone in human body?", [
                            {"role": "user", "content": "What are my marks?"},
                            {"role": "assistant", "content": "Private record marker"},
                            {"role": "user", "content": "Explain anatomy"},
                        ])
                        assert general_answer["kind"] == "ai" and "femur" in general_answer["answer"]
                        assert general.call_args.args[1] == [{"role": "user", "content": "Explain anatomy"}]
                        general.reset_mock()
                        assert ask("student", "What is my attendance?")["kind"] == "data"
                        assert not general.called
                    # Exercise actual request formatting with a mock HTTP transport, not just a mocked reply.
                    real_client = httpx.Client
                    def respond(request):
                        payload = json.loads(request.content)
                        assert request.url.host == "generativelanguage.googleapis.com"
                        assert [turn["parts"][0]["text"] for turn in payload["contents"]] == ["Explain anatomy", "Which is the biggest bone in human body?"]
                        assert "tools" not in payload
                        return httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "The femur."}]}}]})
                    with patch.object(general_chat.httpx, "Client", side_effect=lambda **kwargs: real_client(transport=httpx.MockTransport(respond), **kwargs)):
                        assert (
                            general_chat.reply(
                                "Which is the biggest bone in human body?",
                                [
                                    {"role": "user", "content": "Explain anatomy"},
                                    {"role": "assistant", "content": "Private record marker"},
                                    {"role": "user", "content": "What is my attendance?"},
                                ],
                            )
                            == "The femur."
                        )

                    def route_response(request):
                        body = json.loads(request.content)
                        words = json.loads(body["contents"][0]["parts"][0]["text"])
                        assert "Aarav" not in str(words) and "R24CS001" not in str(words) and "78.5" not in str(words) and "private-marker" not in str(words)
                        assert "academics" in words["utterance_words"] and "marks" in words["previous_user_topic_words"]
                        return httpx.Response(
                            200,
                            json={
                                "candidates": [
                                    {
                                        "finishReason": "STOP",
                                        "content": {"parts": [{"text": '{"tool":"subject_performance"}'}]},
                                    }
                                ]
                            },
                        )

                    with patch.object(
                        student_intent.httpx,
                        "Client",
                        side_effect=lambda **kwargs: real_client(
                            transport=httpx.MockTransport(route_response), **kwargs
                        ),
                    ):
                        assert (
                            student_intent.model_choice(
                                "What is holding Aarav Sharma R24CS001 back in my academics?",
                                "My marks 78.5% private-marker",
                            )
                            == "subject_performance"
                        )
                with patch("app.services.grounded_generation._request_gemini", side_effect=httpx.ReadTimeout("offline mock")):
                    fallback = ask("student", novel_question)
                    assert fallback["kind"] == "documents" and novel_fact in fallback["answer"]
            call("DELETE", f"/ai/documents/{doc['id']}", "admin")
            assert novel_fact not in ask("student", novel_question)["answer"]
            restricted_fact = "The rubyquartz archive code is 73."
            restricted_question = "What is the rubyquartz archive code?"
            private_doc = call("POST", "/ai/documents/text", "admin",
                               json={"title": "Synthetic admin-only retrieval test", "content_raw": restricted_fact,
                                     "access_permission": "ADMIN_ONLY"}).json()
            private_answer = ask("admin", restricted_question)
            assert restricted_fact in private_answer["answer"]
            private_source = next(source for source in private_answer["sources"] if source["document_id"] == private_doc["id"])
            assert restricted_fact not in ask("student", restricted_question)["answer"]
            call("GET", f"/ai/documents/{private_doc['id']}/chunks/{private_source['chunk_id']}", "student",
                 expected=(403, 404), params={"index_version": private_source["index_version"],
                                             "document_version": private_source["document_version"]})
            call("DELETE", f"/ai/documents/{private_doc['id']}", "admin")
            with sqlite3.connect(target) as conn:
                cross_tenant_id = conn.execute("SELECT id FROM students WHERE university_id != 1 LIMIT 1").fetchone()[0]
            call("GET", f"/students/{cross_tenant_id}/analytics", "admin", expected=(403, 404))
            print("PASS: dynamic document upload, retrieval, citations, evidence-only model contract, safe fallback and deletion")
            comparison = ask("admin", f"Compare {own[0]['full_name']} and {other['full_name']}")
            assert {item["student_id"] for item in comparison["analytics"]["items"]} == {sid, other["id"]}
            followed = ask("admin", "What about his marks?", [{"role": "user", "content": f"Tell me about {own[0]['usn']}"}])
            assert "assessment" in followed["answer"].lower()
            assert {item["student_id"] for item in ask("mentor", "Rank my mentees by urgency")["analytics"]["items"]} <= mentor_ids
            call("GET", f"/students/{other['id']}/analytics", "student", expected=(403, 404))
            call("GET", f"/students/{restricted['id']}/analytics", "mentor", expected=(403, 404))
            call("GET", "/students/", "platform_admin", expected=(403, 404))
            call("GET", "/risk/alerts", "placement_officer", expected=(403, 404))
            assert "restricted" in ask("placement_officer", "How many open cases?")["answer"]
            assert not ask("platform_admin", "Rank students by urgency").get("analytics", {}).get("items")
            call("GET", "/assistant/status", expected=(401, 403))
            print("PASS: assistant accuracy, follow-up, citations and tested access boundaries")

            # Write workflows on disposable database only.
            csv = "usn,name,email,department_code,semester,cgpa\nSMOKE-2026,Smoke Student,smoke@reva.example,CSE,5,7.5\n".encode()
            uploaded = {"file": ("smoke.csv", csv, "text/csv")}
            preview = call("POST", "/imports/preview", "admin", files=uploaded, data={"import_type": "students"}).json()
            assert preview["valid_rows_count"] == 1
            imported = call("POST", "/imports/execute", "admin", expected=(201,), files=uploaded, data={"import_type": "students"}).json()
            assert imported["successful_rows"] == 1
            call("GET", f"/students/{sid}/analytics", "student")
            call("POST", "/risk/evaluate", "admin", json={"student_ids": [sid]})
            call("POST", f"/recommendations/generate/{sid}", "admin")
            call("GET", "/recommendations/", "student")
            role = call("GET", "/placement/roles", "student").json()[0]
            readiness = call("GET", f"/placement/readiness/{sid}", "student", params={"role": role["code"]}).json()
            assert "readiness_score" in readiness
            call("PUT", "/career/goals", "student", json={"role_ids": [role["id"]]})
            call("GET", "/career/coach/roadmap", "student", params={"role_id": role["id"]})
            intervention = call("POST", "/interventions", "mentor", expected=(201,),
                                json={"student_id": mentees[0]["id"], "title": "Release smoke check", "priority": "MEDIUM"}).json()
            case_id = intervention["id"]
            call("POST", f"/interventions/{case_id}/notes", "mentor", expected=(201,), json={"note_text": "Smoke check note."})
            call("GET", f"/interventions/{case_id}", "mentor")
            assignment_data = call("GET", "/academics/attendance/assignments", "faculty").json()
            for assignment in assignment_data["assignments"]:
                aid = assignment["id"]
                date = assignment_data["today"]
                register = call("GET", f"/academics/attendance/{aid}", "faculty", params={"class_date": date, "slot": "SMOKE"}).json()
                if not register["editable"] or not register["students"]:
                    continue
                marks = [{"student_id": s["id"], "status": "PRESENT"} for s in register["students"]]
                body = {"class_date": date, "slot": "SMOKE", "version": register["version"], "marks": marks}
                call("PUT", f"/academics/attendance/{aid}", "faculty", json=body)
                updated = call("GET", f"/academics/attendance/{aid}", "faculty", params={"class_date": date, "slot": "SMOKE"}).json()
                assert updated["version"] == register["version"] + 1
                # An unchanged replay is idempotent; a different stale submission must fail.
                call("PUT", f"/academics/attendance/{aid}", "faculty", json=body)
                body["marks"][0]["status"] = "ABSENT"
                body["reason"] = "Smoke stale correction"
                call("PUT", f"/academics/attendance/{aid}", "faculty", json=body, expected=(409,))
                break
            else:
                raise AssertionError("No editable attendance assignment in the demo; check academic term dates.")
            for mode, prompt in (("PUBLIC_MODE_A", "What is the minimum attendance policy?"),
                                 ("PERSONAL_MODE_B", "What is my attendance?")):
                conv = call("POST", "/ai/conversations", "student", json={"mode": mode, "title": "Release smoke check"}).json()
                response = call("POST", f"/ai/conversations/{conv['id']}/messages", "student", json={"content": prompt}).json()
                assert response["content"]
                call("GET", f"/ai/conversations/{conv['id']}", "mentor", expected=(403, 404))
                call("DELETE", f"/ai/conversations/{conv['id']}", "student")
            print(
                "PASS: CSV import, risk evaluation, recommendation generation, placement/career, mentor "
                "case/notes, faculty attendance/stale write rejection and both stored assistant modes"
            )
            print(f"PASS: {len(checks)} explicit API status assertions, static probes reported separately.")
        from app.core.database import engine
        engine.dispose()


if __name__ == "__main__":
    check()
