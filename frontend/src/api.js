const TOKEN_KEY = 'reportformatter.token'

const messages = {
  'Email already registered': 'Пользователь с такой почтой уже существует',
  'Invalid email or password': 'Неверная почта или пароль',
  'Incorrect current password': 'Неверный текущий пароль',
  'Rule is used by a report': 'Удалите отчеты, которые используют это правило, и повторите попытку',
  'Rule not found': 'Правило не найдено',
  'Shared rules are read-only': 'Встроенное правило доступно только для чтения',
  'Report not found': 'Отчет не найден',
  'Issue not found': 'Замечание не найдено',
  'File not found': 'Файл отчета не найден',
  'Only .docx files are supported': 'Нужен файл в формате .docx',
  'Invalid DOCX document': 'Не удалось прочитать DOCX',
  'Document exceeds the processing limit': 'Документ слишком большой для обработки',
  'PDF preview is unavailable': 'Не удалось подготовить PDF для предпросмотра',
  'Title page boundary not found': 'Не удалось найти конец титульного листа. Добавьте после него разрыв страницы или уточните настройку титульного листа.',
  'Document checking is unavailable': 'Автоматическая проверка пока недоступна',
  'Document formatting is unavailable': 'Автоматическое исправление пока недоступно',
}

export function hasSession() {
  return Boolean(localStorage.getItem(TOKEN_KEY))
}

export function logout() {
  localStorage.removeItem(TOKEN_KEY)
  clearLists()
}

async function request(path, { method = 'GET', data, form, blob, anonymous, signal } = {}) {
  const token = anonymous ? null : localStorage.getItem(TOKEN_KEY)
  const headers = {}
  if (token) headers.Authorization = `Bearer ${token}`
  if (data !== undefined) headers['Content-Type'] = 'application/json'

  let response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      signal,
      body: form ?? (data === undefined ? undefined : JSON.stringify(data)),
    })
  } catch (err) {
    if (signal?.aborted) throw err
    throw new Error('Не удалось связаться с сервером')
  }

  if (!response.ok) {
    const body = await response.json().catch(() => null)
    if (response.status === 401 && token && token === localStorage.getItem(TOKEN_KEY)) {
      logout()
      window.dispatchEvent(new Event('reportformatter:session-ended'))
    }
    const fallback = response.status === 422
      ? 'Проверьте введенные данные'
      : 'Сервер не смог выполнить запрос'
    const detail = body?.detail
    throw new Error(messages[detail] ?? (typeof detail === 'string' && /[А-Яа-я]/.test(detail) ? detail : fallback))
  }

  if (response.status === 204) return
  return blob ? response.blob() : response.json()
}

export async function login(data) {
  const result = await request('/auth/login', { method: 'POST', data, anonymous: true })
  localStorage.setItem(TOKEN_KEY, result.access_token)
  clearLists()
  return result.user
}

export const register = (data) => request('/auth/register', { method: 'POST', data, anonymous: true })
export const getProfile = () => request('/auth/me')
export const updateProfile = (data) => request('/auth/me', { method: 'PATCH', data })
export const deleteProfile = () => request('/auth/me', { method: 'DELETE' })
export const getMcpTokens = () => request('/mcp-tokens')
export const createMcpToken = (name) => request('/mcp-tokens', { method: 'POST', data: { name } })
export const revokeMcpToken = (id) => request(`/mcp-tokens/${id}`, { method: 'DELETE' })

function createListCache(path, { clearOnError = false } = {}) {
  const listeners = new Set()
  let session

  function currentSession() {
    const token = localStorage.getItem(TOKEN_KEY)
    if (session?.token !== token) {
      session = { token, items: null, pending: null, revision: 0 }
    }
    return session
  }

  function notify() {
    for (const listener of listeners) listener()
  }

  function refresh() {
    const current = currentSession()
    if (current.pending) return current.pending

    const revision = current.revision
    const pending = request(path)
      .then((items) => {
        if (current !== currentSession()) return
        // A response started before a write can contain outdated items.
        if (revision === current.revision) {
          current.items = items
          notify()
        } else if (current.items === null) {
          current.pending = null
          return refresh()
        }
        return current.items
      })
      .catch((error) => {
        if (clearOnError && current === currentSession() && revision === current.revision) {
          current.items = null
          notify()
        }
        throw error
      })
      .finally(() => {
        if (current.pending === pending) current.pending = null
      })
    current.pending = pending
    return pending
  }

  return {
    getSnapshot: () => session?.token === localStorage.getItem(TOKEN_KEY) ? session.items : null,
    subscribe(listener) {
      listeners.add(listener)
      const onStorage = (event) => {
        if (event.key === TOKEN_KEY || event.key === null) listener()
      }
      window.addEventListener('storage', onStorage)
      return () => {
        listeners.delete(listener)
        window.removeEventListener('storage', onStorage)
      }
    },
    refresh,
    clear() {
      session = undefined
      notify()
    },
    invalidate() {
      const current = currentSession()
      current.revision += 1
      current.items = null
      notify()
      return refresh()
    },
    async mutate(write, update) {
      const current = currentSession()
      const result = await write()
      if (current === currentSession()) {
        current.revision += 1
        if (current.items !== null) {
          current.items = update(current.items, result)
          notify()
        } else if (listeners.size > 0 && !current.pending) {
          // A successful write can recover a list whose first load failed.
          refresh().catch(() => {})
        }
      }
      return result
    },
  }
}

export const adminOverview = createListCache('/admin', { clearOnError: true })
const organizationCaches = new Map()

export function organizationCache(id, globalAdmin) {
  // A global administrator receives the member list. Never reuse it for a local role.
  const key = `${globalAdmin}:${id}`
  if (!organizationCaches.has(key)) {
    organizationCaches.set(key, createListCache(`/admin/organizations/${id}`, { clearOnError: true }))
  }
  return organizationCaches.get(key)
}

export const rulesList = createListCache('/rules')
export const reportsList = createListCache('/reports')
export const foldersList = createListCache('/folders')

function clearLists() {
  adminOverview.clear()
  for (const cache of organizationCaches.values()) cache.clear()
  organizationCaches.clear()
  rulesList.clear()
  reportsList.clear()
  foldersList.clear()
  previewSession?.controller.abort()
  previewSession = undefined
}

export const getRules = rulesList.refresh
export const getReports = reportsList.refresh
export const getFolders = foldersList.refresh

const replaceItem = (items, item) => items.map((current) => current.id === item.id ? item : current)
const removeItem = (items, id) => items.filter((item) => item.id !== id)
const appendItem = (items, item) => items.some((current) => current.id === item.id)
  ? replaceItem(items, item)
  : [...items, item]

export const createFolder = (data) => foldersList.mutate(() => request('/folders', { method: 'POST', data }), appendItem)
export const updateFolder = (id, data) => foldersList.mutate(() => request(`/folders/${id}`, { method: 'PATCH', data }), replaceItem)
export async function deleteFolder(id) {
  await request(`/folders/${id}`, { method: 'DELETE' })
  await Promise.all([foldersList.invalidate(), reportsList.invalidate(), rulesList.invalidate()])
}
export const moveRule = (id, folderId) => rulesList.mutate(
  () => request(`/rules/${id}/folder`, { method: 'PATCH', data: { folder_id: folderId } }), replaceItem,
)
export const moveRuleDraft = (id, folderId) => request(`/rules/drafts/${id}/folder`, { method: 'PATCH', data: { folder_id: folderId } })

export const getRule = (id) => request(`/rules/${id}`)
export const getRuleDrafts = () => request('/rules/drafts')
export const getRuleDraft = (id) => request(`/rules/drafts/${id}`)
export const saveRuleDraft = (id, data) => request(`/rules/drafts/${id}`, { method: 'PUT', data })
export const deleteRuleDraft = (id) => request(`/rules/drafts/${id}`, { method: 'DELETE' })
export function extractRule(file, sourceKind, folderId = null) {
  const form = new FormData()
  form.append('file', file)
  form.append('source_kind', sourceKind)
  if (folderId !== null) form.append('folder_id', folderId)
  return request('/rules/extract', { method: 'POST', form })
}
export const confirmRuleDraft = (id, data) => rulesList.mutate(
  () => request(`/rules/drafts/${id}/confirm`, { method: 'POST', data }), appendItem,
)
export const reviewRule = (id, data) => rulesList.mutate(
  () => request(`/rules/${id}/review`, { method: 'PUT', data }), replaceItem,
)
export const createRule = (data) => rulesList.mutate(
  () => request('/rules', { method: 'POST', data }),
  appendItem,
)
export const updateRule = (id, data) => rulesList.mutate(
  () => request(`/rules/${id}`, { method: 'PUT', data }),
  replaceItem,
)
export const deleteRule = (id) => rulesList.mutate(
  () => request(`/rules/${id}`, { method: 'DELETE' }),
  (rules) => removeItem(rules, id),
)

export const getReport = (id) => request(`/reports/${id}`)
export const getReportFile = (id) => request(`/reports/${id}/file`, { blob: true })
export const getFormattedReport = (id) => request(`/reports/${id}/formatted`, { blob: true })
const MAX_PREVIEW_BYTES = 8 * 1024 * 1024
const MAX_REPORT_PREVIEWS = 6
let previewSession

function getPreviewSession() {
  const token = localStorage.getItem(TOKEN_KEY)
  if (!previewSession || previewSession.token !== token) {
    previewSession?.controller.abort()
    previewSession = { token, controller: new AbortController(), files: new WeakMap(), reports: new Map() }
  }
  return previewSession
}

function rememberPreview(entries, key, load) {
  const pending = load().then((pdf) => {
    if (pdf.size > MAX_PREVIEW_BYTES && entries.get(key) === pending) entries.delete(key)
    return pdf
  }).catch((error) => {
    if (entries.get(key) === pending) entries.delete(key)
    throw error
  })
  entries.set(key, pending)
  return pending
}

function rememberReportPreview(reports, id, load) {
  const pending = rememberPreview(reports, id, load)
  if (reports.size > MAX_REPORT_PREVIEWS) reports.delete(reports.keys().next().value)
  return pending
}

export function getReportPreview(id) {
  const { controller, reports } = getPreviewSession()
  const key = String(id)
  const cached = reports.get(key)
  if (cached) {
    reports.delete(key)
    reports.set(key, cached)
    return cached
  }
  return rememberReportPreview(reports, key, () =>
    request(`/reports/${id}/preview`, { blob: true, signal: controller.signal }))
}

export function previewDocument(file) {
  const { controller, files } = getPreviewSession()
  return files.get(file) ?? rememberPreview(files, file, () => {
    const form = new FormData()
    form.append('file', file)
    return request('/reports/preview', { method: 'POST', form, blob: true, signal: controller.signal })
  })
}

export const updateReport = (id, data) => reportsList.mutate(
  () => request(`/reports/${id}`, { method: 'PATCH', data }),
  replaceItem,
)
export const deleteReport = (id) => reportsList.mutate(
  async () => {
    await request(`/reports/${id}`, { method: 'DELETE' })
    getPreviewSession().reports.delete(String(id))
  },
  (reports) => removeItem(reports, id),
)
export const checkReport = (id) => reportsList.mutate(
  () => request(`/reports/${id}/check`, { method: 'POST' }),
  replaceItem,
)
export const formatReport = (id) => reportsList.mutate(
  () => request(`/reports/${id}/format?metadata_only=true`, { method: 'POST' }),
  (reports) => reports.map((report) => report.id === id ? { ...report, status: 'fixed', formatted_available: true } : report),
)

export function createReport(file, ruleId, hasTitlePage = null, folderId = null) {
  const form = new FormData()
  form.append('file', file)
  form.append('rule_id', ruleId)
  if (hasTitlePage !== null) form.append('has_title_page', String(hasTitlePage))
  if (folderId !== null) form.append('folder_id', folderId)
  return reportsList.mutate(
    async () => {
      const session = getPreviewSession()
      const report = await request('/reports', { method: 'POST', form })
      const source = session.files.get(file)
      if (source && session === getPreviewSession()) {
        rememberReportPreview(session.reports, String(report.id), () => source).catch(() => {})
      }
      return report
    },
    (reports, report) => [report, ...removeItem(reports, report.id)],
  )
}

function updateReportIssues(reports, reportId, update) {
  return reports.map((report) =>
    report.id === reportId ? { ...report, formatted_available: false, status: report.status === 'fixed' ? 'checked' : report.status, issues: update(report.issues) } : report,
  )
}

export const getIssues = (reportId) => request(`/reports/${reportId}/issues`)
export const getIssue = (reportId, id) => request(`/reports/${reportId}/issues/${id}`)
export const createIssue = (reportId, data) => reportsList.mutate(
  () => request(`/reports/${reportId}/issues`, { method: 'POST', data }),
  (reports, issue) => updateReportIssues(reports, reportId, (issues) => appendItem(issues, issue)),
)
export const updateIssue = (reportId, id, data) => reportsList.mutate(
  () => request(`/reports/${reportId}/issues/${id}`, { method: 'PUT', data }),
  (reports, issue) => updateReportIssues(reports, reportId, (issues) => replaceItem(issues, issue)),
)
export const deleteIssue = (reportId, id) => reportsList.mutate(
  () => request(`/reports/${reportId}/issues/${id}`, { method: 'DELETE' }),
  (reports) => updateReportIssues(reports, reportId, (issues) => removeItem(issues, id)),
)

export const getReportBlocks = (id) => request(`/reports/${id}/blocks`)
export const getFormattedPdf = (id) => request(`/reports/${id}/formatted?pdf=true`, { blob: true })
export const compareReport = (id) => request(`/reports/${id}/comparison`)

export const createOrganization = (name) => adminOverview.mutate(
  () => request('/admin/organizations', { method: 'POST', data: { name } }),
  (overview, item) => ({ ...overview, organizations: [...overview.organizations, item] }),
)
export const assignMember = (id, email, admin) => request(`/admin/organizations/${id}/members`, {
  method: 'PUT', data: { email, organization_admin: admin },
})
export const removeMember = (id, member) => request(`/admin/organizations/${id}/members/${member}`, { method: 'DELETE' })
export const publishRule = (id, source) => request(`/admin/organizations/${id}/rules/${source}`, { method: 'POST' })
export const withdrawRule = (id, rule) => request(`/admin/organizations/${id}/rules/${rule}`, { method: 'DELETE' })
