import { useEffect, useState } from 'react'
import { assignMember, createOrganization, getAdminOverview, getOrganization, publishRule,
  removeMember, rulesList, withdrawRule } from '../api.js'

function OrganizationPanel({ organization, globalAdmin }) {
  const [data, setData] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [email, setEmail] = useState('')
  const [admin, setAdmin] = useState(false)
  const [source, setSource] = useState('')
  const { id } = organization

  useEffect(() => {
    let active = true
    getOrganization(id).then((value) => { if (active) setData(value) })
      .catch((err) => { if (active) setError(err.message) })
    return () => { active = false }
  }, [id])

  async function change(action, success) {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await action()
      rulesList.clear()
      setData(await getOrganization(id))
      setMessage(success)
      return true
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  if (!data) return <p role="status">{error || 'Загружаем организацию…'}</p>
  const available = data.personal.filter((item) => !data.rules.some((rule) => rule.source_id === item.id))
  return <>
    {error && <p className="status-error" role="alert">{error}</p>}
    {message && <p className="status-ok" role="status">{message}</p>}
    <div className="admin-sections">
      {globalAdmin && <section className="admin-section">
        <h2>Участники · {data.members.length}</h2>
        <form onSubmit={async (event) => {
          event.preventDefault()
          if (data.members.some((item) => item.email === email.trim())) {
            setError('Участник уже в организации. Измените роль в списке ниже.')
            return
          }
          if (await change(() => assignMember(id, email.trim(), admin), 'Участник добавлен')) {
            setEmail('')
            setAdmin(false)
          }
        }}>
          <label className="field">Почта зарегистрированного пользователя
            <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label><input type="checkbox" checked={admin} onChange={(e) => setAdmin(e.target.checked)} /> Администратор организации</label>
          <button className="btn-secondary" disabled={busy}>Добавить участника</button>
        </form>
        {data.members.map((item) => <div className="org-row" key={item.id}>
          <strong>{item.email}</strong>
          <span className="hint">{item.organization_admin ? 'Администратор организации' : 'Участник'}</span>
          <div>
            <button className="btn-secondary" disabled={busy} onClick={() => change(
              () => assignMember(id, item.email, !item.organization_admin), 'Роль в организации изменена'
            )}>{item.organization_admin ? 'Снять права' : 'Назначить администратором'}</button>
            <button className="btn-secondary" disabled={busy} onClick={() => {
              if (window.confirm(`Исключить ${item.email} из организации? Прежние отчеты сохранятся.`)) {
                change(() => removeMember(id, item.id), 'Участник исключен')
              }
            }}>Исключить</button>
          </div>
        </div>)}
      </section>}
      <section className="admin-section">
        <h2>Правила организации · {data.rules.length}</h2>
        <p>Участники получат копию правила вместе с источниками требований. В прежних отчетах сохранится исходная версия.</p>
        {available.length > 0 ? <form onSubmit={async (event) => {
          event.preventDefault()
          if (await change(() => publishRule(id, source), 'Правило опубликовано')) setSource('')
        }}>
          <label className="field">Мое правило
            <select required value={source} onChange={(e) => setSource(e.target.value)}>
              <option value="">Выберите правило</option>
              {available.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>
          <button className="btn-primary" disabled={busy || !source}>Опубликовать копию</button>
        </form> : <p className="hint">Для новой публикации создайте личное правило в разделе правил.</p>}
        {data.rules.map((item) => <div key={item.id} className="org-row">
          <strong>{item.name}</strong>
          <div>
            {item.source_id && <button className="btn-secondary" disabled={busy} onClick={() => change(
              () => publishRule(id, item.source_id), 'Версия обновлена'
            )}>Обновить из моего правила</button>}
            <button className="btn-secondary" disabled={busy} onClick={() => {
              if (window.confirm(`Снять с публикации «${item.name}»?`)) {
                change(() => withdrawRule(id, item.id), 'Правило снято с публикации')
              }
            }}>Снять с публикации</button>
          </div>
        </div>)}
      </section>
    </div>
  </>
}

export default function AdminPage() {
  const [overview, setOverview] = useState(null)
  const [selected, setSelected] = useState(null)
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    let active = true
    getAdminOverview().then((data) => { if (active) setOverview(data) })
      .catch((err) => { if (active) setError(err.message) })
    return () => { active = false }
  }, [])
  const organization = overview?.organizations.find((item) => item.id === selected) ?? overview?.organizations[0]
  return <main className="admin-page">
    <h1>Администрирование</h1>
    {error && <p className="status-error" role="alert">{error}</p>}
    {!overview && !error && <p role="status">Загружаем организации…</p>}
    {overview?.global_admin && <section className="admin-section org-toolbar">
      {organization && <label className="field">Текущая организация
        <select value={organization.id} onChange={(event) => setSelected(Number(event.target.value))}>
          {overview.organizations.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      </label>}
      <form onSubmit={async (event) => {
        event.preventDefault()
        setBusy(true)
        setError('')
        try {
          const item = await createOrganization(name.trim())
          setOverview({ ...overview, organizations: [...overview.organizations, item] })
          setSelected(item.id)
          setName('')
        } catch (err) { setError(err.message) } finally { setBusy(false) }
      }}>
        <label className="field">Новая организация<input required maxLength={120} value={name} onChange={(event) => setName(event.target.value)} /></label>
        <button className="btn-secondary" disabled={busy || !name.trim()}>Создать</button>
      </form>
    </section>}
    {!overview?.global_admin && organization && <h2>{organization.name}</h2>}
    {organization && <OrganizationPanel key={organization.id} organization={organization} globalAdmin={overview.global_admin} />}
    {overview?.global_admin && <details className="admin-section admin-services">
      <summary>Состояние сервисов</summary>
      <p>Проверка доступности обработки документов и модели в разработке.</p>
    </details>}
  </main>
}
