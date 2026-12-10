import { useEffect, useState } from 'react'
import { getAdminOverview } from '../api.js'

export default function AdminPage() {
  const [sections, setSections] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    getAdminOverview().then((data) => { if (active) setSections(data.sections) })
      .catch((err) => { if (active) setError(err.message) })
    return () => { active = false }
  }, [])
  return <main className="admin-page">
    <h1>Администрирование</h1>
    <p className="lede">Заготовка рабочего пространства администратора. Возможности разделов предстоит согласовать.</p>
    {error && <p className="status-error" role="alert">{error}</p>}
    {!sections && !error && <p role="status">Загружаем разделы…</p>}
    <div className="admin-sections">{sections?.map((section) => <section key={section.id} className="admin-section">
      <div className="rule-card-head"><h2>{section.title}</h2><span className="badge">В разработке</span></div>
      <p>{section.description}</p>
      <div className="admin-placeholder"><p>Пока здесь нет данных и действий</p></div>
    </section>)}</div>
  </main>
}
