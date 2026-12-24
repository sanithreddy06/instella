import secrets

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.v1.auth import DEMO_ACCOUNTS
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import get_password_hash
from app.main import app
from app.models.user import User


@pytest.fixture
def restore_demo_accounts():
    fields = ("email", "hashed_password", "is_synthetic", "failed_login_count", "locked_until", "last_login_at")
    with SessionLocal() as db:
        originals = {account.id: {field: getattr(account, field) for field in fields}
                     for account in db.query(User).filter(User.email.in_(
                         [email.replace("@reva.example", "@reva.in") for email in DEMO_ACCOUNTS.values()])).all()}
    yield
    with SessionLocal.begin() as db:
        for account_id, values in originals.items():
            account = db.get(User, account_id)
            for field, value in values.items():
                setattr(account, field, value)


def test_six_local_demo_accounts_use_normal_authentication(monkeypatch, restore_demo_accounts):
    password = secrets.token_urlsafe(24)
    monkeypatch.setattr(settings, 'INSTELLA_DEMO_LOGIN', True)
    monkeypatch.setattr(settings, 'KAMPPRO_DEMO_PASSWORD', SecretStr(password))
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'development')
    with SessionLocal.begin() as db:
        for email in DEMO_ACCOUNTS.values():
            original = email.replace('@reva.example', '@reva.in')
            account = db.query(User).filter_by(email=original).one()
            account.email = email
            account.is_synthetic = True
            account.hashed_password = get_password_hash(password)
    local = TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 52000))
    assert local.get('/api/v1/auth/demo').json() == {'enabled': True}
    for role in DEMO_ACCOUNTS:
        result = local.post('/api/v1/auth/demo', json={'role': role})
        assert result.status_code == 200
        token = result.json()
        assert token['user']['role'] == role
        headers = {'Authorization': 'Bearer ' + token['access_token']}
        assert local.get('/api/v1/auth/me', headers=headers).json()['role'] == role
        dashboard = '/api/v1/platform/universities' if role == 'platform_admin' else '/api/v1/dashboards/me'
        assert local.get(dashboard, headers=headers).status_code == 200
    assert local.post('/api/v1/auth/demo', json={'role': 'other'}).status_code == 404
    assert local.post('/api/v1/auth/demo', json={'role': 'student'}, headers={'Origin': 'https://untrusted.example'}).status_code == 404
    remote = TestClient(app, base_url='http://127.0.0.1', client=('192.0.2.1', 52000))
    assert remote.post('/api/v1/auth/demo', json={'role': 'student'}).status_code == 404
    monkeypatch.setattr(settings, 'KAMPPRO_DEMO_PASSWORD', SecretStr(secrets.token_urlsafe(24)))
    assert local.post('/api/v1/auth/demo', json={'role': 'student'}).status_code == 401
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'production')
    assert local.get('/api/v1/auth/demo').json() == {'enabled': False}
    assert local.post('/api/v1/auth/demo', json={'role': 'student'}).status_code == 404
    monkeypatch.setattr(settings, 'ENVIRONMENT', 'development')
    monkeypatch.setattr(settings, 'INSTELLA_DEMO_LOGIN', False)
    assert local.post('/api/v1/auth/demo', json={'role': 'student'}).status_code == 404
