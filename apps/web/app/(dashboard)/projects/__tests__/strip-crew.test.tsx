import * as React from 'react'
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within, act } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn() },
  setActiveCompanyId: vi.fn(),
  ApiError: class ApiError extends Error {
    status: number
    detail: string
    constructor(status: number, detail: string) {
      super(detail)
      this.status = status
      this.detail = detail
    }
  },
}))
vi.mock('next/navigation', () => ({ usePathname: () => '/projects/p1', useParams: () => ({ id: 'p1' }) }))

import { api, ApiError } from '@/lib/api'
import { datesBetween, monthGridFor } from '@/lib/calendar-dates'
import { StripCrew, PICKER_ROWS } from '../[id]/calendar/strip-crew'
import { MonthGrid } from '../[id]/calendar/month-grid'
import { CrewAvailabilityView } from '../../contacts/crew-availability'
import { CrewTab } from '../[id]/crew-tab'
import { useCompanyStore } from '@/stores/company-store'
import type {
  CalendarStrip,
  CrewAssignment,
  CrewAvailability,
  CrewAvailabilityPerson,
  CrewClash,
  ProjectCrewStrip,
} from '@/types'

/**
 * Crew on the calendar (B2c-1 part 3; UI-2 made it one row per person).
 *
 * The components are rendered with the API's own shapes, and what is under
 * test is what they SEND and which of the API's fields they draw: the note
 * with the green check and the red cross, the status each one asks for, the
 * picker's sort and filters as query parameters, the person chosen as the
 * POST body — and the clash sentence exactly as the API wrote it. Counts,
 * states and clashes are never worked out on the page.
 */

const SHOOT: CalendarStrip = {
  id: 'b1',
  kind: 'strip',
  type: 'shoot',
  label: 'Shoot',
  start_date: '2026-07-06',
  end_date: '2026-07-08',
  location: null,
  default_call_time: '08:00:00',
  default_wrap_time: null,
  notes: null,
  position: null,
  is_active: true,
  counts: { shoot: 3 },
  days: datesBetween('2026-07-06', '2026-07-08').map((date) => ({
    id: `d-${date}`,
    block_id: 'b1',
    date,
    type: date === '2026-07-07' ? 'off' : 'shoot',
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
}

const CLASH: CrewClash = {
  kind: 'assignment',
  party_id: 'anna',
  party_name: 'Anna Huber',
  dates: ['2026-07-08'],
  message: 'Anna Huber is already booked on Doku Herbst, strip “Dreh”, on 8 July 2026. Check with them, or untick those days.',
  assignment_id: 'a-other',
  project_id: 'p2',
  project_name: 'Doku Herbst',
  project_number: 'PRJ-2',
  block_id: 'b2',
  strip_name: 'Dreh',
  status: 'booked',
  unavailability_id: null,
  reason: null,
  start_date: null,
  end_date: null,
}

function assignment(overrides: Partial<CrewAssignment> = {}): CrewAssignment {
  return {
    id: 'a1',
    project_id: 'p1',
    block_id: 'b1',
    party_id: 'anna',
    party_name: 'Anna Huber',
    is_team_member: false,
    role_item_id: 'i-dop',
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
    clashes: [CLASH],
    hotel_visible: false,
    hotel_stays: [],
    created_at: '2026-11-27T10:00:00Z',
    ...overrides,
  }
}

function crewStrip(assignments: CrewAssignment[]): ProjectCrewStrip {
  return {
    block_id: 'b1',
    strip_name: 'Shoot',
    type: 'shoot',
    start_date: '2026-07-06',
    end_date: '2026-07-08',
    counts: {
      scheduled: assignments.filter((a) => a.status === 'scheduled').length,
      booked: assignments.filter((a) => a.status === 'booked').length,
      declined: assignments.filter((a) => a.status === 'declined').length,
      with_clashes: assignments.filter((a) => a.clashes.length).length,
    },
    assignments,
  }
}

function person(overrides: Partial<CrewAvailabilityPerson> = {}): CrewAvailabilityPerson {
  return {
    is_team_member: false,
    party_id: 'ben',
    name: 'Ben Ohr',
    roles: ['Gaffer'],
    rate: '400.00',
    free_days: 3,
    days: datesBetween('2026-07-06', '2026-07-08').map((date) => ({ date, state: 'free', clash: false, entries: [] })),
    ...overrides,
  }
}

const BUSY_CLEO = person({
  party_id: 'cleo',
  name: 'Cleo Lang',
  roles: ['DoP'],
  rate: '600.00',
  free_days: 1,
  days: [
    { date: '2026-07-06', state: 'unavailable', clash: false, entries: [{ kind: 'unavailable', reason: 'Vacation', status: null, assignment_id: null, project_id: null, project_name: null, block_id: null, strip_name: null, unavailability_id: 'u1' }] },
    { date: '2026-07-07', state: 'booked', clash: false, entries: [{ kind: 'assignment', status: 'booked', project_name: 'Doku Herbst', strip_name: 'Dreh', assignment_id: 'x', project_id: 'p2', block_id: 'b2', reason: null, unavailability_id: null }] },
    { date: '2026-07-08', state: 'free', clash: false, entries: [] },
  ],
})

function availability(people: CrewAvailabilityPerson[], ratesVisible = true, total = people.length): CrewAvailability {
  return { range_start: '2026-07-06', range_end: '2026-07-08', rates_visible: ratesVisible, people, total, days_in_range: 3 }
}

function routeGets(people: CrewAvailabilityPerson[], ratesVisible = true) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/crew/roles') return { used: [], catalog: [], labor_items: [{ item_id: 'i-dop', name: 'DoP' }, { item_id: 'i-gaf', name: 'Gaffer' }] }
    if (path.startsWith('/crew/availability')) return availability(people, ratesVisible)
    if (path.startsWith('/projects')) return { projects: [{ id: 'p1', name: 'Spot Sommer' }], total: 1, limit: 200, offset: 0 }
    throw new Error(`unexpected GET ${path}`)
  })
}

function renderCrew(assignments: CrewAssignment[], { canEdit = true, canSeeRates = true } = {}) {
  const onChanged = vi.fn()
  render(
    <StripCrew
      projectId="p1"
      strip={SHOOT}
      crew={crewStrip(assignments)}
      canEdit={canEdit}
      canSeeRates={canSeeRates}
      currency="EUR"
      onChanged={onChanged}
    />,
  )
  return onChanged
}

/** The strip as the API holds it: `onChanged` reloads, as the tabs do. */
function Live({ initial, added }: { initial: CrewAssignment[]; added: CrewAssignment }) {
  const [list, setList] = React.useState(initial)
  return (
    <StripCrew
      projectId="p1"
      strip={SHOOT}
      crew={crewStrip(list)}
      canEdit
      canSeeRates
      currency="EUR"
      onChanged={() => setList([...initial, added])}
    />
  )
}

const row = (name: string) => screen.getAllByTestId('strip-crew-row').find((li) => li.textContent?.includes(name)) as HTMLElement

async function openPicker() {
  const user = userEvent.setup()
  await user.click(screen.getByTestId('crew-picker-search'))
  return { user, rows: await screen.findAllByTestId('crew-picker-row') }
}

describe('the strip panel: one row per person', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    routeGets([person(), BUSY_CLEO])
  })

  it('a row shows name, Team chip, role, days, status and the API’s clash sentence', () => {
    renderCrew([
      assignment(),
      assignment({ id: 'a2', party_id: 'max', party_name: 'Max Crew', is_team_member: true, role_name: 'Gaffer', status: 'booked', clashes: [] }),
    ])
    const rows = screen.getAllByTestId('strip-crew-row')
    expect(rows.map((li) => li.getAttribute('data-status'))).toEqual(['scheduled', 'booked'])
    expect(rows[0]).toHaveTextContent('DoP')
    expect(within(rows[0]).getByTestId('strip-crew-days-summary')).toHaveTextContent('6–8 Jul · 2 days')
    expect(within(rows[0]).getByTestId('strip-crew-status')).toHaveTextContent('scheduled')
    expect(within(rows[0]).getByTestId('strip-crew-clash')).toHaveAttribute('title', CLASH.message)
    expect(within(rows[0]).queryByTestId('team-chip')).toBeNull()
    expect(within(rows[1]).getByTestId('team-chip')).toHaveTextContent('Team')
    expect(within(rows[1]).queryByTestId('strip-crew-clash')).toBeNull()
    expect(screen.getByTestId('strip-crew-counts')).toHaveTextContent('1 booked · 1 scheduled')
  })

  it('no checkbox and no bulk button anywhere on a collapsed strip', () => {
    renderCrew([assignment(), assignment({ id: 'a2', party_id: 'ben', party_name: 'Ben Ohr', status: 'booked', clashes: [] })])
    expect(screen.queryAllByRole('checkbox')).toEqual([])
    expect(document.querySelector('input[type="checkbox"]')).toBeNull()
    expect(screen.queryByText(/Mark selected as booked/)).toBeNull()
    expect(screen.queryByTestId('strip-crew-notice')).toBeNull()
  })

  it('the note field asks how it was confirmed while scheduled, and for a reason once booked', () => {
    renderCrew([assignment(), assignment({ id: 'a2', party_id: 'ben', party_name: 'Ben Ohr', status: 'booked', clashes: [] })])
    expect(within(row('Anna Huber')).getByTestId('strip-crew-note')).toHaveAttribute('placeholder', 'Confirmed how? e.g. by phone')
    expect(within(row('Ben Ohr')).getByTestId('strip-crew-note')).toHaveAttribute('placeholder', 'Reason (optional)')
  })

  it('scheduled: the check marks them booked and sends the note', async () => {
    vi.mocked(api.post).mockResolvedValue(assignment({ status: 'booked' }))
    const onChanged = renderCrew([assignment()])
    fireEvent.change(screen.getByTestId('strip-crew-note'), { target: { value: 'by phone' } })
    fireEvent.click(screen.getByRole('button', { name: 'Mark booked' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/crew/a1/status', { status: 'booked', note: 'by phone' }))
    await waitFor(() => expect(onChanged).toHaveBeenCalled())
    expect(screen.getByTestId('strip-crew-note')).toHaveValue('')
  })

  it('scheduled: the cross means they said no — declined, with the note, without asking', async () => {
    vi.mocked(api.post).mockResolvedValue(assignment({ status: 'declined' }))
    renderCrew([assignment()])
    fireEvent.change(screen.getByTestId('strip-crew-note'), { target: { value: 'on holiday' } })
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/crew/a1/status', { status: 'declined', note: 'on holiday' }))
    expect(screen.queryByTestId('strip-crew-confirm')).toBeNull()
  })

  it('booked: the check is a muted mark, and the cross asks before cancelling', async () => {
    vi.mocked(api.post).mockResolvedValue(assignment({ status: 'cancelled' }))
    renderCrew([assignment({ status: 'booked', clashes: [] })])
    expect(screen.queryByRole('button', { name: 'Mark booked' })).toBeNull()
    expect(screen.getByTestId('strip-crew-booked-mark')).toHaveTextContent('booked')

    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(api.post).not.toHaveBeenCalled()
    expect(screen.getByTestId('strip-crew-confirm')).toHaveTextContent('Cancel Anna Huber on 6–8 Jul? They stay in the history.')

    // Keep closes it and sends nothing.
    fireEvent.click(screen.getByRole('button', { name: 'Keep' }))
    expect(screen.queryByTestId('strip-crew-confirm')).toBeNull()
    expect(api.post).not.toHaveBeenCalled()

    fireEvent.change(screen.getByTestId('strip-crew-note'), { target: { value: 'shoot moved' } })
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    fireEvent.click(screen.getByRole('button', { name: 'Cancel booking' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/crew/a1/status', { status: 'cancelled', note: 'shoot moved' }))
    expect(api.post).toHaveBeenCalledTimes(1)
  })

  it('a refusal shows the API’s sentence and keeps the note', async () => {
    vi.mocked(api.post).mockRejectedValue(new ApiError(409, 'Anna Huber is already on this strip again. Change that entry instead.'))
    renderCrew([assignment()])
    fireEvent.change(screen.getByTestId('strip-crew-note'), { target: { value: 'by phone' } })
    fireEvent.click(screen.getByRole('button', { name: 'Mark booked' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Anna Huber is already on this strip again. Change that entry instead.')
    expect(screen.getByTestId('strip-crew-note')).toHaveValue('by phone')
  })

  it('declined and cancelled people sit dimmed under “Not on this strip”, with Restore', async () => {
    vi.mocked(api.post).mockResolvedValue(assignment())
    renderCrew([
      assignment({ id: 'a1', clashes: [] }),
      assignment({ id: 'a2', party_id: 'ben', party_name: 'Ben Ohr', status: 'declined', status_note: 'on holiday', clashes: [] }),
      assignment({ id: 'a3', party_id: 'cleo', party_name: 'Cleo Lang', status: 'cancelled', clashes: [] }),
    ])
    expect(screen.getAllByTestId('strip-crew-row')).toHaveLength(1)
    const gone = screen.getByTestId('strip-crew-gone')
    expect(within(gone).getByText('Not on this strip (2)')).toBeInTheDocument()
    const goneRows = within(gone).getAllByTestId('strip-crew-gone-row')
    expect(goneRows.map((li) => li.getAttribute('data-status'))).toEqual(['declined', 'cancelled'])
    expect(goneRows[0]).toHaveTextContent('on holiday')
    expect(goneRows[0].className).toMatch(/opacity-60/)
    fireEvent.click(within(goneRows[1]).getByRole('button', { name: 'Restore' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/crew/a3/status', { status: 'scheduled', note: null }))
  })

  it('every control is reachable and works from the keyboard', async () => {
    vi.mocked(api.post).mockResolvedValue(assignment({ status: 'booked' }))
    renderCrew([assignment({ clashes: [] })])
    const user = userEvent.setup()
    const note = screen.getByTestId('strip-crew-note')
    note.focus()
    await user.keyboard('by phone')
    await user.tab()
    expect(screen.getByRole('button', { name: 'Mark booked' })).toHaveFocus()
    await user.keyboard('{Enter}')
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/crew/a1/status', { status: 'booked', note: 'by phone' }))
    await user.tab()
    expect(screen.getByRole('button', { name: 'Cancel' })).toHaveFocus()
    // The name opens the days from the keyboard, too.
    screen.getByTestId('strip-crew-name').focus()
    await user.keyboard('{Enter}')
    expect(screen.getByTestId('strip-crew-name')).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByTestId('strip-crew-editor')).toBeInTheDocument()
  })

  it('behind the name: the clashes, the days checklist with call and wrap of their own', async () => {
    vi.mocked(api.patch).mockResolvedValue(assignment())
    renderCrew([assignment()])
    expect(screen.queryByTestId('strip-crew-days')).toBeNull()
    fireEvent.click(screen.getByTestId('strip-crew-name'))
    expect(within(screen.getByTestId('strip-crew-row-clashes')).getByText(CLASH.message)).toBeInTheDocument()
    const boxes = within(screen.getByTestId('strip-crew-days')).getAllByTestId('strip-crew-day')
    expect(boxes.map((box) => (box as HTMLInputElement).checked)).toEqual([true, false, true])
    fireEvent.click(boxes[2]) // untick 8 July
    fireEvent.click(boxes[1]) // tick 7 July, the off day
    const call = screen.getByLabelText('Call on 6 July 2026')
    fireEvent.change(call, { target: { value: '06:30' } })
    fireEvent.blur(call) // a click on Save leaves the field first
    fireEvent.click(screen.getByTestId('strip-crew-save-days'))
    await waitFor(() =>
      expect(api.patch).toHaveBeenCalledWith('/projects/p1/crew/a1', {
        days: [
          { date: '2026-07-06', call_time: '06:30', wrap_time: null },
          { date: '2026-07-07', call_time: null, wrap_time: null },
        ],
      }),
    )
  })

  it('E-fixes: each time says where it comes from — the day, the strip, own (with Reset) or not set', async () => {
    vi.mocked(api.patch).mockResolvedValue(assignment())
    renderCrew([
      assignment({
        days: [
          { date: '2026-07-06', call_time: null, wrap_time: null, effective_call_time: '18:00:00', effective_wrap_time: '23:00:00', day_type: 'shoot',
            inherited_call_time: '18:00:00', inherited_call_source: 'day', inherited_wrap_time: '23:00:00', inherited_wrap_source: 'day' },
          { date: '2026-07-08', call_time: '06:00:00', wrap_time: null, effective_call_time: '06:00:00', effective_wrap_time: null, day_type: 'shoot',
            inherited_call_time: '08:00:00', inherited_call_source: 'strip', inherited_wrap_time: null, inherited_wrap_source: null },
        ],
      }),
    ])
    fireEvent.click(screen.getByTestId('strip-crew-name'))
    // Mathias's case: set on the day, the person's field is not empty.
    expect(screen.getByLabelText('Call on 6 July 2026')).toHaveValue('18:00')
    expect(screen.getByLabelText('Wrap on 6 July 2026')).toHaveValue('23:00')
    const calls = screen.getAllByTestId('strip-crew-call-source').map((s) => s.textContent)
    const wraps = screen.getAllByTestId('strip-crew-wrap-source').map((s) => s.textContent)
    expect(calls).toEqual(['from the day', 'own'])
    expect(wraps).toEqual(['from the day', 'not set'])
    // Reset the own call on 8 July: back to the strip's, sent as no time.
    fireEvent.click(screen.getByRole('button', { name: 'Reset Call on 8 July 2026' }))
    expect(screen.getByLabelText('Call on 8 July 2026')).toHaveValue('08:00')
    expect(screen.getAllByTestId('strip-crew-call-source').map((s) => s.textContent)).toEqual(['from the day', 'from the strip'])
    fireEvent.click(screen.getByTestId('strip-crew-save-days'))
    await waitFor(() =>
      expect(api.patch).toHaveBeenCalledWith('/projects/p1/crew/a1', {
        days: [
          { date: '2026-07-06', call_time: null, wrap_time: null },
          { date: '2026-07-08', call_time: null, wrap_time: null },
        ],
      }),
    )
  })

  it('drops a day left outside the strip (the strip was shortened) on the next save', async () => {
    vi.mocked(api.patch).mockResolvedValue(assignment())
    const outside = assignment({
      days: [
        ...assignment().days,
        { date: '2026-07-09', call_time: null, wrap_time: null, effective_call_time: null, effective_wrap_time: null, day_type: null },
      ],
    })
    renderCrew([outside])
    fireEvent.click(screen.getByTestId('strip-crew-name'))
    fireEvent.click(screen.getByTestId('strip-crew-save-days'))
    await waitFor(() =>
      expect(api.patch).toHaveBeenCalledWith('/projects/p1/crew/a1', {
        days: [
          { date: '2026-07-06', call_time: null, wrap_time: null },
          { date: '2026-07-08', call_time: null, wrap_time: null },
        ],
      }),
    )
  })

  it('behind the name of a booked person: how it was confirmed, and by whom', () => {
    renderCrew([assignment({ status: 'booked', status_note: 'by phone', booked_by_name: 'Mathias' })])
    fireEvent.click(screen.getByTestId('strip-crew-name'))
    expect(screen.getByText(/Confirmed: by phone \(Mathias\)/)).toBeInTheDocument()
  })

  it('is read-only without projects.edit and says why', () => {
    renderCrew(
      [assignment(), assignment({ id: 'a2', party_id: 'ben', party_name: 'Ben Ohr', status: 'declined', clashes: [] })],
      { canEdit: false },
    )
    expect(screen.getByTestId('strip-crew-read-only')).toHaveTextContent('needs the project edit permission')
    expect(screen.queryByTestId('crew-picker-search')).toBeNull()
    expect(screen.queryByTestId('strip-crew-note')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Mark booked' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Cancel' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Restore' })).toBeNull()
    fireEvent.click(screen.getByTestId('strip-crew-name'))
    expect(screen.queryByTestId('strip-crew-save-days')).toBeNull()
  })

  it('shows no rate and no rate sort or filter without budgets.view', async () => {
    routeGets([person({ rate: null }), { ...BUSY_CLEO, rate: null }], false)
    renderCrew([assignment({ rates_visible: false, day_rate: null })], { canSeeRates: false })
    await openPicker()
    expect(screen.queryByTestId('crew-picker-max-rate')).toBeNull()
    expect(within(screen.getByTestId('crew-picker-sort')).queryByText('Day rate')).toBeNull()
    expect(screen.queryAllByTestId('crew-picker-rate')).toEqual([])
    fireEvent.click(screen.getByTestId('strip-crew-name'))
    expect(screen.queryByTestId('strip-crew-rate')).toBeNull()
    expect(screen.getByTestId('crew-picker').textContent).not.toMatch(/€|\d+[.,]\d{2}/)
  })
})

describe('the strip panel: the Add person picker', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    routeGets([person(), BUSY_CLEO])
  })

  it('opens on focus and asks for the first rows, free people first', async () => {
    renderCrew([assignment()])
    expect(screen.queryByTestId('crew-picker-dropdown')).toBeNull()
    expect(screen.getByLabelText('Add person')).toBeInTheDocument()
    await openPicker()
    expect(api.get).toHaveBeenCalledWith(`/crew/availability?from=2026-07-06&to=2026-07-08&sort=free_first&limit=${PICKER_ROWS}`)
    expect(screen.getByTestId('crew-picker-sort')).toHaveValue('free_first')
  })

  it('an empty search shows at most 8 rows, never the whole company', async () => {
    const twenty = Array.from({ length: 20 }, (_, i) => person({ party_id: `p${i}`, name: `Person ${String(i).padStart(2, '0')}` }))
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/crew/roles') return { used: [], catalog: [], labor_items: [] }
      // A server that ignored the limit: the page still shows no more than 8.
      if (path.startsWith('/crew/availability')) return availability(twenty, true, 20)
      throw new Error(`unexpected GET ${path}`)
    })
    renderCrew([])
    const { rows } = await openPicker()
    expect(rows).toHaveLength(PICKER_ROWS)
    expect(PICKER_ROWS).toBe(8)
    expect(screen.getByTestId('crew-picker-more')).toHaveTextContent('Showing 8 of 20. Type to narrow it down.')
  })

  it('a typed search may bring back more, in a list that scrolls', async () => {
    const twelve = Array.from({ length: 12 }, (_, i) => person({ party_id: `p${i}`, name: `Anna ${i}` }))
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/crew/roles') return { used: [], catalog: [], labor_items: [] }
      if (path.startsWith('/crew/availability')) return availability(path.includes('search=') ? twelve : twelve.slice(0, 8), true, 12)
      throw new Error(`unexpected GET ${path}`)
    })
    renderCrew([])
    const { user } = await openPicker()
    await user.type(screen.getByTestId('crew-picker-search'), 'anna')
    await waitFor(() => expect(screen.getAllByTestId('crew-picker-row')).toHaveLength(12))
    expect(api.get).toHaveBeenCalledWith('/crew/availability?from=2026-07-06&to=2026-07-08&sort=free_first&search=anna&limit=50')
    expect(screen.getByRole('listbox').className).toMatch(/overflow-y-auto/)
  })

  it('two lines per person: name and Team chip; role, rate and what the strip’s dates look like', async () => {
    routeGets([person({ party_id: 'max', name: 'Max Crew', is_team_member: true, rate: '650.00' }), BUSY_CLEO, person({ party_id: 'anna', name: 'Anna Huber' })])
    renderCrew([assignment()])
    const { rows } = await openPicker()
    expect(within(rows[0]).getByTestId('team-chip')).toHaveTextContent('Team')
    expect(within(rows[0]).getByTestId('crew-picker-rate')).toHaveTextContent('650.00')
    expect(within(rows[0]).getByTestId('crew-picker-availability')).toHaveAttribute('data-state', 'free')
    expect(within(rows[0]).getByTestId('crew-picker-availability')).toHaveTextContent('free')
    expect(within(rows[1]).queryByTestId('team-chip')).toBeNull()
    expect(rows[1]).toHaveTextContent('DoP')
    expect(within(rows[1]).getByTestId('crew-picker-availability')).toHaveAttribute('data-state', 'clash')
    expect(within(rows[1]).getByTestId('crew-picker-availability')).toHaveTextContent('clash with Doku Herbst · unavailable 1 day')
    // Anna is on this strip already: booked here, and choosing her sends nothing.
    expect(within(rows[2]).getByTestId('crew-picker-availability')).toHaveTextContent('booked here')
    fireEvent.mouseDown(rows[2])
    expect(api.post).not.toHaveBeenCalled()
  })

  it('somebody who said no on this strip is not added twice: Restore is where they come back', async () => {
    renderCrew([assignment({ id: 'a2', party_id: 'ben', party_name: 'Ben Ohr', status: 'declined', clashes: [] })])
    const { rows } = await openPicker()
    expect(within(rows[0]).getByTestId('crew-picker-availability')).toHaveTextContent('said no here — Restore them below')
    expect(rows[0]).toHaveAttribute('aria-disabled', 'true')
    fireEvent.mouseDown(rows[0])
    expect(api.post).not.toHaveBeenCalled()
  })

  it('a different sort is a different request', async () => {
    renderCrew([])
    await openPicker()
    expect(within(screen.getByTestId('crew-picker-sort')).getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Free first',
      'A–Z',
      'Day rate',
      'Booked first',
    ])
    for (const sort of ['name', 'rate', 'booked_first']) {
      fireEvent.change(screen.getByTestId('crew-picker-sort'), { target: { value: sort } })
      await waitFor(() => expect(api.get).toHaveBeenCalledWith(`/crew/availability?from=2026-07-06&to=2026-07-08&sort=${sort}&limit=8`))
    }
  })

  it('names each role with how many of its people are free for the whole strip, out of how many hold it', async () => {
    routeGets([person()])
    const base = vi.mocked(api.get).getMockImplementation()!
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path.startsWith('/crew/role-availability')) {
        return {
          range_start: '2026-07-06', range_end: '2026-07-08', days_in_range: 3,
          roles: [{ item_id: 'i-dop', name: 'DoP', capacity: 3, free_throughout: 1, days: [] }],
        } as never
      }
      return base(path)
    })
    renderCrew([assignment()])
    await openPicker()
    const select = screen.getByTestId('crew-picker-role')
    await waitFor(() => expect(within(select).getByText('DoP · 1 of 3 free')).toBeInTheDocument())
    // The question was asked for the strip's own days; a role the answer does not mention keeps its plain name.
    expect(api.get).toHaveBeenCalledWith('/crew/role-availability?from=2026-07-06&to=2026-07-08')
    expect(within(select).getByText('Gaffer')).toBeInTheDocument()
    // The value is still the role's id: the label is only a hint.
    expect(within(select).getByText('DoP · 1 of 3 free')).toHaveValue('i-dop')
  })

  it('sends role, max rate, search and Available only', async () => {
    renderCrew([assignment()])
    const { user } = await openPicker()
    await waitFor(() => expect(within(screen.getByTestId('crew-picker-role')).getByText('Gaffer')).toBeInTheDocument())
    fireEvent.change(screen.getByTestId('crew-picker-role'), { target: { value: 'i-gaf' } })
    fireEvent.change(screen.getByTestId('crew-picker-max-rate'), { target: { value: '450,50' } })
    await user.type(screen.getByTestId('crew-picker-search'), 'be')
    await user.click(screen.getByTestId('crew-picker-available'))
    expect(screen.getByTestId('crew-picker-available')).toHaveAttribute('aria-pressed', 'true')
    await waitFor(() =>
      expect(api.get).toHaveBeenCalledWith(
        '/crew/availability?from=2026-07-06&to=2026-07-08&sort=free_first&role_item_id=i-gaf&max_rate=450.50&search=be&available_only=true&limit=50',
      ),
    )
  })

  it('choosing adds them as scheduled at once, closes the list and puts the cursor in their note', async () => {
    const added = assignment({ id: 'n1', party_id: 'ben', party_name: 'Ben Ohr', clashes: [] })
    vi.mocked(api.post).mockResolvedValue({ assignments: [added], clashes: [CLASH] })
    render(<Live initial={[assignment()]} added={added} />)
    const { rows } = await openPicker()
    fireEvent.mouseDown(rows[0])
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/blocks/b1/crew', { people: [{ party_id: 'ben' }] }))
    await waitFor(() => expect(within(row('Ben Ohr')).getByTestId('strip-crew-note')).toHaveFocus())
    expect(screen.queryByTestId('crew-picker-dropdown')).toBeNull()
    expect(row('Ben Ohr')).toHaveAttribute('data-status', 'scheduled')
    expect(within(screen.getByTestId('strip-crew-warnings')).getByText(CLASH.message)).toBeInTheDocument()
    expect(screen.queryByText(/added as scheduled/)).toBeNull()
  })

  it('a role filter goes along with the person chosen', async () => {
    vi.mocked(api.post).mockResolvedValue({ assignments: [assignment({ id: 'n1' })], clashes: [] })
    renderCrew([])
    await openPicker()
    await waitFor(() => expect(within(screen.getByTestId('crew-picker-role')).getByText('DoP')).toBeInTheDocument())
    fireEvent.change(screen.getByTestId('crew-picker-role'), { target: { value: 'i-dop' } })
    await waitFor(() => expect(api.get).toHaveBeenCalledWith(expect.stringContaining('role_item_id=i-dop')))
    fireEvent.mouseDown(screen.getAllByTestId('crew-picker-row')[1])
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/projects/p1/blocks/b1/crew', { people: [{ party_id: 'cleo', role_item_id: 'i-dop' }] }),
    )
  })

  it('from the keyboard: arrows move, Enter chooses, Escape closes', async () => {
    vi.mocked(api.post).mockResolvedValue({ assignments: [assignment({ id: 'n1', party_id: 'cleo' })], clashes: [] })
    renderCrew([])
    const { user, rows } = await openPicker()
    expect(rows[0]).toHaveAttribute('aria-selected', 'true')
    await user.keyboard('{Escape}')
    expect(screen.queryByTestId('crew-picker-dropdown')).toBeNull()
    await user.keyboard('{ArrowDown}')
    await screen.findAllByTestId('crew-picker-row')
    await user.keyboard('{ArrowDown}')
    expect(screen.getAllByTestId('crew-picker-row')[1]).toHaveAttribute('aria-selected', 'true')
    await user.keyboard('{Enter}')
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/blocks/b1/crew', { people: [{ party_id: 'cleo' }] }))
  })

  it('“Not in the crew list?” finds contacts by the typed name and says why it is dead until then', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/crew/roles') return { used: [], catalog: [], labor_items: [] }
      if (path.startsWith('/crew/availability')) return availability([])
      if (path.startsWith('/parties')) return { parties: [{ id: 'z', name: 'Zoe Neu', is_crew: false }], total: 1 }
      throw new Error(`unexpected GET ${path}`)
    })
    renderCrew([])
    const user = userEvent.setup()
    await user.click(screen.getByTestId('crew-picker-search'))
    expect(await screen.findByTestId('crew-picker-empty')).toHaveTextContent('Nobody in the crew list matches.')
    expect(screen.getByTestId('crew-picker-others')).toBeDisabled()
    expect(screen.getByText('Type a name first.')).toBeInTheDocument()
    await user.type(screen.getByTestId('crew-picker-search'), 'zoe')
    await user.click(screen.getByTestId('crew-picker-others'))
    expect(await screen.findByTestId('crew-picker-not-crew')).toHaveTextContent('Zoe Neu')
  })

  it('closes when the person clicks elsewhere', async () => {
    renderCrew([])
    await openPicker()
    act(() => {
      fireEvent.mouseDown(document.body)
    })
    expect(screen.queryByTestId('crew-picker-dropdown')).toBeNull()
  })
})


describe('the strip badge on the calendar', () => {
  it('reads "1 booked · 2 scheduled" with a marker when somebody clashes', () => {
    render(
      <MonthGrid
        month="2026-07"
        weeks={monthGridFor('2026-07')}
        strips={[SHOOT]}
        today="2026-07-01"
        projectStart="2026-07-01"
        projectEnd={null}
        canEdit={false}
        selectedStripId={null}
        pick={null}
        onPickRange={() => {}}
        onPickDay={() => {}}
        onOpenStrip={() => {}}
        onMove={() => {}}
        onResize={() => {}}
        onShowDay={() => {}}
        crewCounts={{ b1: { booked: 1, scheduled: 2, declined: 3, with_clashes: 1 } }}
      />,
    )
    expect(screen.getByTestId('strip-crew-badge')).toHaveTextContent('1 booked · 2 scheduled')
    expect(screen.getByTestId('strip-crew-clash-marker')).toBeInTheDocument()
  })

  it('has no badge on a strip with nobody on it', () => {
    render(
      <MonthGrid
        month="2026-07"
        weeks={monthGridFor('2026-07')}
        strips={[SHOOT]}
        today="2026-07-01"
        projectStart="2026-07-01"
        projectEnd={null}
        canEdit={false}
        selectedStripId={null}
        pick={null}
        onPickRange={() => {}}
        onPickDay={() => {}}
        onOpenStrip={() => {}}
        onMove={() => {}}
        onResize={() => {}}
        onShowDay={() => {}}
        crewCounts={{ b1: { booked: 0, scheduled: 0, declined: 2, with_clashes: 0 } }}
      />,
    )
    expect(screen.queryByTestId('strip-crew-badge')).toBeNull()
  })
})

describe('Contacts → Crew → Availability', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    routeGets([person(), BUSY_CLEO])
  })

  it('draws each cell from the API state and a click opens what is on that day', async () => {
    render(<CrewAvailabilityView laborItems={[{ item_id: 'i-dop', name: 'DoP' }]} canSeeRates currency="EUR" />)
    const rows = await screen.findAllByTestId('crew-availability-row')
    const cells = within(rows[1]).getAllByTestId('crew-availability-cell')
    expect(cells.map((cell) => cell.getAttribute('data-state'))).toEqual(['unavailable', 'booked', 'free'])
    fireEvent.click(cells[1])
    expect(screen.getByTestId('crew-day-popup')).toHaveTextContent('Doku Herbst · Dreh')
    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    fireEvent.click(cells[0])
    expect(screen.getByTestId('crew-day-popup')).toHaveTextContent('Not available: Vacation')
    // UI-3 part 6: no detail bar under the grid any more.
    expect(screen.queryByTestId('crew-availability-detail')).toBeNull()
  })

  it('sends the role, rate and project filters', async () => {
    render(<CrewAvailabilityView laborItems={[{ item_id: 'i-dop', name: 'DoP' }]} canSeeRates currency="EUR" />)
    await screen.findAllByTestId('crew-availability-row')
    fireEvent.change(screen.getByTestId('crew-availability-from'), { target: { value: '2026-07-06' } })
    fireEvent.change(screen.getByTestId('crew-availability-role'), { target: { value: 'i-dop' } })
    fireEvent.change(screen.getByTestId('crew-availability-max-rate'), { target: { value: '620' } })
    await waitFor(() => expect(within(screen.getByTestId('crew-availability-project')).getByText('Spot Sommer')).toBeInTheDocument())
    fireEvent.change(screen.getByTestId('crew-availability-project'), { target: { value: 'p1' } })
    await waitFor(() =>
      expect(api.get).toHaveBeenCalledWith('/crew/availability?from=2026-07-06&to=2026-07-12&role_item_id=i-dop&max_rate=620&project_id=p1'),
    )
  })

  it('has no rate column and no rate filter without budgets.view', async () => {
    routeGets([person({ rate: null })], false)
    render(<CrewAvailabilityView laborItems={[]} canSeeRates={false} currency="EUR" />)
    await screen.findAllByTestId('crew-availability-row')
    expect(screen.queryByTestId('crew-availability-max-rate')).toBeNull()
    expect(screen.queryAllByTestId('crew-availability-rate')).toEqual([])
  })
})

describe('Project → Crew: adding and booking from the tab', () => {
  const PREP: CalendarStrip = { ...SHOOT, id: 'b0', label: 'Prep', start_date: '2026-07-01', end_date: '2026-07-02', days: [] }
  const project = { id: 'p1' } as never

  beforeEach(() => {
    vi.clearAllMocks()
    useCompanyStore.setState({
      companies: [
        {
          id: 'c1',
          legal_name: 'YON Studio OG',
          trading_name: null,
          display_name: 'YON Studio OG',
          default_currency: 'EUR',
          role: 'owner',
          permissions: ['projects.view', 'projects.edit', 'parties.view', 'budgets.view'],
          expires_at: null,
        },
      ],
      activeCompanyId: 'c1',
      loaded: true,
      error: null,
    })
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      // The tab asks for cancelled rows too: they fill "Not on this strip".
      if (path === '/projects/p1/crew?include_cancelled=true')
        return {
          project_id: 'p1',
          rates_visible: true,
          strips: [
            { ...crewStrip([]), block_id: 'b0', strip_name: 'Prep', start_date: '2026-07-01', end_date: '2026-07-02' },
            crewStrip([assignment(), assignment({ id: 'a9', party_id: 'zoe', party_name: 'Zoe Neu', status: 'cancelled', clashes: [] })]),
          ],
        }
      if (path === '/projects/p1/calendar')
        return { project_id: 'p1', project_start: '2026-07-01', project_end: null, strips: [PREP, SHOOT], counts: {} }
      if (path === '/crew/roles') return { used: [], catalog: [], labor_items: [{ item_id: 'i-dop', name: 'DoP' }] }
      if (path.startsWith('/crew/availability')) return availability([person()])
      throw new Error(`unexpected GET ${path}`)
    })
  })

  it('every strip card has Add person, and the picker asks for that strip’s dates', async () => {
    render(<CrewTab project={project} canEdit onOpenStrip={() => {}} />)
    const cards = await screen.findAllByTestId('project-crew-strip')
    expect(cards).toHaveLength(2)
    expect(within(cards[0]).getByText('Prep')).toBeInTheDocument()
    const user = userEvent.setup()
    await user.click(within(cards[0]).getByTestId('crew-picker-search'))
    const rows = await within(cards[0]).findAllByTestId('crew-picker-row')
    expect(api.get).toHaveBeenCalledWith('/crew/availability?from=2026-07-01&to=2026-07-02&sort=free_first&limit=8')
    vi.mocked(api.post).mockResolvedValue({ assignments: [assignment({ id: 'n1', party_id: 'ben', block_id: 'b0' })], clashes: [] })
    fireEvent.mouseDown(rows[0])
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/blocks/b0/crew', { people: [{ party_id: 'ben' }] }))
    // The tab reloads the crew from the API after the add.
    await waitFor(() =>
      expect(vi.mocked(api.get).mock.calls.filter(([path]) => path === '/projects/p1/crew?include_cancelled=true')).toHaveLength(2),
    )
  })

  it('books a scheduled person from the tab with the confirmed-how note; a cancelled one is under the fold', async () => {
    vi.mocked(api.post).mockResolvedValue(assignment({ status: 'booked' }))
    render(<CrewTab project={project} canEdit onOpenStrip={() => {}} />)
    const cards = await screen.findAllByTestId('project-crew-strip')
    expect(within(cards[1]).getAllByTestId('strip-crew-row')).toHaveLength(1)
    expect(within(within(cards[1]).getByTestId('strip-crew-gone')).getByText('Zoe Neu')).toBeInTheDocument()
    fireEvent.change(within(cards[1]).getByTestId('strip-crew-note'), { target: { value: 'by phone' } })
    fireEvent.click(within(cards[1]).getByRole('button', { name: 'Mark booked' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/crew/a1/status', { status: 'booked', note: 'by phone' }))
  })

  it('is read-only without projects.edit and says why', async () => {
    render(<CrewTab project={project} canEdit={false} onOpenStrip={() => {}} />)
    const cards = await screen.findAllByTestId('project-crew-strip')
    expect(within(cards[1]).queryByTestId('crew-picker-search')).toBeNull()
    expect(within(cards[1]).getByTestId('strip-crew-read-only')).toHaveTextContent('needs the project edit permission')
  })
})

describe('crew links on the strip', () => {
  it('looks at the links again once someone is booked, so the chip stops saying "Not booked yet"', async () => {
    useCompanyStore.setState({ activeCompanyId: 'c-links' })
    // The API's side of the chip: it carries the booking status of the moment.
    let status: 'scheduled' | 'booked' = 'scheduled'
    routeGets([person()])
    const other = vi.mocked(api.get).getMockImplementation()!
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/projects/p1/crew-links') {
        return {
          chips: [{
            assignment_id: 'a1', status, has_link: true, asked_at: '2026-07-01T10:00:00Z', asked_via: 'email',
            answer: 'yes', answered_at: '2026-07-01T11:00:00Z', updates_on: true, told: null, told_at: null,
          }],
        }
      }
      return other(path)
    })
    vi.mocked(api.post).mockImplementation(async () => {
      status = 'booked'
      return assignment({ status: 'booked' })
    })
    function Booking() {
      const [now, setNow] = React.useState<'scheduled' | 'booked'>('scheduled')
      return (
        <StripCrew projectId="p1" strip={SHOOT} crew={crewStrip([assignment({ status: now, clashes: [] })])}
          canEdit canSeeRates currency="EUR" onChanged={() => setNow(status)} />
      )
    }
    render(<Booking />)
    expect(await screen.findByText('Not booked yet')).toBeInTheDocument()
    expect(screen.queryByText('Gets emails about this job')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'Mark booked' }))
    expect(await screen.findByText('Gets emails about this job')).toBeInTheDocument()
    expect(screen.getByTestId('crew-link-tell-booked')).toBeInTheDocument()
    expect(screen.getByTestId('crew-link-tell-all')).toHaveTextContent('Email who got the job')
  })
})
