import { Link, NavLink } from 'react-router-dom'


export default function Header({ user, onLogout }) {
  return (
    <header className="header">
        <Link to="/" className="brand">
          <img src={`${import.meta.env.BASE_URL}favicon.svg`} className="brand-icon" alt="" />
          <span className="logo">ReportFormatter</span>
        </Link>
        <nav className="nav" aria-label="Основная навигация">
          <NavLink to="/" end className="nav-link">
            Форматировать
          </NavLink>
          <NavLink to="/reports" className="nav-link">
            Мои отчеты
          </NavLink>
          <NavLink to="/rules" className="nav-link">
            ГОСТы
          </NavLink>
          {(user?.role === 'admin' || user?.organization_admin) && <NavLink to="/admin" className="nav-link">Администрирование</NavLink>}
        </nav>
        <div className="auth">
          {user ? (
            <>
              <NavLink to="/profile" className="auth-login">Профиль</NavLink>
              <button type="button" className="btn-secondary" onClick={onLogout}>Выйти</button>
            </>
          ) : (
            <>
              <Link to="/login" className="auth-login">Войти</Link>
              <Link to="/login?mode=register" className="auth-signup">Регистрация</Link>
            </>
          )}
        </div>
    </header>
  )
}
