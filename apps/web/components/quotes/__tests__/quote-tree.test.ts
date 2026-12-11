import { describe, it, expect } from 'vitest'
import * as tree from '../quote-tree'
import { lineCount, rowsOf, type Box, type Kind, type Row, type Say, type TreeSource } from '../quote-tree'
import { translate, type Messages } from '@/lib/i18n'
import en from '@/lib/i18n/messages/en.json'
import de from '@/lib/i18n/messages/de.json'

// The sentences come from the real catalogues, so these tests read the words a person reads.
const sayIn = (locale: 'en' | 'de', messages: Messages): Say => (key, params) => translate(locale, messages, key, params)
const say = sayIn('en', en as Messages)
const step = (q: TreeSource, r: Row[], kind: Kind, id: string, d: -1 | 1) => tree.step(q, r, kind, id, d, say)
const refusal = (q: TreeSource, r: Row[], kind: Kind, id: string, c: string | null) => tree.refusal(q, r, kind, id, c, say)
const destinations = (q: TreeSource, r: Row[], kind: Kind, id: string) => tree.destinations(q, r, kind, id, say)
const dropAt = (q: TreeSource, r: Row[], b: Box[], kind: Kind, id: string, y: number) => tree.dropAt(q, r, b, kind, id, y, say)

/**
 * Where a move goes (Q2 Part 2), without a browser. The server checks every
 * move again; these tests pin that the screen asks for the right place and
 * refuses with the server's own sentences before sending anything.
 *
 *   Crew (g1)            depth 0
 *     DoP (l1)           depth 1
 *     Gaffer (l2)        depth 1
 *   Camera (g2)          depth 0
 *     Alexa (l3)         depth 1
 *     Lenses (g3)        depth 1, a sub-group of Camera
 *       Primes (l4)      depth 2
 *   Taxi (l5)            depth 0
 */
const QUOTE: TreeSource = {
  tree: [
    { kind: 'group', id: 'g1', depth: 0, group_id: null },
    { kind: 'line', id: 'l1', depth: 1, group_id: 'g1' },
    { kind: 'line', id: 'l2', depth: 1, group_id: 'g1' },
    { kind: 'group', id: 'g2', depth: 0, group_id: null },
    { kind: 'line', id: 'l3', depth: 1, group_id: 'g2' },
    { kind: 'group', id: 'g3', depth: 1, group_id: 'g2' },
    { kind: 'line', id: 'l4', depth: 2, group_id: 'g3' },
    { kind: 'line', id: 'l5', depth: 0, group_id: null },
  ],
  groups: [
    { id: 'g1', title: 'Crew' },
    { id: 'g2', title: 'Camera' },
    { id: 'g3', title: 'Lenses' },
  ],
  lines: [
    { id: 'l1', name: 'DoP' },
    { id: 'l2', name: 'Gaffer' },
    { id: 'l3', name: 'Alexa' },
    { id: 'l4', name: 'Primes' },
    { id: 'l5', name: 'Taxi' },
  ],
}
const ROWS = rowsOf(QUOTE)

/** Every row 40 px high, one under the other, in tree order. */
const BOXES: Box[] = ROWS.map((r, i) => ({ kind: r.kind, id: r.id, top: i * 40, bottom: i * 40 + 40 }))

describe('up and down', () => {
  it('swaps with the neighbour inside the container', () => {
    expect(step(QUOTE, ROWS, 'line', 'l2', -1)).toEqual({ ok: true, target: { group_id: 'g1', index: 0 } })
    expect(step(QUOTE, ROWS, 'line', 'l1', 1)).toEqual({ ok: true, target: { group_id: 'g1', index: 1 } })
    expect(step(QUOTE, ROWS, 'group', 'g2', -1)).toEqual({ ok: true, target: { group_id: null, index: 0 } })
  })

  it('steps out of a group at its first or last place, just before or after it', () => {
    expect(step(QUOTE, ROWS, 'line', 'l1', -1)).toEqual({ ok: true, target: { group_id: null, index: 0 } })
    expect(step(QUOTE, ROWS, 'line', 'l2', 1)).toEqual({ ok: true, target: { group_id: null, index: 1 } })
    expect(step(QUOTE, ROWS, 'line', 'l4', 1)).toEqual({ ok: true, target: { group_id: 'g2', index: 2 } })
  })

  it('says why at the very top and the very end, instead of a dead button', () => {
    expect(step(QUOTE, ROWS, 'group', 'g1', -1)).toEqual({ ok: false, reason: '“Crew” is already at the top of the quote.' })
    expect(step(QUOTE, ROWS, 'line', 'l5', 1)).toEqual({ ok: false, reason: '“Taxi” is already at the end of the quote.' })
  })
})

describe('the server’s refusals, word for word', () => {
  it('a group cannot go into itself or into its own sub-group', () => {
    expect(refusal(QUOTE, ROWS, 'group', 'g2', 'g2')).toBe('“Camera” cannot go inside itself or inside one of its own groups.')
    expect(refusal(QUOTE, ROWS, 'group', 'g2', 'g3')).toBe('“Camera” cannot go inside itself or inside one of its own groups.')
  })

  it('groups go two levels deep at most', () => {
    expect(refusal(QUOTE, ROWS, 'group', 'g2', 'g1')).toBe(
      '“Camera” has groups inside it, so it stays at the top level. Groups go two levels deep at most.',
    )
    expect(refusal(QUOTE, ROWS, 'group', 'g1', 'g3')).toBe(
      '“Lenses” is already inside a group, so no group can go into it. Groups go two levels deep at most.',
    )
    expect(refusal(QUOTE, ROWS, 'group', 'g1', 'g2')).toBeNull()
    expect(refusal(QUOTE, ROWS, 'line', 'l1', 'g3')).toBeNull()
  })

  it('"Move to…" offers only places the server takes, and not where the item already is', () => {
    expect(destinations(QUOTE, ROWS, 'group', 'g2').map((d) => d.label)).toEqual([])
    expect(destinations(QUOTE, ROWS, 'group', 'g1').map((d) => d.label)).toEqual(['End of “Camera”'])
    expect(destinations(QUOTE, ROWS, 'line', 'l1').map((d) => d.label)).toEqual(['End of the quote', 'End of “Camera”', 'End of “Lenses”'])
  })
})

describe('the drop point of a drag', () => {
  it('upper half of a row: just before it', () => {
    // Over Alexa's upper half (row 4: 160–200).
    const drop = dropAt(QUOTE, ROWS, BOXES, 'line', 'l1', 165)
    expect(drop.outcome).toEqual({ ok: true, target: { group_id: 'g2', index: 0 } })
    expect(drop.line).toEqual({ y: 160, depth: 1 })
  })

  it('lower half of a line: just after it', () => {
    const drop = dropAt(QUOTE, ROWS, BOXES, 'line', 'l5', 195)
    expect(drop.outcome).toEqual({ ok: true, target: { group_id: 'g2', index: 1 } })
  })

  it('lower half of a group header: first inside that group', () => {
    // Camera's header is row 3: 120–160.
    const drop = dropAt(QUOTE, ROWS, BOXES, 'line', 'l1', 150)
    expect(drop.outcome).toEqual({ ok: true, target: { group_id: 'g2', index: 0 } })
    expect(drop.line).toEqual({ y: 160, depth: 1 })
  })

  it('below every row: the end of the quote, counted without the item', () => {
    const drop = dropAt(QUOTE, ROWS, BOXES, 'line', 'l1', 999)
    expect(drop.outcome).toEqual({ ok: true, target: { group_id: null, index: 3 } })
  })

  it('a group dropped on its own lines is refused, with the reason, and nothing is sent', () => {
    // Camera over Primes (row 7: 240–280), which is inside Camera's Lenses.
    const drop = dropAt(QUOTE, ROWS, BOXES, 'group', 'g2', 250)
    expect(drop.outcome).toEqual({ ok: false, reason: '“Camera” cannot go inside itself or inside one of its own groups.' })
    expect(drop.line).not.toBeNull()
  })

  it('a group with sub-groups dropped into another group is refused', () => {
    // Camera over the lower half of Crew's header (0–40).
    const drop = dropAt(QUOTE, ROWS, BOXES, 'group', 'g2', 30)
    expect(drop.outcome).toEqual({
      ok: false,
      reason: '“Camera” has groups inside it, so it stays at the top level. Groups go two levels deep at most.',
    })
  })

  it('letting go where the item already is sends nothing', () => {
    expect(dropAt(QUOTE, ROWS, BOXES, 'line', 'l2', 85).outcome).toEqual({ ok: true, target: null })
    // Just after DoP is where Gaffer already is.
    expect(dropAt(QUOTE, ROWS, BOXES, 'line', 'l2', 75).outcome).toEqual({ ok: true, target: null })
  })

  it('a pointer in a gap between rows belongs to the lower row', () => {
    const gappy = BOXES.map((b, i) => ({ ...b, top: i * 50, bottom: i * 50 + 40 }))
    // 295 is between Lenses (250–290) and Primes (300–340): before Primes.
    expect(dropAt(QUOTE, ROWS, gappy, 'line', 'l5', 295).outcome).toEqual({ ok: true, target: { group_id: 'g3', index: 0 } })
  })
})

describe('counting a group’s lines for the delete question', () => {
  it('counts the lines of its sub-groups too', () => {
    expect(lineCount(ROWS, 'g2')).toBe(2)
    expect(lineCount(ROWS, 'g3')).toBe(1)
    expect(lineCount(ROWS, 'g1')).toBe(2)
  })
})

describe('the same refusals in German', () => {
  const sagen = sayIn('de', de as Messages)
  it('say who and why in German, with the group named', () => {
    expect(tree.refusal(QUOTE, ROWS, 'group', 'g2', 'g2', sagen)).toBe('„Camera“ kann nicht in sich selbst oder in eine ihrer eigenen Gruppen verschoben werden.')
    expect(tree.step(QUOTE, ROWS, 'group', 'g1', -1, sagen)).toEqual({ ok: false, reason: '„Crew“ steht schon ganz oben im Angebot.' })
    expect(tree.destinations(QUOTE, ROWS, 'line', 'l1', sagen).map((d) => d.label)).toEqual(['Ende des Angebots', 'Ende von „Camera“', 'Ende von „Lenses“'])
  })
})
