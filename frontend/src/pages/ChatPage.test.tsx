import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError } from '../lib/api'
import type { ChatMessage, ConversationDetail, StudyDocument } from '../lib/types'
import { ChatPage } from './ChatPage'

const DOCUMENT: StudyDocument = {
  id: 'd1',
  filename: 'biology-notes.pdf',
  subject_id: null,
  status: 'ready',
  failure_code: null,
  failure_message: null,
  page_count: 6,
  size_bytes: 4096,
  content_type: 'application/pdf',
  embedding_space_id: 'space1',
  embedding_model: 'local-hash-384',
  embedding_dim: 384,
  created_at: '2026-03-01T10:00:00',
  updated_at: '2026-03-01T10:00:00',
}

const CONVERSATION: ConversationDetail = {
  id: 'c1',
  title: 'Physics chat',
  document_ids: ['d1'],
  created_at: '2026-03-02T10:00:00',
  updated_at: '2026-03-02T10:00:00',
  messages: [],
}

const USER_MESSAGE: ChatMessage = {
  id: 'm1',
  role: 'user',
  content: 'What is photosynthesis?',
  provider: null,
  model: null,
  citations: [],
  flags: [],
  created_at: '2026-03-02T10:01:00',
}

function renderPage() {
  return render(
    <MemoryRouter>
      <ChatPage />
    </MemoryRouter>,
  )
}

async function openChat(user: ReturnType<typeof userEvent.setup>) {
  await screen.findByRole('button', { name: 'Open Physics chat' })
  await user.click(screen.getByRole('button', { name: 'Open Physics chat' }))
  await screen.findByRole('heading', { name: 'Physics chat' })
}

beforeEach(() => {
  vi.spyOn(api, 'listConversations').mockResolvedValue({
    items: [CONVERSATION],
    total: 1,
    limit: 50,
    offset: 0,
  })
  vi.spyOn(api, 'listDocuments').mockResolvedValue({
    items: [DOCUMENT],
    total: 1,
    limit: 50,
    offset: 0,
  })
  vi.spyOn(api, 'getConversation').mockResolvedValue(CONVERSATION)
  vi.spyOn(api, 'createConversation')
  vi.spyOn(api, 'updateConversation')
  vi.spyOn(api, 'deleteConversation').mockResolvedValue(undefined)
  vi.spyOn(api, 'streamMessage')
})

describe('chat page', () => {
  it('streams an answer and shows its citations', async () => {
    vi.spyOn(api, 'streamMessage').mockImplementation(async (_id, _content, handlers) => {
      handlers.onMeta?.({ mode: 'provider', provider: 'openai_compatible', model: 'test-model', flags: [] })
      handlers.onToken?.('Photosynthesis converts light ')
      handlers.onToken?.('into chemical energy [S1].')
      handlers.onDone?.({
        message_id: 'a1',
        citations: [
          {
            marker: '[S1]',
            document_id: 'd1',
            filename: 'biology-notes.pdf',
            page: 3,
            chunk_id: 'ch1',
            snippet: 'Plants convert light into chemical energy.',
          },
        ],
        flags: [],
        provider: 'openai_compatible',
        model: 'test-model',
      })
    })
    const user = userEvent.setup()
    renderPage()
    await openChat(user)

    await user.type(screen.getByLabelText('Your question'), 'What is photosynthesis?')
    await user.click(screen.getByRole('button', { name: 'Send' }))

    expect(api.streamMessage).toHaveBeenCalledWith(
      'c1',
      'What is photosynthesis?',
      expect.any(Object),
      expect.any(AbortSignal),
    )
    const answer = await screen.findByRole('article', { name: 'Assistant answer' })
    expect(within(answer).getByText(/Photosynthesis converts light into chemical energy \[S1\]\./)).toBeInTheDocument()
    const sources = within(answer).getByLabelText('Sources')
    expect(within(sources).getByText('biology-notes.pdf')).toBeInTheDocument()
    expect(within(sources).getByText('page 3')).toBeInTheDocument()
    expect(within(sources).getByText(/Plants convert light into chemical energy/)).toBeInTheDocument()
    expect(screen.getByRole('article', { name: 'Your message' })).toHaveTextContent('What is photosynthesis?')
  })

  it('shows honest flags, such as a refusal with no documents', async () => {
    vi.spyOn(api, 'getConversation').mockResolvedValue({
      ...CONVERSATION,
      document_ids: [],
      messages: [
        USER_MESSAGE,
        {
          id: 'm2',
          role: 'assistant',
          content: 'No documents are selected for this conversation.',
          provider: 'local_extractive',
          model: 'local-extractive-v1',
          citations: [],
          flags: ['no_documents'],
          created_at: '2026-03-02T10:02:00',
        },
      ],
    })
    const user = userEvent.setup()
    renderPage()
    await openChat(user)

    const answer = await screen.findByRole('article', { name: 'Assistant answer' })
    expect(within(answer).getByText(/No documents are linked to this conversation/)).toBeInTheDocument()
    expect(within(answer).getByText(/Extractive mode/)).toBeInTheDocument()
    expect(within(answer).queryByLabelText('Sources')).not.toBeInTheDocument()
  })

  it('reports a provider failure from the stream as an error message', async () => {
    vi.spyOn(api, 'streamMessage').mockImplementation(async (_id, _content, handlers) => {
      handlers.onMeta?.({ mode: 'provider', provider: 'openai_compatible', model: 'm', flags: [] })
      handlers.onError?.({
        error: { code: 'provider_auth', message: 'The AI provider rejected the API key.' },
        flags: ['provider_error'],
      })
    })
    const user = userEvent.setup()
    renderPage()
    await openChat(user)

    await user.type(screen.getByLabelText('Your question'), 'Hello?')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The AI provider rejected the API key. (provider_auth)',
    )
  })

  it('reports an API failure before the stream starts', async () => {
    vi.spyOn(api, 'streamMessage').mockRejectedValue(
      new ApiError(401, 'not_authenticated', 'Sign in to continue.'),
    )
    const user = userEvent.setup()
    renderPage()
    await openChat(user)

    await user.type(screen.getByLabelText('Your question'), 'Hello?')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Sign in to continue. (not_authenticated)')
    expect(screen.queryAllByRole('article', { name: 'Assistant answer' })).toHaveLength(0)
  })

  it('starts a new chat with the chosen documents', async () => {
    vi.spyOn(api, 'createConversation').mockResolvedValue({
      ...CONVERSATION,
      id: 'c2',
      title: 'New biology chat',
    })
    const user = userEvent.setup()
    renderPage()

    await user.click(await screen.findByRole('button', { name: 'New chat' }))
    await user.type(screen.getByLabelText('Title (optional)'), 'New biology chat')
    await user.click(screen.getByRole('checkbox', { name: 'biology-notes.pdf' }))
    await user.click(screen.getByRole('button', { name: 'Start chat' }))

    expect(api.createConversation).toHaveBeenCalledWith({
      title: 'New biology chat',
      document_ids: ['d1'],
    })
    expect(await screen.findByRole('heading', { name: 'New biology chat' })).toBeInTheDocument()
  })
})
