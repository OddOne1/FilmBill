/** A crew person's Bookings tab (Crew & Roles, slice 3). */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), delete: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  useParams: () => ({ id: 'p1' }),
  usePathname: () => '/contacts/p1',
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { PartyBookingsTab } from '../[id]/bookings-tab'

const D = (day: number) => `2099-07-${String(day).padStart(2, '0')}`

const BOOKINGS = {
  party_id: 'p1',
  bookings: [
    {
      id: 'a1', party_id: 'p1', party_name: 'Anna Huber', project_id: 'pr1', project_name: 'Sommerdreh', project_number: 'PRJ-1',
      block_id: 'b1', strip_name: 'Shoot', role_item_id: 'r1', role_name: 'DoP', status: 'booked', status_note: null,
      dates: [D(6), D(7)], day_types: ['travel', 'shoot'], clashes: [],
    },
    {
      id: 'a2', party_id: 'p1', party_name: 'Anna Huber', project_id: 'pr2', project_name: 'Doku', project_number: 'PRJ-2',
      block_id: 'b2', strip_name: 'Dreh', role_item_id: null, role_name: null, status: 'scheduled', status_note: null,
      dates: [D(7)], day_types: ['shoot'],
      clashes: [{ kind: 'assignment', message: 'Anna Huber is also on Sommerdreh on 7 July.' }],
    },
  ],
  unavailability: [{ id: 'u1', party_id: 'p1', start_date: D(10), end_date: D(11), reason: 'holiday', note: null, created_at: '' }],
}

function answer(bookings = BOOKINGS) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/parties/p1/bookings') return bookings as never
    if (path === '/parties/p1/unavailability') return { party_id: 'p1', periods: bookings.unavailability } as never
    throw new Error(`unexpected GET ${path}`)
  })
}

const timeline = async () => within(await screen.findByTestId('booking-timeline'))
const ready = async () => (await timeline()).findByText('Sommerdreh')

beforeEach(() => vi.clearAllMocks())

describe('a person’s Bookings tab', () => {
  it('draws their bookings by day type with the role beside the strip, and their time off in grey', async () => {
    answer()
    render(<PartyBookingsTab partyId="p1" partyName="Anna Huber" canEdit />)
    await ready()
    const rows = screen.getAllByTestId('booking-timeline-row')
    const line = (name: string) => rows.find((row) => within(row).queryByText(name))!
    const kinds = (row: HTMLElement) =>
      within(row).getAllByTestId('booking-timeline-cell').map((cell) => cell.getAttribute('data-type') + '/' + cell.getAttribute('data-status'))
    expect(kinds(line('Sommerdreh'))).toEqual(['travel/booked', 'shoot/booked'])
    expect(kinds(line('Doku'))).toEqual(['shoot/scheduled'])
    expect(within(line('Sommerdreh')).getByText('Shoot · DoP')).toBeInTheDocument()
    // The time off is a line of its own, grey, with the reason.
    expect(kinds(line('Not available'))).toEqual(['unavailable/unavailable', 'unavailable/unavailable'])
    expect(within(line('Not available')).getByText('holiday')).toBeInTheDocument()
    // A clash marks the day and says why on hover.
    const clash = within(line('Doku')).getByTestId('booking-timeline-cell')
    expect(clash.className).toContain('ring-status-error')
    expect(clash.getAttribute('title')).toContain('also on Sommerdreh')
  })

  it('lists the bookings by date with the role, and “no role” where there was none', async () => {
    answer()
    render(<PartyBookingsTab partyId="p1" partyName="Anna Huber" canEdit />)
    await ready()
    const list = screen.getByTestId('party-booking-list')
    const rows = within(list).getAllByTestId('party-booking-row')
    expect(rows).toHaveLength(2)
    expect(rows[0]).toHaveTextContent('Sommerdreh')
    expect(rows[0]).toHaveTextContent('DoP')
    expect(rows[1]).toHaveTextContent('no role')
    expect(rows[1]).toHaveTextContent('clash')
  })

  it('holds “Not available” here, and reads the bookings again after a period is removed', async () => {
    answer()
    vi.mocked(api.post).mockResolvedValue({ party_id: 'p1', periods: [] } as never)
    render(<PartyBookingsTab partyId="p1" partyName="Anna Huber" canEdit />)
    await ready()
    const section = await screen.findByTestId('crew-unavailability')
    expect(within(section).getAllByTestId('crew-unavailability-row')).toHaveLength(1)
    const before = vi.mocked(api.get).mock.calls.filter(([path]) => path === '/parties/p1/bookings').length
    fireEvent.click(within(section).getByRole('button', { name: 'Remove' }))
    await waitFor(() =>
      expect(vi.mocked(api.get).mock.calls.filter(([path]) => path === '/parties/p1/bookings').length).toBe(before + 1),
    )
  })

  it('says so when the person is not booked anywhere, and still offers the timeline', async () => {
    answer({ ...BOOKINGS, bookings: [], unavailability: [] })
    render(<PartyBookingsTab partyId="p1" partyName="Anna Huber" canEdit />)
    expect(await screen.findByTestId('party-bookings-empty')).toHaveTextContent('Anna Huber is not booked on any project yet')
    expect(screen.getByTestId('booking-timeline')).toBeInTheDocument()
    expect(screen.queryByTestId('party-booking-list')).toBeNull()
  })
})

describe('in German', () => {
  it('says Zeitraum, Rolle, keine Rolle and gebucht, never the English left in place', async () => {
    answer()
    render(
      <I18nProvider locale="de" messages={de as Messages} formality="sie">
        <PartyBookingsTab partyId="p1" partyName="Anna Huber" canEdit />
      </I18nProvider>,
    )
    await ready()
    const list = screen.getByTestId('party-booking-list')
    expect(within(list).getByText('Zeitraum')).toBeInTheDocument()
    expect(within(list).getByText('Rolle')).toBeInTheDocument()
    expect(within(list).getByText('keine Rolle')).toBeInTheDocument()
    expect(within(list).getByText('gebucht')).toBeInTheDocument()
    expect(screen.getByTestId('booking-timeline-from')).toBeInTheDocument()
    expect(screen.getByText('Alle Buchungen')).toBeInTheDocument()
  })
})
