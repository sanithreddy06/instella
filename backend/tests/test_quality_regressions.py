from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from conftest import REVA

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.placement import PlacementOpportunity
from app.services import kamppro_assistant
from app.services.placement_service import PlacementService, effective_opportunity_status


def test_expired_opportunities_are_closed_and_cannot_be_applied_to(client, auth):
    student = auth(REVA['student'])
    sid = client.get('/api/v1/auth/me', headers=student).json()['student_id']
    with SessionLocal.begin() as db:
        original = db.query(PlacementOpportunity).first()
        row = PlacementOpportunity(
            university_id=original.university_id, company_name='Synthetic Deadline Fixture', title='Deadline Fixture',
            opportunity_type='JOB', application_deadline=datetime.now(timezone.utc).date() - timedelta(days=1),
            ctc_stipend='Synthetic stipend', status='OPEN', eligible_departments=['CSE'], eligible_semesters=[5], min_cgpa=0,
            min_attendance=0, max_backlogs=99, open_positions=1,
        )
        db.add(row)
        db.flush()
        oid = row.id
    admin = auth(REVA['placement'])
    listings = client.get('/api/v1/placement/opportunities', headers=admin).json()
    assert next(item for item in listings if item['id'] == oid)['status'] == 'CLOSED'
    active = client.get('/api/v1/placement/opportunities?status=OPEN', headers=admin).json()
    assert all(item['id'] != oid for item in active)
    closed = client.get('/api/v1/placement/opportunities?status=CLOSED', headers=admin).json()
    assert any(item['id'] == oid for item in closed)
    matches = client.get(f'/api/v1/placement/students/{sid}/matching-opportunities', headers=student).json()
    assert all(item['id'] != oid for item in matches)
    applied = client.post('/api/v1/placement/applications', headers=student, json={'opportunity_id': oid})
    assert applied.status_code == 400
    assert 'no longer accepting' in applied.json()['detail']


def test_deadline_includes_today_and_closed_status_is_preserved():
    today = datetime.now(timezone.utc).date()
    assert effective_opportunity_status(SimpleNamespace(status='OPEN', application_deadline=today)) == 'OPEN'
    assert effective_opportunity_status(SimpleNamespace(status='ARCHIVED', application_deadline=today)) == 'ARCHIVED'


def test_empty_opportunity_filter_does_not_seed_or_write(client, auth, monkeypatch):
    def fail(*args):
        pytest.fail('A read with no matches must never seed data')
    monkeypatch.setattr(PlacementService, 'seed_canonical_opportunities', fail)
    response = client.get('/api/v1/placement/opportunities?search=synthetic-no-match-fixture', headers=auth(REVA['placement']))
    assert response.status_code == 200 and response.json() == []


def test_mentor_prep_keeps_student_facts_local_with_provider_configured(client, auth, monkeypatch):
    monkeypatch.setattr(settings, 'LLM_PROVIDER', 'openai_compatible')
    monkeypatch.setattr(settings, 'LLM_API_KEY', 'synthetic-provider-placeholder')
    monkeypatch.setattr(settings, 'LLM_BASE_URL', 'https://provider.example/v1')
    def fail(*args, **kwargs):
        pytest.fail('Meeting preparation must not send student facts externally')
    monkeypatch.setattr(kamppro_assistant.httpx, 'post', fail)
    headers = auth(REVA['mentor'])
    sid = client.get('/api/v1/students/', headers=headers).json()[0]['id']
    response = client.post('/api/v1/assistant/prep', headers=headers, json={'student_id': sid})
    assert response.status_code == 200
    assert response.json()['kind'] == 'template'
