import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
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
vi.mock('next/navigation', () => ({
  usePathname: () => '/projects/p1',
  useParams: () => ({ id: 'p1' }),
  useRouter: () => ({ push: vi.fn() }),
}))

import { api } from '@/lib/api'
import { DAY_TYPES } from '../projects-chrome'
import ProjectDetailPage from '../[id]/page'
import type { BlockChange, CalendarDay, CalendarStrip, ProjectCalendar } from '@/types'
import { datesBetween } from '@/lib/calendar-dates'
import { ALL_PERMISSIONS, makeProject, seedCompany } from './fixtures'

/**
 * The Days tab as a calendar (B2a), driven the way a person drives it: by
 * pointer events (drag across days, drag a strip, drag its edge) and by the
 * keyboard and buttons that do the same without dragging.
 *
 * Responses are in the API's own shapes. **The counts are the API's**: the
 * calendar fixture says `7 shoot` while its strips hold four shoot days, so
 * a screen that counted for itself would print 4 — the mutation this file
 * exists to catch.
 */

function day(date: string, type: string, overrides: Partial<CalendarDay> = {}, main = 'shoot'): CalendarDay {
  return {
    id: `day-${date}-${type}`,
    block_id: 'b-main',
    date,
    type,
    location: null,
    call_time: null,
    wrap_time: null,
    notes: null,
    effective_location: 'Kaprun',
    effective_call_time: null,
    effective_wrap_time: null,
    is_override: type !== main,
    has_own_data: false,
    updated_at: '2026-11-25T00:00:00Z',
    ...overrides,
  }
}

function strip(
  id: string,
  start: string,
  end: string,
  overrides: Partial<CalendarStrip> = {},
  types: Record<string, string> = {},
): CalendarStrip {
  const main = overrides.type ?? 'shoot'
  const days = datesBetween(start, end).map((date) => ({
    ...day(date, types[date] ?? main, {}, main),
    id: `${id}-${date}`,
    block_id: id,
  }))
  return {
    id,
    kind: 'strip',
    type: main,
    label: null,
    start_date: start,
    end_date: end,
    location: 'Kaprun',
    default_call_time: null,
    default_wrap_time: null,
    notes: null,
    position: null,
    is_active: true,
    days,
    counts: {},
    ...overrides,
  }
}

// Monday 2 March – Thursday 5 March 2026, a travel day at the start.
const MAIN = strip('b-main', '2026-03-02', '2026-03-05', { label: 'Main shoot', counts: { travel: 1, shoot: 3 } }, { '2026-03-02': 'travel' })

function calendar(strips: CalendarStrip[] = [MAIN], counts: Record<string, number> = { shoot: 7, prep: 1 }): ProjectCalendar {
  return { project_id: 'p1', project_start: '2026-03-02', project_end: '2026-03-13', strips, counts }
}

function change(next: Partial<BlockChange> = {}): BlockChange {
  return { applied: true, needs_confirm: false, detail: 'Done.', strip: MAIN, days_with_data: [], added: 0, removed: 0, changed: 0, counts: { shoot: 7, prep: 1 }, ...next }
}

let current: ProjectCalendar

function mockApi() {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/projects/p1') return makeProject() as never
    if (path === '/projects/p1/calendar') return current as never
    // B2c-1: the crew on the strips, in the API's own shape (none here).
    if (path === '/projects/p1/crew?include_cancelled=true') return { project_id: 'p1', rates_visible: true, strips: [] } as never
    if (path === '/crew/roles') return { used: [], catalog: [], labor_items: [] } as never
    return [] as never
  })
}

async function openDays() {
  render(<ProjectDetailPage />)
  fireEvent.click(await screen.findByRole('tab', { name: 'Calendar' }))
  await screen.findAllByTestId('calendar-strip')
}

const cell = (date: string) => document.querySelector(`[data-testid="calendar-day"][data-date="${date}"]`) as HTMLElement
const stripDay = (id: string, date: string) =>
  document.querySelector(`[data-strip-id="${id}"] [data-testid="strip-day"][data-date="${date}"]`) as HTMLElement
const bar = (id: string) => document.querySelector(`[data-testid="calendar-strip"][data-strip-id="${id}"]`) as HTMLElement

/** A drag the way the grid follows one: down on an element, moves over
 *  others (they bubble to `window`, where the grid listens), up. */
function drag(from: Element, ...over: Element[]) {
  fireEvent.pointerDown(from, { button: 0 })
  for (const element of over) fireEvent.pointerMove(element)
  fireEvent.pointerUp(over[over.length - 1] ?? from)
  // The click a browser fires after the drag: must not open anything.
  fireEvent.click(over[over.length - 1] ?? from)
}

beforeEach(() => {
  vi.clearAllMocks()
  seedCompany(ALL_PERMISSIONS)
  current = calendar()
  mockApi()
})

describe('the calendar', () => {
  it('prints the API’s counts, not the number of days it was sent', async () => {
    await openDays()
    expect(screen.getByTestId('day-counts').textContent).toBe('1 prep · 7 shoot')
  })

  it('opens on the month of the first strip and draws the strip across its days', async () => {
    await openDays()
    expect(screen.getByTestId('calendar-month').textContent).toBe('March 2026')
    const days = Array.from(bar('b-main').querySelectorAll('[data-testid="strip-day"]'))
    expect(days.map((element) => element.getAttribute('data-date'))).toEqual(['2026-03-02', '2026-03-03', '2026-03-04', '2026-03-05'])
    // The travel day is marked as an override and carries the plane.
    expect(stripDay('b-main', '2026-03-02').getAttribute('data-override')).toBe('true')
    expect(within(stripDay('b-main', '2026-03-02')).getByLabelText('Travel day')).toBeInTheDocument()
    expect(stripDay('b-main', '2026-03-03').getAttribute('data-override')).toBeNull()
  })

  it('wraps a strip across week rows like a multi-day event', async () => {
    // Thursday 12 – Tuesday 17 March: two week rows.
    current = calendar([strip('b-long', '2026-03-12', '2026-03-17', { label: 'Long' })])
    await openDays()
    expect(document.querySelectorAll('[data-strip-id="b-long"]')).toHaveLength(2)
  })

  it('stacks overlapping strips in lanes and shows "+N" for the ones that do not fit', async () => {
    current = calendar([
      MAIN,
      strip('b-2', '2026-03-04', '2026-03-04', { label: 'BTS' }),
      strip('b-3', '2026-03-04', '2026-03-06', { label: 'Second unit', type: 'prep' }),
      strip('b-4', '2026-03-04', '2026-03-04', { label: 'Recce', type: 'prep' }),
    ])
    await openDays()

    const lanes = ['b-main', 'b-2', 'b-3'].map((id) => bar(id).getAttribute('data-lane'))
    expect(new Set(lanes).size).toBe(3)
    expect(bar('b-4')).toBeNull()
    const more = within(cell('2026-03-04')).getByTestId('day-more')
    expect(more.textContent).toBe('+1')

    fireEvent.click(more)
    const list = await screen.findByTestId('day-strips')
    expect(within(list).getAllByRole('button').map((b) => b.textContent)).toEqual(
      expect.arrayContaining([expect.stringContaining('Recce')]),
    )
    fireEvent.click(within(list).getByText('Recce'))
    expect(within(await screen.findByTestId('strip-panel')).getAllByText('Recce').length).toBeGreaterThan(0)
  })

  it('lists only the booked days below the calendar, by month, and jumps there on click', async () => {
    current = calendar([
      MAIN,
      strip('b-may', '2026-05-11', '2026-05-12', { type: 'post', label: 'Grade' }),
      strip('b-bts', '2026-03-04', '2026-03-04', { label: 'BTS' }, { '2026-03-04': 'travel' }),
    ])
    await openDays()
    const booked = screen.getByTestId('booked-days')
    // Six dates, not the 92 of March–May: only days that are planned.
    const blocks = within(booked).getAllByTestId('booked-day')
    expect(blocks.map((block) => block.textContent)).toEqual(['02.03.', '03.03.', '04.03.', '05.03.', '11.05.', '12.05.'])
    expect(within(booked).getAllByTestId('booked-month').map((m) => m.getAttribute('data-month'))).toEqual(['2026-03', '2026-05'])
    // 4 March is shoot in one strip and travel in the other: both colours.
    expect(blocks[2].getAttribute('aria-label')).toContain('Shoot, Travel')

    fireEvent.click(blocks[4])
    expect(screen.getByTestId('calendar-month').textContent).toBe('May 2026')
    expect(bar('b-may')).not.toBeNull()
  })

  it('marks today and the project’s start and end', async () => {
    await openDays()
    expect(within(cell('2026-03-02')).getByTestId('project-start-mark')).toBeInTheDocument()
    expect(within(cell('2026-03-13')).getByTestId('project-end-mark')).toBeInTheDocument()
  })
})

describe('always six weeks (UI-1)', () => {
  const weekStarts = () =>
    screen.getAllByTestId('calendar-week').map((row) => row.querySelector('[data-testid="calendar-day"]')!.getAttribute('data-date'))

  it('draws six week rows in every month, stepping through the project', async () => {
    await openDays()
    for (let step = 0; step < 14; step += 1) {
      expect(screen.getAllByTestId('calendar-week')).toHaveLength(6)
      expect(screen.getAllByTestId('calendar-day')).toHaveLength(42)
      fireEvent.click(screen.getByRole('button', { name: 'Next month' }))
    }
  })

  it('March 2027 opens on the week of 22–28 February, and draws a strip that falls in it', async () => {
    // A strip in the filler week before March: drawn like any other day.
    current = calendar([strip('b-feb', '2027-02-23', '2027-02-25', { label: 'Recce' }), strip('b-mar', '2027-03-08', '2027-03-09')])
    await openDays()
    expect(screen.getByTestId('calendar-month').textContent).toBe('February 2027')
    fireEvent.click(screen.getByRole('button', { name: 'Next month' }))
    expect(screen.getByTestId('calendar-month').textContent).toBe('March 2027')
    expect(weekStarts()).toEqual(['2027-02-22', '2027-03-01', '2027-03-08', '2027-03-15', '2027-03-22', '2027-03-29'])
    const days = Array.from(bar('b-feb').querySelectorAll('[data-testid="strip-day"]')).map((el) => el.getAttribute('data-date'))
    expect(days).toEqual(['2027-02-23', '2027-02-24', '2027-02-25'])
  })

  it('February 2027 has a week before and a week after', async () => {
    current = calendar([strip('b-feb', '2027-02-10', '2027-02-11')])
    await openDays()
    expect(weekStarts()).toEqual(['2027-01-25', '2027-02-01', '2027-02-08', '2027-02-15', '2027-02-22', '2027-03-01'])
  })

  it('the data the grid draws is the whole project, so the filler weeks are never empty by accident', async () => {
    // The calendar is one request for every strip of the project, with no
    // date range at all — so it covers the grid's range (and more) by
    // construction. Asserted on what was asked for.
    current = calendar([strip('b-mar', '2027-03-08', '2027-03-09')])
    await openDays()
    const calendarCalls = vi.mocked(api.get).mock.calls.map(([path]) => String(path)).filter((path) => path.includes('/calendar'))
    expect(calendarCalls.length).toBeGreaterThan(0)
    expect(new Set(calendarCalls)).toEqual(new Set(['/projects/p1/calendar']))
  })

  it('puts Booked days directly under the calendar, in the calendar’s own column', async () => {
    await openDays()
    const column = screen.getByTestId('calendar-column')
    const booked = screen.getByTestId('booked-days')
    expect(column).toContainElement(screen.getByTestId('month-grid'))
    expect(column).toContainElement(booked)
    // Right after the grid, not after the side panel's row.
    expect(booked.parentElement!.previousElementSibling).toBe(screen.getByTestId('month-grid'))
    // Open the side panel: it sits beside the column, and Booked days stays
    // inside the column — so it is never wider than the calendar.
    fireEvent.click(bar('b-main'))
    const panel = await screen.findByTestId('strip-panel')
    expect(column).not.toContainElement(panel)
    expect(column).toContainElement(screen.getByTestId('booked-days'))
    // It fits inside its box: at most the column's width, months and days
    // wrapping rather than running past it.
    expect(booked.className).toContain('max-w-full')
    expect(booked.className).toContain('overflow-x-auto')
    for (const days of within(booked).getAllByTestId('booked-month-days')) expect(days.className).toContain('flex-wrap')
  })
})

describe('creating a strip', () => {
  it('by dragging across empty days, then Create', async () => {
    vi.mocked(api.post).mockResolvedValue(
      change({ strip: strip('b-new', '2026-03-10', '2026-03-12', { label: 'BTS shoot' }), counts: { shoot: 10, prep: 1 }, detail: '3 days added.' }) as never,
    )
    await openDays()

    drag(cell('2026-03-10'), cell('2026-03-11'), cell('2026-03-12'))
    const form = await screen.findByTestId('create-strip-form')
    expect((within(form).getByLabelText('New strip from') as HTMLInputElement).value).toBe('2026-03-10')
    expect((within(form).getByLabelText('New strip to') as HTMLInputElement).value).toBe('2026-03-12')

    fireEvent.change(within(form).getByLabelText('New strip label'), { target: { value: 'BTS shoot' } })
    fireEvent.click(within(form).getByLabelText('Weekends off'))
    fireEvent.click(within(form).getByText('Create'))

    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(vi.mocked(api.post).mock.calls[0]).toEqual([
      '/projects/p1/blocks',
      { type: 'shoot', label: 'BTS shoot', location: null, start_date: '2026-03-10', end_date: '2026-03-12', weekends: 'off' },
    ])
    // The header follows the API's answer, and the new strip is drawn and open.
    await waitFor(() => expect(screen.getByTestId('day-counts').textContent).toBe('1 prep · 10 shoot'))
    expect(bar('b-new')).not.toBeNull()
    expect(screen.getByTestId('strip-panel')).toBeInTheDocument()
  })

  it('by clicking a day and shift-clicking another', async () => {
    await openDays()
    fireEvent.click(cell('2026-03-16'))
    fireEvent.click(cell('2026-03-19'), { shiftKey: true })
    const form = await screen.findByTestId('create-strip-form')
    expect((within(form).getByLabelText('New strip from') as HTMLInputElement).value).toBe('2026-03-16')
    expect((within(form).getByLabelText('New strip to') as HTMLInputElement).value).toBe('2026-03-19')
  })

  it('the last day follows the first, so its picker opens on the right day', async () => {
    await openDays()
    fireEvent.click(screen.getByText('Add strip'))
    const form = await screen.findByTestId('create-strip-form')
    const from = within(form).getByLabelText('New strip from') as HTMLInputElement
    const to = within(form).getByLabelText('New strip to') as HTMLInputElement
    fireEvent.change(from, { target: { value: '2027-02-22' } })
    expect(to.value).toBe('2027-02-22')
    expect(to.min).toBe('2027-02-22')
    fireEvent.change(to, { target: { value: '2027-02-28' } })
    // A later first day pulls the last day along only when it would be before it.
    fireEvent.change(from, { target: { value: '2027-02-24' } })
    expect(to.value).toBe('2027-02-28')
    fireEvent.change(from, { target: { value: '2027-03-02' } })
    expect(to.value).toBe('2027-03-02')
  })

  it('from the keyboard with the Add strip button and date fields', async () => {
    await openDays()
    fireEvent.click(screen.getByText('Add strip'))
    const form = await screen.findByTestId('create-strip-form')
    expect(within(form).getByText('Pick the first day.')).toBeInTheDocument()
    expect(within(form).getByText('Create')).toBeDisabled()
    fireEvent.change(within(form).getByLabelText('New strip from'), { target: { value: '2026-03-20' } })
    fireEvent.change(within(form).getByLabelText('New strip to'), { target: { value: '2026-03-20' } })
    expect(within(form).getByText('Create')).not.toBeDisabled()
  })
})

describe('the strip panel', () => {
  it('opens by click and by Enter, and Escape closes it', async () => {
    await openDays()
    fireEvent.click(bar('b-main'))
    expect(await screen.findByTestId('strip-panel')).toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByTestId('strip-panel')).toBeNull())

    bar('b-main').focus()
    fireEvent.keyDown(bar('b-main'), { key: 'Enter' })
    expect(await screen.findByTestId('strip-panel')).toBeInTheDocument()
  })

  it('one Day type dropdown: sets exactly the selected day, and the counts follow the API', async () => {
    const after = strip('b-main', '2026-03-02', '2026-03-05', { label: 'Main shoot', counts: { travel: 2, shoot: 2 } }, { '2026-03-02': 'travel', '2026-03-04': 'travel' })
    vi.mocked(api.put).mockResolvedValue(change({ strip: after, counts: { shoot: 6, travel: 2, prep: 1 } }) as never)
    await openDays()
    fireEvent.click(bar('b-main'))
    const panel = await screen.findByTestId('strip-panel')

    // Nothing selected: the control is off and says why (rule 17c).
    expect(within(panel).getByRole('button', { name: 'Apply' })).toBeDisabled()
    expect(within(panel).getByTestId('selection-hint')).toHaveTextContent('Select one or more days above to change their type.')

    fireEvent.click(within(panel).getByLabelText('4 March 2026, Shoot'))
    const dayType = within(panel).getByLabelText('Day type') as HTMLSelectElement
    expect(dayType.value).toBe('shoot')
    const options = Array.from(dayType.options).filter((option) => option.value).map((option) => option.value)
    // The options are the existing day types, nothing else.
    expect(options).toEqual(DAY_TYPES)
    fireEvent.change(dayType, { target: { value: 'travel' } })
    fireEvent.click(within(panel).getByRole('button', { name: 'Apply' }))

    await waitFor(() => expect(api.put).toHaveBeenCalled())
    // Exactly the one selected day: the 2nd, 3rd and 5th are not sent.
    expect(vi.mocked(api.put).mock.calls[0]).toEqual(['/projects/p1/blocks/b-main/days', { days: [{ date: '2026-03-04', type: 'travel' }] }])
    await waitFor(() => expect(screen.getByTestId('day-counts').textContent).toBe('1 prep · 6 shoot · 2 travel'))
    expect(within(panel).getByTestId('strip-counts').textContent).toBe('2 shoot · 2 travel')
    expect(stripDay('b-main', '2026-03-04').getAttribute('data-type')).toBe('travel')
    expect(stripDay('b-main', '2026-03-03').getAttribute('data-type')).toBe('shoot')
  })

  it('a mixed selection asks for a type; the strip’s own type takes the days back to it', async () => {
    vi.mocked(api.put).mockResolvedValue(change() as never)
    await openDays()
    fireEvent.click(bar('b-main'))
    const panel = await screen.findByTestId('strip-panel')
    fireEvent.click(within(panel).getByLabelText('3 March 2026, Shoot'))
    fireEvent.click(within(panel).getByLabelText('5 March 2026, Shoot'), { shiftKey: true })
    fireEvent.click(within(panel).getByLabelText('2 March 2026, Travel'), { ctrlKey: true })

    const dayType = within(panel).getByLabelText('Day type') as HTMLSelectElement
    expect(dayType.value).toBe('')
    expect(within(panel).getByRole('button', { name: 'Apply' })).toBeDisabled()
    expect(within(panel).getByTestId('day-type-hint')).toHaveTextContent('The selected days have different types.')

    fireEvent.change(dayType, { target: { value: 'shoot' } })
    fireEvent.click(within(panel).getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(api.put).toHaveBeenCalled())
    expect(vi.mocked(api.put).mock.calls[0][1]).toEqual({
      days: ['2026-03-02', '2026-03-03', '2026-03-04', '2026-03-05'].map((date) => ({ date, type: null })),
    })
  })

  it('no other day-type buttons are left: no Mark as, no Back to, no Set selected, no first/last day = travel', async () => {
    await openDays()
    fireEvent.click(bar('b-main'))
    const panel = await screen.findByTestId('strip-panel')
    fireEvent.click(within(panel).getByLabelText('3 March 2026, Shoot'))
    for (const gone of ['Mark as travel', 'Mark as off', 'Back to shoot', 'Set selected', 'First day = travel', 'Last day = travel']) {
      expect(within(panel).queryByRole('button', { name: gone }), gone).toBeNull()
    }
    expect(within(panel).queryByLabelText('Override type')).toBeNull()
    expect(within(within(panel).getByTestId('day-type-control')).getAllByRole('button').map((b) => b.textContent)).toEqual(['Apply'])
  })

  it('resizes through its fields, and no longer offers Move/Duplicate to start on (drag covers it)', async () => {
    vi.mocked(api.post).mockResolvedValue(change() as never)
    await openDays()
    fireEvent.click(bar('b-main'))
    const panel = await screen.findByTestId('strip-panel')

    expect(within(panel).queryByLabelText('Move to start on')).toBeNull()
    expect(within(panel).queryByLabelText('Duplicate to start on')).toBeNull()
    expect(within(panel).queryByRole('button', { name: 'Duplicate' })).toBeNull()

    const end = within(panel).getByLabelText('Strip end')
    fireEvent.change(end, { target: { value: '2026-03-06' } })
    fireEvent.blur(end)
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/projects/p1/blocks/b-main/resize', { start_date: '2026-03-02', end_date: '2026-03-06', confirm: false }),
    )
  })

  it('Remove strip is the last thing in the panel, below the stop and everything else', async () => {
    await openDays()
    fireEvent.click(bar('b-main'))
    const panel = await screen.findByTestId('strip-panel')
    const remove = within(panel).getByRole('button', { name: 'Remove strip' })
    // Nothing that is a control follows it inside the panel.
    const following = Array.from(panel.querySelectorAll('button, input, select, textarea, a')).filter(
      (el) => remove.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING,
    )
    expect(following).toEqual([])
  })

  describe('multi-stop projects', () => {
    const STOPS = ['s1', 's2'].map((id, index) => ({
      id,
      project_id: 'p1',
      name: `Stop ${index + 1}`,
      position: index + 1,
      status: 'planning',
      client_party_id: null,
      client_name: null,
      notes: null,
      is_active: true,
      start_date: null,
      end_date: null,
      counts: { strips: 0, budgets: 0, quotes: 0, invoices: 0, call_sheets: 0 },
      created_at: '2026-12-10T00:00:00Z',
      updated_at: '2026-12-10T00:00:00Z',
    }))

    function withStops(strip: CalendarStrip) {
      current = calendar([strip])
      const base = vi.mocked(api.get).getMockImplementation()!
      vi.mocked(api.get).mockImplementation(async (path: string) => {
        if (path === '/projects/p1/stops/figures') return { currency: 'EUR', stops: [] } as never
        if (path.startsWith('/projects/p1/stops?') || path === '/projects/p1/stops')
          return { stops: STOPS, stop_label: null, stop_label_plural: null, project_level: { strips: 1, budgets: 0, quotes: 0, invoices: 0, call_sheets: 0 } } as never
        return base(path)
      })
    }

    it('a strip made under All stops can be moved into a stop, with a preview first', async () => {
      withStops({ ...MAIN, stop_id: null } as CalendarStrip)
      vi.mocked(api.post).mockResolvedValue({ moved: false, to_stop_id: 's2', to_stop_name: 'Stop 2', items: [{ kind: 'strip', id: 'b-main', label: 'Main', from_stop_id: null, to_stop_id: 's2', finalized: false, follows: false, unchanged: false }], notes: [], changed: 1 } as never)
      await openDays()
      fireEvent.click(bar('b-main'))
      const panel = await screen.findByTestId('strip-panel')
      const row = await within(panel).findByTestId('strip-stop')
      expect(within(row).getByTestId('stop-name')).toHaveTextContent('Project level')
      fireEvent.click(within(row).getByTestId('stop-move-open'))
      const select = await screen.findByLabelText('Move to')
      fireEvent.change(select, { target: { value: 's2' } })
      await waitFor(() =>
        expect(api.post).toHaveBeenCalledWith('/projects/p1/stops/move', { kind: 'strip', ids: ['b-main'], to_stop_id: 's2', confirm: false }),
      )
      fireEvent.click(await screen.findByRole('button', { name: 'Move' }))
      await waitFor(() =>
        expect(api.post).toHaveBeenCalledWith('/projects/p1/stops/move', { kind: 'strip', ids: ['b-main'], to_stop_id: 's2', confirm: true }),
      )
    })

    it('a strip that is already in a stop can move to another stop or back to project level', async () => {
      withStops({ ...MAIN, stop_id: 's1' } as CalendarStrip)
      await openDays()
      fireEvent.click(bar('b-main'))
      const panel = await screen.findByTestId('strip-panel')
      const row = await within(panel).findByTestId('strip-stop')
      expect(within(row).getByTestId('stop-name')).toHaveTextContent('Stop 1')
      fireEvent.click(within(row).getByTestId('stop-move-open'))
      const select = (await screen.findByLabelText('Move to')) as HTMLSelectElement
      const options = Array.from(select.options).map((o) => o.textContent)
      expect(options).toContain('Stop 2')
      expect(options).not.toContain('Stop 1')
      expect(options).toContain('Project level')
    })
  })

  it('shows the strip’s old location text read-only, and a day’s location is a pick, not text (L1)', async () => {
    vi.mocked(api.patch).mockResolvedValue({} as never)
    await openDays()
    fireEvent.click(bar('b-main'))
    const panel = await screen.findByTestId('strip-panel')
    // The B2a free text stays, shown as "Old text" with the manual conversion.
    expect(within(panel).getByTestId('strip-location-old-text')).toHaveTextContent('Old text: Kaprun')
    expect(within(panel).getByTestId('strip-location-from-text')).toHaveTextContent('Create location from this text')
    fireEvent.click(within(panel).getByLabelText('3 March 2026, Shoot'))
    const details = within(screen.getByTestId('day-details'))
    // No free-text field any more: the day picks a location record.
    expect(details.queryByLabelText('Location 2026-03-03')).toBeNull()
    expect(details.getByLabelText('Different location for 2026-03-03')).toBeInTheDocument()
    expect(api.patch).not.toHaveBeenCalled()
  })
})

describe('dragging strips', () => {
  it('drags the body to move the strip by the days the pointer travelled', async () => {
    vi.mocked(api.post).mockResolvedValue(change() as never)
    await openDays()

    // Grab the strip on the 3rd, let go over the 10th: one week later.
    drag(stripDay('b-main', '2026-03-03'), cell('2026-03-05'), cell('2026-03-10'))

    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(vi.mocked(api.post).mock.calls[0]).toEqual(['/projects/p1/blocks/b-main/move', { start_date: '2026-03-09' }])
    // The click that follows the drop did not open the panel.
    expect(screen.queryByTestId('strip-panel')).toBeNull()
  })

  it('drags the right edge to resize, and asks first when days with details would go', async () => {
    vi.mocked(api.post)
      .mockResolvedValueOnce(
        change({
          applied: false,
          needs_confirm: true,
          detail: '1 day that would be taken out has notes, a location or times of its own: 5 March 2026. Confirm to take it out anyway.',
          days_with_data: [day('2026-03-05', 'shoot', { notes: 'Drone permit', has_own_data: true })],
        }) as never,
      )
      .mockResolvedValueOnce(change({ removed: 1 }) as never)
    await openDays()

    const handle = within(bar('b-main')).getByTestId('strip-handle-end')
    drag(handle, cell('2026-03-04'))

    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(1))
    expect(vi.mocked(api.post).mock.calls[0]).toEqual([
      '/projects/p1/blocks/b-main/resize',
      { start_date: '2026-03-02', end_date: '2026-03-04', confirm: false },
    ])
    const dialog = await screen.findByRole('dialog')
    expect(dialog.textContent).toContain('5 March 2026')

    fireEvent.click(within(dialog).getByText('Take them out'))
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(2))
    expect(vi.mocked(api.post).mock.calls[1][1]).toEqual({ start_date: '2026-03-02', end_date: '2026-03-04', confirm: true })
  })

  it('drags the left edge to make the strip start earlier', async () => {
    vi.mocked(api.post).mockResolvedValue(change() as never)
    await openDays()
    drag(within(bar('b-main')).getByTestId('strip-handle-start'), cell('2026-02-27'))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(vi.mocked(api.post).mock.calls[0][1]).toEqual({ start_date: '2026-02-27', end_date: '2026-03-05', confirm: false })
  })
})

describe('read-only mode', () => {
  it('without projects.edit: nothing to drag or press, and a sentence says why', async () => {
    seedCompany(['projects.view'])
    await openDays()
    expect(screen.queryByText('Add strip')).toBeNull()
    expect(screen.getByTestId('calendar-read-only').textContent).toContain('project edit permission')
    expect(screen.getByTestId('projects-read-only')).toBeInTheDocument()
    expect(screen.queryByTestId('strip-handle-end')).toBeNull()

    // A drag does nothing.
    drag(stripDay('b-main', '2026-03-03'), cell('2026-03-10'))
    drag(cell('2026-03-16'), cell('2026-03-18'))
    expect(api.post).not.toHaveBeenCalled()
    expect(screen.queryByTestId('create-strip-form')).toBeNull()

    // The panel opens, but shows values instead of fields and no buttons.
    fireEvent.click(bar('b-main'))
    const panel = await screen.findByTestId('strip-panel')
    expect(within(panel).queryByLabelText('Strip label')).toBeNull()
    expect(within(panel).queryByText('Mark as travel')).toBeNull()
    expect(within(panel).queryByText('Remove strip')).toBeNull()
  })

  it('a staff member sees the Budgets tab explain why it is closed', async () => {
    seedCompany(['projects.view'])
    render(<ProjectDetailPage />)
    fireEvent.click(await screen.findByRole('tab', { name: 'Budgets' }))
    expect(screen.getByTestId('budgets-no-access').textContent).toContain('cost rates and margins')
    expect(vi.mocked(api.get).mock.calls.some((call) => String(call[0]).includes('/budgets'))).toBe(false)
  })
})

describe('editing one day', () => {
  it('clicking a day inside a strip opens the panel on that day', async () => {
    await openDays()
    fireEvent.click(stripDay('b-main', '2026-03-04'))
    const details = await screen.findByTestId('day-details')
    expect(details.textContent).toContain('4 March 2026')
    expect((within(details).getByLabelText('Type 2026-03-04') as HTMLSelectElement).value).toBe('shoot')
    expect(within(details).getByLabelText('Start time 2026-03-04')).toBeInTheDocument()
    expect(within(details).getByLabelText('End time 2026-03-04')).toBeInTheDocument()
  })

  it('changes any day’s type there, and back to the strip’s main type', async () => {
    vi.mocked(api.put).mockResolvedValue(change() as never)
    await openDays()
    fireEvent.click(stripDay('b-main', '2026-03-04'))
    const details = await screen.findByTestId('day-details')
    fireEvent.change(within(details).getByLabelText('Type 2026-03-04'), { target: { value: 'office' } })
    await waitFor(() => expect(api.put).toHaveBeenCalledTimes(1))
    expect(vi.mocked(api.put).mock.calls[0]).toEqual(['/projects/p1/blocks/b-main/days', { days: [{ date: '2026-03-04', type: 'office' }] }])

    // The travel day back to shoot (the main type) is sent as null.
    fireEvent.click(stripDay('b-main', '2026-03-02'))
    const travel = await screen.findByTestId('day-details')
    fireEvent.change(within(travel).getByLabelText('Type 2026-03-02'), { target: { value: 'shoot' } })
    await waitFor(() => expect(api.put).toHaveBeenCalledTimes(2))
    expect(vi.mocked(api.put).mock.calls[1][1]).toEqual({ days: [{ date: '2026-03-02', type: null }] })
  })

  it('sets a start and end time on a travel day like on any other', async () => {
    vi.mocked(api.patch).mockResolvedValue({} as never)
    await openDays()
    fireEvent.click(stripDay('b-main', '2026-03-02'))
    const details = await screen.findByTestId('day-details')
    const start = within(details).getByLabelText('Start time 2026-03-02')
    fireEvent.change(start, { target: { value: '06:15' } })
    fireEvent.blur(start)
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/projects/p1/days/b-main-2026-03-02', { call_time: '06:15' }))
    const end = within(details).getByLabelText('End time 2026-03-02')
    fireEvent.change(end, { target: { value: '21:00' } })
    fireEvent.blur(end)
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/projects/p1/days/b-main-2026-03-02', { wrap_time: '21:00' }))
  })

  it('E-fixes: an empty time shows the strip’s, “from the strip”; an own one is “own” and Reset removes it', async () => {
    vi.mocked(api.patch).mockResolvedValue({} as never)
    const timed = strip('b-main', '2026-03-02', '2026-03-05', { label: 'Main shoot', default_call_time: '07:00:00', counts: { shoot: 4 } })
    timed.days[1] = { ...timed.days[1], call_time: '06:00:00', effective_call_time: '06:00:00' }
    current = calendar([timed])
    await openDays()
    fireEvent.click(stripDay('b-main', '2026-03-02'))
    let details = await screen.findByTestId('day-details')
    expect(within(details).getByLabelText('Start time 2026-03-02')).toHaveValue('07:00')
    expect(within(details).getByTestId('day-call-source')).toHaveTextContent('from the strip')
    expect(within(details).getByTestId('day-wrap-source')).toHaveTextContent('not set')
    fireEvent.click(stripDay('b-main', '2026-03-03'))
    details = await screen.findByTestId('day-details')
    expect(within(details).getByLabelText('Start time 2026-03-03')).toHaveValue('06:00')
    expect(within(details).getByTestId('day-call-source')).toHaveTextContent('own')
    fireEvent.click(within(details).getByTestId('day-call-reset'))
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/projects/p1/days/b-main-2026-03-03', { call_time: null }))
  })

  it('saves a typed time once, when the field is left, and not while it is being typed', async () => {
    vi.mocked(api.patch).mockResolvedValue({} as never)
    await openDays()
    fireEvent.click(stripDay('b-main', '2026-03-03'))
    const details = await screen.findByTestId('day-details')
    const end = within(details).getByLabelText('End time 2026-03-03')
    end.focus()
    fireEvent.change(end, { target: { value: '1930' } })
    // Longer than the pause-save this replaced (800 ms), which took the focus away.
    await new Promise((resolve) => setTimeout(resolve, 1000))
    expect(api.patch).not.toHaveBeenCalled()
    expect(end).toHaveFocus()
    fireEvent.blur(end)
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/projects/p1/days/b-main-2026-03-03', { wrap_time: '19:30' }))
    expect(api.patch).toHaveBeenCalledTimes(1)
  })

  it('a day added on its own (outside any strip) is edited and removed from its panel', async () => {
    const loose: CalendarStrip = {
      ...strip('d-loose', '2026-03-20', '2026-03-20', { kind: 'day', type: 'office', label: null, location: null }),
    }
    loose.days = [{ ...loose.days[0], id: 'd-loose', block_id: null, is_override: false }]
    current = calendar([MAIN, loose])
    vi.mocked(api.patch).mockResolvedValue({} as never)
    vi.mocked(api.post).mockResolvedValue({} as never)
    await openDays()
    fireEvent.click(stripDay('d-loose', '2026-03-20'))
    const details = await screen.findByTestId('day-details')
    fireEvent.change(within(details).getByLabelText('Type 2026-03-20'), { target: { value: 'prep' } })
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/projects/p1/days/d-loose', { type: 'prep' }))
    fireEvent.click(screen.getByText('Remove this day'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/days/d-loose/remove'))
  })

  it('there is no List view any more', async () => {
    await openDays()
    expect(screen.queryByText('List')).toBeNull()
    expect(screen.queryByTestId('day-list')).toBeNull()
  })
})

/**
 * UI-3 part 5 (D202): a reload, or a pasted link, lands on the same place.
 * Each test renders the page with the query string a reload would carry
 * and asserts what is on screen — not what the hook returned.
 */
describe('the address holds the place', () => {
  const tabSelected = (name: string) => screen.getByRole('tab', { name }).getAttribute('aria-selected')

  it('the tab is called Calendar, and an old ?tab=days link still opens it', async () => {
    window.history.replaceState(null, '', '/projects/p1?tab=days')
    render(<ProjectDetailPage />)
    await screen.findAllByTestId('calendar-strip')
    expect(tabSelected('Calendar')).toBe('true')
    expect(screen.queryByRole('tab', { name: 'Days' })).toBeNull()
  })

  it('?tab=calendar&strip=… reopens the strip panel, on the strip’s month', async () => {
    window.history.replaceState(null, '', '/projects/p1?tab=calendar&strip=b-main')
    render(<ProjectDetailPage />)
    const panel = await screen.findByTestId('strip-panel')
    expect(within(panel).getByText('Main shoot')).toBeInTheDocument()
    expect(screen.getByTestId('calendar-month').textContent).toBe('March 2026')
  })

  it('?month=… reopens that month', async () => {
    window.history.replaceState(null, '', '/projects/p1?tab=calendar&month=2026-04')
    render(<ProjectDetailPage />)
    await waitFor(() => expect(screen.getByTestId('calendar-month').textContent).toBe('April 2026'))
  })

  it('a tab click and opening a strip push a history entry; stepping months replaces it', async () => {
    render(<ProjectDetailPage />)
    const start = window.history.length
    fireEvent.click(await screen.findByRole('tab', { name: 'Calendar' }))
    await screen.findAllByTestId('calendar-strip')
    expect(window.location.search).toBe('?tab=calendar')
    expect(window.history.length).toBe(start + 1)

    fireEvent.click(bar('b-main'))
    await screen.findByTestId('strip-panel')
    expect(new URLSearchParams(window.location.search).get('strip')).toBe('b-main')
    expect(window.history.length).toBe(start + 2)

    fireEvent.click(screen.getByRole('button', { name: 'Next month' }))
    expect(screen.getByTestId('calendar-month').textContent).toBe('April 2026')
    expect(new URLSearchParams(window.location.search).get('month')).toBe('2026-04')
    expect(window.history.length).toBe(start + 2)
  })

  it('Back closes the strip again (the browser’s popstate is followed)', async () => {
    render(<ProjectDetailPage />)
    fireEvent.click(await screen.findByRole('tab', { name: 'Calendar' }))
    await screen.findAllByTestId('calendar-strip')
    fireEvent.click(bar('b-main'))
    await screen.findByTestId('strip-panel')

    window.history.back()
    await waitFor(() => expect(screen.queryByTestId('strip-panel')).toBeNull())
    expect(tabSelected('Calendar')).toBe('true')
  })
})
