/**
 * The quote's order on screen (Q2 Part 2), as plain functions.
 *
 * The order itself comes from the server: `quote.tree` is the same walk the
 * preview and the PDF are built from, so the editor never sorts anything of
 * its own. What lives here is only *where a move would go*: the up and down
 * buttons, the "Move to…" list and the drop point of a drag. Each answers
 * with the one request the server takes — `{group_id, index}` — or with the
 * sentence that says why not. The server checks every move again; these
 * sentences are the same ones it answers with, so a refused drag snaps back
 * with the reason before any request is sent.
 *
 * No money is touched here (rule 2): counting a group's lines is counting.
 */

export type Kind = 'line' | 'group'

export interface Row {
  kind: Kind
  id: string
  depth: number
  /** The group this row sits in; null is the quote itself. */
  parent: string | null
}

export interface Target {
  group_id: string | null
  index: number
}

/** Says one of the screen's sentences in the person's language (`t` from `useT`). */
export type Say = (key: TreeWord, params?: { name: string }) => string
export type TreeWord =
  | 'ql.tree.gone'
  | 'ql.tree.top'
  | 'ql.tree.end'
  | 'ql.tree.inside'
  | 'ql.tree.hasGroups'
  | 'ql.tree.nested'
  | 'ql.tree.itself'
  | 'ql.tree.endOfQuote'
  | 'ql.tree.endOfGroup'

export type Outcome = { ok: true; target: Target } | { ok: false; reason: string }

/** The minimum a caller tells us about the quote, so tests need no fixture. */
export interface TreeSource {
  tree: { kind: Kind; id: string; depth: number; group_id?: string | null }[]
  groups: { id: string; title: string }[]
  lines: { id: string; name: string }[]
}

export function rowsOf(quote: TreeSource): Row[] {
  return quote.tree.map((n) => ({ kind: n.kind, id: n.id, depth: n.depth, parent: n.group_id ?? null }))
}

export function nameOf(quote: TreeSource, kind: Kind, id: string): string {
  return kind === 'group'
    ? quote.groups.find((g) => g.id === id)?.title ?? 'This group'
    : quote.lines.find((l) => l.id === id)?.name ?? 'This line'
}

/** The rows directly inside one container, in order. */
export function childrenOf(rows: Row[], parent: string | null): Row[] {
  return rows.filter((r) => r.parent === parent)
}

/** Every group inside `groupId`, at any depth, and the group itself. */
export function groupSubtree(rows: Row[], groupId: string): Set<string> {
  const out = new Set<string>([groupId])
  let grew = true
  while (grew) {
    grew = false
    for (const r of rows) {
      if (r.kind === 'group' && r.parent !== null && out.has(r.parent) && !out.has(r.id)) {
        out.add(r.id)
        grew = true
      }
    }
  }
  return out
}

/** How many lines a group holds, its sub-groups' included. */
export function lineCount(rows: Row[], groupId: string): number {
  const inside = groupSubtree(rows, groupId)
  return rows.filter((r) => r.kind === 'line' && r.parent !== null && inside.has(r.parent)).length
}

function rowOf(rows: Row[], kind: Kind, id: string): Row | undefined {
  return rows.find((r) => r.kind === kind && r.id === id)
}

/**
 * Why `item` cannot go into `container`, or null when it can — the server's
 * three refusals (quote_service.move), word for word.
 */
export function refusal(quote: TreeSource, rows: Row[], kind: Kind, id: string, container: string | null, say: Say): string | null {
  if (kind !== 'group' || container === null) return null
  const title = nameOf(quote, 'group', id)
  if (groupSubtree(rows, id).has(container)) {
    return say('ql.tree.inside', { name: title })
  }
  if (childrenOf(rows, id).some((r) => r.kind === 'group')) {
    return say('ql.tree.hasGroups', { name: title })
  }
  const target = rowOf(rows, 'group', container)
  if (target && target.parent !== null) {
    return say('ql.tree.nested', { name: nameOf(quote, 'group', container) })
  }
  return null
}

/** Where the item is now, in the server's terms. */
export function currentPlace(rows: Row[], kind: Kind, id: string): Target | null {
  const row = rowOf(rows, kind, id)
  if (!row) return null
  const index = childrenOf(rows, row.parent).findIndex((r) => r.kind === kind && r.id === id)
  return { group_id: row.parent, index }
}

function same(a: Target | null, b: Target): boolean {
  return !!a && a.group_id === b.group_id && a.index === b.index
}

/**
 * One step up or down. Inside its container the item swaps with its
 * neighbour; at the first or last place of a group it steps out of the group,
 * just before or just after it. At the very top or bottom of the quote there
 * is nowhere to go, and the answer says so (the button is not dead: 17c).
 */
export function step(quote: TreeSource, rows: Row[], kind: Kind, id: string, direction: -1 | 1, say: Say): Outcome {
  const row = rowOf(rows, kind, id)
  if (!row) return { ok: false, reason: say('ql.tree.gone') }
  const siblings = childrenOf(rows, row.parent)
  const at = siblings.findIndex((r) => r.kind === kind && r.id === id)
  const name = nameOf(quote, kind, id)
  const next = at + direction
  if (next >= 0 && next < siblings.length) return { ok: true, target: { group_id: row.parent, index: next } }
  if (row.parent === null) {
    return { ok: false, reason: say(direction < 0 ? 'ql.tree.top' : 'ql.tree.end', { name }) }
  }
  const parent = rowOf(rows, 'group', row.parent)
  if (!parent) return { ok: false, reason: say('ql.tree.gone') }
  const outer = childrenOf(rows, parent.parent)
  const parentAt = outer.findIndex((r) => r.kind === 'group' && r.id === parent.id)
  const target = { group_id: parent.parent, index: direction < 0 ? parentAt : parentAt + 1 }
  const why = refusal(quote, rows, kind, id, target.group_id, say)
  return why ? { ok: false, reason: why } : { ok: true, target }
}

export interface Destination {
  /** null: the quote's top level. */
  group_id: string | null
  label: string
}

/**
 * What "Move to…" lists: the end of the quote and the end of every group the
 * item may go into. A group it may not go into is left out of the list; the
 * same group is refused with its reason when it is the drop point of a drag.
 */
export function destinations(quote: TreeSource, rows: Row[], kind: Kind, id: string, say: Say): Destination[] {
  const row = rowOf(rows, kind, id)
  const out: Destination[] = []
  if (row?.parent !== null) out.push({ group_id: null, label: say('ql.tree.endOfQuote') })
  for (const r of rows) {
    if (r.kind !== 'group' || r.id === row?.parent) continue
    if (refusal(quote, rows, kind, id, r.id, say)) continue
    out.push({ group_id: r.id, label: say('ql.tree.endOfGroup', { name: nameOf(quote, 'group', r.id) }) })
  }
  return out
}

/** The end of a container, counted without the item (the server's index). */
export function endOf(rows: Row[], kind: Kind, id: string, container: string | null): Target {
  const others = childrenOf(rows, container).filter((r) => !(r.kind === kind && r.id === id))
  return { group_id: container, index: others.length }
}

/** A rendered row's box, measured when the drag starts. */
export interface Box {
  kind: Kind
  id: string
  top: number
  bottom: number
}

export interface Drop {
  outcome: Outcome | { ok: true; target: null }
  /** Where the indicator line is drawn: the y in the list, and how far in. */
  line: { y: number; depth: number } | null
}

/**
 * Where a drag lands for a pointer at `y`.
 *
 * Over the upper half of a row: just before that row, in its container. Over
 * the lower half of a line: just after it. Over the lower half of a group
 * header: first inside that group. Below every row: the end of the quote.
 * The dragged item and everything inside it are not drop points — landing
 * there is "into itself", refused with the server's sentence. Dropping where
 * the item already is changes nothing (`target: null`) and sends nothing.
 */
export function dropAt(quote: TreeSource, rows: Row[], boxes: Box[], kind: Kind, id: string, y: number, say: Say): Drop {
  const inside = kind === 'group' ? groupSubtree(rows, id) : new Set<string>()
  const moving = (r: Row) => (r.kind === kind && r.id === id) || (r.parent !== null && inside.has(r.parent))
  const visible = boxes.filter((b) => b.bottom > b.top)
  if (visible.length === 0) return { outcome: { ok: true, target: null }, line: null }

  const last = visible[visible.length - 1]
  let place: { container: string | null; before: Row | null; after: Row | null; y: number; depth: number }
  // The first row whose bottom is below the pointer: in a gap between two
  // rows that is the lower one, entered from its top.
  const over = y >= last.bottom ? null : visible.find((b) => y < b.bottom) ?? null
  if (over === null) {
    place = { container: null, before: null, after: null, y: last.bottom, depth: 0 }
  } else {
    const row = rowOf(rows, over.kind, over.id)
    if (!row) return { outcome: { ok: true, target: null }, line: null }
    const upper = y < (over.top + over.bottom) / 2
    if (moving(row)) {
      if (row.kind === kind && row.id === id) return { outcome: { ok: true, target: null }, line: null }
      return {
        outcome: { ok: false, reason: refusal(quote, rows, kind, id, row.kind === 'group' ? row.id : row.parent, say) ?? say('ql.tree.itself', { name: nameOf(quote, kind, id) }) },
        line: { y: upper ? over.top : over.bottom, depth: row.depth },
      }
    }
    if (upper) place = { container: row.parent, before: row, after: null, y: over.top, depth: row.depth }
    else if (row.kind === 'group') place = { container: row.id, before: null, after: null, y: over.bottom, depth: row.depth + 1 }
    else place = { container: row.parent, before: null, after: row, y: over.bottom, depth: row.depth }
  }

  const why = refusal(quote, rows, kind, id, place.container, say)
  const line = { y: place.y, depth: place.depth }
  if (why) return { outcome: { ok: false, reason: why }, line }

  const others = childrenOf(rows, place.container).filter((r) => !(r.kind === kind && r.id === id))
  const index = place.before
    ? others.indexOf(place.before)
    : place.after
      ? others.indexOf(place.after) + 1
      : place.container === null
        ? others.length
        : 0
  const target = { group_id: place.container, index }
  if (same(currentPlace(rows, kind, id), target)) return { outcome: { ok: true, target: null }, line: null }
  return { outcome: { ok: true, target }, line }
}
