from io import BytesIO

from docx import Document
from docx.shared import Pt


def sample_bytes():
    doc = Document()
    doc.styles['Normal'].font.size = Pt(14)
    doc.styles['Normal'].font.name = 'Times New Roman'
    doc.add_paragraph('Основной текст отчета.')
    doc.add_heading('1 Метод', level=1)
    file = BytesIO(); doc.save(file)
    return file.getvalue()


def draft(api, headers):
    response = api.post('/api/rules/extract', headers=headers, data={'source_kind': 'sample'},
                        files={'file': ('sample.docx', sample_bytes())})
    assert response.status_code == 201, response.text
    return response.json()


def review(data, **updates):
    requirements = [dict(item, decision='reject') for item in data['requirements']]
    size = next(item for item in requirements if item['scope'] == 'body' and item['parameter'] == 'font_size')
    size['decision'] = 'accept'
    return {'name': data['name'], 'requirements': requirements, 'checks': data['checks'], **updates}


def test_draft_review_authorization_and_reuse(api, auth):
    data = draft(api, auth)
    assert all(item['decision'] == 'pending' for item in data['requirements'])
    assert any(item['id'] == data['id'] for item in api.get('/api/rules/drafts', headers=auth).json())
    assert api.get(f"/api/rules/drafts/{data['id']}").status_code == 401
    payload = review(data)
    first = payload['requirements'][0]
    old_sources = first['sources']
    first['sources'] = []
    assert api.put(f"/api/rules/drafts/{data['id']}", headers=auth, json=payload).status_code == 422
    first['sources'] = old_sources
    assert api.put(f"/api/rules/drafts/{data['id']}", headers=auth, json=payload).status_code == 200
    response = api.post(f"/api/rules/drafts/{data['id']}/confirm", headers=auth, json=payload)
    assert response.status_code == 201, response.text
    rule = response.json()
    assert rule['source_name'] == 'sample.docx'
    assert api.get(f"/api/rules/drafts/{data['id']}", headers=auth).status_code == 404
    report_ids = []
    for _ in range(2):
        report = api.post('/api/reports', headers=auth, data={'rule_id': rule['id'], 'has_title_page': 'false'},
                          files={'file': ('report.docx', sample_bytes())})
        assert report.status_code == 201, report.text
        report_id = report.json()['id']; report_ids.append(report_id)
        result = api.post(f'/api/reports/{report_id}/check', headers=auth)
        assert result.status_code == 200, result.text
        assert result.json()['status'] == 'checked'
    payload['requirements'] = [dict(item, value=12) if item['decision'] == 'accept' else item for item in payload['requirements']]
    updated = api.put(f"/api/rules/{rule['id']}/review", headers=auth, json=payload)
    assert updated.status_code == 200, updated.text
    for report_id in report_ids:
        report = api.get(f'/api/reports/{report_id}', headers=auth).json()
        assert report['status'] == 'uploaded'
        result = api.post(f'/api/reports/{report_id}/check', headers=auth).json()
        assert any(item['parameter'] == 'font_size' for item in result['issues'])
    formatted = api.post(f'/api/reports/{report_ids[0]}/format', headers=auth)
    assert formatted.status_code == 200
    assert Document(BytesIO(formatted.content)).paragraphs[0].runs[0].font.size.pt == 12


def test_other_user_cannot_access_drafts_or_profiles(api, auth):
    data = draft(api, auth)
    credentials = {'email': f"intruder-{data['id']}@example.test", 'password': 'ProfileTest123'}
    assert api.post('/api/auth/register', json=credentials).status_code == 201
    token = api.post('/api/auth/login', json=credentials).json()['access_token']
    outsider = {'Authorization': 'Bearer ' + token}
    path = f"/api/rules/drafts/{data['id']}"
    assert api.get(path, headers=outsider).status_code == 404
    assert api.put(path, headers=outsider, json=review(data)).status_code == 404
    assert api.post(path + '/confirm', headers=outsider, json=review(data)).status_code == 404
    assert api.delete(path, headers=outsider).status_code == 404
    rule = api.post(path + '/confirm', headers=auth, json=review(data)).json()
    assert api.get(f"/api/rules/{rule['id']}", headers=outsider).status_code == 404
    assert api.put(f"/api/rules/{rule['id']}/review", headers=outsider, json=review(data)).status_code == 404


def test_pending_and_conflicting_requirements_cannot_be_confirmed(api, auth):
    data = draft(api, auth)
    pending = {'name': data['name'], 'requirements': data['requirements'], 'checks': data['checks']}
    path = f"/api/rules/drafts/{data['id']}/confirm"
    assert api.post(path, headers=auth, json=pending).status_code == 422
    payload = review(data)
    accepted = next(item for item in payload['requirements'] if item['decision'] == 'accept')
    payload['requirements'].append(dict(accepted, id='manual-conflict', value=12, sources=[]))
    result = api.post(path, headers=auth, json=payload)
    assert result.status_code == 422 and 'конфликт' in result.json()['detail']


def test_missing_llm_is_explicit_and_never_creates_empty_draft(api, auth):
    before = len(api.get('/api/rules/drafts', headers=auth).json())
    response = api.post('/api/rules/extract', headers=auth, data={'source_kind': 'method'}, files={'file': ('method.docx', sample_bytes())})
    assert response.status_code == 503
    assert len(api.get('/api/rules/drafts', headers=auth).json()) == before


def test_legacy_profile_and_account_deletion(api, auth):
    data = draft(api, auth)
    response = api.post('/api/rules', headers=auth, json={'name': 'Обычный профиль'})
    assert response.status_code == 201, response.text
    rule = response.json()
    assert rule['requirements'] is None
    assert rule['font_name'] == 'Times New Roman'
    assert rule['margin_left'] == 3
    assert api.delete('/api/auth/me', headers=auth).status_code == 204
    assert api.get(f"/api/rules/drafts/{data['id']}", headers=auth).status_code == 401
