/**
 * The layout operations a drag and a keyboard button share (D1).
 *
 * Asserted on the JSON that comes out, because that JSON is what the engine
 * checks, previews and saves — a button and a drag that "look the same" but
 * leave different rows behind would save different sheets.
 */
import { describe, expect, it } from 'vitest'
import api from './fixtures/api.json'
import {
  findBlock,
  insertBlock,
  intoContainerTarget,
  keyboardBlocked,
  keyboardTarget,
  moveBlock,
  stepWidth,
  type Block,
  type Layout,
} from '../layout-ops'
import { translate, type Messages } from '@/lib/i18n'
import en from '@/lib/i18n/messages/en.json'

const english = (key: Parameters<typeof translate>[2], params?: Parameters<typeof translate>[3]) =>
  translate('en', en as Messages, key, params, 'sie')

function block(type: string, id: string, extra: Partial<Block> = {}): Block {
  const entry = api.catalog.blocks.find((b) => b.type === type)!
  return { ...(JSON.parse(JSON.stringify(entry.default_block)) as Block), id, ...extra }
}

/** Rows as block ids only — row ids are made fresh by a move. */
function shape(layout: Layout | null): unknown {
  const of = (b: Block): unknown =>
    b.rows ? { [b.id]: b.rows.map((r) => r.blocks.map(of)) } : b.items ? { [b.id]: b.items.map((i) => i.id) } : b.id
  return layout?.rows.map((r) => r.blocks.map(of))
}

const page = api.catalog.default_page as Layout['page']

function sheet(): Layout {
  return {
    page,
    rows: [
      { id: 'r1', blocks: [block('header', 'a', { width: { unit: 'cols', value: 4 } }), block('header', 'b', { width: { unit: 'cols', value: 4 } }), block('header', 'c', { width: { unit: 'cols', value: 4 } })] },
      { id: 'r2', blocks: [block('contacts_table', 'crew')] },
      { id: 'r3', blocks: [block('free_text', 'notes')] },
    ],
  }
}

describe('a drag and a keyboard button are the same move', () => {
  it('Move right equals dropping the block after its right neighbour', () => {
    const keyboard = moveBlock(sheet(), 'a', keyboardTarget(sheet(), 'a', 'right')!)
    const drag = moveBlock(sheet(), 'a', { kind: 'inRow', parentId: null, rowIndex: 0, index: 2 })
    expect(shape(keyboard)).toEqual([['b', 'a', 'c'], ['crew'], ['notes']])
    expect(keyboard).toEqual(drag)
  })

  it('Move up on a block alone in its row swaps it with the row above', () => {
    const keyboard = moveBlock(sheet(), 'notes', keyboardTarget(sheet(), 'notes', 'up')!)
    const drag = moveBlock(sheet(), 'notes', { kind: 'newRow', parentId: null, rowIndex: 1 })
    expect(shape(keyboard)).toEqual([['a', 'b', 'c'], ['notes'], ['crew']])
    expect(shape(drag)).toEqual(shape(keyboard))
  })

  it('Move down on a block that shares its row gives it a row of its own just below', () => {
    const moved = moveBlock(sheet(), 'b', keyboardTarget(sheet(), 'b', 'down')!)
    expect(shape(moved)).toEqual([['a', 'c'], ['b'], ['crew'], ['notes']])
  })

  it('Move down on the last row is refused with a reason, not silently', () => {
    expect(keyboardTarget(sheet(), 'notes', 'down')).toBeNull()
    expect(keyboardBlocked(sheet(), 'notes', 'down', english)).toBe('This block is already at the bottom.')
  })

  it('Beside the row above joins the end of that row', () => {
    const moved = moveBlock(sheet(), 'crew', keyboardTarget(sheet(), 'crew', 'join_above')!)
    // The engine refuses this one (R1); the operation itself only arranges.
    expect(shape(moved)).toEqual([['a', 'b', 'c', 'crew'], ['notes']])
  })
})

describe('containers', () => {
  function withContainer(mode: 'flow' | 'free'): Layout {
    const box = block('container', 'box', { settings: { ...block('container', 'x').settings, mode } })
    if (mode === 'free') {
      box.items = []
      delete box.rows
      box.width = { unit: 'mm', value: 170 }
    } else {
      box.rows = []
    }
    return { page, rows: [{ id: 'r0', blocks: [box] }, ...sheet().rows] }
  }

  it('a block moved into a flow container becomes its last row, and Out brings it back after it', () => {
    const into = moveBlock(withContainer('flow'), 'a', intoContainerTarget(withContainer('flow'), 'box')!)!
    expect(shape(into)).toEqual([[{ box: [['a']] }], ['b', 'c'], ['crew'], ['notes']])
    expect(findBlock(into, 'a')!.location).toMatchObject({ parentId: 'box', level: 2 })
    const out = moveBlock(into, 'a', keyboardTarget(into, 'a', 'out')!)
    expect(shape(out)).toEqual([[{ box: [] }], ['a'], ['b', 'c'], ['crew'], ['notes']])
  })

  it('a block cannot be moved into itself', () => {
    expect(moveBlock(withContainer('flow'), 'box', { kind: 'newRow', parentId: 'box', rowIndex: 0 })).toBeNull()
  })

  it('a block dropped into a free container gets a frame at the drop point and loses its row width', () => {
    const into = moveBlock(withContainer('free'), 'a', { kind: 'free', parentId: 'box', x: 12.34, y: 5 })!
    const placed = findBlock(into, 'a')!
    expect(placed.location).toMatchObject({ parentId: 'box', rowIndex: -1 })
    expect(placed.block.frame).toEqual({ x: 12.3, y: 5, w: 40, h: 15 })
    // Nudged with the keyboard: same frame size, same place in the stack.
    const nudged = moveBlock(into, 'a', keyboardTarget(into, 'a', 'right')!)!
    expect(findBlock(nudged, 'a')!.block.frame).toEqual({ x: 17.3, y: 5, w: 40, h: 15 })
    // Out again: a column width, no frame.
    const out = moveBlock(nudged, 'a', keyboardTarget(nudged, 'a', 'out')!)!
    const back = findBlock(out, 'a')!.block
    expect(back.frame).toBeUndefined()
    expect(back.width).toEqual({ unit: 'cols', value: 4 })
  })

  it('a new block from the palette lands where it is dropped', () => {
    const added = insertBlock(sheet(), block('free_text', 'new1'), { kind: 'newRow', parentId: null, rowIndex: 1 })
    expect(shape(added)).toEqual([['a', 'b', 'c'], ['new1'], ['crew'], ['notes']])
  })
})

describe('Narrower and Wider step in the block’s own unit', () => {
  it('columns by one, mm and percent by five, within their limits', () => {
    expect(stepWidth({ unit: 'cols', value: 4 }, 1)).toEqual({ unit: 'cols', value: 5 })
    expect(stepWidth({ unit: 'mm', value: 40 }, -1)).toEqual({ unit: 'mm', value: 35 })
    expect(stepWidth({ unit: 'percent', value: 50 }, 1)).toEqual({ unit: 'percent', value: 55 })
    expect(stepWidth({ unit: 'cols', value: 12 }, 1)).toBeNull()
    expect(stepWidth({ unit: 'fill', value: null }, 1)).toBeNull()
  })
})
