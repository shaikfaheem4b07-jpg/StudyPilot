import type { MindMapGraph } from './types'

export const VIEW_WIDTH = 780
const ROOT_X = 160
const BRANCH_X = 300
const LEAF_X = 500
const ROW_GAP = 34

export interface Point {
  x: number
  y: number
}

export interface GraphLayout {
  positions: Record<string, Point>
  height: number
}

/** Lay the map out as a left-to-right tree: root, branches, leaves. A tree
 *  layout keeps every label on its own row, so labels do not overlap. */
export function layoutTree(graph: MindMapGraph): GraphLayout {
  const positions: Record<string, Point> = {}
  if (graph.nodes.length === 0) {
    return { positions, height: 320 }
  }

  const children: Record<string, string[]> = {}
  for (const edge of graph.edges) {
    if (!children[edge.source]) {
      children[edge.source] = []
    }
    children[edge.source].push(edge.target)
  }

  const root = graph.nodes.find((node) => node.id === 'root') ?? graph.nodes[0]
  const branches = (children[root.id] ?? []).filter((id, index, list) => list.indexOf(id) === index)
  const leavesOf: Record<string, string[]> = {}
  for (const branchId of branches) {
    leavesOf[branchId] = (children[branchId] ?? []).filter(
      (id, index, list) => list.indexOf(id) === index && id !== root.id,
    )
  }

  const reached = new Set<string>([root.id, ...branches, ...Object.values(leavesOf).flat()])
  const orphans = graph.nodes.filter((node) => !reached.has(node.id)).map((node) => node.id)
  for (const orphan of orphans) {
    branches.push(orphan)
    leavesOf[orphan] = []
  }

  const rows = branches.reduce((total, branchId) => total + 1 + leavesOf[branchId].length, 0)
  const height = Math.max(320, rows * ROW_GAP + 40)
  let cursor = Math.max(20, (height - rows * ROW_GAP) / 2) + ROW_GAP / 2

  const branchYs: number[] = []
  for (const branchId of branches) {
    branchYs.push(cursor)
    positions[branchId] = { x: BRANCH_X, y: cursor }
    cursor += ROW_GAP
    for (const leafId of leavesOf[branchId]) {
      positions[leafId] = { x: LEAF_X, y: cursor }
      cursor += ROW_GAP
    }
  }

  const rootY = branchYs.length > 0 ? branchYs[Math.floor((branchYs.length - 1) / 2)] : height / 2
  positions[root.id] = { x: ROOT_X, y: rootY }
  return { positions, height }
}

export function shortLabel(label: string, max = 44): string {
  return label.length > max ? `${label.slice(0, max - 1)}...` : label
}
