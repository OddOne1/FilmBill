/** My schedule and My crew profile in German. */
import * as React from 'react'
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), put: vi.fn(), post: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/my/schedule',
  useParams: () => ({}),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import MyCrewProfilePage from '../crew-profile/page'
import MySchedulePage from '../schedule/page'
import { useCompanyStore } from '@/stores/company-store'
import type { MyCrewProfile, MySchedule } from '@/types'

const german = (ui: React.ReactNode, formality: 'sie' | 'du' = 'sie') => (
  <I18nProvider locale="de" messages={de as Messages} formality={formality}>
    {ui}
  </I18nProvider>
)

beforeEach(() => {
  vi.clearAllMocks()
  useCompanyStore.setState({
    companies: [
      {
        id: 'c1', legal_name: 'YON Studio OG', trading_name: null, display_name: 'YON Studio OG', default_currency: 'EUR',
        role: 'staff', permissions: ['company.view', 'projects.view'], expires_at: null,
      },
    ],
    activeCompanyId: 'c1',
    loaded: true,
    error: null,
  })
})

const DAYS = [
  { date: '2026-12-07', call_time: '08:00:00', wrap_time: '19:00:00', location: 'Studio Wien', day_type: 'shoot' as const },
  { date: '2026-12-08', call_time: '07:30:00', wrap_time: null, location: 'Studio Wien', day_type: 'travel' as const },
]

describe('My schedule in German', () => {
  it('names the status, the day types, the call and the wrap in German', async () => {
    const schedule: MySchedule = {
      available: true,
      upcoming: [
        {
          assignment_id: 'a1', project_id: 'p1', project_name: 'Spot', block_id: 'b1', can_open_project: true, strip_name: 'Dreh',
          role_name: 'DoP', status: 'booked', note: 'Telefonisch bestätigt', location: 'Studio Wien',
          first_date: '2026-12-07', last_date: '2026-12-08', days: DAYS,
          groups: [
            { day_type: 'shoot', first_date: '2026-12-07', last_date: '2026-12-07', days: [DAYS[0]] },
            { day_type: 'travel', first_date: '2026-12-08', last_date: '2026-12-08', days: [DAYS[1]] },
          ],
        },
      ],
      past: [],
    }
    vi.mocked(api.get).mockResolvedValue(schedule as never)
    render(german(<MySchedulePage />))
    expect(await screen.findByRole('heading', { name: 'Mein Terminplan' })).toBeInTheDocument()
    expect(screen.getByText('Ihre eigenen Buchungen in YON Studio OG. Nur lesbar.')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Kommend' })).toBeInTheDocument()
    expect(screen.getByTestId('schedule-status')).toHaveTextContent('Gebucht')
    const titles = screen.getAllByTestId('schedule-group-title').map((node) => node.textContent ?? '')
    expect(titles[0]).toMatch(/^Dreh · /)
    expect(titles[1]).toMatch(/^Reise · /)
    const days = screen.getAllByTestId('schedule-day').map((node) => node.textContent ?? '')
    expect(days[0]).toContain('Call 08:00 · Wrap 19:00 · Studio Wien')
    expect(days[0]).toMatch(/Mo\.?,? 7\. Dez\.? 2026/)
    expect(screen.getByText('Notiz: Telefonisch bestätigt')).toBeInTheDocument()
  })

  it('says in German when nothing is booked and when the schedule is off', async () => {
    vi.mocked(api.get).mockResolvedValue({ available: false, upcoming: [], past: [] } as never)
    render(german(<MySchedulePage />))
    const text = await screen.findByTestId('schedule-unavailable')
    expect(text.textContent).toContain('Ihr Terminplan erscheint, sobald Sie als Crew arbeiten.')
    expect(within(text).getByRole('link', { name: 'Mein Crew-Profil' })).toHaveAttribute('href', '/my/crew-profile')
  })
})

describe('My crew profile in German', () => {
  const profile = (overrides: Partial<MyCrewProfile> = {}): MyCrewProfile => ({
    is_crew: true, crew_state: 'crew', contact_name: 'Nora Tester',
    roles: [{ id: 'r1', item_id: 'i-gaf', name: 'Gaffer', confirmed: true, set_by: 'admin' }],
    labor_items: [{ item_id: 'i-gaf', name: 'Gaffer' }, { item_id: 'i-dop', name: 'DoP' }],
    message: null,
    ...overrides,
  })

  it('names the switch, the roles and their state in German', async () => {
    vi.mocked(api.get).mockResolvedValue(profile() as never)
    render(german(<MyCrewProfilePage />))
    expect(await screen.findByRole('heading', { name: 'Mein Crew-Profil' })).toBeInTheDocument()
    expect(screen.getByLabelText('Ich arbeite auch als Crew')).toBeInTheDocument()
    expect(screen.getByText('Ihr Kontakt: Nora Tester')).toBeInTheDocument()
    expect(screen.getByTestId('role-state-i-gaf')).toHaveTextContent('bestätigt')
    expect(screen.getByRole('button', { name: 'Rollen speichern' })).toBeInTheDocument()
  })

  it('tells a person who stops working as crew what happens to their bookings, in du wording too', async () => {
    vi.mocked(api.get).mockResolvedValue(profile() as never)
    vi.mocked(api.put).mockResolvedValue({
      profile: profile({ is_crew: false, roles: [] }),
      future_bookings: [{ id: 'x1' }, { id: 'x2' }],
    } as never)
    render(german(<MyCrewProfilePage />, 'du'))
    fireEvent.click(await screen.findByTestId('works-as-crew-switch'))
    await waitFor(() => expect(screen.getByTestId('crew-profile-notice')).toBeInTheDocument())
    expect(screen.getByTestId('crew-profile-notice').textContent).toBe(
      'Du arbeitest nicht mehr als Crew. Deine 2 künftigen Buchungen bleiben, wie sie sind; es wurde nichts gelöscht.',
    )
  })
})
