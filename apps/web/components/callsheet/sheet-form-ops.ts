/**
 * The few changes the call sheet form makes to a sheet's rows. Nothing here
 * moves what is already there: a section is added at the end, and weather
 * goes where the standard call sheet has it.
 */
import { childrenOf, containerMode, findBlock, insertBlock, isContainer, newId, removeBlock, walk, type Block, type Layout, type Row } from '@/components/design/layout-ops'
import { freshBlock, type Catalog } from '@/components/design/design-api'

/** The text blocks the standard call sheet starts with; they stay. */
const STANDARD_TEXTS = ['remarks', 'notes']

export function canRemove(block: Block): boolean {
  return (block.type === 'free_text' || block.type === 'custom_table') && !STANDARD_TEXTS.includes(block.id)
}

/** Added on this call sheet (not part of the layout it came from): it can be
 *  placed anywhere on the page. The layout's own sections stay put. */
export function isAdded(block: Block): boolean {
  return canRemove(block) && block.id.startsWith('extra')
}

/** A place an added section can go: between two rows of the page or of a
 *  day's section. */
export interface Gap {
  parentId: string | null
  rowIndex: number
  /** The row that comes after the gap, else the one before it: where to draw it. */
  before: string | null
  after: string | null
}

/** Every place `id` can go, in reading order, and which one it is in now. */
export function gapsFor(layout: Layout, id: string): { gaps: Gap[]; current: number } {
  const without = removeBlock(layout, id)
  const gaps: Gap[] = []
  const collect = (rows: Row[], parentId: string | null) => {
    rows.forEach((row, i) => {
      gaps.push({ parentId, rowIndex: i, before: row.id, after: rows[i - 1]?.id ?? null })
      for (const block of row.blocks) {
        if (isContainer(block) && containerMode(block) === 'flow' && (block.rows ?? []).length > 0) collect(block.rows ?? [], block.id)
      }
    })
    gaps.push({ parentId, rowIndex: rows.length, before: null, after: rows[rows.length - 1]?.id ?? null })
  }
  collect(without.rows, null)
  // Where it is now: in its parent, before the row that follows it.
  const found = findBlock(layout, id)
  let current = -1
  if (found) {
    const { parentId, rowIndex } = found.location
    const rows = parentId === null ? layout.rows : findBlock(layout, parentId)?.block.rows ?? []
    const next = rows[rows[rowIndex].blocks.length > 1 ? rowIndex : rowIndex + 1]?.id ?? null
    current = gaps.findIndex((g) => g.parentId === parentId && g.before === next)
  }
  return { gaps, current }
}

/** `id` moved into `gap`, on a row of its own. Nothing else changes. */
export function placeSection(layout: Layout, id: string, gap: Gap): Layout {
  const found = findBlock(layout, id)
  if (!found) return layout
  return insertBlock(removeBlock(layout, id), found.block, { kind: 'newRow', parentId: gap.parentId, rowIndex: gap.rowIndex }) ?? layout
}

export function hasAdded(layout: Layout): boolean {
  return walk(layout.rows).some((entry) => isAdded(entry.block))
}

export function hasBlockType(layout: Layout, type: string): boolean {
  return walk(layout.rows).some((entry) => entry.block.type === type)
}

/** A blank the person has not filled in yet. */
export function isEmptyBlock(block: Block): boolean {
  if (block.type === 'free_text') {
    const html = String(block.settings.html ?? '')
    return !/<img\b/i.test(html) && !html.replace(/<[^>]*>|&nbsp;/g, '').trim()
  }
  if (block.type === 'schedule' || block.type === 'custom_table') return (block.settings.rows ?? []).length === 0
  return false
}

export function addSection(layout: Layout, catalog: Catalog, type: 'free_text' | 'custom_table', columnName: (n: number) => string): { layout: Layout; id: string } {
  const block = freshBlock(catalog, type, () => newId('extra'))
  // A blank to fill in, without the designer's placeholder words.
  if (type === 'free_text') block.settings = { ...block.settings, html: '' }
  // The column names the catalogue starts with are English.
  if (type === 'custom_table') block.settings = { ...block.settings, columns: (block.settings.columns as any[]).map((c, i) => ({ ...c, title: columnName(i + 1) })) }
  const next = insertBlock(layout, block, { kind: 'newRow', parentId: null, rowIndex: layout.rows.length })
  return { layout: next ?? layout, id: block.id }
}

/** One weather block per day section, after its key times; a sheet without
 *  day sections gets one under its header. */
export function addWeather(layout: Layout, catalog: Catalog): Layout {
  if (hasBlockType(layout, 'weather')) return layout
  const taken = new Set(walk(layout.rows).map((entry) => entry.block.id))
  const weather = (day: string | null) => {
    const wanted = day ? `weather-${day}` : 'weather'
    const block = freshBlock(catalog, 'weather', () => (taken.has(wanted) ? newId('weather') : wanted))
    taken.add(block.id)
    block.settings = { ...block.settings, day }
    return block
  }
  const sections = walk(layout.rows)
    .map((entry) => entry.block)
    .filter((b) => isContainer(b) && b.settings.mode !== 'free' && b.settings.day && childrenOf(b).length > 0)
  if (sections.length === 0) {
    const header = layout.rows.findIndex((row) => row.blocks.some((b) => b.type === 'header'))
    return insertBlock(layout, weather(null), { kind: 'newRow', parentId: null, rowIndex: header + 1 }) ?? layout
  }
  return sections.reduce((current, section) => {
    const times = (section.rows ?? []).findIndex((row) => row.blocks.some((b) => b.type === 'key_times'))
    return insertBlock(current, weather(section.settings.day), { kind: 'newRow', parentId: section.id, rowIndex: times + 1 }) ?? current
  }, layout)
}
