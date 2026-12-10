import subprocess
import sys

from test_profile_api import sample_bytes


def create_folder(api, auth, name, parent=None):
    response = api.post('/api/folders', headers=auth, json={'name': name, 'parent_id': parent})
    assert response.status_code == 201, response.text
    return response.json()


def test_roles_are_server_controlled_and_checked_on_every_request(api, auth):
    me = api.get('/api/auth/me', headers=auth).json()
    assert me['role'] == 'user'
    assert api.get('/api/admin', headers=auth).status_code == 403
    assert api.post('/api/auth/register', json={'email': 'self-admin@example.test', 'password': 'ProfileTest123', 'role': 'admin'}).status_code == 422
    assert api.patch('/api/auth/me', headers=auth, json={'current_password': 'ProfileTest123', 'role': 'admin'}).status_code == 422
    subprocess.run([sys.executable, '-m', 'app.admin', me['email']], check=True, capture_output=True)
    assert api.get('/api/auth/me', headers=auth).json()['role'] == 'admin'
    sections = api.get('/api/admin', headers=auth)
    assert sections.status_code == 200 and len(sections.json()['sections']) == 4
    assert all(item['status'] == 'planned' for item in sections.json()['sections'])
    subprocess.run([sys.executable, '-m', 'app.admin', me['email'], '--role', 'user'], check=True, capture_output=True)
    assert api.get('/api/admin', headers=auth).status_code == 403


def test_folder_cycles_and_owner_boundaries(api, auth):
    parent = create_folder(api, auth, 'Диплом')
    child = create_folder(api, auth, 'Глава 1', parent['id'])
    grandchild = create_folder(api, auth, 'Материалы', child['id'])
    for destination in (parent['id'], child['id'], grandchild['id']):
        assert api.patch(f"/api/folders/{parent['id']}", headers=auth, json={'parent_id': destination}).status_code == 422
    assert api.patch(f"/api/folders/{child['id']}", headers=auth, json={'name': 'Глава 2'}).status_code == 200
    assert api.patch(f"/api/folders/{grandchild['id']}", headers=auth, json={'parent_id': None}).status_code == 200
    assert api.post('/api/folders', headers=auth, json={'name': 'диплом'}).status_code == 409
    assert api.post('/api/folders', headers=auth, json={'name': '../escape'}).status_code == 422
    credentials = {'email': f"folders-outsider-{parent['id']}@example.test", 'password': 'ProfileTest123'}
    api.post('/api/auth/register', json=credentials)
    outsider = {'Authorization': 'Bearer ' + api.post('/api/auth/login', json=credentials).json()['access_token']}
    assert api.get('/api/folders', headers=outsider).json() == []
    assert api.patch(f"/api/folders/{parent['id']}", headers=outsider, json={'name': 'stolen'}).status_code == 404
    assert api.delete(f"/api/folders/{parent['id']}", headers=outsider).status_code == 404
    assert api.post('/api/folders', headers=outsider, json={'name': 'child', 'parent_id': parent['id']}).status_code == 404
    assert api.post('/api/rules', headers=outsider, json={'name': 'bad', 'folder_id': parent['id']}).status_code == 404


def test_deleting_folder_preserves_reports_rules_drafts_and_children(api, auth):
    original_bytes = sample_bytes()
    parent = create_folder(api, auth, 'Предмет')
    child = create_folder(api, auth, 'Раздел', parent['id'])
    rule = api.post('/api/rules', headers=auth, json={'name': 'Правила', 'folder_id': parent['id']}).json()
    draft = api.post('/api/rules/extract', headers=auth, data={'source_kind': 'sample', 'folder_id': parent['id']}, files={'file': ('sample.docx', sample_bytes())}).json()
    report_response = api.post('/api/reports', headers=auth, data={'rule_id': rule['id'], 'folder_id': parent['id'], 'has_title_page': 'false'}, files={'file': ('report.docx', original_bytes)})
    assert report_response.status_code == 201, report_response.text
    report = report_response.json()
    checked = api.post(f"/api/reports/{report['id']}/check", headers=auth).json()
    moved = api.patch(f"/api/reports/{report['id']}", headers=auth, json={'folder_id': child['id']})
    assert moved.status_code == 200 and moved.json()['issues'] == checked['issues']
    assert api.delete(f"/api/folders/{parent['id']}", headers=auth).status_code == 204
    assert api.get(f"/api/rules/{rule['id']}", headers=auth).json()['folder_id'] is None
    assert api.get(f"/api/rules/drafts/{draft['id']}", headers=auth).json()['folder_id'] is None
    child_after = next(item for item in api.get('/api/folders', headers=auth).json() if item['id'] == child['id'])
    assert child_after['parent_id'] is None
    assert api.get(f"/api/reports/{report['id']}/file", headers=auth).content == original_bytes
    assert api.get(f"/api/reports/{report['id']}", headers=auth).json()['folder_id'] == child['id']
    assert api.delete(f"/api/folders/{child['id']}", headers=auth).status_code == 204
    assert api.get(f"/api/reports/{report['id']}", headers=auth).json()['folder_id'] is None
    assert api.delete('/api/auth/me', headers=auth).status_code == 204


def test_confirmed_draft_keeps_its_folder(api, auth):
    from test_profile_api import review
    folder = create_folder(api, auth, 'Образцы')
    draft = api.post('/api/rules/extract', headers=auth, data={'source_kind': 'sample'}, files={'file': ('sample.docx', sample_bytes())}).json()
    assert api.patch(f"/api/rules/drafts/{draft['id']}/folder", headers=auth, json={'folder_id': folder['id']}).status_code == 200
    rule = api.post(f"/api/rules/drafts/{draft['id']}/confirm", headers=auth, json=review(draft)).json()
    assert rule['folder_id'] == folder['id']
