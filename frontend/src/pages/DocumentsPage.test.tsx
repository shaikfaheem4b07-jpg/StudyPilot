import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError } from '../lib/api'
import type { StudyDocument, SummaryResult } from '../lib/types'
import { DocumentsPage } from './DocumentsPage'

function document(overrides: Partial<StudyDocument> = {}): StudyDocument {
  return {
    id: 'd1',
    filename: 'lecture-notes.pdf',
    subject_id: null,
    status: 'ready',
    failure_code: null,
    failure_message: null,
    page_count: 4,
    size_bytes: 2048,
    content_type: 'application/pdf',
    embedding_space_id: 'space1',
    embedding_model: 'local-hash-384',
    embedding_dim: 384,
    created_at: '2026-03-01T10:00:00',
    updated_at: '2026-03-01T10:00:00',
    ...overrides,
  }
}

function renderPage() {
  return render(
    <MemoryRouter>
      <DocumentsPage />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.spyOn(api, 'listDocuments').mockResolvedValue({ items: [], total: 0, limit: 50, offset: 0 })
  vi.spyOn(api, 'listSubjects').mockResolvedValue({ items: [], total: 0, limit: 50, offset: 0 })
  vi.spyOn(api, 'uploadDocument')
  vi.spyOn(api, 'renameDocument')
  vi.spyOn(api, 'deleteDocument').mockResolvedValue(undefined)
  vi.spyOn(api, 'reprocessDocument')
  vi.spyOn(api, 'documentSummary')
})

describe('documents page', () => {
  it('lists documents, shows a failed document message and disables summary until ready', async () => {
    vi.spyOn(api, 'listDocuments').mockResolvedValue({
      items: [
        document(),
        document({
          id: 'd2',
          filename: 'scanned.pdf',
          status: 'failed',
          page_count: null,
          failure_code: 'scanned_or_empty',
          failure_message: 'The PDF has no extractable text. It may be a scan.',
        }),
      ],
      total: 2,
      limit: 50,
      offset: 0,
    })
    renderPage()

    const failed = await screen.findByRole('listitem', { name: 'scanned.pdf' })
    expect(within(failed).getByText(/no extractable text/)).toBeInTheDocument()
    expect(within(failed).getByText(/scanned_or_empty/)).toBeInTheDocument()
    expect(within(failed).getByRole('button', { name: 'Summary scanned.pdf' })).toBeDisabled()

    const ready = screen.getByRole('listitem', { name: 'lecture-notes.pdf' })
    expect(within(ready).getByText('ready')).toBeInTheDocument()
    expect(within(ready).getByRole('button', { name: 'Summary lecture-notes.pdf' })).toBeEnabled()
  })

  it('uploads a PDF with a subject and refreshes the list', async () => {
    vi.spyOn(api, 'listSubjects').mockResolvedValue({
      items: [
        {
          id: 's1',
          name: 'Biology',
          description: null,
          created_at: '2026-03-01T10:00:00',
          updated_at: '2026-03-01T10:00:00',
        },
      ],
      total: 1,
      limit: 50,
      offset: 0,
    })
    vi.spyOn(api, 'uploadDocument').mockResolvedValue(document({ filename: 'cell-biology.pdf' }))
    vi.spyOn(api, 'listDocuments')
      .mockResolvedValueOnce({ items: [], total: 0, limit: 50, offset: 0 })
      .mockResolvedValue({
        items: [document({ filename: 'cell-biology.pdf' })],
        total: 1,
        limit: 50,
        offset: 0,
      })
    const user = userEvent.setup()
    renderPage()

    await screen.findByText('No documents yet.')
    const file = new File(['%PDF-1.4 test'], 'cell-biology.pdf', { type: 'application/pdf' })
    await user.upload(screen.getByLabelText('PDF file'), file)
    await user.selectOptions(screen.getByLabelText('Subject (optional)'), 's1')
    await user.click(screen.getByRole('button', { name: 'Upload PDF' }))

    expect(api.uploadDocument).toHaveBeenCalledWith(file, 's1')
    expect(await screen.findByText(/Uploaded "cell-biology.pdf"/)).toBeInTheDocument()
    expect(await screen.findByRole('listitem', { name: 'cell-biology.pdf' })).toBeInTheDocument()
  })

  it('shows the extractive summary with page references', async () => {
    vi.spyOn(api, 'listDocuments').mockResolvedValue({
      items: [document()],
      total: 1,
      limit: 50,
      offset: 0,
    })
    const summary: SummaryResult = {
      document_id: 'd1',
      filename: 'lecture-notes.pdf',
      mode: 'extractive',
      provider: 'local_extractive',
      model: 'local-extractive-v1',
      sentences: [{ text: 'Photosynthesis converts light into chemical energy.', page: 2, marker: '[S1]' }],
      note: 'Extractive mode: sentences are quoted from your document.',
    }
    vi.spyOn(api, 'documentSummary').mockResolvedValue(summary)
    const user = userEvent.setup()
    renderPage()

    await user.click(await screen.findByRole('button', { name: 'Summary lecture-notes.pdf' }))
    expect(api.documentSummary).toHaveBeenCalledWith('d1')
    const panel = await screen.findByRole('region', { name: 'Document summary' })
    expect(within(panel).getByText(/Photosynthesis converts light/)).toBeInTheDocument()
    expect(within(panel).getByText(/page 2/)).toBeInTheDocument()
    expect(within(panel).getByText(/Extractive mode/)).toBeInTheDocument()
  })

  it('reports upload and API failures with a safe message', async () => {
    vi.spyOn(api, 'uploadDocument').mockRejectedValue(
      new ApiError(415, 'unsupported_file_type', 'Only PDF files are supported.'),
    )
    const user = userEvent.setup()
    renderPage()

    await screen.findByText('No documents yet.')
    const file = new File(['broken'], 'notes.pdf', { type: 'application/pdf' })
    await user.upload(screen.getByLabelText('PDF file'), file)
    await user.click(screen.getByRole('button', { name: 'Upload PDF' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Only PDF files are supported. (unsupported_file_type)',
    )
  })

  it('renames and deletes a document only after confirmation', async () => {
    vi.spyOn(api, 'listDocuments').mockResolvedValue({
      items: [document()],
      total: 1,
      limit: 50,
      offset: 0,
    })
    vi.spyOn(api, 'renameDocument').mockResolvedValue(document({ filename: 'week-1.pdf' }))
    vi.spyOn(window, 'prompt').mockReturnValue('week-1.pdf')
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    const user = userEvent.setup()
    renderPage()

    await user.click(await screen.findByRole('button', { name: 'Rename lecture-notes.pdf' }))
    expect(api.renameDocument).toHaveBeenCalledWith('d1', 'week-1.pdf')

    await user.click(screen.getByRole('button', { name: 'Delete lecture-notes.pdf' }))
    expect(api.deleteDocument).not.toHaveBeenCalled()

    vi.spyOn(window, 'confirm').mockReturnValue(true)
    await user.click(screen.getByRole('button', { name: 'Delete lecture-notes.pdf' }))
    expect(api.deleteDocument).toHaveBeenCalledWith('d1')
  })
})
