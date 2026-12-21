import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent, within } from '@testing-library/react'

vi.mock('next/navigation', () => ({ usePathname: () => '/projects/p1', useParams: () => ({ id: 'p1' }) }))

import { StripAgenda } from '../[id]/calendar/strip-agenda'
import type { CalendarStrip } from '@/types'

/**
 * The phone's list of a month's strips (rule P5). The grid's bars are 40 px
 * wide on a phone and read "S…"; this list is what is read and tapped there.
 */

function strip(over: Partial<CalendarStrip>): CalendarStrip {
  return {
    id: 's1',
    kind: 'strip',
    type: 'shoot',
    label: 'Shoot',
    start_date: '2027-01-12',
    end_date: '2027-01-14',
    location: null,
    default_call_time: null,
    default_wrap_time: null,
    notes: null,
    position: null,
    ...over,
  } as CalendarStrip
}

describe('the strip agenda', () => {
  it('lists the strips that touch the month in date order, hides the others, and opens one on tap', () => {
    const onOpen = vi.fn()
    const strips = [
      strip({ id: 'late', label: 'Wrap', type: 'wrap', start_date: '2027-01-28', end_date: '2027-01-29' }),
      strip({ id: 'early', label: 'Prep', type: 'prep', start_date: '2027-01-05', end_date: '2027-01-05', location: 'Wien' }),
      strip({ id: 'spill', label: 'Spill', start_date: '2026-12-30', end_date: '2027-01-02' }),
      strip({ id: 'feb', label: 'February', start_date: '2027-02-03', end_date: '2027-02-04' }),
    ]
    render(<StripAgenda month="2027-01" strips={strips} onOpen={onOpen} />)
    const items = screen.getAllByTestId('strip-agenda-item')
    // The one that starts in December but runs into January is listed (first); February's is not.
    expect(items.map((item) => item.textContent)).toEqual([
      expect.stringContaining('Spill'),
      expect.stringContaining('Prep'),
      expect.stringContaining('Wrap'),
    ])
    expect(within(items[1]).getByText(/Wien/)).toBeInTheDocument()
    fireEvent.click(items[1])
    expect(onOpen).toHaveBeenCalledWith(expect.objectContaining({ id: 'early' }), '2027-01-05')
  })

  it('says nothing, and takes no room, when the month has no strips', () => {
    const { container } = render(<StripAgenda month="2027-03" strips={[strip({})]} onOpen={vi.fn()} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('is for phones only: hidden from 768 px up, so the desktop screen is unchanged', () => {
    render(<StripAgenda month="2027-01" strips={[strip({})]} onOpen={vi.fn()} />)
    expect(screen.getByTestId('strip-agenda').className.split(/\s+/)).toContain('md:hidden')
  })
})
