/**
 * The project calendar in German: the month grid, the new-strip form, the
 * side panel of a strip, and the strip's crew section — through the real
 * provider and the real German catalogue. ("Strip" is "Zeitraum"; a budget section stays "Abschnitt".)
 */
import * as React from 'react'
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, within, waitFor } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/projects/p1',
  useParams: () => ({ id: 'p1' }),
  useRouter: () => ({ push: vi.fn() }),
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { datesBetween, monthGridFor } from '@/lib/calendar-dates'
import { MonthGrid } from '../[id]/calendar/month-grid'
import { BookedDays, CreateStripForm } from '../[id]/calendar/calendar-parts'
import { StripPanel, type StripActions } from '../[id]/calendar/strip-panel'
import { StripCrew, daysRangeText } from '../[id]/calendar/strip-crew'
import { StripGear } from '../[id]/calendar/strip-gear'
import { CrewAvailabilityView } from '../../contacts/crew-availability'
import type { CalendarStrip, CrewAssignment, ProjectCrewStrip, ProjectGearStrip } from '@/types'

const german = (ui: React.ReactNode) => (
  <I18nProvider locale="de" messages={de as Messages} formality="sie">
    {ui}
  </I18nProvider>
)

const SHOOT: CalendarStrip = {
  id: 'b1',
  kind: 'strip',
  type: 'shoot',
  label: null,
  start_date: '2026-07-06',
  end_date: '2026-07-08',
  location: null,
  default_call_time: '08:00:00',
  default_wrap_time: null,
  notes: null,
  position: null,
  is_active: true,
  counts: { shoot: 2, travel: 1 },
  days: datesBetween('2026-07-06', '2026-07-08').map((date) => ({
    id: `d-${date}`,
    block_id: 'b1',
    date,
    type: date === '2026-07-07' ? 'travel' : 'shoot',
    location: null,
    call_time: null,
    wrap_time: null,
    notes: null,
    effective_location: null,
    effective_call_time: '08:00:00',
    effective_wrap_time: null,
    is_override: date === '2026-07-07',
    has_own_data: false,
    updated_at: '2026-11-27T10:00:00Z',
  })),
} as unknown as CalendarStrip

const ACTIONS: StripActions = {
  run: vi.fn(),
  resize: vi.fn(),
  reload: vi.fn(),
  onRemoved: vi.fn(),
  onError: vi.fn(),
}

const ASSIGNMENT = {
  id: 'a1',
  project_id: 'p1',
  block_id: 'b1',
  party_id: 'anna',
  party_name: 'Anna Huber',
  is_team_member: false,
  role_item_id: null,
  role_name: 'DoP',
  status: 'scheduled',
  rates_visible: true,
  day_rate: '650.00',
  status_note: null,
  booked_on: null,
  booked_by_name: null,
  days: [
    { date: '2026-07-06', call_time: null, wrap_time: null, effective_call_time: '08:00:00', effective_wrap_time: null, day_type: 'shoot' },
    { date: '2026-07-08', call_time: null, wrap_time: null, effective_call_time: '08:00:00', effective_wrap_time: null, day_type: 'shoot' },
  ],
  clashes: [],
  hotel_visible: false,
  hotel_stays: [],
  created_at: '2026-11-27T10:00:00Z',
} as unknown as CrewAssignment

const CREW = {
  block_id: 'b1',
  strip_name: 'Dreh',
  type: 'shoot',
  start_date: '2026-07-06',
  end_date: '2026-07-08',
  counts: { scheduled: 1, booked: 1, declined: 0, with_clashes: 0 },
  assignments: [ASSIGNMENT, { ...ASSIGNMENT, id: 'a2', party_name: 'Ben Ohr', status: 'booked' }],
} as unknown as ProjectCrewStrip

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/crew/roles') return { used: [], catalog: [], labor_items: [] } as never
    return {} as never
  })
})

describe('the calendar, in German', () => {
  it('writes the month grid headers, the day types and the dates in German', () => {
    render(
      german(
        <MonthGrid
          month="2026-07"
          weeks={monthGridFor('2026-07')}
          strips={[SHOOT]}
          today="2026-07-01"
          projectStart="2026-07-06"
          projectEnd="2026-07-08"
          canEdit
          selectedStripId={null}
          pick={null}
          onPickRange={vi.fn()}
          onPickDay={vi.fn()}
          onOpenStrip={vi.fn()}
          onMove={vi.fn()}
          onResize={vi.fn()}
          onShowDay={vi.fn()}
          crewCounts={{ b1: { booked: 1, scheduled: 2, declined: 0, with_clashes: 1 } as never }}
        />,
      ),
    )
    const grid = screen.getByRole('grid', { name: 'Kalender' })
    const headers = within(grid).getAllByRole('columnheader').map((h) => h.textContent)
    expect(headers).toEqual(['KW', 'Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So'])
    expect(screen.getAllByText('Beginn').length).toBeGreaterThan(0)
    expect(screen.getByTestId('strip-crew-badge')).toHaveTextContent('1 gebucht · 2 geplant')
    expect(screen.getByTestId('strip-crew-clash-marker')).toHaveAttribute('aria-label', 'Crew-Überschneidung')
    // The strip's own name is its type, in German.
    expect(screen.getByRole('button', { name: /Dreh, 2026-07-06 bis 2026-07-08/ })).toBeInTheDocument()
  })

  it('names the new-strip form in German', () => {
    render(
      german(<CreateStripForm initial={{ from: '2026-07-06', to: '2026-07-06' }} busy={false} onCreate={vi.fn()} onCancel={vi.fn()} />),
    )
    expect(screen.getByRole('form', { name: 'Neuer Zeitraum' })).toBeInTheDocument()
    expect(screen.getByLabelText('Art des neuen Zeitraums')).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Reise' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Anlegen' })).toBeEnabled()
  })

  it('says why a new strip cannot be created yet, in German', () => {
    render(german(<CreateStripForm initial={null} busy={false} onCreate={vi.fn()} onCancel={vi.fn()} />))
    expect(screen.getByText('Wählen Sie den ersten Tag.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Anlegen' })).toBeDisabled()
  })

  it('names the booked days in German', () => {
    render(
      german(
        <BookedDays typesByDate={new Map([['2026-07-06', ['shoot']]])} currentMonth="2026-07" onPick={vi.fn()} />,
      ),
    )
    expect(screen.getByRole('navigation', { name: 'Gebuchte Tage' })).toBeInTheDocument()
    expect(screen.getByTestId('booked-day').getAttribute('aria-label')).toMatch(/6\. Juli 2026: Dreh\. Im Kalender anzeigen/)
  })
})

describe('a strip panel, in German', () => {
  it('names the fields, the day chips and the actions in German', () => {
    render(german(<StripPanel projectId="p1" strip={SHOOT} canEdit actions={ACTIONS} onClose={vi.fn()} />))
    const panel = screen.getByTestId('strip-panel')
    expect(panel).toHaveAttribute('aria-label', 'Zeitraum Dreh')
    expect(screen.getByTestId('strip-counts')).toHaveTextContent('2 Dreh · 1 Reise')
    expect(screen.getByLabelText('Bezeichnung des Zeitraums')).toBeInTheDocument()
    expect(screen.getByLabelText('Standard-Beginnzeit')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Zeitraum entfernen' })).toBeInTheDocument()
    // The chips: weekday letter in German (Monday = M, Tuesday = D).
    const chips = screen.getAllByTestId('day-chip')
    expect(chips[0]).toHaveAttribute('aria-label', '6. Juli 2026, Dreh')
    expect(chips[1].textContent).toMatch(/^D7/)
    expect(screen.getByTestId('selection-hint')).toHaveTextContent('Wählen Sie oben einen oder mehrere Tage aus')
  })
})

describe('the crew of a strip, in German', () => {
  it('names the counts, the rows and the days summary in German', () => {
    render(
      german(
        <StripCrew projectId="p1" strip={SHOOT} crew={CREW} canEdit canSeeRates currency="EUR" onChanged={vi.fn()} />,
      ),
    )
    expect(screen.getByTestId('strip-crew-counts')).toHaveTextContent('1 gebucht · 1 geplant')
    const rows = screen.getAllByTestId('strip-crew-row')
    expect(within(rows[0]).getByTestId('strip-crew-days-summary')).toHaveTextContent('6.–8. Juli · 2 Tage')
    expect(within(rows[0]).getByTestId('strip-crew-status')).toHaveTextContent('geplant')
    expect(within(rows[1]).getByTestId('strip-crew-status')).toHaveTextContent('gebucht')
    expect(within(rows[0]).getByRole('button', { name: 'Als gebucht markieren' })).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Person hinzufügen' })).toBeInTheDocument()
  })

  it('writes a range of days in German', () => {
    const t = (key: string) => (de as Record<string, string>)[key]
    expect(daysRangeText(['2026-03-12', '2026-03-13', '2026-03-14'], t as never, 'de-AT')).toBe('12.–14. März')
    expect(daysRangeText([], t as never, 'de-AT')).toBe('keine Tage')
  })

  it('says why a reader cannot change the crew, in German', () => {
    render(
      german(
        <StripCrew projectId="p1" strip={SHOOT} crew={CREW} canEdit={false} canSeeRates={false} currency="EUR" onChanged={vi.fn()} />,
      ),
    )
    expect(screen.getByTestId('strip-crew-read-only')).toHaveTextContent('Sie sehen, wer in diesem Zeitraum eingeplant ist')
  })
})

describe('the gear of a strip, in German', () => {
  it('names the counts and the empty state in German', () => {
    const gear = {
      block_id: 'b1',
      strip_name: 'Dreh',
      type: 'shoot',
      start_date: '2026-07-06',
      end_date: '2026-07-08',
      counts: { booked: 2, scheduled: 1, overbooked: 0 },
      total_weight_kg: '0.0',
      items_without_weight: 0,
      bookings: [],
    } as unknown as ProjectGearStrip
    render(german(<StripGear projectId="p1" strip={SHOOT} gear={gear} canEdit onChanged={vi.fn()} />))
    expect(screen.getByTestId('strip-gear-counts')).toHaveTextContent('2 gebucht · 1 geplant')
    expect(screen.getByText('In diesem Zeitraum ist noch kein Equipment. Fügen Sie Equipment hinzu, um zu planen, was an diesen Tagen rausgeht.')).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Equipment hinzufügen' })).toBeInTheDocument()
  })
})

describe('the crew planner, in German', () => {
  it('names the filters, the legend and a booked day in German', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path.startsWith('/projects')) return { projects: [], total: 0, limit: 200, offset: 0 } as never
      if (path.startsWith('/crew/availability')) {
        return {
          range_start: '2026-07-06',
          range_end: '2026-07-06',
          rates_visible: false,
          total: 1,
          days_in_range: 1,
          people: [
            {
              is_team_member: false,
              party_id: 'anna',
              name: 'Anna Huber',
              roles: ['DoP'],
              rate: null,
              free_days: 0,
              days: [
                {
                  date: '2026-07-06',
                  state: 'booked',
                  clash: false,
                  entries: [
                    { kind: 'assignment', status: 'booked', day_type: 'shoot', role_name: 'DoP', project_name: 'Spot', strip_name: 'Dreh', assignment_id: 'a', project_id: 'p1', block_id: 'b1', reason: null, unavailability_id: null },
                  ],
                },
              ],
            },
          ],
        } as never
      }
      return [] as never
    })
    render(german(<CrewAvailabilityView laborItems={[]} canSeeRates={false} />))
    const cell = await screen.findByTestId('crew-availability-cell')
    expect(cell).toHaveAttribute('aria-label', 'Anna Huber, 6. Juli 2026: Spot · Dreh · DoP · gebucht')
    expect(screen.getByLabelText('Angezeigte Tage')).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Alle Rollen' })).toBeInTheDocument()
    expect(screen.getByTestId('crew-availability-legend')).toHaveTextContent('nicht verfügbar')
    await waitFor(() => expect(screen.getByTestId('crew-availability-row')).toBeInTheDocument())
  })
})
