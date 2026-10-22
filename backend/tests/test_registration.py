import pytest
from sqlalchemy import select, func
from app import config, main
from app.db import SessionLocal
from app.models import User, Verification, Membership, Session
from app.auth import check_password

ACCOUNT = {'name': '  Жаңа фермер  ', 'email': '  NEW.FARMER@example.com ', 'password': 'FarmerPassword123!'}


@pytest.fixture
def open_registration(monkeypatch):
    monkeypatch.setattr(config, 'REGISTRATION_MODE', 'open')
    def no_email(*args):
        pytest.fail('Open registration must not send email')
    monkeypatch.setattr(main, 'send_verification', no_email)


def test_open_signup_creates_private_account_and_persistent_session(client, open_registration, polygon, monkeypatch):
    result = client.post('/api/auth/register', json={**ACCOUNT, 'role': 'ADM', 'verified': True})
    assert result.status_code == 201, result.text
    data = result.json()
    assert data['status'] == 'signed_in'
    user = data['user']
    assert user['role'] == 'FRM' and user['workspace_role'] == 'owner'
    assert user['email_verified'] is False
    assert user['name'] == 'Жаңа фермер' and user['email'] == 'new.farmer@example.com'
    assert 'HttpOnly' in result.headers['set-cookie']
    assert client.get('/api/auth/me').json()['user']['id'] == user['id']
    assert len(client.get('/api/workspaces').json()) == 1
    assert client.get('/api/users').status_code == 403
    assert client.post('/api/workspaces', json={'name': 'My farm'}).status_code == 403  # CSRF
    client.headers['X-CSRF-Token'] = data['csrf']
    assert client.post('/api/workspaces', json={'name': 'My farm'}).status_code == 201
    with SessionLocal() as db:
        saved = db.get(User, user['id'])
        assert not saved.verified and not saved.email_verification_required
        assert saved.password_hash != ACCOUNT['password'] and check_password(ACCOUNT['password'], saved.password_hash)
        assert db.scalar(select(func.count()).select_from(Verification)) == 0
        other = db.scalar(select(User).where(User.role == 'ANL'))
        other_membership = db.scalar(select(Membership).where(Membership.user_id == other.id))
        other_workspace = other_membership.workspace_id
    assert client.get('/api/auth/me', headers={'X-Workspace-ID': other_workspace}).status_code == 404
    assert client.post('/api/auth/logout').status_code == 200
    assert client.get('/api/auth/me').json()['user'] is None
    monkeypatch.setattr(config, 'REGISTRATION_MODE', 'disabled')
    # Closing new registrations does not lock out an existing personal account.
    assert client.post('/api/auth/login', json=ACCOUNT).status_code == 200


def test_unverified_signup_cannot_be_added_to_another_team(client, login, open_registration):
    assert client.post('/api/auth/register', json=ACCOUNT).status_code == 201
    login('ADM')
    team = client.post('/api/workspaces', json={'name': 'Protected farm'}).json()
    response = client.post('/api/workspaces/'+team['id']+'/members', json={'email': 'new.farmer@example.com'})
    assert response.status_code == 404


def test_duplicate_email_does_not_change_password_or_create_session(client, open_registration):
    assert client.post('/api/auth/register', json=ACCOUNT).status_code == 201
    with SessionLocal() as db:
        count = db.scalar(select(func.count()).select_from(Session))
    response = client.post('/api/auth/register', json={**ACCOUNT, 'email': 'NEW.FARMER@EXAMPLE.COM', 'password': 'AnotherPassword123!'})
    assert response.status_code == 409 and 'set-cookie' not in response.headers
    assert client.post('/api/auth/login', json={**ACCOUNT, 'password': 'AnotherPassword123!'}).status_code == 401
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Session)) == count


@pytest.mark.parametrize('body', [{**ACCOUNT, 'password':'short'}, {**ACCOUNT, 'name':'  '}, {**ACCOUNT, 'password':'я'*40+'12'}])
def test_invalid_registration_creates_nothing(client, open_registration, body):
    assert client.post('/api/auth/register', json=body).status_code == 422
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(User)) == 4


def test_closed_registration_and_email_delivery_failure_are_atomic(client, monkeypatch):
    monkeypatch.setattr(config, 'REGISTRATION_MODE', 'disabled')
    assert client.get('/api/auth/me').json()['runtime']['registration'] is False
    assert client.post('/api/auth/register', json=ACCOUNT).status_code == 503
    monkeypatch.setattr(config, 'REGISTRATION_MODE', 'email')
    def failed_email(*args):
        raise RuntimeError('SMTP unavailable')
    monkeypatch.setattr(main, 'send_verification', failed_email)
    assert client.post('/api/auth/register', json=ACCOUNT).status_code == 503
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(User)) == 4
        assert db.scalar(select(func.count()).select_from(Verification)) == 0


def test_open_mode_does_not_activate_existing_pending_or_disabled_users(client, open_registration):
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == 'frm@example.com'))
        user.verified = False
        db.commit()
    body = {'email':'frm@example.com','password':'TestingPassword123!'}
    assert client.post('/api/auth/login', json=body).status_code == 403
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == 'frm@example.com'))
        user.email_verification_required = False
        user.active = False
        db.commit()
    assert client.post('/api/auth/login', json=body).status_code == 401


def test_signup_rate_limit_and_runtime_capability(client, open_registration):
    runtime = client.get('/api/auth/me').json()['runtime']
    assert runtime['registration'] and runtime['registration_mode'] == 'open'
    assert client.post('/api/auth/register', json=ACCOUNT).status_code == 201
    for _ in range(4):
        assert client.post('/api/auth/register', json=ACCOUNT).status_code == 409
    assert client.post('/api/auth/register', json=ACCOUNT).status_code == 429


def test_additive_migration_preserves_pending_and_open_accounts():
    from sqlalchemy import text
    from app.db import engine
    from app.migrate import migrate
    # Simulate the previously deployed schema with an unverified account.
    with engine.begin() as connection:
        connection.execute(text("UPDATE users SET verified=FALSE WHERE role='FRM'"))
        connection.execute(text('ALTER TABLE users DROP COLUMN email_verification_required'))
    migrate()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.role == 'FRM'))
        assert not user.verified and user.email_verification_required
        user.email_verification_required = False
        db.commit()
    migrate()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.role == 'FRM'))
        assert not user.verified and not user.email_verification_required
