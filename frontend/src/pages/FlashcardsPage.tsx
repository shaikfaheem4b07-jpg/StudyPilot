import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, ApiError } from '../lib/api'
import type {
  Deck,
  DeckDetail,
  Flashcard,
  FlashcardReview,
  QueueCard,
  StudyDocument,
  Subject,
} from '../lib/types'

const CARD_COUNTS = [5, 10, 20]
const RATINGS = [
  { value: 1, label: 'Again', hint: 'I forgot it' },
  { value: 3, label: 'Hard', hint: 'I remembered with difficulty' },
  { value: 4, label: 'Good', hint: 'I remembered it' },
  { value: 5, label: 'Easy', hint: 'It was easy' },
]

function errorMessage(err: unknown): string {
  return err instanceof ApiError ? `${err.message} (${err.code})` : 'The request failed. Try again.'
}

function ratingLabel(rating: number): string {
  if (rating < 3) {
    return 'Again'
  }
  if (rating === 3) {
    return 'Hard'
  }
  if (rating === 4) {
    return 'Good'
  }
  return 'Easy'
}

export function FlashcardsPage() {
  const [decks, setDecks] = useState<Deck[]>([])
  const [documents, setDocuments] = useState<StudyDocument[]>([])
  const [subjects, setSubjects] = useState<Subject[]>([])
  const [history, setHistory] = useState<FlashcardReview[]>([])
  const [queue, setQueue] = useState<QueueCard[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [title, setTitle] = useState('')
  const [subjectId, setSubjectId] = useState('')
  const [documentIds, setDocumentIds] = useState<string[]>([])
  const [count, setCount] = useState(10)
  const [generating, setGenerating] = useState(false)
  const [generateError, setGenerateError] = useState<string | null>(null)

  const [currentDeck, setCurrentDeck] = useState<DeckDetail | null>(null)
  const [front, setFront] = useState('')
  const [back, setBack] = useState('')
  const [cardError, setCardError] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)

  const [reviewing, setReviewing] = useState(false)
  const [reviewIndex, setReviewIndex] = useState(0)
  const [revealed, setRevealed] = useState(false)
  const [ratingBusy, setRatingBusy] = useState(false)
  const [reviewMessage, setReviewMessage] = useState<string | null>(null)
  const [reviewError, setReviewError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setLoadError(null)
    try {
      const [deckResult, documentResult, subjectResult, historyResult, queueResult] =
        await Promise.allSettled([
          api.listDecks(),
          api.listDocuments({ status: 'ready' }),
          api.listSubjects(),
          api.reviewHistory(20),
          api.reviewQueue(100),
        ])
      if (deckResult.status === 'fulfilled') {
        setDecks(deckResult.value.items)
      } else {
        setLoadError(errorMessage(deckResult.reason))
      }
      if (documentResult.status === 'fulfilled') {
        setDocuments(documentResult.value.items)
      }
      if (subjectResult.status === 'fulfilled') {
        setSubjects(subjectResult.value.items)
      }
      if (historyResult.status === 'fulfilled') {
        setHistory(historyResult.value.items)
      }
      if (queueResult.status === 'fulfilled') {
        setQueue(queueResult.value.items)
      }
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  async function startReview() {
    setReviewError(null)
    setReviewMessage(null)
    try {
      const due = await api.reviewQueue(100)
      setQueue(due.items)
      if (due.items.length === 0) {
        setReviewMessage('No cards are due today. Come back later or add new cards.')
        return
      }
      setReviewIndex(0)
      setRevealed(false)
      setReviewing(true)
    } catch (err) {
      setReviewError(errorMessage(err))
    }
  }

  async function rate(quality: number) {
    const card = queue[reviewIndex]
    if (!card || ratingBusy) {
      return
    }
    setRatingBusy(true)
    setReviewError(null)
    try {
      const result = await api.reviewCard(card.id, quality)
      setHistory((prev) => [result.review, ...prev].slice(0, 20))
      setDecks((prev) =>
        prev.map((deck) =>
          deck.id === card.deck_id ? { ...deck, due_count: Math.max(0, deck.due_count - 1) } : deck,
        ),
      )
      setReviewMessage(
        `Next review in ${result.review.interval_days} day${result.review.interval_days === 1 ? '' : 's'}.`,
      )
      setRevealed(false)
      if (reviewIndex + 1 >= queue.length) {
        setReviewing(false)
        void load()
      } else {
        setReviewIndex((index) => index + 1)
      }
    } catch (err) {
      setReviewError(errorMessage(err))
    } finally {
      setRatingBusy(false)
    }
  }

  async function generateDeck(event: FormEvent) {
    event.preventDefault()
    setGenerateError(null)
    if (documents.length === 0) {
      setGenerateError('Upload a ready PDF before you generate flashcards.')
      return
    }
    if (!subjectId && documentIds.length === 0) {
      setGenerateError('Choose at least one document, or choose a subject.')
      return
    }
    setGenerating(true)
    try {
      const deck = await api.createDeck({
        title: title.trim() || null,
        document_ids: documentIds,
        subject_id: subjectId || null,
        card_count: count,
      })
      setCurrentDeck(deck)
      setTitle('')
      setDocumentIds([])
      setCardError(null)
      await load()
    } catch (err) {
      setGenerateError(errorMessage(err))
    } finally {
      setGenerating(false)
    }
  }

  async function openDeck(deck: Deck) {
    setCardError(null)
    setLoadError(null)
    try {
      setCurrentDeck(await api.getDeck(deck.id))
    } catch (err) {
      setLoadError(errorMessage(err))
    }
  }

  async function removeDeck(deck: Deck) {
    if (!window.confirm(`Delete the deck "${deck.title}" and its review history?`)) {
      return
    }
    setBusyId(deck.id)
    setLoadError(null)
    try {
      await api.deleteDeck(deck.id)
      if (currentDeck?.id === deck.id) {
        setCurrentDeck(null)
      }
      await load()
    } catch (err) {
      setLoadError(errorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  async function addCard(event: FormEvent) {
    event.preventDefault()
    if (!currentDeck) {
      return
    }
    setCardError(null)
    const cleanFront = front.trim()
    const cleanBack = back.trim()
    if (!cleanFront || !cleanBack) {
      setCardError('Enter both the question and the answer.')
      return
    }
    setBusyId('new-card')
    try {
      await api.addCard(currentDeck.id, { front: cleanFront, back: cleanBack })
      setFront('')
      setBack('')
      setCurrentDeck(await api.getDeck(currentDeck.id))
      await load()
    } catch (err) {
      setCardError(errorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  async function removeCard(deckId: string, card: Flashcard) {
    if (!window.confirm('Delete this card and its review history?')) {
      return
    }
    setBusyId(card.id)
    setCardError(null)
    try {
      await api.deleteCard(deckId, card.id)
      setCurrentDeck(await api.getDeck(deckId))
      await load()
    } catch (err) {
      setCardError(errorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  const currentCard = reviewing ? queue[reviewIndex] : undefined
  const dueTotal = queue.length

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">Flashcards</h1>
          <p className="mt-1 text-sm text-muted">
            Review cards with SM-2 spacing. Cards you find hard come back sooner.
          </p>
        </div>
        <button type="button" className="btn-primary" onClick={() => void startReview()}>
          Review due cards{dueTotal > 0 ? ` (${dueTotal})` : ''}
        </button>
      </header>

      {loadError && (
        <div className="alert-error" role="alert">
          {loadError}
        </div>
      )}

      {reviewError && (
        <div className="alert-error" role="alert">
          {reviewError}
        </div>
      )}

      {reviewMessage && (
        <div className="alert-success" role="status">
          {reviewMessage}
        </div>
      )}

      {reviewing && currentCard && (
        <section className="card space-y-4" aria-label="Review session">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-semibold text-white">
              Card {reviewIndex + 1} of {queue.length}
            </h2>
            <span className="badge">{currentCard.deck_title}</span>
          </div>
          <p className="whitespace-pre-wrap text-base leading-relaxed text-slate-100">{currentCard.front}</p>
          {currentCard.filename && currentCard.page ? (
            <p className="text-xs text-muted">
              {currentCard.filename}, page {currentCard.page}
            </p>
          ) : null}

          {revealed ? (
            <div className="space-y-3">
              <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-3">
                <p className="text-xs font-semibold uppercase tracking-wide text-emerald-200">Answer</p>
                <p className="mt-1 text-base font-semibold text-white">{currentCard.back}</p>
                {currentCard.snippet && (
                  <p className="mt-2 text-xs text-slate-300">{currentCard.snippet}</p>
                )}
              </div>
              <p className="text-xs text-muted">How well did you remember?</p>
              <div className="flex flex-wrap gap-2">
                {RATINGS.map((rating) => (
                  <button
                    key={rating.value}
                    type="button"
                    className={rating.value < 3 ? 'btn-danger btn-small' : 'btn-secondary btn-small'}
                    title={rating.hint}
                    onClick={() => void rate(rating.value)}
                    disabled={ratingBusy}
                  >
                    {rating.label}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <button type="button" className="btn-primary" onClick={() => setRevealed(true)}>
              Show answer
            </button>
          )}
        </section>
      )}

      <section className="card" aria-label="Generate flashcards">
        <h2 className="text-lg font-semibold text-white">Generate a deck</h2>
        <form className="mt-4 grid gap-4 sm:grid-cols-2" onSubmit={generateDeck} noValidate>
          {generateError && (
            <div className="alert-error sm:col-span-2" role="alert">
              {generateError}
            </div>
          )}
          <div>
            <label className="label" htmlFor="deck-title">
              Title (optional)
            </label>
            <input
              id="deck-title"
              className="input"
              placeholder="Week 3 cards"
              maxLength={200}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </div>
          <div>
            <label className="label" htmlFor="deck-subject">
              Subject (optional)
            </label>
            <select
              id="deck-subject"
              className="input"
              value={subjectId}
              onChange={(e) => {
                setSubjectId(e.target.value)
                setDocumentIds([])
              }}
            >
              <option value="">Any subject</option>
              {subjects.map((subject) => (
                <option key={subject.id} value={subject.id}>
                  {subject.name}
                </option>
              ))}
            </select>
          </div>
          <fieldset className="sm:col-span-2">
            <legend className="label">Documents</legend>
            {documents.length === 0 ? (
              <p className="text-sm text-muted">
                No ready documents. <Link to="/documents" className="text-cyan hover:underline">Upload a PDF</Link>{' '}
                first.
              </p>
            ) : (
              <ul className="grid gap-2 sm:grid-cols-2">
                {documents.map((document) => (
                  <li key={document.id}>
                    <label className="flex items-center gap-2 text-sm text-slate-200">
                      <input
                        type="checkbox"
                        checked={documentIds.includes(document.id)}
                        onChange={() =>
                          setDocumentIds((prev) =>
                            prev.includes(document.id)
                              ? prev.filter((item) => item !== document.id)
                              : [...prev, document.id],
                          )
                        }
                      />
                      {document.filename}
                    </label>
                  </li>
                ))}
              </ul>
            )}
            <p className="mt-1 text-xs text-muted">No documents chosen means all ready documents or the chosen subject.</p>
          </fieldset>
          <div>
            <label className="label" htmlFor="deck-count">
              Cards
            </label>
            <select
              id="deck-count"
              className="input"
              value={count}
              onChange={(e) => setCount(Number(e.target.value))}
            >
              {CARD_COUNTS.map((value) => (
                <option key={value} value={value}>
                  {value} cards
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-end">
            <button type="submit" className="btn-primary" disabled={generating || documents.length === 0}>
              {generating ? 'Generating...' : 'Generate deck'}
            </button>
          </div>
        </form>
      </section>

      {currentDeck && (
        <section className="card space-y-4" aria-label="Deck cards">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold text-white">{currentDeck.title}</h2>
              <p className="text-xs text-muted">
                {currentDeck.cards_total} cards, {currentDeck.due_count} due now.
              </p>
            </div>
            <button type="button" className="btn-secondary btn-small" onClick={() => setCurrentDeck(null)}>
              Close deck
            </button>
          </div>

          {cardError && (
            <div className="alert-error" role="alert">
              {cardError}
            </div>
          )}

          <ul className="space-y-2">
            {currentDeck.cards.map((card) => (
              <li key={card.id} className="rounded-xl border border-white/10 bg-surface p-3" aria-label={card.front}>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-sm text-slate-100">{card.front}</p>
                    <p className="mt-1 text-sm font-semibold text-emerald-200">{card.back}</p>
                    <p className="mt-1 text-xs text-muted">
                      {card.filename ? `${card.filename}, page ${card.page} - ` : ''}
                      next review in {card.interval_days} day{card.interval_days === 1 ? '' : 's'}
                      {card.repetitions > 0 ? ` - ${card.repetitions} reviews in a row` : ''}
                      {card.lapses > 0 ? ` - ${card.lapses} lapse${card.lapses === 1 ? '' : 's'}` : ''}
                    </p>
                  </div>
                  <button
                    type="button"
                    className="btn-danger btn-small"
                    aria-label={`Delete card ${card.front.slice(0, 40)}`}
                    onClick={() => void removeCard(currentDeck.id, card)}
                    disabled={busyId === card.id}
                  >
                    Delete
                  </button>
                </div>
              </li>
            ))}
          </ul>

          <form className="grid gap-3 sm:grid-cols-2" onSubmit={addCard} noValidate>
            <div>
              <label className="label" htmlFor="card-front">
                New card: question
              </label>
              <input
                id="card-front"
                className="input"
                value={front}
                maxLength={500}
                placeholder="What does an inode store?"
                onChange={(e) => setFront(e.target.value)}
              />
            </div>
            <div>
              <label className="label" htmlFor="card-back">
                New card: answer
              </label>
              <input
                id="card-back"
                className="input"
                value={back}
                maxLength={2000}
                placeholder="File metadata"
                onChange={(e) => setBack(e.target.value)}
              />
            </div>
            <div className="sm:col-span-2">
              <button type="submit" className="btn-secondary" disabled={busyId === 'new-card'}>
                {busyId === 'new-card' ? 'Saving...' : 'Add card'}
              </button>
            </div>
          </form>
        </section>
      )}

      <section className="space-y-4" aria-label="Saved decks">
        <h2 className="text-lg font-semibold text-white">Your decks</h2>
        {loading ? (
          <p className="text-sm text-muted">Loading decks...</p>
        ) : decks.length === 0 ? (
          <div className="card">
            <p className="text-sm text-muted">No decks yet. Generate one above.</p>
          </div>
        ) : (
          <ul className="space-y-3">
            {decks.map((deck) => (
              <li key={deck.id} className="card" aria-label={deck.title}>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h3 className="truncate text-base font-semibold text-white">{deck.title}</h3>
                    <p className="mt-1 text-xs text-muted">
                      {deck.cards_total} cards - {deck.due_count} due now
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      className="btn-secondary btn-small"
                      aria-label={`Open ${deck.title}`}
                      onClick={() => void openDeck(deck)}
                    >
                      Open
                    </button>
                    <button
                      type="button"
                      className="btn-danger btn-small"
                      aria-label={`Delete ${deck.title}`}
                      onClick={() => void removeDeck(deck)}
                      disabled={busyId === deck.id}
                    >
                      Delete
                    </button>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="space-y-3" aria-label="Review history">
        <h2 className="text-lg font-semibold text-white">Review history</h2>
        {history.length === 0 ? (
          <div className="card">
            <p className="text-sm text-muted">No reviews yet. Start a review session above.</p>
          </div>
        ) : (
          <ul className="space-y-2">
            {history.map((review) => (
              <li key={review.id} className="card py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="min-w-0 truncate text-sm text-slate-200">{review.front}</p>
                  <span
                    className={`badge ${
                      review.rating < 3 ? 'border-rose-500/40 text-rose-200' : 'border-emerald-500/40 text-emerald-200'
                    }`}
                  >
                    {ratingLabel(review.rating)}
                  </span>
                </div>
                <p className="mt-1 text-xs text-muted">
                  {review.deck_title} - {new Date(review.reviewed_at).toLocaleString()} - next in{' '}
                  {review.interval_days} day{review.interval_days === 1 ? '' : 's'}
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
