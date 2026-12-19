import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError } from '../lib/api'
import type { Deck, DeckDetail, Flashcard, QueueCard, StudyDocument } from '../lib/types'
import { FlashcardsPage } from './FlashcardsPage'

const DOCUMENT: StudyDocument = {
  id: 'd1',
  filename: 'os-notes.pdf',
  subject_id: null,
  status: 'ready',
  failure_code: null,
  failure_message: null,
  page_count: 3,
  size_bytes: 2048,
  content_type: 'application/pdf',
  embedding_space_id: 'space1',
  embedding_model: 'local-lexical-hash-v1',
  embedding_dim: 384,
  created_at: '2026-03-01T10:00:00',
  updated_at: '2026-03-01T10:00:00',
}

const DECK: Deck = {
  id: 'deck1',
  title: 'Deck: os-notes',
  subject_id: null,
  document_ids: ['d1'],
  created_at: '2026-03-02T10:00:00',
  cards_total: 5,
  due_count: 2,
}

function card(overrides: Partial<Flashcard> = {}): Flashcard {
  return {
    id: 'c1',
    front: 'Fill in the blank: "Round robin scheduling gives each process a fixed time ____."',
    back: 'slice',
    document_id: 'd1',
    filename: 'os-notes.pdf',
    page: 1,
    snippet: 'Round robin scheduling gives each process a fixed time slice.',
    ease_factor: 2.5,
    interval_days: 0,
    repetitions: 0,
    lapses: 0,
    due_at: '2026-03-02T10:00:00',
    last_reviewed_at: null,
    ...overrides,
  }
}

const DETAIL: DeckDetail = { ...DECK, cards: [card(), card({ id: 'c2', front: 'Second card', back: 'answer' })] }

function queueCard(overrides: Partial<QueueCard> = {}): QueueCard {
  return { ...card(), deck_id: 'deck1', deck_title: 'Deck: os-notes', ...overrides }
}

function renderPage() {
  return render(
    <MemoryRouter>
      <FlashcardsPage />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.spyOn(api, 'listDecks').mockResolvedValue({ items: [], total: 0 })
  vi.spyOn(api, 'listDocuments').mockResolvedValue({ items: [DOCUMENT], total: 1, limit: 50, offset: 0 })
  vi.spyOn(api, 'listSubjects').mockResolvedValue({ items: [], total: 0, limit: 50, offset: 0 })
  vi.spyOn(api, 'reviewHistory').mockResolvedValue({ items: [], total: 0 })
  vi.spyOn(api, 'reviewQueue').mockResolvedValue({ items: [], total: 0 })
  vi.spyOn(api, 'createDeck')
  vi.spyOn(api, 'getDeck')
  vi.spyOn(api, 'deleteDeck').mockResolvedValue(undefined)
  vi.spyOn(api, 'addCard')
  vi.spyOn(api, 'deleteCard').mockResolvedValue(undefined)
  vi.spyOn(api, 'reviewCard')
})

describe('flashcards page', () => {
  it('generates a deck from the chosen document and lists its cards', async () => {
    vi.spyOn(api, 'createDeck').mockResolvedValue(DETAIL)
    vi.spyOn(api, 'listDecks')
      .mockResolvedValueOnce({ items: [], total: 0 })
      .mockResolvedValue({ items: [DECK], total: 1 })
    const user = userEvent.setup()
    renderPage()

    await screen.findByText('No decks yet. Generate one above.')
    await user.type(screen.getByLabelText('Title (optional)'), 'Week 3 cards')
    await user.click(screen.getByRole('checkbox', { name: 'os-notes.pdf' }))
    await user.selectOptions(screen.getByLabelText('Cards'), '5')
    await user.click(screen.getByRole('button', { name: 'Generate deck' }))

    expect(api.createDeck).toHaveBeenCalledWith({
      title: 'Week 3 cards',
      document_ids: ['d1'],
      subject_id: null,
      card_count: 5,
    })
    expect(
      await screen.findByRole('heading', { level: 2, name: 'Deck: os-notes' }),
    ).toBeInTheDocument()
    expect(screen.getByText('Second card')).toBeInTheDocument()
    expect(screen.getByText('5 cards, 2 due now.')).toBeInTheDocument()
    expect(await screen.findByRole('listitem', { name: 'Deck: os-notes' })).toHaveTextContent('5 cards - 2 due now')
  })

  it('reviews due cards, reveals answers and rates them', async () => {
    vi.spyOn(api, 'listDecks').mockResolvedValue({ items: [DECK], total: 1 })
    vi.spyOn(api, 'reviewQueue').mockResolvedValue({
      items: [queueCard(), queueCard({ id: 'c2', front: 'Second due card', back: 'answer2' })],
      total: 2,
    })
    vi.spyOn(api, 'reviewCard').mockResolvedValue({
      card: card({ interval_days: 1, repetitions: 1, ease_factor: 2.6 }),
      review: {
        id: 'r1',
        card_id: 'c1',
        deck_id: 'deck1',
        deck_title: 'Deck: os-notes',
        front: queueCard().front,
        rating: 4,
        reviewed_at: '2026-03-02T11:00:00',
        interval_days: 1,
        ease_factor: 2.6,
        due_at: '2026-03-03T11:00:00',
      },
    })
    const user = userEvent.setup()
    renderPage()

    const start = await screen.findByRole('button', { name: 'Review due cards (2)' })
    await user.click(start)
    expect(await screen.findByRole('heading', { name: 'Card 1 of 2' })).toBeInTheDocument()
    expect(screen.getByText(/Round robin scheduling/)).toBeInTheDocument()
    expect(screen.queryByText('slice')).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Show answer' }))
    expect(screen.getByText('slice')).toBeInTheDocument()
    expect(screen.getByText(/Round robin scheduling gives each process a fixed time slice/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Good' }))
    expect(api.reviewCard).toHaveBeenCalledWith('c1', 4)
    expect(await screen.findByRole('heading', { name: 'Card 2 of 2' })).toBeInTheDocument()
    expect(await screen.findByText('Next review in 1 day.')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Show answer' }))
    await user.click(screen.getByRole('button', { name: 'Again' }))
    expect(api.reviewCard).toHaveBeenLastCalledWith('c2', 1)
    expect(screen.queryByRole('region', { name: 'Review session' })).not.toBeInTheDocument()
  })

  it('says honestly when no cards are due', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('No decks yet. Generate one above.')
    await user.click(screen.getByRole('button', { name: 'Review due cards' }))
    expect(await screen.findByText(/No cards are due today/)).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Review session' })).not.toBeInTheDocument()
  })

  it('shows deck cards, adds a manual card and deletes only after confirmation', async () => {
    vi.spyOn(api, 'listDecks').mockResolvedValue({ items: [DECK], total: 1 })
    vi.spyOn(api, 'getDeck').mockResolvedValue(DETAIL)
    vi.spyOn(api, 'addCard').mockResolvedValue(card({ id: 'c3', front: 'What is a quantum?', back: 'A time slice.' }))
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    const user = userEvent.setup()
    renderPage()

    await user.click(await screen.findByRole('button', { name: 'Open Deck: os-notes' }))
    expect(
      await screen.findByRole('heading', { level: 2, name: 'Deck: os-notes' }),
    ).toBeInTheDocument()
    expect(screen.getAllByText(/next review in 0 days/)).toHaveLength(2)

    await user.type(screen.getByLabelText('New card: question'), 'What is a quantum?')
    await user.type(screen.getByLabelText('New card: answer'), 'A time slice.')
    await user.click(screen.getByRole('button', { name: 'Add card' }))
    expect(api.addCard).toHaveBeenCalledWith('deck1', {
      front: 'What is a quantum?',
      back: 'A time slice.',
    })

    const firstCard = screen.getByRole('listitem', { name: DETAIL.cards[0].front })
    await user.click(within(firstCard).getByRole('button', { name: /Delete card/ }))
    expect(api.deleteCard).not.toHaveBeenCalled()

    vi.spyOn(window, 'confirm').mockReturnValue(true)
    await user.click(within(firstCard).getByRole('button', { name: /Delete card/ }))
    expect(api.deleteCard).toHaveBeenCalledWith('deck1', 'c1')

    const row = screen.getByRole('listitem', { name: 'Deck: os-notes' })
    await user.click(within(row).getByRole('button', { name: 'Delete Deck: os-notes' }))
    expect(api.deleteDeck).toHaveBeenCalledWith('deck1')
  })

  it('reports generation and review errors from the API', async () => {
    vi.spyOn(api, 'createDeck').mockRejectedValue(
      new ApiError(422, 'not_enough_content', 'The selected documents do not contain enough text to build flashcards.'),
    )
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('No decks yet. Generate one above.')
    await user.click(screen.getByRole('checkbox', { name: 'os-notes.pdf' }))
    await user.click(screen.getByRole('button', { name: 'Generate deck' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The selected documents do not contain enough text to build flashcards. (not_enough_content)',
    )
  })
})
