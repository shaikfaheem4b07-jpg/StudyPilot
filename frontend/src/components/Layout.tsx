import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useEffect, useState } from 'react'
import { useAuth } from '../auth/AuthContext'
import { useTheme } from '../theme/ThemeProvider'
import { CommandPalette } from './CommandPalette'
import { Notifications } from './Notifications'

const navLinkClass = ({ isActive }: { isActive: boolean }) =>
  `block rounded-xl border-l-2 px-3 py-2 text-sm font-medium transition ${
    isActive
      ? 'border-primary bg-primary/15 text-ink'
      : 'border-transparent text-muted hover:bg-hover hover:text-ink'
  }`

export function Layout() {
  const { user, logout } = useAuth()
  const { theme, toggle } = useTheme()
  const navigate = useNavigate()
  const [signingOut, setSigningOut] = useState(false)
  const [paletteOpen, setPaletteOpen] = useState(false)

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setPaletteOpen((value) => !value)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])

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
    <div className="min-h-screen">
      <div className="mx-auto flex max-w-[1440px] flex-col md:flex-row">
        <aside className="border-b border-line bg-surface px-4 py-4 md:sticky md:top-0 md:h-screen md:w-64 md:shrink-0 md:border-b-0 md:border-r md:py-6">
          <div className="mb-5 flex items-center gap-2 md:mb-6">
            <span
              aria-hidden="true"
              className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary/20 text-sm font-black text-primary"
            >
              SP
            </span>
            <div>
              <p className="text-lg font-extrabold leading-tight tracking-tight text-ink">
                Study<span className="text-primary">Pilot</span>
              </p>
              <p className="text-xs text-muted">AI study workspace</p>
            </div>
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
            <NavLink to="/exam-predictor" className={navLinkClass}>
              Exam predictor
            </NavLink>
            <NavLink to="/mind-maps" className={navLinkClass}>
              Mind maps
            </NavLink>
            <NavLink to="/formula-solver" className={navLinkClass}>
              Formula solver
            </NavLink>
            <NavLink to="/ai-providers" className={navLinkClass}>
              AI providers
            </NavLink>
          </nav>
          <div className="mt-6 border-t border-line pt-4">
            {user && (
              <p className="truncate text-sm font-medium text-ink" title={user.email}>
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

        <div className="min-w-0 flex-1">
          <header className="sticky top-0 z-30 border-b border-line bg-bg/85 px-4 py-3 backdrop-blur sm:px-6 lg:px-10">
            <div className="mx-auto flex max-w-5xl items-center gap-2">
              <button
                type="button"
                className="btn-secondary flex-1 justify-start text-muted sm:max-w-xs"
                onClick={() => setPaletteOpen(true)}
                aria-label="Open command palette"
              >
                <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                  <circle cx="11" cy="11" r="7" />
                  <path d="m20 20-3.5-3.5" strokeLinecap="round" />
                </svg>
                <span className="truncate text-sm">Search or jump to...</span>
                <span className="kbd ml-auto hidden sm:inline">Ctrl K</span>
              </button>
              <div className="ml-auto flex items-center gap-1">
                <button
                  type="button"
                  className="btn-ghost btn-small"
                  onClick={toggle}
                  aria-label="Toggle light or dark theme"
                  title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
                >
                  {theme === 'dark' ? (
                    <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                      <circle cx="12" cy="12" r="4" />
                      <path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M19.1 4.9l-1.4 1.4M6.3 17.7l-1.4 1.4" strokeLinecap="round" />
                    </svg>
                  ) : (
                    <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                      <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  )}
                </button>
                <Notifications />
              </div>
            </div>
          </header>
          <main className="px-4 py-6 sm:px-6 lg:px-10">
            <div className="mx-auto max-w-5xl">
              <Outlet />
            </div>
          </main>
        </div>
      </div>
      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />
    </div>
  )
}
