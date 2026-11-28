import { useEffect, useRef, useState } from 'react'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'

export default function PdfDocument({ url }) {
  const viewport = useRef(null)
  const controls = useRef(null)
  const [zoom, setZoom] = useState(null)
  const [error, setError] = useState(false)

  useEffect(() => {
    const container = viewport.current
    const controller = new AbortController()
    const { signal } = controller
    const initialPixelRatio = window.devicePixelRatio || 1
    let viewer
    let task
    let documentScale = null
    let pageScaleRatio = 1

    function updateForBrowserZoom() {
      if (documentScale === null) return
      const ratio = initialPixelRatio / (window.devicePixelRatio || 1)
      if (ratio === pageScaleRatio) return
      pageScaleRatio = ratio
      // Keep the document at the same physical scale when the browser zoom changes.
      viewer.currentScale = documentScale * pageScaleRatio
    }

    function fit() {
      pageScaleRatio = initialPixelRatio / (window.devicePixelRatio || 1)
      viewer.currentScaleValue = 'page-width'
      const fittedScale = viewer.currentScale
      documentScale = fittedScale / pageScaleRatio
      viewer.currentScale = fittedScale
      setZoom(Math.round(documentScale * 100))
    }

    function zoomBy(factor, origin) {
      if (documentScale === null) return
      updateForBrowserZoom()
      const next = Math.max(0.25, Math.min(4, documentScale * factor))
      if (next === documentScale) return
      viewer.updateScale({ scaleFactor: next / documentScale, drawingDelay: 120, origin })
      documentScale = viewer.currentScale / pageScaleRatio
      setZoom(Math.round(documentScale * 100))
    }

    container.addEventListener('wheel', (event) => {
      if (documentScale === null || (!event.ctrlKey && !event.metaKey)) return
      event.preventDefault()
      if (event.deltaY) zoomBy(event.deltaY < 0 ? 1.12 : 1 / 1.12, [event.clientX, event.clientY])
    }, { passive: false, signal })
    window.addEventListener('resize', updateForBrowserZoom, { signal })

    async function load() {
      try {
        const pdf = await import('pdfjs-dist')
        const [{ EventBus, PDFViewer }] = await Promise.all([
          import('pdfjs-dist/web/pdf_viewer.mjs'),
          import('pdfjs-dist/web/pdf_viewer.css'),
        ])
        if (signal.aborted) return
        pdf.GlobalWorkerOptions.workerSrc = workerUrl

        const events = new EventBus()
        viewer = new PDFViewer({
          container,
          eventBus: events,
          abortSignal: signal,
          annotationMode: pdf.AnnotationMode.DISABLE,
          enableAutoLinking: false,
        })
        events.on('pagesinit', fit, { signal })
        events.on('pagerendered', ({ error }) => {
          if (error) setError(true)
        }, { signal })
        task = pdf.getDocument({ url, useWasm: false })
        const document = await task.promise
        if (signal.aborted) return
        controls.current = { fit, zoomBy }
        viewer.setDocument(document)
      } catch {
        if (!signal.aborted) setError(true)
      }
    }
    void load()

    return () => {
      controls.current = null
      viewer?.setDocument(null)
      controller.abort()
      task?.destroy().catch(() => {})
    }
  }, [url])

  return (
    <div className="doc-preview pdf-frame">
      <div className="pdf-zoom" role="group" aria-label="Масштаб PDF">
        <button type="button" disabled={zoom === null} onClick={() => controls.current?.zoomBy(1 / 1.12)} aria-label="Уменьшить PDF">−</button>
        <button type="button" disabled={zoom === null} onClick={() => controls.current?.fit()} title="По ширине" aria-label="Подогнать PDF по ширине">
          {zoom === null ? '…' : `${zoom}%`}
        </button>
        <button type="button" disabled={zoom === null} onClick={() => controls.current?.zoomBy(1.12)} aria-label="Увеличить PDF">+</button>
      </div>
      <div ref={viewport} className="pdf-scroll" role="region" aria-label="Страницы PDF" tabIndex={0}>
        {error && <p className="status-error" role="alert">Не удалось показать PDF в редакторе.</p>}
        <div className="pdfViewer" />
      </div>
    </div>
  )
}
