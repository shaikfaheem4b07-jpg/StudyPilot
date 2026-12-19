import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useState } from 'react'
import { useAuth } from '../auth/AuthContext'

const navLinkClass = ({ isActive }: { isActive: boolean }) =>
  `block rounded-xl px-3 py-2 text-sm font-medium transition ${
    isActive ? 'bg-primary/20 text-white' : 'text-slate-300 hover:bg-white/5 hover:text-white'
  }`

export function Layout() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [signingOut, setSigningOut] = useState(false)

  async function handleSignOut() {
    setSigningOut(true)
    try {
      await logout()
      navigate('/login', { replace: true })
    } finally {
      setSigningOut(false)
    }
  }

  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <aside className="border-b border-white/10 bg-surface px-4 py-5 md:w-64 md:shrink-0 md:border-b-0 md:border-r">
        <div className="mb-6">
          <p className="text-lg font-extrabold tracking-tight text-white">
            Study<span className="text-primary">Pilot</span>
          </p>
          <p className="text-xs text-muted">AI study workspace</p>
        </div>
        <nav aria-label="Main navigation" className="space-y-1">
          <NavLink to="/" end className={navLinkClass}>
            Dashboard
          </NavLink>
          <NavLink to="/chat" className={navLinkClass}>
            Chat
          </NavLink>
          <NavLink to="/documents" className={navLinkClass}>
            Documents
          </NavLink>
          <NavLink to="/subjects" className={navLinkClass}>
            Subjects
          </NavLink>
          <NavLink to="/quizzes" className={navLinkClass}>
            Quizzes
          </NavLink>
          <NavLink to="/flashcards" className={navLinkClass}>
            Flashcards
          </NavLink>
          <NavLink to="/ai-providers" className={navLinkClass}>
            AI providers
          </NavLink>
        </nav>
        <div className="mt-8 border-t border-white/10 pt-4">
          {user && (
            <p className="truncate text-sm font-medium text-slate-200" title={user.email}>
              {user.display_name || user.email}
            </p>
          )}
          {user && <p className="truncate text-xs text-muted">{user.email}</p>}
          <button
            type="button"
            className="btn-secondary btn-small mt-3 w-full"
            onClick={handleSignOut}
            disabled={signingOut}
          >
            {signingOut ? 'Signing out...' : 'Sign out'}
          </button>
        </div>
      </aside>
      <main className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-10">
        <div className="mx-auto max-w-5xl">
          <Outlet />
        </div>
      </main>
    </div>
  )
}
