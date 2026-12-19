import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError } from '../lib/api'
import type { Quiz, QuizAttempt, QuizDetail, StudyDocument } from '../lib/types'
import { QuizzesPage } from './QuizzesPage'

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

const QUIZ: Quiz = {
  id: 'q1',
  title: 'Quiz: os-notes',
  mode: 'extractive',
  subject_id: null,
  document_ids: ['d1'],
  question_count: 3,
  created_at: '2026-03-02T10:00:00',
  stats: { attempts: 0, best_percent: null, last_percent: null },
}

const DETAIL: QuizDetail = {
  ...QUIZ,
  questions: [
    {
      id: 'qq1',
      ordinal: 0,
      prompt: 'Fill in the blank: "Round robin scheduling gives each process a fixed time ____."',
      options: ['slice', 'queue', 'frame', 'page'],
      filename: 'os-notes.pdf',
      page: 1,
    },
    {
      id: 'qq2',
      ordinal: 1,
      prompt: 'Fill in the blank: "The page table maps virtual pages to physical ____."',
      options: ['frames', 'tables', 'blocks', 'files'],
      filename: 'os-notes.pdf',
      page: 2,
    },
    {
      id: 'qq3',
      ordinal: 2,
      prompt: 'Fill in the blank: "An ____ stores the metadata of a file."',
      options: ['inode', 'index', 'arena', 'buffer'],
      filename: 'os-notes.pdf',
      page: 3,
    },
  ],
}

const ATTEMPT: QuizAttempt = {
  id: 'a1',
  quiz_id: 'q1',
  score_correct: 2,
  score_total: 3,
  percent: 67,
  created_at: '2026-03-02T10:05:00',
  results: [
    {
      question_id: 'qq1',
      ordinal: 0,
      prompt: DETAIL.questions[0].prompt,
      options: DETAIL.questions[0].options,
      selected_index: 0,
      correct_index: 0,
      is_correct: true,
      explanation: 'The source sentence is: "Round robin scheduling gives each process a fixed time slice."',
      document_id: 'd1',
      filename: 'os-notes.pdf',
      page: 1,
      snippet: 'Round robin scheduling gives each process a fixed time slice.',
    },
    {
      question_id: 'qq2',
      ordinal: 1,
      prompt: DETAIL.questions[1].prompt,
      options: DETAIL.questions[1].options,
      selected_index: 1,
      correct_index: 0,
      is_correct: false,
      explanation: 'The source sentence is: "The page table maps virtual pages to physical frames."',
      document_id: 'd1',
      filename: 'os-notes.pdf',
      page: 2,
      snippet: 'The page table maps virtual pages to physical frames.',
    },
    {
      question_id: 'qq3',
      ordinal: 2,
      prompt: DETAIL.questions[2].prompt,
      options: DETAIL.questions[2].options,
      selected_index: 0,
      correct_index: 0,
      is_correct: true,
      explanation: 'The source sentence is: "An inode stores the metadata of a file."',
      document_id: 'd1',
      filename: 'os-notes.pdf',
      page: 3,
      snippet: 'An inode stores the metadata of a file.',
    },
  ],
}

function renderPage() {
  return render(
    <MemoryRouter>
      <QuizzesPage />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.spyOn(api, 'listQuizzes').mockResolvedValue({ items: [], total: 0 })
  vi.spyOn(api, 'listDocuments').mockResolvedValue({ items: [DOCUMENT], total: 1, limit: 50, offset: 0 })
  vi.spyOn(api, 'listSubjects').mockResolvedValue({ items: [], total: 0, limit: 50, offset: 0 })
  vi.spyOn(api, 'createQuiz')
  vi.spyOn(api, 'getQuiz')
  vi.spyOn(api, 'deleteQuiz').mockResolvedValue(undefined)
  vi.spyOn(api, 'submitQuizAttempt')
})

describe('quizzes page', () => {
  it('generates a quiz from the chosen document and shows the questions', async () => {
    vi.spyOn(api, 'createQuiz').mockResolvedValue(DETAIL)
    vi.spyOn(api, 'listQuizzes')
      .mockResolvedValueOnce({ items: [], total: 0 })
      .mockResolvedValue({ items: [QUIZ], total: 1 })
    const user = userEvent.setup()
    renderPage()

    await screen.findByText('No quizzes yet. Generate one above.')
    await user.type(screen.getByLabelText('Title (optional)'), 'Week 3 revision')
    await user.click(screen.getByRole('checkbox', { name: 'os-notes.pdf' }))
    await user.selectOptions(screen.getByLabelText('Questions'), '3')
    await user.click(screen.getByRole('button', { name: 'Generate quiz' }))

    expect(api.createQuiz).toHaveBeenCalledWith({
      title: 'Week 3 revision',
      document_ids: ['d1'],
      subject_id: null,
      question_count: 3,
    })
    expect(
      await screen.findByRole('heading', { level: 2, name: 'Quiz: os-notes' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('article', { name: 'Question 1' })).toHaveTextContent('fixed time ____')
    expect(screen.getByRole('article', { name: 'Question 3' })).toHaveTextContent('page 3')
  })

  it('requires a document or subject before generation', async () => {
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('No quizzes yet. Generate one above.')
    await user.click(screen.getByRole('button', { name: 'Generate quiz' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Choose at least one document, or choose a subject.')
    expect(api.createQuiz).not.toHaveBeenCalled()
  })

  it('scores the attempt and shows explanations with sources', async () => {
    vi.spyOn(api, 'listQuizzes').mockResolvedValue({ items: [QUIZ], total: 1 })
    vi.spyOn(api, 'getQuiz').mockResolvedValue(DETAIL)
    vi.spyOn(api, 'submitQuizAttempt').mockResolvedValue(ATTEMPT)
    const user = userEvent.setup()
    renderPage()

    await user.click(await screen.findByRole('button', { name: 'Open Quiz: os-notes' }))
    await screen.findByRole('heading', { level: 2, name: 'Quiz: os-notes' })

    // Submitting early is blocked.
    await user.click(screen.getByRole('button', { name: 'Submit answers' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Answer all 3 questions before you submit.')
    expect(api.submitQuizAttempt).not.toHaveBeenCalled()

    const q1 = screen.getByRole('article', { name: 'Question 1' })
    const q2 = screen.getByRole('article', { name: 'Question 2' })
    const q3 = screen.getByRole('article', { name: 'Question 3' })
    await user.click(within(q1).getByLabelText('slice'))
    await user.click(within(q2).getByLabelText('tables'))
    await user.click(within(q3).getByLabelText('inode'))
    await user.click(screen.getByRole('button', { name: 'Submit answers' }))

    expect(api.submitQuizAttempt).toHaveBeenCalledWith('q1', [
      { question_id: 'qq1', selected_index: 0 },
      { question_id: 'qq2', selected_index: 1 },
      { question_id: 'qq3', selected_index: 0 },
    ])
    const score = await screen.findByRole('status', { name: 'Quiz score' })
    expect(score).toHaveTextContent('2 / 3 correct (67%)')
    expect(within(q2).getByText(/Not correct. The answer is "frames"/)).toBeInTheDocument()
    expect(within(q2).getByText(/Source: os-notes.pdf, page 2/)).toBeInTheDocument()
    expect(within(q1).getByText(/The source sentence is/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Submit answers' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(screen.getByRole('button', { name: 'Submit answers' })).toBeInTheDocument()
    expect(screen.queryByRole('status', { name: 'Quiz score' })).not.toBeInTheDocument()
  })

  it('shows saved quiz stats and deletes only after confirmation', async () => {
    vi.spyOn(api, 'listQuizzes').mockResolvedValue({
      items: [{ ...QUIZ, stats: { attempts: 2, best_percent: 67, last_percent: 33 } }],
      total: 1,
    })
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    const user = userEvent.setup()
    renderPage()

    const row = await screen.findByRole('listitem', { name: 'Quiz: os-notes' })
    expect(within(row).getByText(/2 attempts/)).toBeInTheDocument()
    expect(within(row).getByText(/best 67%/)).toBeInTheDocument()
    expect(within(row).getByText(/last 33%/)).toBeInTheDocument()

    await user.click(within(row).getByRole('button', { name: 'Delete Quiz: os-notes' }))
    expect(api.deleteQuiz).not.toHaveBeenCalled()

    vi.spyOn(window, 'confirm').mockReturnValue(true)
    await user.click(within(row).getByRole('button', { name: 'Delete Quiz: os-notes' }))
    expect(api.deleteQuiz).toHaveBeenCalledWith('q1')
  })

  it('reports generation errors from the API', async () => {
    vi.spyOn(api, 'createQuiz').mockRejectedValue(
      new ApiError(
        422,
        'not_enough_content',
        'The selected documents do not contain enough text to build a quiz.',
      ),
    )
    const user = userEvent.setup()
    renderPage()
    await screen.findByText('No quizzes yet. Generate one above.')
    await user.click(screen.getByRole('checkbox', { name: 'os-notes.pdf' }))
    await user.click(screen.getByRole('button', { name: 'Generate quiz' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The selected documents do not contain enough text to build a quiz. (not_enough_content)',
    )
  })
})
