import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'

export type ThemeChoice = 'dark' | 'light' | 'system'
type ResolvedTheme = 'dark' | 'light'

/** Same key the old prototype used, so an existing choice carries over. */
export const THEME_KEY = 'studypilot_theme'

function readChoice(): ThemeChoice {
  try {
    const raw = window.localStorage.getItem(THEME_KEY)
    if (raw === 'light' || raw === 'dark' || raw === 'system') {
      return raw
    }
  } catch {
    // Storage can be blocked. Fall back to the system setting.
  }
  return 'system'
}

function resolveTheme(choice: ThemeChoice, prefersLight: boolean): ResolvedTheme {
  return choice === 'system' ? (prefersLight ? 'light' : 'dark') : choice
}

function prefersLightNow(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-color-scheme: light)').matches
}

interface ThemeState {
  choice: ThemeChoice
  theme: ResolvedTheme
  setChoice: (choice: ThemeChoice) => void
  toggle: () => void
}

const ThemeContext = createContext<ThemeState | null>(null)

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [choice, setChoiceState] = useState<ThemeChoice>(readChoice)
  const [prefersLight, setPrefersLight] = useState<boolean>(prefersLightNow)

  useEffect(() => {
    if (typeof window.matchMedia !== 'function') {
      return
    }
    const query = window.matchMedia('(prefers-color-scheme: light)')
    const update = () => setPrefersLight(query.matches)
    query.addEventListener('change', update)
    return () => query.removeEventListener('change', update)
  }, [])

  const theme = resolveTheme(choice, prefersLight)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])

  const setChoice = useCallback((next: ThemeChoice) => {
    setChoiceState(next)
    try {
      window.localStorage.setItem(THEME_KEY, next)
    } catch {
      // A blocked storage only means the choice is not remembered.
    }
  }, [])

  const toggle = useCallback(() => {
    setChoice(theme === 'dark' ? 'light' : 'dark')
  }, [setChoice, theme])

  const value = useMemo(() => ({ choice, theme, setChoice, toggle }), [choice, theme, setChoice, toggle])

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}

export function useTheme(): ThemeState {
  const context = useContext(ThemeContext)
  if (!context) {
    throw new Error('useTheme must be used inside ThemeProvider')
  }
  return context
}
