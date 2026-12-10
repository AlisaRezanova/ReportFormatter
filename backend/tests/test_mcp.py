import base64
from io import BytesIO

from docx import Document

from test_profile_api import draft, review, sample_bytes


def token(api, auth):
    response = api.post('/api/mcp-tokens', headers=auth, json={'name': 'OpenCode test'})
    assert response.status_code == 201, response.text
    return response.json()


def rpc(api, token_value, method, params=None):
    return api.post('/mcp', headers={
        'Authorization': 'Bearer ' + token_value,
        'Accept': 'application/json, text/event-stream',
        'MCP-Protocol-Version': '2025-11-25',
    }, json={'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or {}})


def call(api, token_value, name, arguments):
    response = rpc(api, token_value, 'tools/call', {'name': name, 'arguments': arguments})
    assert response.status_code == 200, response.text
    data = response.json()
    assert 'result' in data, data
    return data['result']


def test_mcp_tokens_revocation_and_scope(api, auth):
    record = token(api, auth)
    listed = api.get('/api/mcp-tokens', headers=auth)
    assert record['token'] not in listed.text
    assert 'token_hash' not in listed.text and '"token"' not in listed.text
    assert api.get('/api/auth/me', headers={'Authorization': 'Bearer ' + record['token']}).status_code == 401
    assert api.get('/api/admin', headers={'Authorization': 'Bearer ' + record['token']}).status_code == 401
    status = rpc(api, record['token'], 'tools/list').status_code
    assert status == 200
    assert api.delete(f"/api/mcp-tokens/{record['id']}", headers=auth).status_code == 204
    status = rpc(api, record['token'], 'tools/list').status_code
    assert status == 401
    assert api.post('/mcp', json={}).status_code == 401


def test_mcp_check_matches_http_and_downloads_docx(api, auth):
    original_bytes = sample_bytes()
    source = draft(api, auth)
    payload = review(source)
    for item in payload['requirements']:
        if item['decision'] == 'accept': item['value'] = 12
    rule = api.post(f"/api/rules/drafts/{source['id']}/confirm", headers=auth, json=payload).json()
    response = api.post('/api/reports', headers=auth, data={'rule_id': rule['id'], 'has_title_page': 'false'}, files={'file': ('report.docx', original_bytes)})
    assert response.status_code == 201, response.text
    report = response.json()
    record = token(api, auth)
    catalog = rpc(api, record['token'], 'tools/list')
    assert catalog.status_code == 200, catalog.text
    tools = catalog.json()['result']['tools']
    assert {'list_reports', 'list_profiles', 'list_folders', 'get_profile', 'check_report', 'get_report_issues', 'format_report'} <= {item['name'] for item in tools}
    assert all('ctx' not in item['inputSchema'].get('properties', {}) for item in tools)
    checked = api.post(f"/api/reports/{report['id']}/check", headers=auth).json()
    mcp_check = call(api, record['token'], 'check_report', {'report_id': report['id']})
    assert 'structuredContent' in mcp_check, mcp_check
    assert not mcp_check.get('isError'), mcp_check
    content = mcp_check['structuredContent']
    without_id = lambda issue: {key: value for key, value in issue.items() if key != 'id'}
    assert [without_id(item) for item in content['issues']] == [without_id(item) for item in checked['issues']]
    formatted = call(api, record['token'], 'format_report', {'report_id': report['id']})
    assert not formatted.get('isError'), formatted
    artifact = formatted['structuredContent']
    assert record['token'] not in str(artifact)
    download = api.get(f"/api/reports/{report['id']}/formatted", headers={'Authorization': 'Bearer ' + record['token']})
    assert download.status_code == 200
    assert Document(BytesIO(download.content)).paragraphs[0].runs[0].font.size.pt == 12
    resource = rpc(api, record['token'], 'resources/read', {'uri': artifact['resource_uri']})
    assert resource.status_code == 200, resource.text
    blob = resource.json()['result']['contents'][0]['blob']
    assert base64.b64decode(blob) == download.content
    assert api.get(f"/api/reports/{report['id']}/file", headers=auth).content == original_bytes
    assert api.get(f"/api/reports/{report['id']}", headers=auth).json()['formatted_available']


def test_mcp_cannot_read_or_format_another_users_report(api, auth):
    rule = api.post('/api/rules', headers=auth, json={'name': 'Private'}).json()
    report = api.post('/api/reports', headers=auth, data={'rule_id': rule['id']}, files={'file': ('private.docx', sample_bytes())}).json()
    credentials = {'email': f"mcp-outsider-{report['id']}@example.test", 'password': 'ProfileTest123'}
    api.post('/api/auth/register', json=credentials)
    outsider = {'Authorization': 'Bearer ' + api.post('/api/auth/login', json=credentials).json()['access_token']}
    record = token(api, outsider)
    assert all(item['id'] != report['id'] for item in call(api, record['token'], 'list_reports', {})['structuredContent']['reports'])
    for name in ('check_report', 'get_report_issues', 'format_report'):
        result = call(api, record['token'], name, {'report_id': report['id']})
        assert result.get('isError'), result
    assert api.get(f"/api/reports/{report['id']}/formatted", headers={'Authorization': 'Bearer ' + record['token']}).status_code == 404
