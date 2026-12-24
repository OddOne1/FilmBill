/**
 * What the Documents editor does to a letter layout's blocks (DD2), as pure
 * functions.
 *
 * The blocks are a list in print order. The items table splits the page into
 * the zone above it and the zone below it; a block's `place` is a column,
 * row, width and height on its zone's grid. A zone nobody has arranged has no
 * places and prints in list order, exactly as the standard page; the first
 * move gives every block of that zone a place.
 */
import type { LetterBlock, LetterCatalog, LetterPlace } from './design-api'

export const COLUMNS = 12
export const MAX_Y = 199
export const MAX_H = 60

export type Zone = 'above' | 'below'

/** Blocks the page places, not the designer (mirrors the engine's list;
 *  the catalog's `movable` says the same). */
export const FIXED = ['letterhead', 'items_table', 'footer_columns']
const TABLE = 'items_table'
export const TITLE = 'document_title'

/** Rows of 5 mm a block gets when it is first placed. */
const DEFAULT_H: Record<string, number> = {
  document_title: 3,
  correction_note: 2,
  billing_line: 2,
  intro_text: 3,
  totals: 6,
  legal_notes: 3,
  payment_block: 4,
  closing_text: 2,
  signature: 2,
  custom_text: 3,
}

export function zoneBlocks(blocks: LetterBlock[], zone: Zone): LetterBlock[] {
  const table = blocks.findIndex((b) => b.type === TABLE)
  return blocks.filter((b, i) => !FIXED.includes(b.type) && (table < 0 || i < table ? 'above' : 'below') === zone)
}

export const isArranged = (zone: LetterBlock[]) => zone.length > 0 && zone.every((b) => !!b.place)

/** Where each block of a zone stands on screen: its own place, or, in a zone
 *  nobody has arranged, one under the other with a free row between. */
export function placesOf(zone: LetterBlock[]): Record<string, LetterPlace> {
  if (isArranged(zone)) return Object.fromEntries(zone.map((b) => [b.id, b.place as LetterPlace]))
  let y = 0
  return Object.fromEntries(
    zone.map((b) => {
      const h = DEFAULT_H[b.type] ?? 3
      const place = { x: 0, y, w: COLUMNS, h }
      y += h + 1
      return [b.id, place]
    }),
  )
}

export function collides(a: LetterPlace, b: LetterPlace): boolean {
  return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h
}

const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value))

export function clampPlace(p: LetterPlace): LetterPlace {
  const w = clamp(Math.round(p.w), 1, COLUMNS)
  return {
    x: clamp(Math.round(p.x), 0, COLUMNS - w),
    y: clamp(Math.round(p.y), 0, MAX_Y),
    w,
    h: clamp(Math.round(p.h), 1, MAX_H),
  }
}

/** The zone's blocks take these places, and the list follows reading order
 *  (top to bottom, then left to right), with the rest of the page unchanged. */
export function arrange(blocks: LetterBlock[], zone: Zone, places: Record<string, LetterPlace>): LetterBlock[] {
  const own = zoneBlocks(blocks, zone)
  const current = placesOf(own)
  const placed = own
    .map((b) => ({ ...b, place: clampPlace(places[b.id] ?? current[b.id]) }))
    .sort((a, b) => a.place.y - b.place.y || a.place.x - b.place.x)
  const ids = new Set(own.map((b) => b.id))
  let next = 0
  return blocks.map((b) => (ids.has(b.id) ? placed[next++] : b))
}

/** One block moved or resized by the keyboard. Null when the spot is taken. */
export function nudge(
  blocks: LetterBlock[],
  zone: Zone,
  id: string,
  change: Partial<LetterPlace>,
): LetterBlock[] | null {
  const places = placesOf(zoneBlocks(blocks, zone))
  const from = places[id]
  const to = clampPlace({
    x: from.x + (change.x ?? 0),
    y: from.y + (change.y ?? 0),
    w: from.w + (change.w ?? 0),
    h: from.h + (change.h ?? 0),
  })
  if (Object.entries(places).some(([other, p]) => other !== id && collides(to, p))) return null
  return arrange(blocks, zone, { ...places, [id]: to })
}

/** Under the lowest block of a zone, full width. */
function atTheEnd(zone: LetterBlock[], type: string): LetterPlace {
  const bottom = Math.max(0, ...Object.values(placesOf(zone)).map((p) => p.y + p.h))
  return clampPlace({ x: 0, y: bottom + 1, w: COLUMNS, h: DEFAULT_H[type] ?? 3 })
}

/** `block` into `zone`: at its end, keeping the zone arranged or not. */
function intoZone(blocks: LetterBlock[], block: LetterBlock, zone: Zone): LetterBlock[] {
  const own = zoneBlocks(blocks, zone)
  const bare: LetterBlock = { id: block.id, type: block.type }
  const added = isArranged(own) ? { ...bare, place: atTheEnd(own, block.type) } : bare
  const table = blocks.findIndex((b) => b.type === TABLE)
  let at: number
  if (zone === 'above') at = table < 0 ? blocks.length : table
  else {
    const footer = blocks.findIndex((b) => b.type === 'footer_columns')
    at = footer > table ? footer : blocks.length
  }
  return [...blocks.slice(0, at), added, ...blocks.slice(at)]
}

export function moveToZone(blocks: LetterBlock[], id: string, zone: Zone): LetterBlock[] {
  const block = blocks.find((b) => b.id === id)
  if (!block) return blocks
  return intoZone(
    blocks.filter((b) => b.id !== id),
    block,
    zone,
  )
}

export function removeBlock(blocks: LetterBlock[], id: string): LetterBlock[] {
  return blocks.filter((b) => b.id !== id)
}

/** A block the layout does not have yet, put where the standard page has it. */
export function addBlock(blocks: LetterBlock[], standard: LetterBlock[], type: string): LetterBlock[] {
  if (blocks.some((b) => b.type === type)) return blocks
  const taken = new Set(blocks.map((b) => b.id))
  let id = `b-${type}`
  for (let n = 2; taken.has(id); n += 1) id = `b-${type}-${n}`
  const block = { id, type }
  if (type === 'letterhead') return [block, ...blocks]
  if (type === 'footer_columns') return [...blocks, block]
  const table = blocks.findIndex((b) => b.type === TABLE)
  if (type === TABLE) {
    const footer = blocks.findIndex((b) => b.type === 'footer_columns')
    const at = footer < 0 ? blocks.length : footer
    return [...blocks.slice(0, at), block, ...blocks.slice(at)]
  }
  const standardTable = standard.findIndex((b) => b.type === TABLE)
  const standardAt = standard.findIndex((b) => b.type === type)
  // A block the standard page does not have (the own text) starts below the table.
  return intoZone(blocks, block, table < 0 || (standardAt >= 0 && standardAt < standardTable) ? 'above' : 'below')
}

/** The sizes offered for the title, in points; the standard page has 15. */
export const TITLE_SIZES = [10, 11, 12, 13, 14, 16, 18, 20, 22, 24, 28, 32, 36]
export const ALIGNMENTS = ['left', 'center', 'right'] as const

export type TitleSettings = { size_pt?: number; align?: (typeof ALIGNMENTS)[number] }
export type ItemColumn = LetterCatalog['item_columns'][number]
export type ColumnSettings = { column_order?: ItemColumn[]; hidden_columns?: ItemColumn[] }
export type LogoSettings = {
  logo_fit?: 'contain' | 'stretch'
  logo_crop_left?: number
  logo_crop_top?: number
  logo_crop_right?: number
  logo_crop_bottom?: number
  logo_asset_id?: string
}
export type BlockSettings = TitleSettings & ColumnSettings & LogoSettings & { separate?: boolean }

/** The settings that are set: the API sends `null` for one left standard. */
export function settingsOf(block: LetterBlock): BlockSettings {
  const { size_pt, align, separate, column_order, hidden_columns, ...rest } = block.settings ?? {}
  const logo = Object.fromEntries(Object.entries(rest).filter(([key, value]) => key.startsWith('logo_') && value))
  return {
    ...(logo as LogoSettings),
    ...(size_pt ? { size_pt } : {}),
    ...(align ? { align } : {}),
    ...(separate ? { separate } : {}),
    ...(column_order?.length ? { column_order } : {}),
    ...(hidden_columns?.length ? { hidden_columns } : {}),
  }
}

/** `blocks` with settings of the block of `type` changed; `undefined` is the standard. */
export function setOf(blocks: LetterBlock[], type: string, change: BlockSettings): LetterBlock[] {
  return blocks.map((b) => (b.type === type ? { ...b, settings: { ...b.settings, ...change } } : b))
}

/** Every column in the order the layout has them; `standard` is the page's own. */
export function columnOrder(settings: ColumnSettings, standard: ItemColumn[]): ItemColumn[] {
  const all = [...(settings.column_order ?? []), ...standard]
  return all.filter((c, i) => all.indexOf(c) === i)
}

/** One column one place up or down. The standard order is stored as nothing. */
export function moveColumn(
  settings: ColumnSettings,
  standard: ItemColumn[],
  column: ItemColumn,
  step: -1 | 1,
  /** Columns this document does not offer: stepped over, so they keep their place. */
  absent: ItemColumn[] = [],
): ColumnSettings {
  const order = columnOrder(settings, standard)
  const at = order.indexOf(column)
  let to = at + step
  while (to >= 0 && to < order.length && absent.includes(order[to])) to += step
  if (to < 0 || to >= order.length) return { column_order: settings.column_order }
  ;[order[at], order[to]] = [order[to], order[at]]
  return { column_order: order.every((c, i) => c === standard[i]) ? undefined : order }
}

export function showColumn(settings: ColumnSettings, column: ItemColumn, show: boolean): ColumnSettings {
  const hidden = (settings.hidden_columns ?? []).filter((c) => c !== column)
  if (!show) hidden.push(column)
  return { hidden_columns: hidden.length ? hidden : undefined }
}

/** The blocks as the API takes them. */
export function toSave(blocks: LetterBlock[]): LetterBlock[] {
  return blocks.map((b) => {
    const settings = settingsOf(b)
    return {
      id: b.id,
      type: b.type,
      ...(b.place ? { place: b.place } : {}),
      ...(Object.keys(settings).length ? { settings } : {}),
    }
  })
}
