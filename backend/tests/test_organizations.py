import subprocess
import sys
from uuid import uuid4

from test_mcp import token, call
from test_profile_api import sample_bytes


def test_organization_scope_and_versions(api, auth):
    email = api.get('/api/auth/me', headers=auth).json()['email']
    subprocess.run([sys.executable, '-m', 'app.admin', email], check=True)

    def account():
        data = {'email': f'{uuid4().hex}@example.test', 'password': 'ProfileTest123'}
        assert api.post('/api/auth/register', json=data).status_code == 201
        return data['email'], {'Authorization': 'Bearer ' + api.post('/api/auth/login', json=data).json()['access_token']}

    base = '/api/admin/organizations'
    first, other = [base + '/' + str(api.post(base, json={'name': name}, headers=auth).json()['id'])
                    for name in ('Университет', 'Колледж')]
    manager_email, manager = account()
    member_email, member = account()
    for address, role in [(manager_email, True), (member_email, False)]:
        assert api.put(first + '/members', headers=auth, json={'email': address, 'organization_admin': role}).status_code == 204
    assert api.put(other + '/members', headers=auth, json={'email': member_email}).status_code == 409
    assert api.get(first, headers=manager).json()['members'] == []
    assert api.get(other, headers=manager).status_code == 403
    assert api.get(first, headers=member).status_code == 403
    assert api.put(first + '/members', headers=manager, json={'email': email}).status_code == 403
    assert api.post(base, headers=manager, json={'name': 'Еще'}).status_code == 403
    source = api.post('/api/rules', headers=manager, json={'name': 'Личное', 'font_size': 17}).json()['id']
    url = first + f'/rules/{source}'
    assert api.post(url, headers=member).status_code == 403
    original = api.post(url, headers=manager).json()['id']
    assert api.get(f'/api/rules/{source}', headers=member).status_code == 404
    assert api.get(f'/api/rules/{original}', headers=auth).status_code == 404
    assert api.delete(f'/api/rules/{original}', headers=member).status_code == 403
    key = token(api, member)['token']

    def profiles():
        return {p['id'] for p in call(api, key, 'list_profiles', {})['structuredContent']['profiles']}

    def upload(rule_id):
        return api.post('/api/reports', headers=member, data={'rule_id': rule_id, 'has_title_page': 'false'},
                        files={'file': ('test.docx', sample_bytes())})

    assert original in profiles()
    report = upload(original).json()['id']
    assert api.get(f'/api/reports/{report}', headers=manager).status_code == 404
    api.put(f'/api/rules/{source}', headers=manager, json={'name': 'Новая версия', 'font_size': 12})
    updated = api.post(url, headers=manager).json()['id']
    assert updated != original and original not in profiles()
    assert upload(original).status_code == 404
    assert api.delete(first + f'/rules/{updated}', headers=manager).status_code == 204
    assert upload(updated).status_code == 404
    published = api.post(url, headers=manager).json()['id']
    me = api.get('/api/auth/me', headers=member).json()
    assert me['organization']['name'] == 'Университет'
    assert api.delete(first + f"/members/{me['id']}", headers=auth).status_code == 204
    assert published not in profiles() and upload(published).status_code == 404
    assert call(api, key, 'get_profile', {'profile_id': published}).get('isError')
    assert api.put(first + '/members', headers=auth, json={'email': manager_email}).status_code == 204
    assert api.get(first, headers=manager).status_code == 403
    assert api.post(url, headers=manager).status_code == 403
    old = api.post(f'/api/reports/{report}/check', headers=member).json()
    assert old['rule_name'] == 'Личное'
    assert any(i['expected'] == '17 пт' for i in old['issues'])
