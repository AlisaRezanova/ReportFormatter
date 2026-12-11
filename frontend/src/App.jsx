import './App.css'
import Header from './components/Header.jsx'
import { useEffect, useState } from 'react'
import { Link, Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { getProfile, hasSession, logout } from './api.js'
import FormatPage from './pages/FormatPage.jsx'
import EditorPage from './pages/EditorPage.jsx'
import RulesPage from './pages/RulesPage.jsx'
import ReportsPage from './pages/ReportsPage.jsx'
import LoginPage from './pages/LoginPage.jsx'
import ProfilePage from './pages/ProfilePage.jsx'
import RuleReviewPage from './pages/RuleReviewPage.jsx'
import AdminPage from './pages/AdminPage.jsx'

export default function App() {
  const location = useLocation()
  const [file, setFile] = useState(null)
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(hasSession)
  const [sessionError, setSessionError] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    function endSession() {
      setUser(null)
      setFile(null)
      setSessionError('')
    }
    window.addEventListener('reportformatter:session-ended', endSession)
    return () => window.removeEventListener('reportformatter:session-ended', endSession)
  }, [])

  useEffect(() => {
    if (!hasSession()) return
    let active = true
    getProfile()
      .then((profile) => { if (active) setUser(profile) })
      .catch((err) => { if (active && hasSession()) setSessionError(err.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [attempt])

  function signOut() {
    logout()
    setUser(null)
    setFile(null)
  }

  function protect(page) {
    return user ? page : <Navigate to="/login" state={{ from: location.pathname + location.search }} replace />
  }

  const header = <Header user={user} onLogout={signOut} />
  let layout = <>{header}<Outlet /></>
  if (loading) {
    layout = <main className="upload"><p>Загружаем профиль…</p></main>
  } else if (sessionError) {
    layout = (
      <main className="upload">
        <p className="status-error" role="alert">{sessionError}</p>
        <button type="button" className="btn-secondary" onClick={() => {
          setSessionError('')
          setLoading(true)
          setAttempt((value) => value + 1)
        }}>Повторить</button>
      </main>
    )
  }

  return (
    <Routes>
      <Route element={layout}>
        <Route path="/" element={<FormatPage onPick={setFile} />} />
        <Route path="/editor" element={protect(<EditorPage file={file} />)} />
        <Route path="/rules" element={protect(<RulesPage />)} />
        <Route path="/rules/import" element={protect(<RuleReviewPage />)} />
        <Route path="/rules/drafts/:draftId" element={protect(<RuleReviewPage />)} />
        <Route path="/rules/:profileId/review" element={protect(<RuleReviewPage />)} />
        <Route path="/reports" element={protect(<ReportsPage />)} />
        <Route path="/profile" element={protect(<ProfilePage user={user} onUpdate={setUser} onDelete={signOut} />)} />
        <Route path="/admin" element={protect((user?.role === 'admin' || user?.organization_admin) ? <AdminPage /> : <main className="rules-page"><h1>Доступ ограничен</h1><p>Этот раздел доступен администратору.</p></main>)} />
        <Route
          path="/login"
          element={user
            ? <Navigate to={location.state?.from ?? '/'} replace />
            : <LoginPage onLogin={setUser} />}
        />
      </Route>
      <Route path="*" element={(
        <>
          {header}
          <main className="upload">
            <h1>404. Страница не найдена</h1>
            <Link to="/" className="btn-primary not-found-home">На главную</Link>
          </main>
        </>
      )} />
    </Routes>
  )
}
