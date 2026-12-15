/** A crew role's Bookings tab: the holders, always all of them (Crew & Roles, slice 4). */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, within } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/catalog/r1',
  useParams: () => ({}),
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { RoleBookingsTab } from '../[id]/role-bookings-tab'

const D = (day: number) => `2099-07-${String(day).padStart(2, '0')}`

function booking(id: string, party: string, name: string, dates: string[], roleId: string | null, roleName: string | null) {
  return {
    id, party_id: party, party_name: name, project_id: 'pr1', project_name: 'Sommerdreh', project_number: 'PRJ-1', block_id: 'b1',
    strip_name: 'Shoot', role_item_id: roleId, role_name: roleName, status: 'booked', status_note: null,
    dates, day_types: dates.map(() => 'shoot'), clashes: [],
  }
}

const PEOPLE = [
  { party_id: 'pa', name: 'Anna Huber' },
  { party_id: 'pb', name: 'Ben Ohr' },
  { party_id: 'pc', name: 'Cleo Lang' },
]

function answer(response: object) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/catalog/items/r1/bookings') return response as never
    throw new Error(`unexpected GET ${path}`)
  })
}

const lines = async () => {
  const timeline = await screen.findByTestId('booking-timeline')
  return within(timeline)
}

beforeEach(() => vi.clearAllMocks())

describe('a role’s Bookings tab', () => {
  it('keeps a line for every holder: the booked one in colour, the others empty with “nothing booked”', async () => {
    answer({
      item_id: 'r1', people: PEOPLE, unavailability: [],
      bookings: [booking('a1', 'pa', 'Anna Huber', [D(6), D(7)], 'r1', 'DoP')],
    })
    render(<RoleBookingsTab itemId="r1" roleName="DoP" />)
    await (await lines()).findByText('Sommerdreh', { exact: false })
    const rows = screen.getAllByTestId('booking-timeline-row')
    expect(rows.map((row) => row.textContent?.slice(0, 9))).toEqual(['Anna Hube', 'Ben Ohrno', 'Cleo Lang'])
    expect(within(rows[0]).getAllByTestId('booking-timeline-cell')).toHaveLength(2)
    expect(within(rows[1]).queryAllByTestId('booking-timeline-cell')).toHaveLength(0)
    expect(rows[1]).toHaveTextContent('nothing booked')
  })

  it('a holder with bookings only outside the days shown still has their line', async () => {
    answer({
      item_id: 'r1', people: PEOPLE, unavailability: [],
      bookings: [
        booking('a1', 'pa', 'Anna Huber', [D(6)], 'r1', 'DoP'),
        booking('b1', 'pb', 'Ben Ohr', ['2099-12-01'], 'r1', 'DoP'),
      ],
    })
    render(<RoleBookingsTab itemId="r1" roleName="DoP" />)
    await (await lines()).findByText('Sommerdreh', { exact: false })
    // The view opens on the first coming booking (Anna's, 6 July); Ben is in December.
    expect(screen.getByTestId('booking-timeline-from')).toHaveValue(D(6))
    const names = screen.getAllByTestId('booking-timeline-row').map((row) => row.textContent?.slice(0, 7))
    expect(names).toEqual(['Anna Hu', 'Ben Ohr', 'Cleo La'])
    fireEvent.change(screen.getByTestId('booking-timeline-from'), { target: { value: '2099-12-01' } })
    const ben = screen.getAllByTestId('booking-timeline-row').find((row) => row.textContent?.startsWith('Ben Ohr'))!
    expect(within(ben).getAllByTestId('booking-timeline-cell')).toHaveLength(1)
  })

  it('names a booking of a holder as another role, because then they are not free', async () => {
    answer({
      item_id: 'r1', people: PEOPLE.slice(0, 1), unavailability: [],
      bookings: [booking('g1', 'pa', 'Anna Huber', [D(6)], 'r2', 'Gaffer')],
    })
    render(<RoleBookingsTab itemId="r1" roleName="DoP" />)
    expect(await screen.findByText('Sommerdreh · Shoot · Gaffer')).toBeInTheDocument()
  })

  it('says so when nobody holds the role', async () => {
    answer({ item_id: 'r1', people: [], bookings: [], unavailability: [] })
    render(<RoleBookingsTab itemId="r1" roleName="DoP" />)
    expect(await screen.findByTestId('role-bookings-empty')).toHaveTextContent('Nobody has the role DoP yet')
  })

  it('speaks German', async () => {
    answer({ item_id: 'r1', people: PEOPLE.slice(0, 2), unavailability: [], bookings: [booking('a1', 'pa', 'Anna Huber', [D(6)], 'r1', 'DoP')] })
    render(
      <I18nProvider locale="de" messages={de as Messages} formality="sie">
        <RoleBookingsTab itemId="r1" roleName="DoP" />
      </I18nProvider>,
    )
    expect(await screen.findByText('Sommerdreh · Shoot')).toBeInTheDocument()
    expect(screen.getAllByTestId('booking-timeline-row')[1]).toHaveTextContent('nichts gebucht')
  })
})
