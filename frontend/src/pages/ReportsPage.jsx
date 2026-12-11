import DeleteReportDialog from '../components/DeleteReportDialog.jsx'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { deleteReport, foldersList, getFolders, getFormattedReport, getReports, reportsList, updateReport } from '../api.js'
import Modal from '../components/Modal.jsx'
import IssueSource from '../components/IssueSource.jsx'
import { getIssueParameterLabel } from '../reportIssues.js'
import FolderBrowser from '../components/FolderBrowser.jsx'
import MoveToFolder from '../components/MoveToFolder.jsx'
import { folderFromParams } from '../folders.js'

const statuses = {
  uploaded: { label: 'Загружен', icon: '↑' },
  checked: { label: 'Проверен', icon: '✓' },
  fixed: { label: 'Создана копия', icon: '✓' },
  failed: { label: 'Ошибка обработки', icon: '!' },
}

const dateFormat = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'long' })

function ReportDate({ value }) {
  return <time dateTime={value}>{dateFormat.format(new Date(value))}</time>
}

function ReportStatus({ value }) {
  const status = statuses[value] ?? { label: 'Неизвестный статус', icon: '?' }
  return (
    <span className={`badge report-status report-status--${value}`}>
      <span aria-hidden="true">{status.icon}</span> {status.label}
    </span>
  )
}

function ReportDetails({ report, onClose }) {
  return (
    <section className="rule-card report-details">
      <h2 id="report-details-title">{report.filename}</h2>
      <dl className="report-fields">
        <div>
          <dt>Дата загрузки</dt>
          <dd><ReportDate value={report.created_at} /></dd>
        </div>
        <div>
          <dt>Статус</dt>
          <dd><ReportStatus value={report.status} /></dd>
        </div>
      </dl>

      <h3>Замечания</h3>
      {report.issues.length === 0 ? (
        <p>{report.status === 'checked' ? 'Замечаний нет.' : 'Сохраненных замечаний нет.'}</p>
      ) : (
        <ul className="report-issues">
          {report.issues.map((issue) => (
            <li key={issue.id}>
              <div className="issue-title">
                <strong>{getIssueParameterLabel(issue.parameter)}</strong>
                <IssueSource issue={issue} />
              </div>
              {issue.kind === 'limitation' && <p className="hint">Ограничение проверки, требуется ручная проверка</p>}
              <dl className="report-fields">
                <div><dt>Ожидаемое значение</dt><dd>{issue.expected}</dd></div>
                <div><dt>Фактическое значение</dt><dd>{issue.actual}</dd></div>
                {issue.location && <div><dt>Место</dt><dd>{issue.location}</dd></div>}
              </dl>
              {issue.related?.length > 0 && <details className="issue-related"><summary>Связанные элементы ({issue.related.length})</summary>
                <ul>{issue.related.map((related, index) => <li key={index}><strong>{related.relation}: {related.location}</strong><p>{related.text}</p></li>)}</ul>
              </details>}
            </li>
          ))}
        </ul>
      )}

      <div className="report-actions">
        <Link to={`/editor?report=${report.id}`} className="btn-secondary report-link">Открыть документ</Link>
        <button type="button" className="btn-secondary" onClick={onClose}>Закрыть</button>
      </div>
    </section>
  )
}

export default function ReportsPage() {
  const [params, setParams] = useSearchParams()
  const folderId = folderFromParams(params)
  const reports = useSyncExternalStore(reportsList.subscribe, reportsList.getSnapshot)
  const folders = useSyncExternalStore(foldersList.subscribe, foldersList.getSnapshot) ?? []
  const visibleReports = reports?.filter((report) => (report.folder_id ?? null) === folderId)
  const [moveStatus, setMoveStatus] = useState(null)
  const [loadError, setLoadError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [detailsId, setDetailsId] = useState(null)
  const details = reports?.find((report) => report.id === detailsId)
  const [pendingDelete, setPendingDelete] = useState(null)
  const [deleting, setDeleting] = useState(null)
  const [deleteError, setDeleteError] = useState(null)

  useEffect(() => {
    let active = true
    getReports()
      .catch((err) => { if (active) setLoadError(err.message) })
    getFolders().catch((err) => { if (active) setLoadError(err.message) })
    return () => { active = false }
  }, [attempt])

  async function dropReport(id, target) {
    const report = visibleReports?.find((item) => item.id === id)
    if (!report || report.folder_id === target) return
    const name = folders.find((item) => item.id === target)?.name ?? 'Без папки'
    try {
      await updateReport(id, { folder_id: target })
      setMoveStatus({ text: `«${report.filename}» перемещен в «${name}»` })
    } catch (err) {
      setMoveStatus({ error: true, text: err.message })
    }
  }

  function retry() {
    setLoadError('')
    setAttempt((value) => value + 1)
  }

  async function remove(report) {
    setDeleting(report.id)
    setDeleteError(null)
    try {
      await deleteReport(report.id)
    } catch (err) {
      setDeleteError({ id: report.id, message: err.message })
    } finally {
      setDeleting(null)
    }
  }

  function closeDetails() {
    setDetailsId(null)
  }

  return (
    <main className="rules-page library-page" aria-label="Мои отчеты">
      <FolderBrowser onDropReport={dropReport} folders={folders} selected={folderId} onSelect={(id) => {
        setMoveStatus(null)
        setParams(id === null ? {} : { folder: id })
      }} />
      <div className="library-content">
        <div className="rules-head">
          <Link to="/" className="btn-primary report-link">Загрузить отчет</Link>
        </div>

        {moveStatus && <p role="status" className={moveStatus.error ? 'status-error' : 'hint'}>{moveStatus.text}</p>}
        {loadError && (
          <div className="rule-card report-state">
            <p className="status-error" role="alert">Не удалось загрузить отчеты. {loadError}</p>
            <button type="button" className="btn-secondary" onClick={retry}>Повторить</button>
          </div>
        )}
        {!reports && !loadError && <p className="rule-card hint" role="status">Загружаем отчеты…</p>}
        {visibleReports?.length === 0 && (
          <div className="rule-card">
            <div className="rule-card-head"><h2>В этой папке пока нет отчетов</h2></div>
            <p>Загрузите документ .docx, чтобы начать работу.</p>
          </div>
        )}

        {visibleReports?.length > 0 && (
          <ul className="rule-cards">
            {visibleReports.map((report) => (
              <li key={report.id} className="rule-card report-card" draggable={folders.length > 0}
                onDragStart={(event) => {
                  event.dataTransfer.effectAllowed = 'move'
                  event.dataTransfer.setData('application/x-report-id', String(report.id))
                }}>
                <div className="rule-card-head">
                  <h2>{report.filename}</h2>
                  <ReportStatus value={report.status} />
                </div>
                <p>Загружен <ReportDate value={report.created_at} /></p>
                {(report.status === 'checked' || (report.status === 'fixed' && report.issues.length > 0)) && (
                  <p>Замечаний: {report.issues.filter((issue) => issue.kind !== 'limitation').length}
                    {report.issues.some((issue) => issue.kind === 'limitation') && ` · Ограничений проверки: ${report.issues.filter((issue) => issue.kind === 'limitation').length}`}</p>
                )}
                <div className="report-actions">
                  <MoveToFolder folders={folders} folderId={report.folder_id} name={report.filename} onMove={(id) => updateReport(report.id, { folder_id: id })} />
                  {report.formatted_available && <button type="button" className="btn-secondary" onClick={async () => {
                    try {
                      const blob = await getFormattedReport(report.id)
                      const url = URL.createObjectURL(blob), link = document.createElement('a')
                      link.href = url; link.download = `formatted_${report.filename}`; link.click()
                      setTimeout(() => URL.revokeObjectURL(url), 1000)
                    } catch (err) { setDeleteError({ id: report.id, message: err.message }) }
                  }}>Скачать исправленный DOCX</button>}
                  <button type="button" className="btn-secondary" disabled={deleting === report.id} onClick={() => setDetailsId(report.id)}>
                    Подробнее
                  </button>
                  <button type="button" className="btn-secondary" disabled={deleting !== null} onClick={() => setPendingDelete(report)}>
                    {deleting === report.id ? 'Удаляем…' : 'Удалить'}
                  </button>
                </div>
                {deleteError?.id === report.id && (
                  <p className="status-error" role="alert">{deleteError.message}</p>
                )}
              </li>
            ))}
          </ul>
        )}

        <DeleteReportDialog report={pendingDelete} onClose={() => setPendingDelete(null)} onConfirm={remove} />
        <Modal open={Boolean(details)} onClose={closeDetails} labelledBy="report-details-title">
          {details && <ReportDetails report={details} onClose={closeDetails} />}
        </Modal>
      </div>
    </main>
  )
}
