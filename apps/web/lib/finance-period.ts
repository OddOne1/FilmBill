/**
 * The periods the finance page offers, as the two dates the API takes.
 *
 * Dates only, never money. A period is a calendar range in the reader's own
 * time zone: "this year" is 1 January to 31 December of the year the reader
 * is in, and the API compares those dates with the day an invoice was paid or
 * a cost was incurred.
 */

export const PERIODS = ['year', 'last-year', 'quarter', 'month', 'all', 'custom'] as const
export type Period = (typeof PERIODS)[number]

export interface DateRange {
  from: string | null
  to: string | null
}

/** `2026-06-05` for the given day, without going through UTC. */
export function isoDate(day: Date): string {
  const month = String(day.getMonth() + 1).padStart(2, '0')
  const date = String(day.getDate()).padStart(2, '0')
  return `${day.getFullYear()}-${month}-${date}`
}

/** The range a preset stands for, on `today`. `custom` and `all` have no
 *  range of their own: `custom` is whatever the person typed. */
export function rangeOf(period: Period, today: Date, custom?: DateRange): DateRange {
  const year = today.getFullYear()
  switch (period) {
    case 'year':
      return { from: `${year}-01-01`, to: `${year}-12-31` }
    case 'last-year':
      return { from: `${year - 1}-01-01`, to: `${year - 1}-12-31` }
    case 'quarter': {
      const first = Math.floor(today.getMonth() / 3) * 3
      return { from: isoDate(new Date(year, first, 1)), to: isoDate(new Date(year, first + 3, 0)) }
    }
    case 'month':
      return {
        from: isoDate(new Date(year, today.getMonth(), 1)),
        to: isoDate(new Date(year, today.getMonth() + 1, 0)),
      }
    case 'custom':
      return { from: custom?.from || null, to: custom?.to || null }
    default:
      return { from: null, to: null }
  }
}
