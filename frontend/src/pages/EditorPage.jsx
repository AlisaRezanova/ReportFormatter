import DeleteReportDialog from '../components/DeleteReportDialog.jsx'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import Modal from '../components/Modal.jsx'
import ReportComparison from '../components/ReportComparison.jsx'
import PdfPreview from '../components/PdfPreview.jsx'
import RuleForm from '../components/RuleForm.jsx'
import {
  checkReport, compareReport, createIssue, createReport, createRule, deleteIssue, deleteReport,
  foldersList, formatReport, getFormattedPdf, getReportBlocks, getFolders, getFormattedReport, getReport, getRules, rulesList, updateIssue, updateReport,
} from '../api.js'
import { getIssueParameterLabel, REQUIRED_SECTION_LABELS } from '../reportIssues.js'
import IssueSource from '../components/IssueSource.jsx'
import { isSupported } from '../profileRequirements.js'
import FolderSelect from '../components/FolderSelect.jsx'

function download(blob, name) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

const manualFields = ['font_name', 'font_size', 'bold', 'italic', 'alignment', 'first_line_indent',
  'line_spacing', 'space_before', 'space_after', 'margin_left', 'margin_right', 'margin_top', 'margin_bottom']

function editable(issue) {
  return !issue.automatic || (manualFields.includes(issue.parameter.replace(/^(heading|code)_/, '')) &&
    /^(Раздел \d+|Блок \d+(, абзац таблицы \d+)?)$/.test(issue.location))
}

const ISSUE_FIELDS = {
  parameter: 'Параметр',
  expected: 'Ожидаемое значение',
  actual: 'Фактическое значение',
}

export default function EditorPage({ file: localFile }) {
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const reportId = params.get('report')
  const [report, setReport] = useState(null)
  const [loadError, setLoadError] = useState(null)
  const [formatted, setFormatted] = useState(null)
  const [titlePage, setTitlePage] = useState(null)
  const [folderId, setFolderId] = useState(null)
  const reportReady = Boolean(reportId && String(report?.id) === reportId)
  const file = reportId ? null : localFile
  const corrected = formatted?.id === reportId && report?.formatted_available ? formatted : null

  const rules = useSyncExternalStore(rulesList.subscribe, rulesList.getSnapshot) ?? []
  const folders = useSyncExternalStore(foldersList.subscribe, foldersList.getSnapshot) ?? []
  const [ruleId, setRuleId] = useState(null)
  const [busy, setBusy] = useState(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [creating, setCreating] = useState(false)
  const [comparison, setComparison] = useState(null)
  const [focus, setFocus] = useState(null)
  const [anchors, setAnchors] = useState(null)
  const [issueDraft, setIssueDraft] = useState(null)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [filename, setFilename] = useState(null)
  const [formError, setFormError] = useState('')

  useEffect(() => {
    if (!reportId) return

    let active = true
    getReport(reportId)
      .then((data) => { if (active) setReport(data) })
      .catch((err) => { if (active) setLoadError({ id: reportId, message: err.message }) })
    return () => { active = false }
  }, [reportId])

  useEffect(() => {
    let active = true
    getRules()
      .catch(() => { if (active) setError('Не удалось загрузить список ГОСТов') })
    getFolders().catch((err) => { if (active) setError(err.message) })
    return () => { active = false }
  }, [])

  if (reportId && !reportReady) {
    const failure = loadError?.id === reportId && loadError.message
    return (
      <main className="upload">
        {failure
          ? <p className="status-error" role="alert">{failure}</p>
          : <p className="hint">Загружаем отчет…</p>}
        {failure && <Link to="/">Загрузить документ</Link>}
      </main>
    )
  }

  if (!report && !file) {
    return (
      <main className="upload">
        <h1>Файл не выбран</h1>
        <p className="lede">Сначала <Link to="/">загрузите отчет</Link>.</p>
      </main>
    )
  }

  const selectedRule = report?.rule_id ?? (rules.some((rule) => rule.id === ruleId)
    ? ruleId
    : rules[0]?.id ?? null)
  const appliedRule = rules.find((rule) => rule.id === selectedRule)

  async function handleCreateRule(data) {
    const rule = await createRule({ ...data, folder_id: report?.folder_id ?? folderId })
    setRuleId(rule.id)
    setCreating(false)
  }

  async function run(action, work) {
    setBusy(action)
    setError('')
    setMessage('')
    try {
      await work()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(null)
    }
  }

  function handleSave() {
    return run('save', async () => {
      const saved = await createReport(file, selectedRule, titlePage, folderId)
      setReport(saved)
      setParams({ report: saved.id }, { replace: true })
      setMessage('Отчет сохранен')
    })
  }

  function handleDeleteReport() {
    return run('delete', async () => {
      await deleteReport(report.id)
      navigate('/', { replace: true })
    })
  }

  async function saveForm(event, action, work) {
    event.preventDefault()
    setBusy(action)
    setFormError('')
    try {
      await work()
    } catch (err) {
      setFormError(err.message)
    } finally {
      setBusy(null)
    }
  }

  function saveFilename(event) {
    return saveForm(event, 'rename', async () => {
      setReport(await updateReport(report.id, { filename }))
      setFilename(null)
    })
  }

  async function locate(issue) {
    setFormatted(null)
    try {
      const blocks = anchors?.id === reportId ? anchors.blocks : await getReportBlocks(reportId)
      setAnchors({ id: reportId, blocks })
      const key = issue.location?.match(/Блок \d+|После блока \d+/)?.[0].replace('После блока', 'Блок')
      const text = blocks[issue.location] ?? blocks[key]
      setFocus({ reportId, id: issue.id, text: text?.replace(/\s+/g, ' ').trim() })
    } catch (err) {
      setError(err.message)
    }
  }

  function saveIssue(event) {
    return saveForm(event, 'issue', async () => {
      const { id, ...data } = issueDraft
      const issue = id ? await updateIssue(report.id, id, data) : await createIssue(report.id, data)
      setFormatted(null)
      setFocus(null)
      setReport((current) => ({
        ...current, formatted_available: false,
        issues: id
          ? current.issues.map((item) => item.id === id ? issue : item)
          : [...current.issues, issue],
      }))
      setIssueDraft(null)
    })
  }

  function editIssue(issue) {
    const { id, parameter = 'font_size', expected = '', actual = '' } = issue ?? {}
    setFormError('')
    setIssueDraft({ id, parameter, expected, actual, location: issue?.location ?? null })
  }

  function removeIssue(issue) {
    if (!window.confirm(issue.automatic
      ? 'Исключить замечание из исправления? Следующая проверка исходника заново составит список.'
      : 'Удалить ручную правку?')) return
    return run('issue', async () => {
      await deleteIssue(report.id, issue.id)
      setFormatted(null)
      setFocus(null)
      setReport((current) => ({
        ...current, formatted_available: false,
        issues: current.issues.filter((item) => item.id !== issue.id),
      }))
    })
  }

  return (
    <main className="editor">
      <PdfPreview
        focus={focus?.reportId === reportId ? focus : null}
        file={file}
        corrected={corrected}
        reportId={reportId}
        filename={corrected ? `formatted_${report.filename}` : file?.name ?? report?.filename}
      />

      <aside className="editor-panel">
        <fieldset className="rule-list" disabled={busy !== null || Boolean(report)}>
          <legend>{report ? 'Правило оформления' : 'Выберите ГОСТ'}</legend>
          {report && !appliedRule && <span>{report.rule_name}</span>}
          {rules.filter((rule) => !report || rule.id === selectedRule).map((rule) => (
            <label
              key={rule.id}
              className={`rule-option${rule.id === selectedRule ? ' is-selected' : ''}`}
            >
              <input
                type="radio"
                name="rule"
                checked={rule.id === selectedRule}
                onChange={() => setRuleId(rule.id)}
              />
              <span>{rule.name}{rule.organization_id && " · Организация"}</span>
            </label>
          ))}
          {!report && (
            <button type="button" className="rule-add" onClick={() => setCreating(true)}>
              + Добавить правило
            </button>
          )}
        </fieldset>

        {appliedRule?.requirements != null && <details className="editor-settings">
          <summary>Принятые требования профиля</summary>
          <div className="editor-settings-body"><p>Источник: {appliedRule.source_name}</p>
            <p>Поддерживаемых правил: {appliedRule.requirements.filter((item) => item.decision === 'accept' && isSupported(item)).length}. Незаданные параметры не проверяются и не исправляются.</p>
            <Link to={`/rules/${appliedRule.id}/review`}>Посмотреть требования и источники</Link>
          </div>
        </details>}

        <details className="editor-settings">
          <summary>Настройки отчета</summary>
          <div className="editor-settings-body">
            <FolderSelect folders={folders} value={report ? report.folder_id : folderId} label="Папка отчета" disabled={busy !== null} onChange={(id) => {
              if (report) run('move', async () => setReport(await updateReport(report.id, { folder_id: id })))
              else setFolderId(id)
            }} />
            <label className="field">
              <span>Титульный лист</span>
              <select
                value={String(report ? report.has_title_page ?? null : titlePage)}
                disabled={busy !== null}
                onChange={(event) => {
                  const value = { null: null, true: true, false: false }[event.target.value]
                  if (report) {
                    run('title-page', async () => {
                      setReport(await updateReport(report.id, { has_title_page: value }))
                      setFormatted(null)
                      setFocus(null)
                    })
                  } else {
                    setTitlePage(value)
                  }
                }}
              >
                <option value="null">Определить автоматически</option>
                <option value="true">Есть титульный лист</option>
                <option value="false">Без титульного листа</option>
              </select>
            </label>
            {report && (
              <div className="panel-actions">
                <button type="button" className="btn-secondary" disabled={busy !== null} onClick={() => {
                  setFormError('')
                  setFilename(report.filename)
                }}>Переименовать отчет</button>
                <button type="button" className="btn-secondary" disabled={busy !== null} onClick={() => setConfirmDelete(true)}>
                  Удалить отчет
                </button>
              </div>
            )}
          </div>
        </details>

        {report ? (
          <>
            <div className="result editor-findings">
              <h2 className="result-title">Замечания</h2>
              {report.issues.length === 0 && <p className="hint">Сохраненных замечаний пока нет.</p>}
              <ul className="issue-list">
                {report.issues.map((issue) => (
                  <li key={issue.id} onClick={(event) => {
                    if (!event.target.closest('button, details')) locate(issue)
                  }} data-selected={focus?.id === issue.id} className={`issue${issue.kind === 'limitation' ? ' issue-limitation' : ''}`}>
                    <div className="issue-title">
                      <button type="button" className="issue-jump" onClick={() => locate(issue)} title="Показать в исходнике">{getIssueParameterLabel(issue.parameter)}</button>
                      <IssueSource issue={issue} />
                    </div>
                    {issue.kind === 'limitation' && <strong className="hint">ⓘ Ограничение проверки</strong>}
                    {issue.location && <span className="hint">{issue.location}</span>}
                    <span>{issue.kind === 'limitation' ? `${issue.actual}. ${issue.expected}` : `Сейчас ${issue.actual}, нужно ${issue.expected}`}</span>
                    {issue.related?.length > 0 && <details className="issue-related"><summary>Связанные элементы ({issue.related.length})</summary>
                      <ul>{issue.related.map((related, index) => <li key={index}><strong>{related.relation}: {related.location}</strong><p>{related.text}</p></li>)}</ul>
                    </details>}
                    <div className="issue-actions">
                      {editable(issue) && <button type="button" className="btn-secondary" disabled={busy !== null} onClick={() => editIssue(issue)}>
                        Редактировать
                      </button>}
                      <button type="button" className="btn-secondary" disabled={busy !== null} onClick={() => removeIssue(issue)}>
                        Удалить
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
              <button type="button" className="btn-secondary" disabled={busy !== null} onClick={() => editIssue()}>
                Добавить замечание
              </button>
            </div>

            <div className="editor-review-actions">
              <button type="button" className="btn-secondary" disabled={busy !== null} onClick={() => run('check', async () => {
                setReport(await checkReport(report.id))
                setFormatted(null)
                setFocus(null)
                setMessage('Проверка завершена')
              })}>Проверить</button>
              <button type="button" className="btn-primary" disabled={busy !== null} onClick={() => run('format', async () => {
                const { missingSections } = await formatReport(report.id)
                setFocus(null)
                setFormatted({ id: reportId })
                setReport((current) => ({ ...current, status: 'fixed', formatted_available: true }))
                setMessage('Исправленная копия готова')
                const unfilled = missingSections
                  .filter((section) => Object.hasOwn(REQUIRED_SECTION_LABELS, section))
                  .map((section) => `«${REQUIRED_SECTION_LABELS[section]}»`)
                if (unfilled.length) {
                  setError(`Не удалось заполнить ${unfilled.length === 1 ? 'раздел' : 'разделы'} ${unfilled.join(' и ')}.`)
                }
              })}>Исправить</button>
              {report.formatted_available && <button type="button" className="btn-secondary" disabled={busy !== null} onClick={() => run('download', async () => {
                download(await getFormattedReport(report.id), `formatted_${report.filename}`)
              })}>Скачать DOCX</button>}
              {report.formatted_available && <button type="button" className="btn-secondary" disabled={busy !== null} onClick={() => run('pdf', async () => {
                download(await getFormattedPdf(report.id), 'formatted_' + report.filename.replace(/\.docx$/i, '.pdf'))
              })}>Скачать PDF</button>}
              {report.formatted_available && <button type="button" className="btn-secondary rule-form-wide"
                disabled={busy !== null} onClick={() => run('compare', async () => {
                  setComparison(await compareReport(report.id))
                })}>
                {busy === 'compare' ? 'Проверяем обе версии…' : 'Сравнить до и после · Бета'}
              </button>}
              <ReportComparison result={comparison} onClose={() => setComparison(null)} />
            </div>
          </>
        ) : (
          <button type="button" className="btn-primary" disabled={busy !== null || selectedRule === null} onClick={handleSave}>
            {busy === 'save' ? 'Сохраняем…' : 'Сохранить отчет'}
          </button>
        )}
        {message && (
          <div className="status-ok editor-notice">
            <span role="status">{message}</span>
            <button
              type="button"
              className="notice-close"
              aria-label="Закрыть уведомление"
              onClick={() => setMessage('')}
            >×</button>
          </div>
        )}
        {error && <p className="status-error" role="alert">{error}</p>}
      </aside>

      <DeleteReportDialog report={confirmDelete ? report : null} onClose={() => setConfirmDelete(false)} onConfirm={handleDeleteReport} />
      <Modal open={filename !== null} onClose={() => setFilename(null)}>
        <form className="rule-form" onSubmit={saveFilename}>
          <h2 className="rule-form-wide">Переименовать отчет</h2>
          <label className="field rule-form-wide">
            <span>Имя файла</span>
            <input value={filename ?? ''} onChange={(event) => setFilename(event.target.value)} required />
          </label>
          {formError && <p className="status-error rule-form-wide" role="alert">{formError}</p>}
          <div className="rule-form-actions rule-form-wide">
            <button type="submit" className="btn-primary" disabled={busy !== null}>Сохранить</button>
          </div>
        </form>
      </Modal>

      <Modal open={issueDraft !== null} onClose={() => setIssueDraft(null)}>
        {issueDraft && (
          <form className="rule-form" onSubmit={saveIssue}>
            <h2 className="rule-form-wide">{issueDraft.id ? 'Редактировать замечание' : 'Добавить замечание'}</h2>
            <p className="hint rule-form-wide">{issueDraft.location ?? (issueDraft.parameter.startsWith('margin_') ? 'Все разделы' : 'Все абзацы основного текста')}. Размер и интервалы до и после абзаца в пт, поля и отступ в см. Для начертания введите «Да» или «Нет», для выравнивания – «По ширине», «По центру», «По левому краю» или «По правому краю».</p>
            {Object.entries(ISSUE_FIELDS).map(([key, label]) => (
              <label className="field rule-form-wide" key={key}>
                <span>{label}</span>
                {key === 'parameter' ? (
                  <select value={issueDraft.parameter} disabled={Boolean(issueDraft.location)} onChange={(event) => setIssueDraft({ ...issueDraft, parameter: event.target.value })}>
                    {[...new Set([...manualFields, issueDraft.parameter])].map((name) => <option key={name} value={name}>{getIssueParameterLabel(name)}</option>)}
                  </select>
                ) : <input value={issueDraft[key]} onChange={(event) => setIssueDraft({ ...issueDraft, [key]: event.target.value })} required />}
              </label>
            ))}
            {formError && <p className="status-error rule-form-wide" role="alert">{formError}</p>}
            <div className="rule-form-actions rule-form-wide">
              <button type="submit" className="btn-primary" disabled={busy !== null}>Сохранить</button>
            </div>
          </form>
        )}
      </Modal>

      <Modal className="rule-settings-dialog" open={creating} onClose={() => setCreating(false)}>
        <RuleForm onSubmit={handleCreateRule} onCancel={() => setCreating(false)} />
      </Modal>
    </main>
  )
}
