import { useEffect, useState, useSyncExternalStore } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import Modal from '../components/Modal.jsx'
import RuleForm from '../components/RuleForm.jsx'
import { createRule, deleteRule, deleteRuleDraft, foldersList, getFolders, getRuleDrafts, getRules, moveRule, moveRuleDraft, rulesList, updateRule } from '../api.js'
import { isSupported } from '../profileRequirements.js'
import FolderBrowser from '../components/FolderBrowser.jsx'
import MoveToFolder from '../components/MoveToFolder.jsx'
import { folderFromParams } from '../folders.js'

const fmt = (n) => String(n).replace('.', ',')

export default function RulesPage() {
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const rules = useSyncExternalStore(rulesList.subscribe, rulesList.getSnapshot)
  const folders = useSyncExternalStore(foldersList.subscribe, foldersList.getSnapshot) ?? []
  const folderId = folderFromParams(params)
  const visibleRules = rules?.filter((item) => item.owner_id === null ? folderId === null : item.folder_id === folderId)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState(null)
  const [deleting, setDeleting] = useState(null)
  const [drafts, setDrafts] = useState([])
  const creating = params.get('new') === '1'

  useEffect(() => {
    let active = true
    getRules()
      .catch((err) => { if (active) setError(err.message) })
    getFolders().catch((err) => { if (active) setError(err.message) })
    getRuleDrafts().then((items) => { if (active) setDrafts(items) })
      .catch((err) => { if (active) setError(err.message) })
    return () => { active = false }
  }, [])

  function closeForm() {
    if (creating) setParams((current) => { const next = new URLSearchParams(current); next.delete('new'); return next })
    setEditing(null)
  }

  async function save(data) {
    await (editing ? updateRule(editing.id, data) : createRule({ ...data, folder_id: folderId }))
    closeForm()
  }

  async function remove(rule) {
    if (!window.confirm(`Удалить правило «${rule.name}»?`)) return
    setDeleting(rule.id)
    setError('')
    try {
      await deleteRule(rule.id)
    } catch (err) {
      setError(err.message)
    } finally {
      setDeleting(null)
    }
  }

  return (
    <main className="rules-page library-page">
      <FolderBrowser folders={folders} selected={folderId} onSelect={(id) => setParams(id === null ? {} : { folder: id })}
        onChange={async () => setDrafts(await getRuleDrafts())} />
      <div className="library-content">
        <div className="rules-head">
          <Link className="btn-primary" to={`/rules/import${folderId === null ? '' : `?folder=${folderId}`}`}>Создать из методички или образца</Link>
          {!creating && (
            <button type="button" className="btn-secondary" onClick={() => setParams((current) => { const next = new URLSearchParams(current); next.set('new', '1'); return next })}>
              + Новое правило
            </button>
          )}
        </div>

        <Modal open={creating || editing !== null} onClose={closeForm}>
          <RuleForm key={editing?.id ?? 'new'} rule={editing} onSubmit={save} onCancel={closeForm} />
        </Modal>

        {error && (
          <p className="status-error" role="alert">
            {error}
          </p>
        )}
        {rules === null && !error && <p className="hint">Загружаем…</p>}
        {drafts.some((item) => item.folder_id === folderId) && <section className="rule-drafts">
          <h2>Черновики требуют проверки</h2>
          <ul>{drafts.filter((item) => item.folder_id === folderId).map((draft) => <li key={draft.id}>
            <div><Link to={`/rules/drafts/${draft.id}`}>{draft.name}</Link><p className="hint">{draft.source_name} · Предложений: {draft.requirements.length}</p></div>
            <MoveToFolder folders={folders} folderId={draft.folder_id} name={draft.name} onMove={async (id) => {
              const updated = await moveRuleDraft(draft.id, id)
              setDrafts((current) => current.map((item) => item.id === draft.id ? updated : item))
            }} />
            <button type="button" className="btn-secondary" disabled={deleting !== null} onClick={async () => {
              if (!window.confirm(`Удалить черновик «${draft.name}»?`)) return
              setDeleting(`draft-${draft.id}`)
              try { await deleteRuleDraft(draft.id); setDrafts((current) => current.filter((item) => item.id !== draft.id)) }
              catch (err) { setError(err.message) } finally { setDeleting(null) }
            }}>Удалить черновик</button>
          </li>)}</ul>
        </section>}
        {visibleRules?.length === 0 && !error && (
          <div className="rule-card">
            <div className="rule-card-head"><h2>В этой папке пока нет правил</h2></div>
            <p>Создайте правило, чтобы задать параметры оформления.</p>
          </div>
        )}

        <ul className="rule-cards">
          {visibleRules?.map((rule) => (
            <li key={rule.id} className="rule-card">
              <div className="rule-card-head">
                <h2>{rule.name}</h2>
                <span className={`badge${rule.owner_id === null ? '' : ' is-own'}`}>
                  {rule.organization_id ? 'Организация' : rule.owner_id === null ? 'Встроенное' : 'Мое'}
                </span>
              </div>
              {rule.requirements !== null ? <>
                <p>Источник: {rule.source_name}</p>
                <p>Принятых правил: {rule.requirements.filter((item) => item.decision === 'accept' && isSupported(item)).length}</p>
                <p className="hint">Остальные параметры не проверяются и не исправляются</p>
              </> : <><p>
                Поля (л / п / в / н): {fmt(rule.margin_left)} / {fmt(rule.margin_right)} /{' '}
                {fmt(rule.margin_top)} / {fmt(rule.margin_bottom)} см
              </p>
              <p>
                {rule.font_name}, {rule.font_size} pt · интервал {fmt(rule.line_spacing)} · отступ{' '}
                {fmt(rule.first_line_indent)} см
              </p>
              <p>Заголовки: {rule.heading_font_name}, {rule.heading_font_size} pt</p></>}
              {rule.owner_id !== null && (
                <div className="panel-actions">
                  <MoveToFolder folders={folders} folderId={rule.folder_id} name={rule.name} onMove={(id) => moveRule(rule.id, id)} />
                  <button type="button" className="btn-secondary" disabled={deleting !== null} onClick={() => rule.requirements !== null ? navigate(`/rules/${rule.id}/review`) : setEditing(rule)}>
                    Редактировать
                  </button>
                  <button type="button" className="btn-secondary" disabled={deleting !== null} onClick={() => remove(rule)}>
                    Удалить
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      </div>
    </main>
  )
}
