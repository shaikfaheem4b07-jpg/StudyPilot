import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { THEME_KEY, ThemeProvider, useTheme } from './ThemeProvider'

function Probe() {
  const { choice, theme, setChoice, toggle } = useTheme()
  return (
    <div>
      <p data-testid="choice">{choice}</p>
      <p data-testid="theme">{theme}</p>
      <button type="button" onClick={toggle}>
        Toggle
      </button>
      <button type="button" onClick={() => setChoice('system')}>
        Use system
      </button>
    </div>
  )
}

function renderProbe() {
  return render(
    <ThemeProvider>
      <Probe />
    </ThemeProvider>,
  )
}

describe('theme provider', () => {
  it('defaults to the system theme and applies the dark token set', () => {
    renderProbe()
    expect(screen.getByTestId('choice')).toHaveTextContent('system')
    expect(screen.getByTestId('theme')).toHaveTextContent('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
  })

  it('toggles to light, updates the document and remembers the choice', async () => {
    const user = userEvent.setup()
    renderProbe()

    await user.click(screen.getByRole('button', { name: 'Toggle' }))
    expect(screen.getByTestId('choice')).toHaveTextContent('light')
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(localStorage.getItem(THEME_KEY)).toBe('light')

    await user.click(screen.getByRole('button', { name: 'Toggle' }))
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(localStorage.getItem(THEME_KEY)).toBe('dark')
  })

  it('reads a saved choice on start', () => {
    localStorage.setItem(THEME_KEY, 'light')
    renderProbe()
    expect(screen.getByTestId('choice')).toHaveTextContent('light')
    expect(document.documentElement.dataset.theme).toBe('light')
  })

  it('ignores an unknown saved value', () => {
    localStorage.setItem(THEME_KEY, 'neon')
    renderProbe()
    expect(screen.getByTestId('choice')).toHaveTextContent('system')
  })

  it('follows the system preference while the choice is system', () => {
    const listeners: Array<() => void> = []
    const query = {
      matches: false,
      media: '(prefers-color-scheme: light)',
      onchange: null,
      addEventListener: (_: string, handler: () => void) => listeners.push(handler),
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    }
    vi.stubGlobal(
      'matchMedia',
      vi.fn(() => query),
    )
    try {
      renderProbe()
      expect(screen.getByTestId('theme')).toHaveTextContent('dark')

      act(() => {
        query.matches = true
        listeners.forEach((handler) => handler())
      })
      expect(screen.getByTestId('theme')).toHaveTextContent('light')
      expect(document.documentElement.dataset.theme).toBe('light')

      vi.unstubAllGlobals()
    } finally {
      vi.unstubAllGlobals()
    }
  })
})
