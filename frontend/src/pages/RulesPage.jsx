import { useEffect, useState, useSyncExternalStore } from 'react'
import { useSearchParams } from 'react-router-dom'
import Modal from '../components/Modal.jsx'
import RuleForm from '../components/RuleForm.jsx'
import { createRule, deleteRule, getRules, rulesList, updateRule } from '../api.js'

const fmt = (n) => String(n).replace('.', ',')

export default function RulesPage() {
  const [params, setParams] = useSearchParams()
  const rules = useSyncExternalStore(rulesList.subscribe, rulesList.getSnapshot)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState(null)
  const [deleting, setDeleting] = useState(null)
  const creating = params.get('new') === '1'

  useEffect(() => {
    let active = true
    getRules()
      .catch((err) => { if (active) setError(err.message) })
    return () => { active = false }
  }, [])

  function closeForm() {
    if (creating) setParams({})
    setEditing(null)
  }

  async function save(data) {
    await (editing ? updateRule(editing.id, data) : createRule(data))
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
    <main className="rules-page">
      <div className="rules-head">
        {!creating && (
          <button type="button" className="btn-primary" onClick={() => setParams({ new: '1' })}>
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
      {rules?.length === 0 && !error && (
        <div className="rule-card">
          <div className="rule-card-head"><h2>Правил пока нет</h2></div>
          <p>Создайте правило, чтобы задать параметры оформления.</p>
        </div>
      )}

      <ul className="rule-cards">
        {rules?.map((rule) => (
          <li key={rule.id} className="rule-card">
            <div className="rule-card-head">
              <h2>{rule.name}</h2>
              <span className={`badge${rule.owner_id === null ? '' : ' is-own'}`}>
                {rule.owner_id === null ? 'Встроенное' : 'Мое'}
              </span>
            </div>
            <p>
              Поля (л / п / в / н): {fmt(rule.margin_left)} / {fmt(rule.margin_right)} /{' '}
              {fmt(rule.margin_top)} / {fmt(rule.margin_bottom)} см
            </p>
            <p>
              {rule.font_name}, {rule.font_size} pt · интервал {fmt(rule.line_spacing)} · отступ{' '}
              {fmt(rule.first_line_indent)} см
            </p>
            <p>Заголовки: {rule.heading_font_name}, {rule.heading_font_size} pt</p>
            {rule.owner_id !== null && (
              <div className="panel-actions">
                <button type="button" className="btn-secondary" disabled={deleting !== null} onClick={() => setEditing(rule)}>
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
    </main>
  )
}
