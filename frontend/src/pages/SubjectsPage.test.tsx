import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError } from '../lib/api'
import type { Subject } from '../lib/types'
import { SubjectsPage } from './SubjectsPage'

function subject(overrides: Partial<Subject> = {}): Subject {
  return {
    id: 's1',
    name: 'Linear algebra',
    description: 'Lectures 1 to 6',
    created_at: '2026-02-01T10:00:00',
    updated_at: '2026-02-01T10:00:00',
    ...overrides,
  }
}

beforeEach(() => {
  vi.spyOn(api, 'listSubjects').mockResolvedValue({ items: [], total: 0, limit: 50, offset: 0 })
  vi.spyOn(api, 'createSubject')
  vi.spyOn(api, 'updateSubject')
  vi.spyOn(api, 'deleteSubject').mockResolvedValue(undefined)
})

describe('subjects page', () => {
  it('lists subjects and creates a new one', async () => {
    vi.spyOn(api, 'listSubjects')
      .mockResolvedValueOnce({ items: [subject()], total: 1, limit: 50, offset: 0 })
      .mockResolvedValue({
        items: [subject(), subject({ id: 's2', name: 'Organic chemistry', description: null })],
        total: 2,
        limit: 50,
        offset: 0,
      })
    vi.spyOn(api, 'createSubject').mockResolvedValue(subject({ id: 's2', name: 'Organic chemistry', description: null }))
    const user = userEvent.setup()
    render(<SubjectsPage />)

    expect(await screen.findByRole('listitem', { name: 'Linear algebra' })).toBeInTheDocument()

    await user.type(screen.getByLabelText('Name'), 'Organic chemistry')
    await user.type(screen.getByLabelText('Description (optional)'), 'Alkanes')
    await user.click(screen.getByRole('button', { name: 'Add subject' }))

    expect(api.createSubject).toHaveBeenCalledWith('Organic chemistry', 'Alkanes')
    expect(await screen.findByRole('listitem', { name: 'Organic chemistry' })).toBeInTheDocument()
    expect(screen.getByLabelText('Name')).toHaveValue('')
  })

  it('validates an empty name before saving', async () => {
    const user = userEvent.setup()
    render(<SubjectsPage />)
    await screen.findByText('No subjects yet. Add one above.')
    await user.click(screen.getByRole('button', { name: 'Add subject' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Enter a subject name.')
    expect(api.createSubject).not.toHaveBeenCalled()
  })

  it('renames a subject and deletes only after confirmation', async () => {
    vi.spyOn(api, 'listSubjects').mockResolvedValue({ items: [subject()], total: 1, limit: 50, offset: 0 })
    vi.spyOn(api, 'updateSubject').mockResolvedValue(subject({ name: 'Algebra II' }))
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    const user = userEvent.setup()
    render(<SubjectsPage />)

    const row = await screen.findByRole('listitem', { name: 'Linear algebra' })
    await user.click(within(row).getByRole('button', { name: 'Rename Linear algebra' }))
    await user.clear(screen.getByLabelText('Subject name'))
    await user.type(screen.getByLabelText('Subject name'), 'Algebra II')
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect(api.updateSubject).toHaveBeenCalledWith('s1', { name: 'Algebra II' })

    const reloaded = await screen.findByRole('listitem', { name: 'Linear algebra' })
    await user.click(within(reloaded).getByRole('button', { name: 'Delete Linear algebra' }))
    expect(api.deleteSubject).not.toHaveBeenCalled()

    vi.spyOn(window, 'confirm').mockReturnValue(true)
    await user.click(within(reloaded).getByRole('button', { name: 'Delete Linear algebra' }))
    expect(api.deleteSubject).toHaveBeenCalledWith('s1')
  })

  it('shows a safe error when loading fails', async () => {
    vi.spyOn(api, 'listSubjects').mockRejectedValue(new ApiError(401, 'unauthorized', 'Sign in to continue.'))
    render(<SubjectsPage />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Sign in to continue. (unauthorized)')
  })
})
