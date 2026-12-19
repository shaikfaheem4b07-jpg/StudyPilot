import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'

export type ThemeChoice = 'dark' | 'light' | 'system'
export type ResolvedTheme = 'dark' | 'light'

/** Same key the old prototype used, so an existing choice carries over. */
export const THEME_KEY = 'studypilot_theme'

export function readThemeChoice(storage?: Storage | null): ThemeChoice {
  const store = storage === undefined ? (typeof window === 'undefined' ? null : window.localStorage) : storage
  try {
    const raw = store?.getItem(THEME_KEY)
    if (raw === 'light' || raw === 'dark' || raw === 'system') {
      return raw
    }
  } catch {
    // Storage can be blocked. Fall back to the system setting.
  }
  return 'system'
}

export function resolveTheme(choice: ThemeChoice, prefersLight: boolean): ResolvedTheme {
  if (choice === 'system') {
    return prefersLight ? 'light' : 'dark'
  }
  return choice
}

interface ThemeState {
  choice: ThemeChoice
  theme: ResolvedTheme
  setChoice: (choice: ThemeChoice) => void
  toggle: () => void
}

const ThemeContext = createContext<ThemeState | null>(null)

function systemPrefersLight(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return false
  }
  return window.matchMedia('(prefers-color-scheme: light)').matches
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [choice, setChoiceState] = useState<ThemeChoice>(() => readThemeChoice())
  const [prefersLight, setPrefersLight] = useState<boolean>(() => systemPrefersLight())

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
      return
    }
    const query = window.matchMedia('(prefers-color-scheme: light)')
    const update = () => setPrefersLight(query.matches)
    update()
    query.addEventListener?.('change', update)
    return () => query.removeEventListener?.('change', update)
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
    setChoiceState((current) => {
      const next: ThemeChoice = resolveTheme(current, systemPrefersLight()) === 'dark' ? 'light' : 'dark'
      try {
        window.localStorage.setItem(THEME_KEY, next)
      } catch {
        // Ignore blocked storage.
      }
      return next
    })
  }, [])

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
