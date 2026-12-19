import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../App'
import { AuthProvider } from '../auth/AuthContext'
import { api } from '../lib/api'
import { THEME_KEY, ThemeProvider } from '../theme/ThemeProvider'
import type { Deck, Mastery, User } from '../lib/types'

const USER: User = {
  id: 'u1',
  email: 'ada@example.com',
  display_name: 'Ada Lovelace',
  created_at: '2026-01-02T03:04:05',
}

const DECK: Deck = {
  id: 'deck1',
  title: 'Deck: biology',
  subject_id: 's1',
  document_ids: ['d1'],
  created_at: '2026-03-02T10:00:00',
  cards_total: 5,
  due_count: 2,
}

const MASTERY: Mastery = {
  threshold: 60,
  items: [
    {
      subject_id: 's1',
      subject_name: 'Biology',
      quiz_attempts: 1,
      quiz_correct: 2,
      quiz_total: 5,
      quiz_percent: 40,
      reviews: 5,
      review_successes: 3,
      review_lapses: 2,
      cards_total: 5,
      cards_due: 2,
      mastery_percent: 50,
    },
  ],
}

function renderApp(path = '/') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <ThemeProvider>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </ThemeProvider>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => ({
      status: 200,
      json: async () => ({ status: 'ready', database: 'ok', storage: 'ok', pgvector: false }),
    })),
  )
  vi.spyOn(api, 'me').mockResolvedValue(USER)
  vi.spyOn(api, 'listProfiles').mockResolvedValue({ items: [], total: 0 })
  vi.spyOn(api, 'listQuizzes').mockResolvedValue({ items: [], total: 0 })
  vi.spyOn(api, 'listDecks').mockResolvedValue({ items: [DECK], total: 1 })
  vi.spyOn(api, 'mastery').mockResolvedValue(MASTERY)
  vi.spyOn(api, 'adapters').mockResolvedValue([])
})

describe('premium shell', () => {
  it('opens the command palette with Ctrl+K and navigates with the keyboard', async () => {
    const user = userEvent.setup()
    renderApp('/')
    await screen.findByRole('heading', { name: 'Dashboard' })

    await user.keyboard('{Control>}k{/Control}')
    const palette = await screen.findByRole('dialog', { name: 'Command palette' })
    expect(within(palette).getByRole('combobox')).toHaveFocus()

    await user.type(within(palette).getByRole('combobox'), 'quiz')
    await user.keyboard('{Enter}')

    expect(await screen.findByRole('heading', { name: 'Quizzes' })).toBeInTheDocument()
    expect(screen.queryByRole('dialog', { name: 'Command palette' })).not.toBeInTheDocument()
  })

  it('closes the palette with Escape and reports when nothing matches', async () => {
    const user = userEvent.setup()
    renderApp('/')
    await screen.findByRole('heading', { name: 'Dashboard' })

    await user.click(screen.getByRole('button', { name: 'Open command palette' }))
    const palette = await screen.findByRole('dialog', { name: 'Command palette' })
    await user.type(within(palette).getByRole('combobox'), 'zzzz')
    expect(within(palette).getByText('No commands match that search.')).toBeInTheDocument()

    await user.keyboard('{Escape}')
    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: 'Command palette' })).not.toBeInTheDocument(),
    )
  })

  it('changes the theme from the palette and keeps it after a reload', async () => {
    const user = userEvent.setup()
    const first = renderApp('/')
    await screen.findByRole('heading', { name: 'Dashboard' })

    await user.click(screen.getByRole('button', { name: 'Open command palette' }))
    await user.click(await screen.findByRole('option', { name: /Use light theme/ }))

    expect(document.documentElement.dataset.theme).toBe('light')
    expect(localStorage.getItem(THEME_KEY)).toBe('light')
    first.unmount()

    renderApp('/')
    await screen.findByRole('heading', { name: 'Dashboard' })
    expect(document.documentElement.dataset.theme).toBe('light')
  })

  it('toggles light and dark from the header button', async () => {
    const user = userEvent.setup()
    renderApp('/')
    await screen.findByRole('heading', { name: 'Dashboard' })

    await user.click(screen.getByRole('button', { name: 'Toggle light or dark theme' }))
    expect(document.documentElement.dataset.theme).toBe('light')
    await user.click(screen.getByRole('button', { name: 'Toggle light or dark theme' }))
    expect(document.documentElement.dataset.theme).toBe('dark')
  })

  it('shows real due cards and weak topics in the notification centre', async () => {
    const user = userEvent.setup()
    renderApp('/')
    await screen.findByRole('heading', { name: 'Dashboard' })

    await user.click(screen.getByRole('button', { name: 'Notifications (2)' }))
    const panel = await screen.findByRole('dialog', { name: 'Notification centre' })

    expect(await within(panel).findByText('2 flashcards due for review')).toBeInTheDocument()
    expect(within(panel).getByText('Biology mastery is 50%')).toBeInTheDocument()
    expect(within(panel).getByText('Below 60%. Take a quiz or review cards.')).toBeInTheDocument()
  })

  it('says plainly when there are no notifications', async () => {
    vi.spyOn(api, 'listDecks').mockResolvedValue({ items: [], total: 0 })
    vi.spyOn(api, 'mastery').mockResolvedValue({ items: [], threshold: 60 })
    const user = userEvent.setup()
    renderApp('/')
    await screen.findByRole('heading', { name: 'Dashboard' })

    await user.click(screen.getByRole('button', { name: 'Notifications' }))
    const panel = await screen.findByRole('dialog', { name: 'Notification centre' })
    expect(await within(panel).findByText('You have no notifications.')).toBeInTheDocument()
  })

  it('shows skeleton placeholders while the dashboard loads', async () => {
    let resolveQuizzes: (value: { items: []; total: number }) => void = () => {}
    vi.spyOn(api, 'listQuizzes').mockReturnValue(
      new Promise((resolve) => {
        resolveQuizzes = resolve
      }),
    )
    renderApp('/')

    const region = await screen.findByRole('status', { name: 'Loading dashboard' })
    expect(region).toHaveTextContent('Loading...')

    resolveQuizzes({ items: [], total: 0 })
    await screen.findByRole('heading', { name: 'Weak topics' })
    await waitFor(() =>
      expect(screen.queryByRole('status', { name: 'Loading dashboard' })).not.toBeInTheDocument(),
    )
  })
})
