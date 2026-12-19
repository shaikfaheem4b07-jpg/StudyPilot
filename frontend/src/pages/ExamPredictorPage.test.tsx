import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError } from '../lib/api'
import type { ExamPrediction, StudyDocument } from '../lib/types'
import { ExamPredictorPage } from './ExamPredictorPage'

const PAPER: StudyDocument = {
  id: 'd1',
  filename: 'paper-2024.pdf',
  subject_id: null,
  status: 'ready',
  failure_code: null,
  failure_message: null,
  page_count: 2,
  size_bytes: 2048,
  content_type: 'application/pdf',
  embedding_space_id: 'space1',
  embedding_model: 'local-lexical-hash-v1',
  embedding_dim: 384,
  created_at: '2026-03-01T10:00:00',
  updated_at: '2026-03-01T10:00:00',
}

const PREDICTION: ExamPrediction = {
  items: [
    {
      topic: 'Memory',
      paper_count: 2,
      page_count: 3,
      mentions: 5,
      confidence: 'medium',
      basis: 'Seen in 2 of 2 past paper(s) and on 3 page(s).',
      evidence: [
        {
          document_id: 'd1',
          filename: 'paper-2024.pdf',
          page: 1,
          snippet: 'Virtual memory lets a process use more memory than the physical RAM.',
        },
      ],
    },
  ],
  paper_count: 2,
  papers: [{ document_id: 'd1', filename: 'paper-2024.pdf' }],
  flags: [],
  disclaimer: 'This is a study hint built only from the past papers you selected. It is not a guarantee.',
}

beforeEach(() => {
  vi.spyOn(api, 'listDocuments').mockResolvedValue({ items: [PAPER], total: 1, limit: 50, offset: 0 })
  vi.spyOn(api, 'predictExam').mockResolvedValue(PREDICTION)
})

describe('ExamPredictorPage', () => {
  it('asks for a past paper and sends the chosen ids', async () => {
    const user = userEvent.setup()
    render(<ExamPredictorPage />)

    await user.click(await screen.findByRole('button', { name: 'Show topic hints' }))
    expect(screen.getByRole('alert')).toHaveTextContent('Choose at least one past paper.')
    expect(api.predictExam).not.toHaveBeenCalled()

    await user.click(screen.getByRole('checkbox', { name: /paper-2024/ }))
    await user.click(screen.getByRole('button', { name: 'Show topic hints' }))

    expect(api.predictExam).toHaveBeenCalledWith({ document_ids: ['d1'] })
  })

  it('shows the disclaimer, confidence label and page evidence', async () => {
    const user = userEvent.setup()
    render(<ExamPredictorPage />)

    await user.click(await screen.findByRole('checkbox', { name: /paper-2024/ }))
    await user.click(screen.getByRole('button', { name: 'Show topic hints' }))

    expect(await screen.findByRole('note')).toHaveTextContent('not a guarantee')
    const card = screen.getByRole('article', { name: 'Topic Memory' })
    expect(card).toHaveTextContent('Medium hint')
    expect(card).toHaveTextContent('paper-2024.pdf - page 1')
    expect(card).toHaveTextContent('Virtual memory lets a process use more memory')
  })

  it('shows the server error and keeps the page usable', async () => {
    vi.spyOn(api, 'predictExam').mockRejectedValue(
      new ApiError(422, 'no_past_papers', 'Choose at least one past paper.'),
    )
    const user = userEvent.setup()
    render(<ExamPredictorPage />)

    await user.click(await screen.findByRole('checkbox', { name: /paper-2024/ }))
    await user.click(screen.getByRole('button', { name: 'Show topic hints' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Choose at least one past paper. (no_past_papers)')
  })
})
