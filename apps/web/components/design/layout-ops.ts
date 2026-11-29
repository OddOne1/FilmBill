/**
 * Pure operations on a sheet layout's JSON (D1).
 *
 * The editor never decides whether a layout is ALLOWED — the engine does,
 * through `POST /documents/layouts/check`, and its sentence is what the
 * person reads. What lives here is only how a move rearranges the JSON, and
 * it lives in one place so that a drag and the keyboard buttons are the same
 * operation: a drag computes a `Target` from where the pointer is, a button
 * computes one from where the block is, and both go through `moveBlock`.
 *
 * Every function returns a NEW layout and leaves its argument untouched.
 */

export interface BlockWidth {
  unit: 'cols' | 'mm' | 'percent' | 'fill'
  value: number | null
}

export interface BlockTitle {
  text: string
  source: 'auto' | 'manual'
}

export interface BlockStyle {
  outline: boolean
  outline_color: string | null
  background: string | null
  header_background: string | null
  font_color: string | null
}

export interface BlockFrame {
  x: number
  y: number
  w: number
  h: number
}

export interface Block {
  id: string
  type: string
  width: BlockWidth
  title: BlockTitle
  style: BlockStyle
  settings: Record<string, any>
  frame?: BlockFrame | null
  rows?: Row[] | null
  items?: Block[] | null
}

export interface Row {
  id: string
  blocks: Block[]
}

export interface Page {
  size: 'A4' | 'Letter'
  orientation: 'portrait' | 'landscape'
  margins_mm: { top: number; right: number; bottom: number; left: number }
  page_numbers: boolean
  column_gap_mm: number
  row_gap_mm: number
}

export interface Layout {
  page: Page
  rows: Row[]
}

/** Where a block goes. `parentId` null is the page; otherwise a container.
 *
 * - `newRow`: a row of its own, inserted at `rowIndex` (0 = first);
 * - `inRow`: into the existing row `rowIndex`, at position `index`;
 * - `free`: into a FREE container, at the frame position given.
 */
export type Target =
  | { kind: 'newRow'; parentId: string | null; rowIndex: number }
  | { kind: 'inRow'; parentId: string | null; rowIndex: number; index: number }
  | { kind: 'free'; parentId: string; x: number; y: number }

export interface Location {
  /** null = the page. */
  parentId: string | null
  /** Index of the row inside the parent (flow) — or -1 inside a free container. */
  rowIndex: number
  /** Index inside the row, or inside the free container's items. */
  index: number
  /** 1 = a page row, 2 = inside a container, 3 = inside a container inside one. */
  level: number
}

let counter = 0
/** An id the engine accepts (`[A-Za-z0-9_-]{1,64}`), unique enough per editor. */
export function newId(prefix = 'b'): string {
  counter += 1
  return `${prefix}${Date.now().toString(36)}${counter.toString(36)}${Math.random().toString(36).slice(2, 6)}`
}

export function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

export function isContainer(block: Block): boolean {
  return block.type === 'container'
}

export function containerMode(block: Block): 'flow' | 'free' {
  return block.settings?.mode === 'free' ? 'free' : 'flow'
}

export function childrenOf(block: Block): Block[] {
  if (!isContainer(block)) return []
  if (containerMode(block) === 'free') return block.items ?? []
  return (block.rows ?? []).flatMap((r) => r.blocks)
}

/** Every block, depth first, with its location. */
export function walk(rows: Row[], parentId: string | null = null, level = 1): { block: Block; location: Location }[] {
  const out: { block: Block; location: Location }[] = []
  rows.forEach((row, r) => {
    row.blocks.forEach((block, i) => {
      out.push({ block, location: { parentId, rowIndex: r, index: i, level } })
      out.push(...walkInside(block, level))
    })
  })
  return out
}

function walkInside(block: Block, level: number): { block: Block; location: Location }[] {
  if (!isContainer(block)) return []
  if (containerMode(block) === 'flow') return walk(block.rows ?? [], block.id, level + 1)
  const out: { block: Block; location: Location }[] = []
  ;(block.items ?? []).forEach((item, i) => {
    out.push({ block: item, location: { parentId: block.id, rowIndex: -1, index: i, level: level + 1 } })
    out.push(...walkInside(item, level + 1))
  })
  return out
}

export function findBlock(layout: Layout, id: string): { block: Block; location: Location } | null {
  return walk(layout.rows).find((entry) => entry.block.id === id) ?? null
}

/** The chain of containers from the page down to (not including) `id`. */
export function ancestors(layout: Layout, id: string): Block[] {
  const chain: Block[] = []
  let current = findBlock(layout, id)
  while (current && current.location.parentId) {
    const parent = findBlock(layout, current.location.parentId)
    if (!parent) break
    chain.unshift(parent.block)
    current = parent
  }
  return chain
}

/** The rows a parent holds (the page's rows for null). Mutable reference. */
function rowsOf(layout: Layout, parentId: string | null): Row[] | null {
  if (parentId === null) return layout.rows
  const found = findBlock(layout, parentId)
  if (!found || !isContainer(found.block) || containerMode(found.block) !== 'flow') return null
  if (!found.block.rows) found.block.rows = []
  return found.block.rows
}

function itemsOf(layout: Layout, parentId: string): Block[] | null {
  const found = findBlock(layout, parentId)
  if (!found || !isContainer(found.block) || containerMode(found.block) !== 'free') return null
  if (!found.block.items) found.block.items = []
  return found.block.items
}

/** Take a block out (mutating `layout`); empty rows disappear. */
function detach(layout: Layout, id: string): Block | null {
  const found = findBlock(layout, id)
  if (!found) return null
  const { parentId, rowIndex, index } = found.location
  if (rowIndex === -1 && parentId) {
    const items = itemsOf(layout, parentId)
    if (!items) return null
    items.splice(index, 1)
    return found.block
  }
  const rows = rowsOf(layout, parentId)
  if (!rows) return null
  rows[rowIndex].blocks.splice(index, 1)
  if (rows[rowIndex].blocks.length === 0) rows.splice(rowIndex, 1)
  return found.block
}

/** The inner size of a free container's frame, in mm (outline and padding off). */
export function freeInner(container: Block, widthMm: number): { w: number; h: number } {
  const padding = Number(container.settings?.padding_mm ?? 0)
  const outline = container.style?.outline ? 0.6 : 0
  const height = Number(container.settings?.height_mm ?? 30)
  return { w: Math.max(widthMm - 2 * padding - outline, 0), h: Math.max(height - 2 * padding - outline, 0) }
}

/**
 * Move `id` to `target`. Returns the new layout, or null when the target does
 * not exist (moving a container into itself, an unknown parent).
 *
 * Coordinates of a `newRow`/`inRow` target are read BEFORE the block is taken
 * out, which is what a person pointing at a gap means; this function corrects
 * for the removal.
 */
export function moveBlock(layout: Layout, id: string, target: Target): Layout | null {
  const next = clone(layout)
  const found = findBlock(next, id)
  if (!found) return null
  if (target.parentId !== null) {
    if (target.parentId === id) return null
    if (ancestorsInclude(next, target.parentId, id)) return null
  }
  const from = found.location
  if (target.kind === 'free' && from.parentId === target.parentId && from.rowIndex === -1) {
    // Nudged inside its own frame: same place in the stacking order.
    const frame = found.block.frame ?? { x: 0, y: 0, w: 40, h: 15 }
    found.block.frame = { ...frame, x: round(target.x), y: round(target.y) }
    return next
  }
  // Whether removing the block deletes its row (it was alone) — then row
  // indexes after it shift up by one.
  let rowRemoved = false
  if (from.rowIndex !== -1) {
    const rows = rowsOf(next, from.parentId)
    rowRemoved = !!rows && rows[from.rowIndex].blocks.length === 1
  }
  const block = detach(next, id)
  if (!block) return null
  return place(next, block, target, from, rowRemoved)
}

function ancestorsInclude(layout: Layout, startId: string, id: string): boolean {
  return ancestors(layout, startId).some((b) => b.id === id)
}

function place(layout: Layout, block: Block, target: Target, from: Location | null, rowRemoved: boolean): Layout | null {
  if (target.kind === 'free') {
    const items = itemsOf(layout, target.parentId)
    if (!items) return null
    const container = findBlock(layout, target.parentId)!.block
    const frame = block.frame ?? { x: 0, y: 0, w: 40, h: 15 }
    block.frame = { x: round(target.x), y: round(target.y), w: frame.w, h: frame.h }
    // A block entering a frame from a row keeps no row width.
    if (container) items.push(block)
    return layout
  }
  // Leaving a free container: the frame goes, a column width comes.
  if (block.frame) {
    delete block.frame
    if (block.width?.unit === 'mm' && !(isContainer(block) && containerMode(block) === 'free')) {
      block.width = { unit: 'cols', value: 12 }
    }
  }
  const rows = rowsOf(layout, target.parentId)
  if (!rows) return null
  let rowIndex = target.rowIndex
  const sameParent = from !== null && from.rowIndex !== -1 && from.parentId === target.parentId
  if (sameParent && rowRemoved && from!.rowIndex < rowIndex) rowIndex -= 1
  if (target.kind === 'newRow') {
    rowIndex = Math.max(0, Math.min(rowIndex, rows.length))
    rows.splice(rowIndex, 0, { id: newId('r'), blocks: [block] })
    return layout
  }
  if (sameParent && rowRemoved && from!.rowIndex === target.rowIndex) {
    // The row it was alone in is gone; "into that row" is a row of its own.
    rows.splice(Math.min(rowIndex, rows.length), 0, { id: newId('r'), blocks: [block] })
    return layout
  }
  const row = rows[rowIndex]
  if (!row) return null
  let index = target.index
  if (sameParent && !rowRemoved && from!.rowIndex === target.rowIndex && from!.index < index) index -= 1
  index = Math.max(0, Math.min(index, row.blocks.length))
  row.blocks.splice(index, 0, block)
  return layout
}

/** A new block (from the palette) put at `target`. */
export function insertBlock(layout: Layout, block: Block, target: Target): Layout | null {
  const next = clone(layout)
  return place(next, clone(block), target, null, false)
}

export function removeBlock(layout: Layout, id: string): Layout {
  const next = clone(layout)
  detach(next, id)
  return next
}

export function updateBlock(layout: Layout, id: string, change: (block: Block) => void): Layout {
  const next = clone(layout)
  const found = findBlock(next, id)
  if (found) change(found.block)
  return next
}

function round(value: number): number {
  return Math.round(value * 10) / 10
}

// ── The keyboard path ──────────────────────────────────────────────────────

export type KeyboardMove = 'up' | 'down' | 'left' | 'right' | 'join_above' | 'out'

/**
 * The target a keyboard button means, or null when there is nowhere to go
 * (the button then says why — rule 17c — via `keyboardBlocked`).
 *
 * - left / right: one place along the row (in a free container: 5 mm);
 * - up / down: a block alone in its row swaps rows with its neighbour; a
 *   block that shares its row moves out into a row of its own just above or
 *   below it;
 * - join_above: into the row above, at its end (beside what is there);
 * - out: out of its container, into a row of its own just after it.
 */
export function keyboardTarget(layout: Layout, id: string, move: KeyboardMove): Target | null {
  const found = findBlock(layout, id)
  if (!found) return null
  const { parentId, rowIndex, index } = found.location
  if (rowIndex === -1 && parentId) {
    const frame = found.block.frame ?? { x: 0, y: 0, w: 0, h: 0 }
    const step = 5
    if (move === 'left') return { kind: 'free', parentId, x: Math.max(frame.x - step, 0), y: frame.y }
    if (move === 'right') return { kind: 'free', parentId, x: frame.x + step, y: frame.y }
    if (move === 'up') return { kind: 'free', parentId, x: frame.x, y: Math.max(frame.y - step, 0) }
    if (move === 'down') return { kind: 'free', parentId, x: frame.x, y: frame.y + step }
    if (move === 'out') return outTarget(layout, parentId)
    return null
  }
  const rows = (parentId === null ? layout.rows : findBlock(layout, parentId)?.block.rows) ?? []
  const row = rows[rowIndex]
  const alone = row.blocks.length === 1
  switch (move) {
    case 'left':
      return index > 0 ? { kind: 'inRow', parentId, rowIndex, index: index - 1 } : null
    case 'right':
      return index < row.blocks.length - 1 ? { kind: 'inRow', parentId, rowIndex, index: index + 2 } : null
    case 'up':
      if (!alone) return { kind: 'newRow', parentId, rowIndex }
      return rowIndex > 0 ? { kind: 'newRow', parentId, rowIndex: rowIndex - 1 } : null
    case 'down':
      if (!alone) return { kind: 'newRow', parentId, rowIndex: rowIndex + 1 }
      return rowIndex < rows.length - 1 ? { kind: 'newRow', parentId, rowIndex: rowIndex + 2 } : null
    case 'join_above':
      return rowIndex > 0 ? { kind: 'inRow', parentId, rowIndex: rowIndex - 1, index: rows[rowIndex - 1].blocks.length } : null
    case 'out':
      return parentId ? outTarget(layout, parentId) : null
  }
  return null
}

function outTarget(layout: Layout, containerId: string): Target | null {
  const container = findBlock(layout, containerId)
  if (!container) return null
  const { parentId, rowIndex } = container.location
  if (rowIndex === -1 && parentId) {
    const frame = container.block.frame ?? { x: 0, y: 0, w: 0, h: 0 }
    return { kind: 'free', parentId, x: frame.x, y: frame.y + frame.h }
  }
  return { kind: 'newRow', parentId, rowIndex: rowIndex + 1 }
}

/** Why a keyboard button does nothing (rule 17c). */
export function keyboardBlocked(layout: Layout, id: string, move: KeyboardMove): string | null {
  if (keyboardTarget(layout, id, move)) return null
  switch (move) {
    case 'left':
      return 'This block is already first in its row.'
    case 'right':
      return 'This block is already last in its row.'
    case 'up':
      return 'This block is already at the top.'
    case 'down':
      return 'This block is already at the bottom.'
    case 'join_above':
      return 'There is no row above this one.'
    case 'out':
      return 'This block is not inside a container.'
  }
  return null
}

/** Into the container at `containerId`, as its last row (flow) or at its top left (free). */
export function intoContainerTarget(layout: Layout, containerId: string): Target | null {
  const container = findBlock(layout, containerId)
  if (!container || !isContainer(container.block)) return null
  if (containerMode(container.block) === 'free') {
    return { kind: 'free', parentId: containerId, x: 0, y: 0 }
  }
  return { kind: 'newRow', parentId: containerId, rowIndex: (container.block.rows ?? []).length }
}

// ── Widths ─────────────────────────────────────────────────────────────────

export const WIDTH_STEP: Record<BlockWidth['unit'], number> = { cols: 1, mm: 5, percent: 5, fill: 0 }
const WIDTH_RANGE: Record<Exclude<BlockWidth['unit'], 'fill'>, [number, number]> = {
  cols: [1, 12],
  mm: [5, 500],
  percent: [1, 100],
}

/** One step narrower (-1) or wider (+1) in the block's own unit. */
export function stepWidth(width: BlockWidth, direction: 1 | -1): BlockWidth | null {
  if (width.unit === 'fill') return null
  const [low, high] = WIDTH_RANGE[width.unit]
  const value = Number(width.value ?? low)
  const next = Math.max(low, Math.min(high, value + direction * WIDTH_STEP[width.unit]))
  if (next === value) return null
  return { unit: width.unit, value: next }
}

export function widthBlocked(width: BlockWidth, direction: 1 | -1): string | null {
  if (width.unit === 'fill') return 'This block fills the rest of its row; choose columns, mm or percent to set a width.'
  if (stepWidth(width, direction)) return null
  return direction === 1 ? 'This block is already as wide as its unit allows.' : 'This block is already as narrow as its unit allows.'
}

/** The width in a new unit, converted from mm where the engine told us the width. */
export function convertWidth(unit: BlockWidth['unit'], currentMm: number | undefined, spaceMm: number): BlockWidth {
  if (unit === 'fill') return { unit, value: null }
  const mm = currentMm && currentMm > 0 ? currentMm : spaceMm
  if (unit === 'mm') return { unit, value: Math.max(5, Math.round(mm)) }
  if (unit === 'percent') return { unit, value: Math.max(1, Math.min(100, Math.round((mm / (spaceMm || 1)) * 100))) }
  return { unit, value: Math.max(1, Math.min(12, Math.round((mm / (spaceMm || 1)) * 12))) }
}

/** How a width reads in the editor. */
export function widthLabel(width: BlockWidth): string {
  switch (width.unit) {
    case 'cols':
      return `${width.value}/12`
    case 'mm':
      return `${width.value} mm`
    case 'percent':
      return `${width.value} %`
    case 'fill':
      return 'Fill'
  }
}
