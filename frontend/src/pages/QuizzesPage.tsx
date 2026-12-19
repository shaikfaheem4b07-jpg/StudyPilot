import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, ApiError } from '../lib/api'
import type { Quiz, QuizAttempt, QuizDetail, QuizQuestion, StudyDocument, Subject } from '../lib/types'

const COUNTS = [3, 5, 10]

function errorMessage(err: unknown): string {
  return err instanceof ApiError ? `${err.message} (${err.code})` : 'The request failed. Try again.'
}

function QuestionCard({
  question,
  selected,
  result,
  onSelect,
}: {
  question: QuizQuestion
  selected: number | undefined
  result: QuizAttempt['results'][number] | undefined
  onSelect: (index: number) => void
}) {
  const answered = selected !== undefined
  return (
    <article className="card" aria-label={`Question ${question.ordinal + 1}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3 className="text-sm font-semibold text-white">Question {question.ordinal + 1}</h3>
        <span className="text-xs text-muted">
          {question.filename} - page {question.page}
        </span>
      </div>
      <p className="mt-3 whitespace-pre-wrap text-sm leading-relaxed text-slate-100">{question.prompt}</p>
      <fieldset className="mt-3 space-y-2">
        <legend className="sr-only">Choose one answer</legend>
        {question.options.map((option, index) => {
          const isCorrect = result?.correct_index === index
          const isWrongPick = result !== undefined && result.selected_index === index && !result.is_correct
          const tone = isCorrect
            ? 'border-emerald-500/50 bg-emerald-500/10'
            : isWrongPick
              ? 'border-rose-500/50 bg-rose-500/10'
              : selected === index
                ? 'border-primary/60 bg-primary/10'
                : 'border-white/10'
          return (
            <label
              key={option}
              className={`flex cursor-pointer items-center gap-2 rounded-xl border px-3 py-2 text-sm text-slate-200 ${tone}`}
            >
              <input
                type="radio"
                name={`question-${question.id}`}
                checked={selected === index}
                disabled={result !== undefined}
                onChange={() => onSelect(index)}
              />
              <span>{option}</span>
              {isCorrect && <span className="ml-auto text-xs text-emerald-200">Correct</span>}
              {isWrongPick && <span className="ml-auto text-xs text-rose-200">Your pick</span>}
            </label>
          )
        })}
      </fieldset>
      {result ? (
        <div className="mt-3 rounded-xl bg-surface p-3 text-xs text-slate-300">
          <p className={result.is_correct ? 'text-emerald-200' : 'text-rose-200'}>
            {result.is_correct ? 'Correct.' : `Not correct. The answer is "${result.options[result.correct_index]}".`}
          </p>
          <p className="mt-1">{result.explanation}</p>
          <p className="mt-1 text-muted">
            Source: {result.filename}, page {result.page}
          </p>
        </div>
      ) : answered ? (
        <p className="mt-2 text-xs text-muted">Answer saved. Submit the quiz to see the result.</p>
      ) : (
        <p className="mt-2 text-xs text-amber-200" role="status">
          Choose an answer for this question.
        </p>
      )}
    </article>
  )
}

export function QuizzesPage() {
  const [quizzes, setQuizzes] = useState<Quiz[]>([])
  const [documents, setDocuments] = useState<StudyDocument[]>([])
  const [subjects, setSubjects] = useState<Subject[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [title, setTitle] = useState('')
  const [subjectId, setSubjectId] = useState('')
  const [documentIds, setDocumentIds] = useState<string[]>([])
  const [count, setCount] = useState(5)
  const [generating, setGenerating] = useState(false)
  const [generateError, setGenerateError] = useState<string | null>(null)

  const [current, setCurrent] = useState<QuizDetail | null>(null)
  const [answers, setAnswers] = useState<Record<string, number>>({})
  const [result, setResult] = useState<QuizAttempt | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [quizError, setQuizError] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setLoadError(null)
    try {
      const [quizResult, documentResult, subjectResult] = await Promise.allSettled([
        api.listQuizzes(),
        api.listDocuments({ status: 'ready' }),
        api.listSubjects(),
      ])
      if (quizResult.status === 'fulfilled') {
        setQuizzes(quizResult.value.items)
      } else {
        setLoadError(errorMessage(quizResult.reason))
      }
      if (documentResult.status === 'fulfilled') {
        setDocuments(documentResult.value.items)
      }
      if (subjectResult.status === 'fulfilled') {
        setSubjects(subjectResult.value.items)
      }
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const resultByQuestion = useMemo(() => {
    const map = new Map<string, QuizAttempt['results'][number]>()
    for (const item of result?.results ?? []) {
      map.set(item.question_id, item)
    }
    return map
  }, [result])

  const answeredCount = current ? current.questions.filter((q) => answers[q.id] !== undefined).length : 0

  async function generate(event: FormEvent) {
    event.preventDefault()
    setGenerateError(null)
    if (documents.length === 0) {
      setGenerateError('Upload a ready PDF before you generate a quiz.')
      return
    }
    if (!subjectId && documentIds.length === 0) {
      setGenerateError('Choose at least one document, or choose a subject.')
      return
    }
    setGenerating(true)
    try {
      const quiz = await api.createQuiz({
        title: title.trim() || null,
        document_ids: documentIds,
        subject_id: subjectId || null,
        question_count: count,
      })
      setCurrent(quiz)
      setAnswers({})
      setResult(null)
      setQuizError(null)
      setTitle('')
      setDocumentIds([])
      await load()
    } catch (err) {
      setGenerateError(errorMessage(err))
    } finally {
      setGenerating(false)
    }
  }

  async function openQuiz(quiz: Quiz) {
    setQuizError(null)
    setResult(null)
    setAnswers({})
    try {
      const detail = await api.getQuiz(quiz.id)
      setCurrent(detail)
    } catch (err) {
      setLoadError(errorMessage(err))
    }
  }

  function choose(questionId: string, index: number) {
    setAnswers((prev) => ({ ...prev, [questionId]: index }))
  }

  async function submit() {
    if (!current) {
      return
    }
    if (answeredCount !== current.questions.length) {
      setQuizError(`Answer all ${current.questions.length} questions before you submit.`)
      return
    }
    setQuizError(null)
    setSubmitting(true)
    try {
      const attempt = await api.submitQuizAttempt(
        current.id,
        current.questions.map((question) => ({
          question_id: question.id,
          selected_index: answers[question.id],
        })),
      )
      setResult(attempt)
      await load()
    } catch (err) {
      setQuizError(errorMessage(err))
    } finally {
      setSubmitting(false)
    }
  }

  function tryAgain() {
    setAnswers({})
    setResult(null)
    setQuizError(null)
  }

  async function removeQuiz(quiz: Quiz) {
    if (!window.confirm(`Delete the quiz "${quiz.title}" and its attempts?`)) {
      return
    }
    setBusyId(quiz.id)
    setLoadError(null)
    try {
      await api.deleteQuiz(quiz.id)
      if (current?.id === quiz.id) {
        setCurrent(null)
        setResult(null)
        setAnswers({})
      }
      await load()
    } catch (err) {
      setLoadError(errorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  const selectedDocuments = documentIds.length > 0 ? `${documentIds.length} chosen` : 'all ready documents'

  return (
    <div className="space-y-8">
      <header>
        <h1 className="text-2xl font-bold text-white">Quizzes</h1>
        <p className="mt-1 text-sm text-muted">
          Build fill-the-blank questions from your own documents. Each question keeps its file and page.
        </p>
      </header>

      {loadError && (
        <div className="alert-error" role="alert">
          {loadError}
        </div>
      )}

      <section className="card" aria-label="Generate quiz">
        <h2 className="text-lg font-semibold text-white">Generate a quiz</h2>
        <form className="mt-4 grid gap-4 sm:grid-cols-2" onSubmit={generate} noValidate>
          {generateError && (
            <div className="alert-error sm:col-span-2" role="alert">
              {generateError}
            </div>
          )}
          <div>
            <label className="label" htmlFor="quiz-title">
              Title (optional)
            </label>
            <input
              id="quiz-title"
              className="input"
              placeholder="Week 3 revision"
              maxLength={200}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </div>
          <div>
            <label className="label" htmlFor="quiz-subject">
              Subject (optional)
            </label>
            <select
              id="quiz-subject"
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
            <p className="mt-1 text-xs text-muted">No documents chosen means {selectedDocuments}.</p>
          </fieldset>
          <div>
            <label className="label" htmlFor="quiz-count">
              Questions
            </label>
            <select
              id="quiz-count"
              className="input"
              value={count}
              onChange={(e) => setCount(Number(e.target.value))}
            >
              {COUNTS.map((value) => (
                <option key={value} value={value}>
                  {value} questions
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-end">
            <button type="submit" className="btn-primary" disabled={generating || documents.length === 0}>
              {generating ? 'Generating...' : 'Generate quiz'}
            </button>
          </div>
        </form>
      </section>

      {current && (
        <section className="space-y-4" aria-label="Take quiz">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-xl font-bold text-white">{current.title}</h2>
              <p className="text-xs text-muted">
                {current.question_count} questions, {current.mode} mode. Answered {answeredCount} of{' '}
                {current.questions.length}.
              </p>
            </div>
            <div className="flex gap-2">
              <button type="button" className="btn-secondary btn-small" onClick={() => setCurrent(null)}>
                Back to list
              </button>
              <button type="button" className="btn-danger btn-small" onClick={() => void removeQuiz(current)}>
                Delete quiz
              </button>
            </div>
          </div>

          {result && (
            <div className="card" role="status" aria-label="Quiz score">
              <p className="text-2xl font-bold text-white">
                {result.score_correct} / {result.score_total} correct ({result.percent}%)
              </p>
              <p className="mt-1 text-sm text-muted">
                {result.percent === 100
                  ? 'All answers are correct.'
                  : 'Review the explanations below, then try again.'}
              </p>
              <button type="button" className="btn-primary btn-small mt-3" onClick={tryAgain}>
                Try again
              </button>
            </div>
          )}

          {quizError && (
            <div className="alert-error" role="alert">
              {quizError}
            </div>
          )}

          <div className="space-y-3">
            {current.questions.map((question) => (
              <QuestionCard
                key={question.id}
                question={question}
                selected={answers[question.id]}
                result={resultByQuestion.get(question.id)}
                onSelect={(index) => choose(question.id, index)}
              />
            ))}
          </div>

          {!result && (
            <button type="button" className="btn-primary" onClick={() => void submit()} disabled={submitting}>
              {submitting ? 'Checking answers...' : 'Submit answers'}
            </button>
          )}
        </section>
      )}

      <section aria-label="Saved quizzes" className="space-y-4">
        <h2 className="text-lg font-semibold text-white">Saved quizzes</h2>
        {loading ? (
          <p className="text-sm text-muted">Loading quizzes...</p>
        ) : quizzes.length === 0 ? (
          <div className="card">
            <p className="text-sm text-muted">No quizzes yet. Generate one above.</p>
          </div>
        ) : (
          <ul className="space-y-3">
            {quizzes.map((quiz) => (
              <li key={quiz.id} className="card" aria-label={quiz.title}>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h3 className="truncate text-base font-semibold text-white">{quiz.title}</h3>
                    <p className="mt-1 text-xs text-muted">
                      {quiz.question_count} questions - {quiz.stats.attempts} attempt
                      {quiz.stats.attempts === 1 ? '' : 's'}
                      {quiz.stats.best_percent !== null ? ` - best ${quiz.stats.best_percent}%` : ''}
                      {quiz.stats.last_percent !== null ? ` - last ${quiz.stats.last_percent}%` : ''}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      className="btn-secondary btn-small"
                      aria-label={`Open ${quiz.title}`}
                      onClick={() => void openQuiz(quiz)}
                    >
                      Open
                    </button>
                    <button
                      type="button"
                      className="btn-danger btn-small"
                      aria-label={`Delete ${quiz.title}`}
                      onClick={() => void removeQuiz(quiz)}
                      disabled={busyId === quiz.id}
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
    </div>
  )
}
