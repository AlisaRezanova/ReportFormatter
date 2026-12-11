import { useState } from 'react'
import { createFolder, deleteFolder, updateFolder } from '../api.js'
import { folderTrail } from '../folders.js'
import FolderSelect from './FolderSelect.jsx'
import Modal from './Modal.jsx'

export default function FolderBrowser({ folders, selected, onSelect, onChange }) {
  const [dialog, setDialog] = useState(null)
  const [name, setName] = useState('')
  const [destination, setDestination] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const current = folders.find((item) => item.id === selected)

  function open(mode) {
    setError(''); setName(mode === 'rename' ? current.name : '')
    setDestination(current?.parent_id ?? null)
    setDialog(mode)
  }

  async function save(event) {
    event.preventDefault()
    if (dialog !== 'move' && !name.trim()) { setError('Введите название папки'); return }
    setBusy(true); setError('')
    try {
      if (dialog === 'new') await createFolder({ name: name.trim(), parent_id: selected })
      else if (dialog === 'rename') await updateFolder(current.id, { name: name.trim() })
      else await updateFolder(current.id, { parent_id: destination })
      setDialog(null)
      await onChange?.()
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }

  async function remove() {
    if (!window.confirm(`Удалить папку «${current.name}»? Ее содержимое и подпапки будут перенесены в родительскую папку.`)) return
    setBusy(true); setError('')
    try {
      const parent = current.parent_id
      await deleteFolder(current.id)
      onSelect(parent)
      await onChange?.()
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }

  return <section className="folder-browser" aria-label="Личные папки">
    {folders.length > 0 && <nav className="folder-breadcrumbs" aria-label="Путь к папке">
      <button type="button" className={selected === null ? 'is-selected' : ''} onClick={() => onSelect(null)}>Без папки</button>
      {folderTrail(folders, selected).map((folder) => <span key={folder.id}><span aria-hidden="true"> / </span>
        <button type="button" aria-current={folder.id === selected ? 'location' : undefined} onClick={() => onSelect(folder.id)}>{folder.name}</button></span>)}
    </nav>}
    <div className="folder-actions">
      <button type="button" className="btn-secondary" disabled={busy} onClick={() => open('new')}>
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
          <path d="M2 5h7l2 2h11v13H2Z M12 10v7m-3.5-3.5h7" />
        </svg>
        Создать папку
      </button>
      {current && <>
        <button type="button" className="btn-secondary" disabled={busy} onClick={() => open('rename')}>Переименовать</button>
        <button type="button" className="btn-secondary" disabled={busy} onClick={() => open('move')}>Переместить</button>
        <button type="button" className="btn-secondary" disabled={busy} onClick={remove}>Удалить папку</button>
      </>}
    </div>
    <ul className="folder-children">
      {folders.filter((folder) => folder.parent_id === selected).sort((a, b) => a.name.localeCompare(b.name, 'ru')).map((folder) => <li key={folder.id}>
        <button type="button" onClick={() => onSelect(folder.id)}><svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M3 7V5h6l2 2h10v13H3Z" fill="none" stroke="currentColor" strokeWidth="1.5" /></svg>{folder.name}</button>
      </li>)}
    </ul>
    {error && !dialog && <p className="status-error" role="alert">{error}</p>}
    <Modal labelledBy="folder-dialog-title" open={dialog !== null} onClose={() => { if (!busy) setDialog(null) }}>
      <form className="rule-form" onSubmit={save}>
        <h2 id="folder-dialog-title" className="rule-form-wide">{dialog === 'new' ? 'Новая папка' : dialog === 'rename' ? 'Переименовать папку' : 'Переместить папку'}</h2>
        <fieldset className="rule-form-wide folder-dialog-fields" disabled={busy}>
          {dialog === 'move' ? <FolderSelect folders={folders} value={destination} onChange={setDestination} excludedId={current?.id} label="Куда переместить папку" />
            : <label className="field"><span>Название папки</span><input value={name} maxLength={100} onChange={(event) => setName(event.target.value)} autoFocus required /></label>}
          {error && <p className="status-error" role="alert">{error}</p>}
          <div className="rule-form-actions">
            <button type="button" className="btn-secondary" onClick={() => setDialog(null)}>Отмена</button>
            <button type="submit" className="btn-primary">Сохранить папку</button>
          </div>
        </fieldset>
      </form>
    </Modal>
  </section>
}
