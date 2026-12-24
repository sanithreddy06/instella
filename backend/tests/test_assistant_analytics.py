from datetime import timedelta
from types import SimpleNamespace as NS

import pytest
from conftest import REVA
from fastapi import HTTPException

from app.core.clock import utcnow
from app.core.database import SessionLocal
from app.models.platform import University
from app.services import assistant_analytics
from app.services.ai_assistant_service import AIAssistantService
from app.services.assistant_analytics import METHOD, classify, score_student
from app.services.grounded_generation import GroundedAnswer


def record(**kwargs):
    return NS(updated_at=utcnow(), **kwargs)


def synthetic_student(**overrides):
    now = utcnow()
    term = NS(semester_number=3)
    student = dict(id=1, user=NS(full_name='Synthetic Student'), usn='SYN001', roll_number='SYN001',
                   status='Active', department_id=1, current_semester=3, cgpa=7.5, updated_at=now,
                   attendance_records=[record(semester=term, total_classes=40, attended_classes=20,
                                              attendance_percentage=50, subject_id=1, subject=NS(name='Synthetic Course'))],
                   semester_records=[record(semester_number=1, sgpa=8.0, backlogs_count=0),
                                     record(semester_number=2, sgpa=7.0, backlogs_count=1)],
                   assessments=[], subject_results=[])
    return NS(**(student | overrides))


def attendance_rule():
    return NS(code='SYN_ATT', is_active=True, indicator_type='attendance_percentage', severity='HIGH',
              threshold_value=75, operator='<', conditions_config=None)


def test_priority_contributions_and_missing_data_are_explicit():
    student = synthetic_student()
    rule = attendance_rule()
    alert = record(rule=NS(indicator_type='attendance_percentage', name='Synthetic Attendance'),
                   severity='HIGH', suggested_action='Agree an attendance plan.')
    cases = [record(created_at=utcnow() - timedelta(days=20))]
    result = score_student(student, [rule], [alert], cases, utcnow())
    assert result['indicators']['attendance'] == 50
    assert result['indicators']['sgpa_change'] == -1
    assert result['score'] == 5  # 1 + attendance channel 2 + case 1 + age 1; alert does not duplicate channel
    assert result['recommendation'] == alert.suggested_action
    assert result['score'] == min(10, 1 + sum(row['points'] for row in result['contributions']))
    assert result == score_student(student, [rule], [alert], cases, utcnow())
    incomplete = synthetic_student(cgpa=0, attendance_records=[], semester_records=[])
    sparse = score_student(incomplete, [rule], [], [], utcnow())
    assert sparse['score'] is None and sparse['category'] == 'insufficient'
    assert sparse['indicators']['attendance'] is None and sparse['indicators']['backlogs'] is None


def test_conflicting_indicators_do_not_cancel_critical_evidence():
    critical = record(rule=NS(indicator_type='backlog_count', name='Synthetic Backlog'), severity='CRITICAL', suggested_action=None)
    healthy = synthetic_student(attendance_records=[record(semester=NS(semester_number=3), total_classes=40,
                              attended_classes=40, attendance_percentage=100, subject_id=1, subject=NS(name='Course'))])
    result = score_student(healthy, [], [critical], [], utcnow())
    assert result['score'] == 8 and result['category'] == 'urgent'
    assert result['indicators']['attendance'] == 100
    assert any(row['factor'] == 'critical_review_floor' for row in result['contributions'])


@pytest.mark.parametrize('question,operation', [
    ('Who needs more attention?', 'priority'), ('Rank my mentees by urgency.', 'priority'),
    ('Which students have poor attendance?', 'attendance'), ('Who has a declining CGPA?', 'declining'),
    ('Which students have multiple unresolved alerts?', 'alerts'), ('Who is at risk academically?', 'risk'),
    ('Compare students based on attendance and academic performance.', 'compare'),
    ('Which students should I contact first?', 'priority'), ('Show students whose performance has improved.', 'improved'),
    ('Summarise the major problems in my department.', 'department'),
])
def test_reusable_intents(question, operation):
    assert classify(question)['operation'] == operation
    assert classify('What is the attendance policy?') is None
    assert classify('Compare attendance policies and regulations') is None


def test_live_queries_do_not_use_rag_and_are_scoped(client, auth, monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail('Live analytics must not retrieve institutional documents')
    monkeypatch.setattr(AIAssistantService, 'answer_documents', fail)
    evaluated = []
    original = assistant_analytics.score_student
    def track(student, *args):
        evaluated.append(student.id)
        return original(student, *args)
    monkeypatch.setattr(assistant_analytics, 'score_student', track)
    for role in ('mentor', 'faculty', 'admin', 'student'):
        headers = auth(REVA[role])
        visible = {row['id'] for row in client.get('/api/v1/students/?limit=1000', headers=headers).json()}
        evaluated.clear()
        response = client.post('/api/v1/assistant/ask', headers=headers, json={'question': 'Rank students by urgency'})
        assert response.status_code == 200, response.text
        data = response.json()
        assert data['kind'] == 'data' and data['sources'] == []
        analysis = data['analytics']
        assert analysis['methodology'] == METHOD
        assert set(evaluated) <= visible  # authorization is enforced before any scoring
        assert {row['student_id'] for row in analysis['items']} <= visible
        assert analysis['generated_at']
        scores = [row['score'] for row in analysis['items'] if row['score'] is not None]
        assert scores == sorted(scores, reverse=True) and all(1 <= score <= 10 for score in scores)
    for email in (REVA['placement'], 'superadmin@acedra.example'):
        result = client.post('/api/v1/assistant/ask', headers=auth(email), json={'question': 'Who needs more attention?'})
        assert result.status_code == 200 and result.json()['analytics']['items'] == []


def test_mixed_queries_project_public_topics_without_student_records(client, auth, monkeypatch):
    captured = []
    def policy(db, user, question, **kwargs):
        captured.append(question)
        return GroundedAnswer()
    monkeypatch.setattr(AIAssistantService, 'answer_documents', policy)
    response = client.post('/api/v1/assistant/ask', headers=auth(REVA['mentor']), json={
        'question': 'Compare students Aarav Sharma and their attendance with the attendance policy; private marker 12345',
    })
    assert response.status_code == 200
    assert response.json()['analytics']['items']
    assert captured == ['university attendance policy']
    assert 'No authorized policy evidence' in response.json()['answer']
    assert 'Not found: I could not verify' not in response.json()['answer']


def test_cross_tenant_scope_empty_and_disabled_modules(client, auth):
    headers = auth('admin@northfield.example')
    allowed = {row['id'] for row in client.get('/api/v1/students/?limit=1000', headers=headers).json()}
    result = client.post('/api/v1/assistant/ask', headers=headers, json={'question': 'Compare students and rank urgency'}).json()
    assert {row['student_id'] for row in result['analytics']['items']} <= allowed
    with SessionLocal.begin() as db:
        tenant = db.query(University).filter_by(slug='northfield').one()
        tid, modules = tenant.id, list(tenant.enabled_modules)
        tenant.enabled_modules = [module for module in modules if module != 'student_intelligence']
    try:
        disabled = client.post('/api/v1/assistant/ask', headers=headers, json={'question': 'Who needs attention?'})
        assert disabled.status_code == 200
        assert not disabled.json()['analytics']['items'] and 'disabled' in disabled.json()['answer']
    finally:
        with SessionLocal.begin() as db:
            db.get(University, tid).enabled_modules = modules


def test_improvement_and_nonadjacent_terms():
    student = synthetic_student(semester_records=[record(semester_number=1, sgpa=7, backlogs_count=0),
                                                record(semester_number=2, sgpa=8, backlogs_count=0)])
    assert score_student(student, [], [], [], utcnow())['indicators']['sgpa_change'] == 1
    student.semester_records[-1].semester_number = 3
    assert score_student(student, [], [], [], utcnow())['indicators']['sgpa_change'] is None


def test_shared_priorities_endpoint_and_no_database_writes(client, auth):
    from sqlalchemy import event

    from app.core.database import engine
    writes = []
    def record_write(connection, cursor, statement, parameters, context, executemany):
        if statement.lstrip().split(maxsplit=1)[0].upper() in {'INSERT', 'UPDATE', 'DELETE', 'REPLACE'}:
            writes.append(statement)
    headers = auth(REVA['mentor'])
    event.listen(engine, 'before_cursor_execute', record_write)
    try:
        asked = client.post('/api/v1/assistant/ask', headers=headers, json={'question': 'Rank my mentees by urgency'}).json()
        priorities = client.get('/api/v1/assistant/priorities', headers=headers)
        assert priorities.status_code == 200
        assert priorities.json()['analytics']['items'] == asked['analytics']['items']
        assert not writes
    finally:
        event.remove(engine, 'before_cursor_execute', record_write)


def test_empty_cohort_and_missing_scope_are_explicit(client, auth):
    from app.models.user import User
    from app.services.assistant_analytics import AssistantAnalytics
    with SessionLocal() as db:
        user = db.query(User).filter_by(email=REVA['mentor']).one()
        with pytest.raises(HTTPException) as error:
            AssistantAnalytics(db, user).answer('rank students', {'operation': 'priority', 'mixed': False})
        assert error.value.status_code == 403
        from app.core.tenancy import TenantScope, set_session_scope
        set_session_scope(db, TenantScope(tenant_id=user.university_id, user_id=user.id, role=user.role, student_ids=set()))
        empty = AssistantAnalytics(db, user).answer('rank students', {'operation': 'priority', 'mixed': False})
        assert empty['items'] == [] and empty['reviewed_count'] == 0
    headers = auth(REVA['mentor'])
    result = client.post('/api/v1/assistant/ask', headers=headers, json={'question': 'Which students have attendance below -1?'}).json()
    assert result['kind'] == 'data'
    assert any('not applied' in message for message in result['analytics']['limitations'])


def test_placement_role_does_not_reveal_private_alert_counts(client, auth, monkeypatch):
    from app.services.kamppro_assistant import InstellaAssistant
    def fail(*args):
        pytest.fail('Placement requests must not aggregate private risk or intervention records')
    monkeypatch.setattr(InstellaAssistant, 'alert_stats', fail)
    monkeypatch.setattr(InstellaAssistant, 'case_stats', fail)
    for question in ('Show open risk alerts', 'How many interventions are unresolved?', 'How many open cases?'):
        result = client.post('/api/v1/assistant/ask', headers=auth(REVA['placement']), json={'question': question})
        assert result.status_code == 200
        assert 'restricted' in result.json()['answer']


def test_institutional_threshold_changes_are_used_without_retraining():
    student = synthetic_student(attendance_records=[record(semester=NS(semester_number=3), total_classes=40,
                              attended_classes=32, attendance_percentage=80, subject_id=1, subject=NS(name='Course'))])
    rule = attendance_rule()
    assert score_student(student, [rule], [], [], utcnow())['contributions'] == []
    rule.threshold_value = 85
    result = score_student(student, [rule], [], [], utcnow())
    assert result['score'] == 3
    assert any('85' in evidence['detail'] for evidence in result['evidence'])


def test_live_filtered_results_never_fall_back_to_documents(client, auth, monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail('Filtered live results, including empty results, must remain local')
    monkeypatch.setattr(AIAssistantService, 'answer_documents', fail)
    headers = auth(REVA['mentor'])
    for question, indicator, predicate in (
        ('Show students whose performance has improved', 'sgpa_change', lambda value: value > 0),
        ('Who has a declining CGPA?', 'sgpa_change', lambda value: value < 0),
        ('Which students have multiple unresolved alerts?', 'open_alerts', lambda value: value >= 2),
    ):
        result = client.post('/api/v1/assistant/ask', headers=headers, json={'question': question})
        assert result.status_code == 200
        assert all(predicate(row['indicators'][indicator]) for row in result.json()['analytics']['items'])


def test_placement_comparisons_request_a_common_role_without_document_fallback(client, auth, monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail('A role-selection clarification must not invoke document retrieval')
    monkeypatch.setattr(AIAssistantService, 'answer_documents', fail)
    response = client.post('/api/v1/assistant/ask', headers=auth(REVA['placement']), json={'question': 'Rank placement applicants by readiness'})
    assert response.status_code == 200
    assert response.json()['analytics']['operation'] == 'placement'
    assert 'shared target' in response.json()['answer']
    assert response.json()['analytics']['items'] == []
