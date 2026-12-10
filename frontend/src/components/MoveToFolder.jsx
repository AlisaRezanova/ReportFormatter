import { useState } from 'react'
import Modal from './Modal.jsx'
import FolderSelect from './FolderSelect.jsx'

export default function MoveToFolder({ folders, folderId, name, onMove, disabled = false }) {
  const [open, setOpen] = useState(false)
  const [destination, setDestination] = useState(folderId)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  return <>
    <button type="button" className="btn-secondary" disabled={disabled || busy} onClick={() => { setDestination(folderId); setError(''); setOpen(true) }}>Переместить</button>
    <Modal open={open} onClose={() => { if (!busy) setOpen(false) }}>
      <form className="rule-form" onSubmit={async (event) => {
        event.preventDefault(); setBusy(true); setError('')
        try { await onMove(destination); setOpen(false) } catch (err) { setError(err.message) } finally { setBusy(false) }
      }}>
        <h2 className="rule-form-wide">Переместить «{name}»</h2>
        <div className="rule-form-wide"><FolderSelect folders={folders} value={destination} onChange={setDestination} disabled={busy} label="Папка назначения" /></div>
        {error && <p className="status-error rule-form-wide" role="alert">{error}</p>}
        <div className="panel-actions rule-form-wide"><button type="button" className="btn-secondary" disabled={busy} onClick={() => setOpen(false)}>Отмена</button><button type="submit" className="btn-primary" disabled={busy}>Переместить</button></div>
      </form>
    </Modal>
  </>
}
