import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../App'
import { AuthProvider } from '../auth/AuthContext'
import { api, ApiError } from '../lib/api'
import { ThemeProvider } from '../theme/ThemeProvider'
import type { User } from '../lib/types'

const USER: User = {
  id: 'u1',
  email: 'ada@example.com',
  display_name: 'Ada Lovelace',
  created_at: '2026-01-02T03:04:05',
}

function renderAt(path: string) {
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

function stubHealth() {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => ({
      status: 200,
      json: async () => ({ status: 'ready', database: 'ok', storage: 'ok', pgvector: false }),
    })),
  )
}

beforeEach(() => {
  stubHealth()
  vi.spyOn(api, 'me').mockRejectedValue(new ApiError(401, 'unauthorized', 'Sign in to continue.'))
  vi.spyOn(api, 'login').mockResolvedValue(USER)
  vi.spyOn(api, 'register').mockResolvedValue(USER)
  vi.spyOn(api, 'logout').mockResolvedValue(undefined)
  vi.spyOn(api, 'listProfiles').mockResolvedValue({ items: [], total: 0 })
  vi.spyOn(api, 'listQuizzes').mockResolvedValue({ items: [], total: 0 })
  vi.spyOn(api, 'listDecks').mockResolvedValue({ items: [], total: 0 })
  vi.spyOn(api, 'mastery').mockResolvedValue({ items: [], threshold: 60 })
  vi.spyOn(api, 'adapters').mockResolvedValue([])
})

describe('routing and auth', () => {
  it('redirects a signed-out visitor from a protected route to the login page', async () => {
    renderAt('/')
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Dashboard' })).not.toBeInTheDocument()
  })

  it('shows the dashboard for a signed-in user', async () => {
    vi.spyOn(api, 'me').mockResolvedValue(USER)
    renderAt('/')
    expect(await screen.findByRole('heading', { name: 'Dashboard' })).toBeInTheDocument()
    expect(screen.getAllByText('ada@example.com').length).toBeGreaterThan(0)
    expect(await screen.findByText('ready')).toBeInTheDocument()
  })

  it('signs in, returns to the requested protected route and keeps the session', async () => {
    vi.spyOn(api, 'me').mockRejectedValueOnce(new ApiError(401, 'unauthorized', 'Sign in to continue.'))
    const user = userEvent.setup()
    renderAt('/ai-providers')

    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
    await user.type(screen.getByLabelText('Email'), 'ada@example.com')
    await user.type(screen.getByLabelText('Password'), 'correct-horse-9')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByRole('heading', { name: 'AI providers' })).toBeInTheDocument()
    expect(api.login).toHaveBeenCalledWith('ada@example.com', 'correct-horse-9')
  })

  it('shows a safe error when login fails', async () => {
    vi.spyOn(api, 'login').mockRejectedValue(new ApiError(401, 'invalid_credentials', 'Email or password is incorrect.'))
    const user = userEvent.setup()
    renderAt('/login')
    await screen.findByRole('heading', { name: 'Sign in' })
    await user.type(screen.getByLabelText('Email'), 'ada@example.com')
    await user.type(screen.getByLabelText('Password'), 'wrong-password')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Email or password is incorrect.')
  })

  it('registers a new account after client-side password checks', async () => {
    const user = userEvent.setup()
    renderAt('/register')
    await screen.findByRole('heading', { name: 'Create account' })
    await user.type(screen.getByLabelText('Email'), 'ada@example.com')
    await user.type(screen.getByLabelText('Display name (optional)'), 'Ada')
    await user.type(screen.getByLabelText('Password'), 'correct-horse-9')
    await user.type(screen.getByLabelText('Confirm password'), 'different-horse-9')
    await user.click(screen.getByRole('button', { name: 'Create account' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The passwords do not match.')
    expect(api.register).not.toHaveBeenCalled()

    await user.clear(screen.getByLabelText('Confirm password'))
    await user.type(screen.getByLabelText('Confirm password'), 'correct-horse-9')
    await user.click(screen.getByRole('button', { name: 'Create account' }))
    expect(await screen.findByRole('heading', { name: 'Dashboard' })).toBeInTheDocument()
    expect(api.register).toHaveBeenCalledWith('ada@example.com', 'correct-horse-9', 'Ada')
  })

  it('signs out and returns to the login page', async () => {
    vi.spyOn(api, 'me').mockResolvedValue(USER)
    const user = userEvent.setup()
    renderAt('/')
    await screen.findByRole('heading', { name: 'Dashboard' })
    await user.click(screen.getByRole('button', { name: 'Sign out' }))
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
    expect(api.logout).toHaveBeenCalledTimes(1)
  })

  it('keeps the user on protected routes only after auth is known', async () => {
    vi.spyOn(api, 'me').mockResolvedValue(USER)
    renderAt('/ai-providers')
    expect(screen.getByRole('status')).toHaveTextContent('Loading StudyPilot')
    expect(await screen.findByRole('heading', { name: 'AI providers' })).toBeInTheDocument()
    waitFor(() => expect(screen.queryByText('Loading StudyPilot')).not.toBeInTheDocument())
  })
})
