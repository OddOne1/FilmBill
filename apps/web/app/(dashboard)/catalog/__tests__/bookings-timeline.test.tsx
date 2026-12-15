/** The equipment item's Bookings tab as the item's own calendar (Crew & Roles, slice 2). */
import * as React from 'react'
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/catalog/d1',
  useParams: () => ({}),
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))

import { api } from '@/lib/api'
import en from '@/lib/i18n/messages/en.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { BookingsTab } from '../[id]/gear/bookings-tab'
import type { DeviceDetail } from '@/types'

// Far enough ahead that "today" never decides what the test sees: the
// timeline opens on the first booking that is not over yet.
const D = (day: number) => `2099-07-${String(day).padStart(2, '0')}`

const BOOKINGS = {
  device_id: 'd1',
  bookings: [
    {
      id: 'b1', project_id: 'p1', project_name: 'Sommerdreh', strip_name: 'Dreh', quantity: 2, status: 'booked',
      warning: null, dates: [D(6), D(7), D(8)], day_types: ['prep', 'shoot', 'travel'],
    },
    {
      id: 'b2', project_id: 'p2', project_name: 'Doku', strip_name: 'Woche 1', quantity: 1, status: 'scheduled',
      warning: { message: 'Overbooked on 8 July' }, dates: [D(8), D(9)], day_types: ['shoot', 'shoot'],
    },
  ],
}

function availability(owned: number) {
  return {
    device_id: 'd1', name: 'Alexa 35', owned,
    days: [D(6), D(7), D(8), D(9)].map((date, i) => ({ date, owned, available: [1, 1, -1, 2][i] })),
  }
}

function answer(owned: number) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path.startsWith('/devices/d1/bookings')) return BOOKINGS as never
    if (path.startsWith('/devices/d1/availability')) return availability(owned) as never
    throw new Error(`unexpected ${path}`)
  })
}

const view = () =>
  render(
    <I18nProvider locale="en" messages={en as Messages}>
      <BookingsTab device={{ id: 'd1', name: 'Alexa 35' } as unknown as DeviceDetail} />
    </I18nProvider>,
  )

beforeEach(() => vi.clearAllMocks())

/** The timeline has the booking's line (the dated list below names it too). */
const inTimeline = async (name: string) => within(await screen.findByTestId('booking-timeline')).findByText(name)

describe('An equipment item’s Bookings tab as its calendar', () => {
  it('draws one line per booking, each day in the colour of its type, hatched only while scheduled', async () => {
    answer(3)
    view()
    await inTimeline('Sommerdreh')
    const rows = screen.getAllByTestId('booking-timeline-row')
    const booked = rows.find((row) => within(row).queryByText('Sommerdreh'))!
    const scheduled = rows.find((row) => within(row).queryByText('Doku'))!
    const typed = (row: HTMLElement) =>
      within(row).queryAllByTestId('booking-timeline-cell').map((cell) => [cell.getAttribute('data-type'), cell.getAttribute('data-status')])
    expect(typed(booked)).toEqual([['prep', 'booked'], ['shoot', 'booked'], ['travel', 'booked']])
    expect(typed(scheduled)).toEqual([['shoot', 'scheduled'], ['shoot', 'scheduled']])
    const solid = within(booked).getAllByTestId('booking-timeline-cell')[0]
    const hatched = within(scheduled).getAllByTestId('booking-timeline-cell')[0]
    expect(hatched.className).toContain('repeating-linear-gradient')
    expect(solid.className).not.toContain('repeating-linear-gradient')
    // Two pieces are booked: the day says so.
    expect(solid).toHaveTextContent('2')
    // The overbooked booking is marked on its days and says why.
    expect(hatched.className).toContain('ring-status-error')
    expect(hatched.getAttribute('title')).toContain('Overbooked on 8 July')
  })

  it('opens on the first coming booking and asks for the free pieces of exactly those days', async () => {
    answer(3)
    view()
    await inTimeline('Sommerdreh')
    expect(screen.getByTestId('booking-timeline-from')).toHaveValue(D(6))
    await waitFor(() =>
      expect(vi.mocked(api.get)).toHaveBeenCalledWith(`/devices/d1/availability?from=${D(6)}&to=${D(19)}`),
    )
  })

  it('adds a line of free pieces for an item owned in several, red when overbooked', async () => {
    answer(3)
    view()
    await waitFor(() => expect(screen.getByTestId('booking-timeline-capacity-label')).toHaveTextContent('Free (of 3)'))
    // The view first shows today and then moves to the first booking: wait for those days' numbers.
    await waitFor(() => expect(screen.getByTestId('booking-timeline-from')).toHaveValue(D(6)))
    await waitFor(() => expect(screen.getAllByTestId('booking-timeline-capacity-cell').length).toBeGreaterThanOrEqual(4))
    const free = screen.getAllByTestId('booking-timeline-capacity-cell').map((cell) => cell.getAttribute('data-free'))
    expect(free.slice(0, 4)).toEqual(['1', '1', '-1', '2'])
    expect(screen.getAllByTestId('booking-timeline-capacity-cell')[2].className).toContain('text-status-error')
  })

  it('has no free line for an item owned once, and keeps the dated list below', async () => {
    answer(1)
    view()
    await inTimeline('Sommerdreh')
    await waitFor(() => expect(vi.mocked(api.get)).toHaveBeenCalledWith(expect.stringContaining('/devices/d1/availability')))
    expect(screen.queryByTestId('booking-timeline-capacity-label')).toBeNull()
    expect(screen.getAllByTestId('device-booking-row')).toHaveLength(2)
  })
})
