import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DATABASE_URL', 'postgresql://unused:unused@localhost/unused_test')
os.environ.setdefault('SECRET_KEY', 'unit-test-only-secret')
os.environ.setdefault('LLM_BASE_URL', '')
os.environ.setdefault('LLM_MODEL', '')


@pytest.fixture(scope='session', autouse=True)
def isolated_uploads(tmp_path_factory):
    from app.domains.reports import service
    previous = service.UPLOAD_DIR
    service.UPLOAD_DIR = tmp_path_factory.mktemp('uploads')
    yield
    service.UPLOAD_DIR = previous


@pytest.fixture(scope='session')
def api():
    url = os.environ.get('TEST_DATABASE_URL', '')
    if not url:
        pytest.skip('API tests require an isolated PostgreSQL via TEST_DATABASE_URL')
    from sqlalchemy.engine import make_url
    if 'test' not in (make_url(url).database or '').lower() or url != os.environ['DATABASE_URL']:
        pytest.fail('Use a dedicated test database, matching DATABASE_URL and TEST_DATABASE_URL')
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app, base_url='http://localhost') as client:
        yield client


@pytest.fixture
def auth(api):
    from uuid import uuid4
    credentials = {'email': f'{uuid4().hex}@example.test', 'password': 'ProfileTest123'}
    assert api.post('/api/auth/register', json=credentials).status_code == 201
    response = api.post('/api/auth/login', json=credentials)
    assert response.status_code == 200
    return {'Authorization': 'Bearer ' + response.json()['access_token']}
