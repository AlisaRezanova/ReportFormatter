import { useState } from 'react'
import { deleteProfile, updateProfile } from '../api.js'
import McpConnections from '../components/McpConnections.jsx'

export default function ProfilePage({ user, onUpdate, onDelete }) {
  const [email, setEmail] = useState(user.email)
  const [currentPassword, setCurrentPassword] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)

  async function save(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setSaved(false)
    try {
      const profile = await updateProfile({
        email,
        current_password: currentPassword,
        ...(password ? { password } : {}),
      })
      onUpdate(profile)
      setEmail(profile.email)
      setCurrentPassword('')
      setPassword('')
      setSaved(true)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function remove() {
    if (!window.confirm('Удалить аккаунт, свои правила, отчеты и замечания?')) return
    setBusy(true)
    setError('')
    setSaved(false)
    try {
      await deleteProfile()
      onDelete()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="auth-page account-page">
      <form className="auth-card" onSubmit={save}>
        <h1>Профиль</h1>
        <div className="account-role">
          <span className="badge">{user.role === 'admin' ? 'Главный администратор' :
            user.organization_admin ? 'Администратор организации' : 'Пользователь'}</span>
          {user.organization && <span>{user.organization.name}</span>}
        </div>
        <label className="field">
          <span>Почта</span>
          <input type="email" autoComplete="email" required value={email} onChange={(event) => setEmail(event.target.value)} />
        </label>
        <label className="field">
          <span>Текущий пароль</span>
          <input type="password" autoComplete="current-password" required value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} />
        </label>
        <label className="field">
          <span>Новый пароль</span>
          <input type="password" autoComplete="new-password" minLength={8} value={password} onChange={(event) => setPassword(event.target.value)} />
        </label>
        {error && <p className="status-error" role="alert">{error}</p>}
        {saved && <p className="status-ok" role="status">Профиль сохранен</p>}
        <button type="submit" className="btn-primary" disabled={busy}>Сохранить профиль</button>
        <button type="button" className="btn-secondary" disabled={busy} onClick={remove}>Удалить аккаунт</button>
      </form>
      <McpConnections />
    </main>
  )
}
