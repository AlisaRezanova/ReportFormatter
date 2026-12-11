import { useState } from 'react'
import Modal from './Modal.jsx'
import FolderList from './FolderList.jsx'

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
        <h2 className="rule-form-wide">Переместить в папку</h2>
        <span className="rule-form-wide move-name">{name}</span>
        <div className="rule-form-wide"><FolderList picker folders={folders} value={destination} onChange={setDestination} /></div>
        {error && <p className="status-error rule-form-wide" role="alert">{error}</p>}
        <div className="rule-form-actions rule-form-wide">
          <button type="button" className="btn-secondary" disabled={busy} onClick={() => setOpen(false)}>Отмена</button>
          <button type="submit" className="btn-primary" disabled={busy || destination === folderId}>Переместить</button>
        </div>
      </form>
    </Modal>
  </>
}
