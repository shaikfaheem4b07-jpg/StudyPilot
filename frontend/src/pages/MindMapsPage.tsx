import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { api, ApiError } from '../lib/api'
import { layoutTree, shortLabel, VIEW_WIDTH } from '../lib/mindmapLayout'
import type { MindMap, MindMapGraph, StudyDocument } from '../lib/types'

function errorMessage(err: unknown): string {
  return err instanceof ApiError ? `${err.message} (${err.code})` : 'The request failed. Try again.'
}

function cloneGraph(graph: MindMapGraph): MindMapGraph {
  return {
    nodes: graph.nodes.map((node) => ({ ...node })),
    edges: graph.edges.map((edge) => ({ ...edge })),
  }
}

function MapGraph({
  graph,
  selectedId,
  onSelect,
}: {
  graph: MindMapGraph
  selectedId: string | null
  onSelect: (id: string) => void
}) {
  const layout = useMemo(() => layoutTree(graph), [graph])
  const positions = layout.positions
  return (
    <svg
      viewBox={`0 0 ${VIEW_WIDTH} ${layout.height}`}
      className="h-auto w-full rounded-xl border border-line bg-surface"
      role="img"
      aria-label="Mind map graph"
    >
      {graph.edges.map((edge) => {
        const from = positions[edge.source]
        const to = positions[edge.target]
        if (!from || !to) {
          return null
        }
        return (
          <line
            key={edge.id}
            x1={from.x}
            y1={from.y}
            x2={to.x}
            y2={to.y}
            stroke="rgb(var(--line))"
            strokeWidth="2"
          />
        )
      })}
      {graph.nodes.map((node) => {
        const point = positions[node.id]
        if (!point) {
          return null
        }
        const selected = node.id === selectedId
        const radius = node.id === 'root' ? 12 : 8
        return (
          <g
            key={node.id}
            role="button"
            aria-label={`Node ${node.label}`}
            tabIndex={0}
            onClick={() => onSelect(node.id)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault()
                onSelect(node.id)
              }
            }}
            style={{ cursor: 'pointer' }}
          >
            <title>{node.detail ? `${node.label} - ${node.detail}` : node.label}</title>
            <circle
              cx={point.x}
              cy={point.y}
              r={radius}
              fill={selected ? 'rgb(var(--cyan))' : 'rgb(var(--primary))'}
              stroke={selected ? 'rgb(var(--ink))' : 'none'}
              strokeWidth="2"
            />
            <text
              x={node.id === 'root' ? point.x - radius - 6 : point.x + radius + 6}
              y={point.y + 4}
              textAnchor={node.id === 'root' ? 'end' : 'start'}
              fontSize="11"
              fill="rgb(var(--ink))"
            >
              {shortLabel(node.label)}
            </text>
          </g>
        )
      })}
    </svg>
  )
}

export function MindMapsPage() {
  const [maps, setMaps] = useState<MindMap[]>([])
  const [documents, setDocuments] = useState<StudyDocument[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const [current, setCurrent] = useState<MindMap | null>(null)
  const [graph, setGraph] = useState<MindMapGraph | null>(null)
  const [dirty, setDirty] = useState(false)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [labelDraft, setLabelDraft] = useState('')
  const [documentId, setDocumentId] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    setLoadError(null)
    try {
      const [mapResult, documentResult] = await Promise.all([
        api.listMindMaps(),
        api.listDocuments({ status: 'ready' }),
      ])
      setMaps(mapResult.items)
      setDocuments(documentResult.items)
      setDocumentId((prev) => prev || documentResult.items[0]?.id || '')
    } catch (err) {
      setLoadError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const selectedNode = graph?.nodes.find((node) => node.id === selectedId) ?? null

  function selectNode(id: string) {
    setSelectedId(id)
    setLabelDraft(graph?.nodes.find((node) => node.id === id)?.label ?? '')
  }

  function openMap(mindMap: MindMap) {
    setCurrent(mindMap)
    setGraph(cloneGraph(mindMap.graph))
    setDirty(false)
    setError(null)
    setSelectedId(null)
    setLabelDraft('')
  }

  async function createMap(event: FormEvent) {
    event.preventDefault()
    setError(null)
    if (!documentId) {
      setError('Choose a document first.')
      return
    }
    setBusy(true)
    try {
      const created = await api.createMindMap({ document_id: documentId })
      setMaps((prev) => [created, ...prev])
      openMap(created)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  function applyLabel() {
    if (!graph || !selectedNode) {
      return
    }
    const label = labelDraft.trim()
    if (!label) {
      setError('A node label cannot be empty.')
      return
    }
    setError(null)
    setGraph({
      ...graph,
      nodes: graph.nodes.map((node) => (node.id === selectedNode.id ? { ...node, label } : node)),
    })
    setDirty(true)
  }

  function deleteNode() {
    if (!graph || !selectedNode || selectedNode.id === 'root') {
      return
    }
    setGraph({
      nodes: graph.nodes.filter((node) => node.id !== selectedNode.id),
      edges: graph.edges.filter(
        (edge) => edge.source !== selectedNode.id && edge.target !== selectedNode.id,
      ),
    })
    setSelectedId(null)
    setLabelDraft('')
    setDirty(true)
  }

  function addChild() {
    if (!graph || !selectedNode) {
      return
    }
    if (graph.nodes.length >= 60) {
      setError('A mind map can hold at most 60 nodes.')
      return
    }
    let counter = graph.nodes.length + 1
    while (graph.nodes.some((node) => node.id === `n${counter}`)) {
      counter += 1
    }
    const newId = `n${counter}`
    setGraph({
      nodes: [...graph.nodes, { id: newId, label: 'New idea', detail: null }],
      edges: [
        ...graph.edges,
        { id: `e-${selectedNode.id}-${newId}`, source: selectedNode.id, target: newId, label: null },
      ],
    })
    setSelectedId(newId)
    setLabelDraft('New idea')
    setDirty(true)
  }

  async function save() {
    if (!current || !graph) {
      return
    }
    setBusy(true)
    setError(null)
    try {
      const saved = await api.updateMindMap(current.id, { graph })
      setCurrent(saved)
      setGraph(cloneGraph(saved.graph))
      setDirty(false)
      setMaps((prev) => prev.map((item) => (item.id === saved.id ? saved : item)))
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  async function remove(mindMap: MindMap) {
    if (!window.confirm(`Delete the mind map "${mindMap.title}"?`)) {
      return
    }
    setError(null)
    try {
      await api.deleteMindMap(mindMap.id)
      setMaps((prev) => prev.filter((item) => item.id !== mindMap.id))
      if (current?.id === mindMap.id) {
        setCurrent(null)
        setGraph(null)
        setDirty(false)
      }
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  return (
    <div className="space-y-8">
      <header>
        <h1 className="text-2xl font-bold text-ink">Mind maps</h1>
        <p className="mt-1 text-sm text-muted">
          Turn a document into a saved graph. Each branch is a repeated word, and each leaf is a
          sentence from your file. You can edit the map and save it.
        </p>
      </header>

      {loadError && (
        <p className="alert-error" role="alert">
          {loadError}
        </p>
      )}

      <form className="card space-y-3" onSubmit={createMap} aria-label="Create a mind map">
        <h2 className="text-sm font-semibold text-ink">New mind map</h2>
        {documents.length === 0 ? (
          <p className="text-sm text-muted">No ready documents yet. Upload a PDF first.</p>
        ) : (
          <div className="flex flex-wrap items-end gap-2">
            <label className="min-w-[12rem] flex-1">
              <span className="label">Document</span>
              <select
                className="input"
                value={documentId}
                onChange={(event) => setDocumentId(event.target.value)}
              >
                {documents.map((document) => (
                  <option key={document.id} value={document.id}>
                    {document.filename}
                  </option>
                ))}
              </select>
            </label>
            <button type="submit" className="btn-primary" disabled={busy}>
              {busy ? 'Building...' : 'Build mind map'}
            </button>
          </div>
        )}
      </form>

      {error && (
        <p className="alert-error" role="alert">
          {error}
        </p>
      )}

      {current && graph && (
        <section className="card space-y-4" aria-label="Mind map editor">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold text-ink">{current.title}</h2>
            <div className="flex items-center gap-2">
              {dirty && <span className="text-xs text-warn">Unsaved changes</span>}
              <button type="button" className="btn-primary btn-small" onClick={() => void save()} disabled={busy || !dirty}>
                {busy ? 'Saving...' : 'Save changes'}
              </button>
            </div>
          </div>
          <MapGraph graph={graph} selectedId={selectedId} onSelect={selectNode} />
          <p className="text-xs text-muted">
            Click a node to select it. Nodes: {graph.nodes.length}, links: {graph.edges.length}.
          </p>
          {selectedNode ? (
            <div className="space-y-3 rounded-xl border border-line p-3" aria-label="Edit selected node">
              <div>
                <p className="text-xs text-muted">Selected node</p>
                <p className="text-sm text-ink">{selectedNode.label}</p>
                {selectedNode.detail && <p className="text-xs text-muted">{selectedNode.detail}</p>}
              </div>
              <label className="block">
                <span className="label">Label</span>
                <input
                  className="input"
                  value={labelDraft}
                  maxLength={160}
                  onChange={(event) => setLabelDraft(event.target.value)}
                />
              </label>
              <div className="flex flex-wrap gap-2">
                <button type="button" className="btn-secondary btn-small" onClick={applyLabel}>
                  Use this label
                </button>
                <button type="button" className="btn-secondary btn-small" onClick={addChild}>
                  Add child node
                </button>
                {selectedNode.id !== 'root' && (
                  <button type="button" className="btn-danger btn-small" onClick={deleteNode}>
                    Delete node
                  </button>
                )}
              </div>
            </div>
          ) : (
            <p className="text-xs text-muted">Select a node in the graph to edit it.</p>
          )}
        </section>
      )}

      <section className="space-y-3" aria-label="Saved mind maps">
        <h2 className="text-lg font-semibold text-ink">Saved mind maps</h2>
        {loading ? (
          <p className="text-sm text-muted">Loading mind maps...</p>
        ) : maps.length === 0 ? (
          <p className="text-sm text-muted">No saved mind maps yet.</p>
        ) : (
          <ul className="space-y-2">
            {maps.map((mindMap) => (
              <li
                key={mindMap.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-card px-3 py-2"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-ink">{mindMap.title}</p>
                  <p className="text-xs text-muted">
                    {mindMap.graph.nodes.length} nodes, {mindMap.graph.edges.length} links
                  </p>
                </div>
                <div className="flex gap-2">
                  <button type="button" className="btn-secondary btn-small" onClick={() => openMap(mindMap)}>
                    Open
                  </button>
                  <button type="button" className="btn-danger btn-small" onClick={() => void remove(mindMap)}>
                    Delete
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
