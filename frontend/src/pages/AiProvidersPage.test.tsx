import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError } from '../lib/api'
import type { AdapterInfo, AiProfile, AiTestResult } from '../lib/types'
import { AiProvidersPage } from './AiProvidersPage'

const ADAPTERS: AdapterInfo[] = [
  {
    name: 'local_extractive',
    label: 'Extractive mode (no AI provider)',
    supports_chat: true,
    supports_embeddings: false,
    uses_key: false,
    key_required: false,
    requires_base_url: false,
    default_base_url: null,
    presets: [],
    builtin: true,
  },
  {
    name: 'openai_compatible',
    label: 'OpenAI-compatible',
    supports_chat: true,
    supports_embeddings: true,
    uses_key: true,
    key_required: false,
    requires_base_url: true,
    default_base_url: null,
    presets: [
      { label: 'OpenAI', base_url: 'https://api.openai.com/v1' },
      { label: 'Ollama (local)', base_url: 'http://localhost:11434/v1' },
    ],
    builtin: false,
  },
  {
    name: 'anthropic',
    label: 'Anthropic Claude',
    supports_chat: true,
    supports_embeddings: false,
    uses_key: true,
    key_required: true,
    requires_base_url: false,
    default_base_url: 'https://api.anthropic.com',
    presets: [],
    builtin: false,
  },
]

function profile(overrides: Partial<AiProfile> = {}): AiProfile {
  return {
    id: 'p1',
    owner_scope: 'user',
    label: 'My provider',
    adapter: 'openai_compatible',
    base_url: 'https://api.openai.com/v1',
    chat_model: 'gpt-4o-mini',
    embedding_model: null,
    embedding_dim: null,
    has_key: true,
    key_last4: '7890',
    is_default: false,
    extra: null,
    created_at: '2026-01-01T00:00:00',
    updated_at: '2026-01-01T00:00:00',
    ...overrides,
  }
}

const DEPLOYMENT = profile({
  id: 'p2',
  owner_scope: 'deployment',
  label: 'Deployment default',
  has_key: false,
  key_last4: null,
  is_default: true,
})

beforeEach(() => {
  vi.spyOn(api, 'adapters').mockResolvedValue(ADAPTERS)
  vi.spyOn(api, 'listProfiles').mockResolvedValue({ items: [], total: 0 })
  vi.spyOn(api, 'createProfile')
  vi.spyOn(api, 'updateProfile')
  vi.spyOn(api, 'deleteProfile').mockResolvedValue(undefined)
  vi.spyOn(api, 'testProfile')
  vi.spyOn(api, 'profileModels')
})

async function renderPage() {
  render(<AiProvidersPage />)
  await screen.findByRole('option', { name: 'Anthropic Claude' })
}

describe('AI providers page', () => {
  it('lists profiles with key last4 and hides controls for deployment-wide profiles', async () => {
    vi.spyOn(api, 'listProfiles').mockResolvedValue({ items: [profile(), DEPLOYMENT], total: 2 })
    await renderPage()
    const mine = await screen.findByRole('listitem', { name: 'My provider' })
    expect(within(mine).getByText('ending 7890')).toBeInTheDocument()
    expect(within(mine).getByText('gpt-4o-mini')).toBeInTheDocument()
    expect(within(mine).getByRole('button', { name: 'Delete My provider' })).toBeInTheDocument()

    const deployment = screen.getByRole('listitem', { name: 'Deployment default' })
    expect(within(deployment).getByText('Deployment - read-only')).toBeInTheDocument()
    expect(within(deployment).queryByRole('button', { name: /Delete/ })).not.toBeInTheDocument()
    expect(within(deployment).queryByRole('button', { name: /default Deployment/ })).not.toBeInTheDocument()
    expect(within(deployment).getByRole('button', { name: 'Test Deployment default' })).toBeInTheDocument()
  })

  it('adds a provider profile and never keeps the API key in the page or browser storage', async () => {
    vi.spyOn(api, 'createProfile').mockResolvedValue(
      profile({ label: 'My OpenAI', key_last4: '3456' }) as AiProfile,
    )
    const user = userEvent.setup()
    await renderPage()

    await user.click(screen.getByRole('button', { name: 'OpenAI' }))
    expect(screen.getByLabelText(/Base URL/)).toHaveValue('https://api.openai.com/v1')
    await user.type(screen.getByLabelText('Label'), 'My OpenAI')
    await user.type(screen.getByLabelText('Chat model'), 'gpt-4o-mini')
    await user.type(screen.getByLabelText(/API key/), 'sk-test-secret-123456')
    await user.click(screen.getByRole('button', { name: 'Add provider profile' }))

    expect(await screen.findByText(/Profile saved/)).toBeInTheDocument()
    expect(api.createProfile).toHaveBeenCalledWith({
      label: 'My OpenAI',
      adapter: 'openai_compatible',
      base_url: 'https://api.openai.com/v1',
      chat_model: 'gpt-4o-mini',
      embedding_model: null,
      embedding_dim: null,
      api_key: 'sk-test-secret-123456',
      is_default: false,
    })
    expect(screen.getByLabelText(/API key/)).toHaveValue('')
    expect(document.body.textContent).not.toContain('sk-test-secret-123456')
    expect(window.localStorage.length).toBe(0)
  })

  it('validates required fields before saving', async () => {
    const user = userEvent.setup()
    await renderPage()

    await user.selectOptions(screen.getByLabelText('Adapter'), 'anthropic')
    await user.type(screen.getByLabelText('Label'), 'Claude')
    await user.type(screen.getByLabelText('Chat model'), 'claude-test')
    await user.click(screen.getByRole('button', { name: 'Add provider profile' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('This adapter needs an API key.')
    expect(api.createProfile).not.toHaveBeenCalled()

    await user.type(screen.getByLabelText(/API key/), 'short')
    await user.click(screen.getByRole('button', { name: 'Add provider profile' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The API key is too short.')
    expect(api.createProfile).not.toHaveBeenCalled()
  })

  it('tests a profile and shows capabilities or a safe error', async () => {
    vi.spyOn(api, 'listProfiles').mockResolvedValue({ items: [profile()], total: 1 })
    const okResult: AiTestResult = {
      profile_id: 'p1',
      key_last4: '7890',
      chat: {
        ok: true,
        model: 'gpt-4o-mini',
        latency_ms: 120,
        capabilities: { streaming: true, json_mode: true, vision: false },
        dim: null,
        error: null,
      },
      embedding: null,
    }
    vi.spyOn(api, 'testProfile')
      .mockResolvedValueOnce(okResult)
      .mockRejectedValueOnce(
        new ApiError(502, 'provider_auth', 'The AI provider rejected the API key.'),
      )
    const user = userEvent.setup()
    await renderPage()

    await user.click(await screen.findByRole('button', { name: 'Test My provider' }))
    expect(await screen.findByText(/Chat: OK - gpt-4o-mini - 120 ms/)).toBeInTheDocument()
    expect(screen.getByText(/Tested key ending 7890/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Test My provider' }))
    expect(
      await screen.findByText(/The AI provider rejected the API key. \(provider_auth\)/),
    ).toBeInTheDocument()
  })

  it('loads the model list for a profile and shows free-text providers honestly', async () => {
    vi.spyOn(api, 'listProfiles').mockResolvedValue({ items: [profile()], total: 1 })
    vi.spyOn(api, 'profileModels')
      .mockResolvedValueOnce({
        profile_id: 'p1',
        adapter: 'openai_compatible',
        supported: true,
        free_text: false,
        models: ['model-a', 'model-b'],
        message: null,
      })
      .mockResolvedValueOnce({
        profile_id: 'p1',
        adapter: 'openai_compatible',
        supported: false,
        free_text: true,
        models: [],
        message: 'This provider does not expose a model list. Type the model name.',
      })
    const user = userEvent.setup()
    await renderPage()

    await user.click(await screen.findByRole('button', { name: 'Models My provider' }))
    expect(await screen.findByText('model-a')).toBeInTheDocument()
    expect(screen.getByText('model-b')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Models My provider' }))
    expect(await screen.findByText(/does not expose a model list/)).toBeInTheDocument()
  })

  it('sets a default and deletes only after confirmation', async () => {
    vi.spyOn(api, 'listProfiles').mockResolvedValue({ items: [profile()], total: 1 })
    vi.spyOn(api, 'updateProfile').mockResolvedValue(profile({ is_default: true }))
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    const user = userEvent.setup()
    await renderPage()

    await user.click(await screen.findByRole('button', { name: 'Set default My provider' }))
    expect(api.updateProfile).toHaveBeenCalledWith('p1', { is_default: true })

    await user.click(screen.getByRole('button', { name: 'Delete My provider' }))
    expect(api.deleteProfile).not.toHaveBeenCalled()

    vi.spyOn(window, 'confirm').mockReturnValue(true)
    await user.click(screen.getByRole('button', { name: 'Delete My provider' }))
    expect(api.deleteProfile).toHaveBeenCalledWith('p1')
  })

  it('shows an API error from profile loading', async () => {
    vi.spyOn(api, 'listProfiles').mockRejectedValue(new ApiError(401, 'unauthorized', 'Sign in to continue.'))
    await renderPage()
    expect(await screen.findByRole('alert')).toHaveTextContent('Sign in to continue. (unauthorized)')
  })
})
