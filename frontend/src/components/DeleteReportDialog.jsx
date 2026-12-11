import Modal from './Modal.jsx'

export default function DeleteReportDialog({ report, onClose, onConfirm }) {
  return (
    <Modal open={Boolean(report)} onClose={onClose} labelledBy="delete-report-title">
      <section className="rule-form delete-report-dialog">
        <h2 id="delete-report-title">Удалить отчет?</h2>
        <p className="rule-form-wide">
          Отчет <strong>«{report?.filename}»</strong>, его исправленная копия и все замечания будут удалены.
          Восстановить их не получится.
        </p>
        <div className="rule-form-actions rule-form-wide">
          <button type="button" className="btn-secondary" autoFocus onClick={onClose}>Отмена</button>
          <button type="button" className="btn-secondary confirm-delete" onClick={() => {
            onClose()
            onConfirm(report)
          }}>Удалить отчет</button>
        </div>
      </section>
    </Modal>
  )
}
