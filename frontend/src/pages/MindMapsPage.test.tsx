import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../lib/api'
import { layoutTree } from '../lib/mindmapLayout'
import type { MindMap, StudyDocument } from '../lib/types'
import { MindMapsPage } from './MindMapsPage'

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

const MAP: MindMap = {
  id: 'm1',
  title: 'Mind map: os-notes',
  document_id: 'd1',
  graph: {
    nodes: [
      { id: 'root', label: 'os-notes', detail: 'Root idea' },
      { id: 'b1', label: 'Memory', detail: 'Word that repeats 4 time(s).' },
      { id: 'b1l1', label: 'Virtual memory lets a process use more memory.', detail: 'os-notes.pdf, page 2' },
    ],
    edges: [
      { id: 'e-root-b1', source: 'root', target: 'b1', label: null },
      { id: 'e-b1-b1l1', source: 'b1', target: 'b1l1', label: null },
    ],
  },
  created_at: '2026-03-02T10:00:00',
  updated_at: '2026-03-02T10:00:00',
}

beforeEach(() => {
  vi.spyOn(api, 'listMindMaps').mockResolvedValue({ items: [MAP], total: 1 })
  vi.spyOn(api, 'listDocuments').mockResolvedValue({ items: [DOCUMENT], total: 1, limit: 50, offset: 0 })
  vi.spyOn(api, 'createMindMap').mockResolvedValue(MAP)
  vi.spyOn(api, 'updateMindMap').mockImplementation(async (_id, input) => ({ ...MAP, graph: input.graph }))
  vi.spyOn(api, 'deleteMindMap').mockResolvedValue(undefined)
})

function graph() {
  return within(screen.getByRole('img', { name: 'Mind map graph' }))
}

describe('MindMapsPage', () => {
  it('builds a map from the chosen document and draws the graph', async () => {
    const user = userEvent.setup()
    render(<MindMapsPage />)

    await user.click(await screen.findByRole('button', { name: 'Build mind map' }))
    expect(api.createMindMap).toHaveBeenCalledWith({ document_id: 'd1' })

    expect(await screen.findByRole('img', { name: 'Mind map graph' })).toBeInTheDocument()
    await user.click(graph().getAllByText('Memory')[0])
    expect(screen.getByText('Word that repeats 4 time(s).')).toBeInTheDocument()
  })

  it('renames, adds and deletes nodes, then saves the graph', async () => {
    const user = userEvent.setup()
    render(<MindMapsPage />)

    await user.click(await screen.findByRole('button', { name: 'Open' }))
    await user.click(graph().getAllByText('Memory')[0])

    const labelInput = screen.getByLabelText('Label')
    await user.clear(labelInput)
    await user.type(labelInput, 'Memory and paging')
    await user.click(screen.getByRole('button', { name: 'Use this label' }))
    expect(screen.getByText('Unsaved changes')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Add child node' }))
    expect(graph().getAllByText('New idea')[0]).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    expect(api.updateMindMap).toHaveBeenCalledTimes(1)
    const savedGraph = vi.mocked(api.updateMindMap).mock.calls[0][1].graph
    expect(savedGraph.nodes.find((node) => node.id === 'b1')?.label).toBe('Memory and paging')
    expect(savedGraph.nodes.some((node) => node.label === 'New idea')).toBe(true)

    await user.click(graph().getAllByText('New idea')[0])
    await user.click(screen.getByRole('button', { name: 'Delete node' }))
    expect(graph().queryAllByText('New idea')[0] ?? null).not.toBeInTheDocument()
  })

  it('does not let the root node be deleted', async () => {
    const user = userEvent.setup()
    render(<MindMapsPage />)

    await user.click(await screen.findByRole('button', { name: 'Open' }))
    await user.click(graph().getAllByText('os-notes')[0])
    expect(screen.queryByRole('button', { name: 'Delete node' })).not.toBeInTheDocument()
  })
})

describe('layoutTree', () => {
  it('puts the root on the left, branches in the middle and leaves on the right', () => {
    const { positions, height } = layoutTree(MAP.graph)
    expect(positions.root.x).toBeLessThan(positions.b1.x)
    expect(positions.b1.x).toBeLessThan(positions.b1l1.x)
    expect(positions.root.y).toBe(positions.b1.y)
    expect(positions.b1l1.y).toBeGreaterThan(positions.b1.y)
    expect(height).toBeGreaterThanOrEqual(320)
    expect(Object.keys(positions)).toHaveLength(3)
  })

  it('puts nodes it cannot reach on their own row', () => {
    const { positions } = layoutTree({
      nodes: [{ id: 'root', label: 'Root' }, { id: 'loose', label: 'Loose' }],
      edges: [],
    })
    expect(positions.loose).toBeDefined()
    expect(positions.loose.x).toBeGreaterThan(positions.root.x)
  })
})
