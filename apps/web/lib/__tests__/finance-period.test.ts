import { describe, it, expect } from 'vitest'
import { isoDate, rangeOf } from '../finance-period'

const day = (y: number, m: number, d: number) => new Date(y, m - 1, d)

describe('finance periods', () => {
  it('this year and last year are whole calendar years', () => {
    expect(rangeOf('year', day(2026, 6, 5))).toEqual({ from: '2026-01-01', to: '2026-12-31' })
    expect(rangeOf('last-year', day(2026, 6, 5))).toEqual({ from: '2025-01-01', to: '2025-12-31' })
  })

  it('a quarter runs from its first day to its last, whichever day of it today is', () => {
    expect(rangeOf('quarter', day(2026, 2, 14))).toEqual({ from: '2026-01-01', to: '2026-03-31' })
    expect(rangeOf('quarter', day(2026, 6, 30))).toEqual({ from: '2026-04-01', to: '2026-06-30' })
    expect(rangeOf('quarter', day(2026, 12, 15))).toEqual({ from: '2026-10-01', to: '2026-12-31' })
  })

  it('a month ends on its real last day, leap February included', () => {
    expect(rangeOf('month', day(2028, 2, 10))).toEqual({ from: '2028-02-01', to: '2028-02-29' })
    expect(rangeOf('month', day(2026, 2, 10))).toEqual({ from: '2026-02-01', to: '2026-02-28' })
    expect(rangeOf('month', day(2026, 12, 31))).toEqual({ from: '2026-12-01', to: '2026-12-31' })
  })

  it('all time has no dates and custom is what was typed', () => {
    expect(rangeOf('all', day(2026, 6, 5))).toEqual({ from: null, to: null })
    expect(rangeOf('custom', day(2026, 6, 5), { from: '2026-03-01', to: '' })).toEqual({ from: '2026-03-01', to: null })
  })

  it('writes the local day, not the UTC one', () => {
    expect(isoDate(new Date(2026, 0, 1, 0, 30))).toBe('2026-01-01')
  })
})
