import { describe, it, expect } from 'vitest'
import { add, changeSetting, moveBy, moveTo, remove, resize } from '../layout'
import type { DashboardCatalogueEntry, DashboardWidgetEntry } from '@/types'

const w = (id: string, type = 'notifications'): DashboardWidgetEntry => ({ id, type, size: 'M', settings: {} })
const ids = (list: DashboardWidgetEntry[]) => list.map((x) => x.id)

describe('editing a dashboard layout', () => {
  const list = [w('a'), w('b'), w('c')]

  it('moves one place earlier or later', () => {
    expect(ids(moveBy(list, 'b', -1))).toEqual(['b', 'a', 'c'])
    expect(ids(moveBy(list, 'b', 1))).toEqual(['a', 'c', 'b'])
  })

  it('does not move the first one earlier or the last one later', () => {
    expect(ids(moveBy(list, 'a', -1))).toEqual(['a', 'b', 'c'])
    expect(ids(moveBy(list, 'c', 1))).toEqual(['a', 'b', 'c'])
    expect(ids(moveBy(list, 'nope', 1))).toEqual(['a', 'b', 'c'])
  })

  it('drops a widget where it was dragged to', () => {
    expect(ids(moveTo(list, 0, 2))).toEqual(['b', 'c', 'a'])
    expect(ids(moveTo(list, 2, 0))).toEqual(['c', 'a', 'b'])
  })

  it('never changes the list it was given', () => {
    moveBy(list, 'b', 1)
    resize(list, 'a', 'L')
    remove(list, 'a')
    expect(ids(list)).toEqual(['a', 'b', 'c'])
    expect(list[0].size).toBe('M')
  })

  it('resizes, changes a setting and removes only the named widget', () => {
    expect(resize(list, 'b', 'L').map((x) => x.size)).toEqual(['M', 'L', 'M'])
    expect(changeSetting(list, 'c', 'rows', 10).map((x) => x.settings)).toEqual([{}, {}, { rows: 10 }])
    expect(ids(remove(list, 'b'))).toEqual(['a', 'c'])
  })

  it('adds a widget at the end with its own defaults and a fresh id', () => {
    const entry: DashboardCatalogueEntry = {
      type: 'notifications',
      sizes: ['S', 'M', 'L'],
      default_size: 'S',
      settings: [{ key: 'rows', kind: 'choice', choices: [3, 5, 10], default: 5 }],
    }
    const next = add([w('w2'), w('w3')], entry)
    expect(next[2]).toEqual({ id: 'w4', type: 'notifications', size: 'S', settings: { rows: 5 } })
    // the same type again gets another id
    expect(new Set(ids(add(next, entry))).size).toBe(4)
  })
})
