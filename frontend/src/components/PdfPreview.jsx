import { useEffect, useState } from 'react'
import { getFormattedPdf, getReportPreview, previewDocument } from '../api.js'
import PdfDocument from './PdfDocument.jsx'

export default function PdfPreview({ file, corrected, reportId, filename, focus }) {
  const source = corrected ?? file ?? reportId
  const [preview, setPreview] = useState(null)
  const [attempt, setAttempt] = useState(0)
  const current = preview?.source === source ? preview : null

  useEffect(() => {
    let active = true
    let url

    queueMicrotask(async () => {
      if (!active || source == null) return
      try {
        const loadReport = corrected ? getFormattedPdf : getReportPreview
        const pdf = file ? await previewDocument(file) : await loadReport(reportId)
        if (!active) return
        url = URL.createObjectURL(pdf)
        setPreview({ source, url })
      } catch (error) {
        if (active) setPreview({ source, error: error.message })
      }
    })

    return () => {
      active = false
      if (url) URL.revokeObjectURL(url)
    }
  }, [source, file, corrected, reportId, attempt])

  return (
    <section className="editor-preview" aria-label="Предпросмотр документа">
      <div className="editor-toolbar">
        <p className="editor-filename">{filename}</p>
        {current?.url && (
          <a className="btn-secondary report-link" href={current.url} target="_blank" rel="noreferrer">
            Открыть PDF
          </a>
        )}
      </div>
      {current?.url ? (
        <PdfDocument key={current.url} url={current.url} focus={focus} />
      ) : (
        <div className="doc-preview preview-status">
          {current?.error ? (
            <>
              <p className="status-error" role="alert">{current.error}</p>
              <button type="button" className="btn-secondary" onClick={() => {
                setPreview(null)
                setAttempt((value) => value + 1)
              }}>Повторить</button>
            </>
          ) : <p className="hint" role="status">Готовим PDF…</p>}
        </div>
      )}
    </section>
  )
}
