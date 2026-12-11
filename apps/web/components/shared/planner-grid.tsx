'use client'

import * as React from 'react'
import { weekdayLetter, type IsoDate } from '@/lib/calendar-dates'
import { useIntlLocale } from '@/components/shared/i18n-provider'

/**
 * The planner grid (B2c-1, shared with gear in B2c-2): rows down the side,
 * days across the top, one cell per row and day. It only lays things out —
 * what a cell says and how it is coloured is the caller's, from the API's
 * answer. Crew & labour → Planner and Equipment → Planner both use it, so
 * the two planners can never drift apart in how they read.
 *
 * UI-3 part 6: it scales. The grid scrolls inside its own box (at most
 * `maxHeight`), the day header and the name column stay put (sticky), and
 * **only the rows in view are rendered**, plus a few either side: every row
 * is `rowHeight` pixels tall, so which rows are visible is a division, and
 * two spacer rows keep the scrollbar honest. 60 people × 31 days draws
 * about 20 rows of 31 cells, not 60. Without a measured height (a test, a
 * first paint) the box is taken to be `maxHeight` tall.
 */

export const PLANNER_ROW_HEIGHT = 28
const OVERSCAN = 6

export function visibleWindow(count: number, scrollTop: number, viewport: number, rowHeight: number, overscan = OVERSCAN) {
  const first = Math.max(0, Math.floor(scrollTop / rowHeight) - overscan)
  const last = Math.min(count, Math.ceil((scrollTop + viewport) / rowHeight) + overscan)
  return { first, last }
}

export function PlannerGrid<Row>({
  dates,
  rows,
  rowKey,
  rowLabel,
  rowHeader,
  cell,
  rowTestId,
  cellWidth = 'w-7',
  rowHeight = PLANNER_ROW_HEIGHT,
  maxHeight = 560,
}: {
  dates: IsoDate[]
  rows: Row[]
  rowKey: (row: Row) => string
  /** The first column's heading ("Person", "Device"). */
  rowLabel: string
  rowHeader: (row: Row) => React.ReactNode
  cell: (row: Row, index: number) => React.ReactNode
  rowTestId?: string
  cellWidth?: string
  rowHeight?: number
  /** The scroll box's height limit, in pixels. */
  maxHeight?: number
}) {
  const box = React.useRef<HTMLDivElement>(null)
  const [scrollTop, setScrollTop] = React.useState(0)
  const [viewport, setViewport] = React.useState(maxHeight)

  React.useEffect(() => {
    const element = box.current
    if (!element) return
    const measure = () => setViewport(element.clientHeight || maxHeight)
    measure()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    return () => observer.disconnect()
  }, [maxHeight])

  const intl = useIntlLocale()
  const { first, last } = visibleWindow(rows.length, scrollTop, viewport, rowHeight)
  const shown = rows.slice(first, last)
  const columns = dates.length + 1

  return (
    <div
      ref={box}
      data-testid="planner-scroll"
      onScroll={(event) => setScrollTop(event.currentTarget.scrollTop)}
      className="relative mt-3 overflow-auto rounded-md border border-border"
      style={{ maxHeight }}
    >
      <table className="border-separate border-spacing-0 text-xs">
        <thead>
          <tr>
            <th className="sticky left-0 top-0 z-30 border-b border-r border-border bg-bg-primary px-2 py-1 text-left font-medium text-text-tertiary">
              {rowLabel}
            </th>
            {dates.map((date) => (
              <th
                key={date}
                className={`${cellWidth} sticky top-0 z-20 border-b border-border bg-bg-primary px-0.5 py-1 text-center font-normal text-text-tertiary`}
              >
                <div>{weekdayLetter(date, intl)}</div>
                <div>{Number(date.slice(8, 10))}</div>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {first > 0 && (
            <tr aria-hidden="true" data-testid="planner-spacer">
              <td colSpan={columns} style={{ height: first * rowHeight }} />
            </tr>
          )}
          {shown.map((row) => (
            <tr key={rowKey(row)} data-testid={rowTestId} style={{ height: rowHeight }}>
              <td className="sticky left-0 z-10 max-w-[14rem] truncate border-r border-border bg-bg-primary px-2">
                {rowHeader(row)}
              </td>
              {dates.map((date, index) => (
                <td key={date} className="px-0.5">
                  {cell(row, index)}
                </td>
              ))}
            </tr>
          ))}
          {last < rows.length && (
            <tr aria-hidden="true" data-testid="planner-spacer">
              <td colSpan={columns} style={{ height: (rows.length - last) * rowHeight }} />
            </tr>
          )}
        </tbody>
      </table>
    </div>
  )
}
