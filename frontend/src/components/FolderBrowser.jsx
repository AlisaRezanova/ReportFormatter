import { useState } from 'react'
import { createFolder, deleteFolder, updateFolder } from '../api.js'
import FolderList from './FolderList.jsx'
import Modal from './Modal.jsx'

export default function FolderBrowser({ folders, selected, onSelect, onChange, onDropReport }) {
  const [expanded, setExpanded] = useState(false)
  const [actions, setActions] = useState(false)
  const [dialog, setDialog] = useState(null)
  const [name, setName] = useState('')
  const [destination, setDestination] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const current = folders.find((item) => item.id === selected)

  function open(mode) {
    setActions(false)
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
    <div className="folder-heading">
      <h2>Папки</h2>
      <button className="folder-toggle" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
        <span>{current?.name ?? 'Без папки'}</span>{expanded ? '⌃' : '⌄'}
      </button>
      <button className="folder-tool" disabled={busy} onClick={() => open('new')}
        title={current ? 'Создать подпапку' : 'Создать папку'} aria-label={current ? 'Создать подпапку' : 'Создать папку'}>+</button>
      {current && <button className="folder-tool" aria-expanded={actions} aria-label="Действия с папкой"
        onClick={() => setActions(!actions)}>…</button>}
    </div>
    {actions && current && <div className="folder-actions">
      <button disabled={busy} onClick={() => open('rename')}>Переименовать</button>
      <button disabled={busy} onClick={() => open('move')}>Переместить</button>
      <button disabled={busy} onClick={() => { setActions(false); remove() }}>Удалить папку</button>
    </div>}
    <div className={expanded ? 'folder-tree expanded' : 'folder-tree'}>
      <FolderList folders={folders} value={selected} onDropReport={onDropReport} onChange={(id) => {
        setExpanded(false)
        setActions(false)
        onSelect(id)
      }} />
    </div>
    {error && !dialog && <p className="status-error" role="alert">{error}</p>}
    <Modal labelledBy="folder-dialog-title" open={dialog !== null} onClose={() => { if (!busy) setDialog(null) }}>
      <form className="rule-form" onSubmit={save}>
        <h2 id="folder-dialog-title" className="rule-form-wide">{dialog === 'new' ? 'Новая папка' : dialog === 'rename' ? 'Переименовать папку' : 'Переместить папку'}</h2>
        {dialog === 'new' && current && <span className="rule-form-wide hint">В папке «{current.name}»</span>}
        <fieldset className="rule-form-wide folder-dialog-fields" disabled={busy}>
          {dialog === 'move' ? <FolderList picker folders={folders} value={destination} onChange={setDestination} excludedId={current?.id} />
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
