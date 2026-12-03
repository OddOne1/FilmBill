import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), upload: vi.fn(), download: vi.fn() },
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

import { api } from '@/lib/api'
import { CrewAvailabilityView } from '../crew-availability'
import type { CrewAvailability, CrewAvailabilityDay, CrewAvailabilityPerson } from '@/types'

/**
 * UI-3 part 6 (D204): the crew planner reads like the calendar. Everything
 * on screen comes from a `/crew/availability` answer in the API's own shape
 * (day type and role per booking, from the API); the tests read the cells,
 * their hover text and the popup a click opens.
 */

type Entry = CrewAvailabilityDay['entries'][number]

function booking(overrides: Partial<Entry>): Entry {
  return {
    kind: 'assignment',
    status: 'booked',
    assignment_id: 'a1',
    project_id: 'p-1000',
    project_name: '1000m',
    block_id: 'b-main',
    strip_name: 'Main shoot',
    unavailability_id: null,
    reason: null,
    day_type: 'shoot',
    role_name: 'DoP',
    ...overrides,
  }
}

function day(date: string, entries: Entry[]): CrewAvailabilityDay {
  const state = entries.length === 0 ? 'free' : entries.some((e) => e.kind === 'unavailable') ? 'unavailable' : entries.some((e) => e.status === 'booked') ? 'booked' : 'scheduled'
  return { date, state, clash: entries.length > 1, entries }
}

function person(overrides: Partial<CrewAvailabilityPerson>): CrewAvailabilityPerson {
  return { party_id: 'anna', name: 'Anna Huber', roles: ['DoP'], rate: '650.00', days: [], free_days: 0, is_team_member: false, ...overrides }
}

const ANNA = person({
  roles: ['DoP', 'Gaffer', 'Focus puller', 'Grip'],
  days: [
    day('2026-12-03', [booking({})]),
    day('2026-12-04', [booking({ status: 'scheduled', day_type: 'travel', assignment_id: 'a2' })]),
    day('2026-12-05', [
      booking({ assignment_id: 'a3' }),
      booking({ assignment_id: 'a4', status: 'scheduled', day_type: 'prep', project_id: 'p-doku', project_name: 'Doku Herbst', block_id: 'b-dreh', strip_name: 'Dreh', role_name: 'Gaffer' }),
    ]),
  ],
})
const BEN = person({
  party_id: 'ben',
  name: 'Ben Ohr',
  roles: ['Sound'],
  rate: '480.00',
  days: [
    day('2026-12-03', [{ ...booking({}), kind: 'unavailable', status: null, project_id: null, project_name: null, block_id: null, strip_name: null, day_type: null, role_name: null, unavailability_id: 'u1', reason: 'Vacation' }]),
    day('2026-12-04', []),
    day('2026-12-05', []),
  ],
})

function answer(people: CrewAvailabilityPerson[]): CrewAvailability {
  return { range_start: '2026-12-03', range_end: '2026-12-05', rates_visible: true, people, total: people.length, days_in_range: 3 }
}

function serve(people: CrewAvailabilityPerson[]) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path.startsWith('/crew/availability')) return answer(people) as never
    if (path.startsWith('/projects')) return { projects: [], total: 0, limit: 200, offset: 0 } as never
    throw new Error(`unexpected GET ${path}`)
  })
}

async function renderPlanner(people = [ANNA, BEN]) {
  serve(people)
  render(<CrewAvailabilityView laborItems={[{ item_id: 'i-dop', name: 'DoP' }]} canSeeRates currency="EUR" />)
  return screen.findAllByTestId('crew-availability-row')
}

const cellsOf = (row: HTMLElement) => within(row).getAllByTestId('crew-availability-cell')
const partsOf = (cell: HTMLElement) => within(cell).queryAllByTestId('crew-cell-part')

beforeEach(() => {
  vi.clearAllMocks()
})

describe('colours follow the calendar', () => {
  it('a booked day has its own day type’s colour, solid; a scheduled one is hatched; unavailable is grey with a mark; free is empty', async () => {
    const [anna, ben] = await renderPlanner()
    const [booked, scheduled] = cellsOf(anna)
    const [bookedPart] = partsOf(booked)
    expect([bookedPart.dataset.type, bookedPart.dataset.status]).toEqual(['shoot', 'booked'])
    expect(bookedPart.className).toContain('bg-accent')
    expect(bookedPart.className).not.toContain('repeating-linear-gradient')

    // The travel day inside the strip is travel-coloured, and hatched.
    const [scheduledPart] = partsOf(scheduled)
    expect([scheduledPart.dataset.type, scheduledPart.dataset.status]).toEqual(['travel', 'scheduled'])
    expect(scheduledPart.className).toContain('bg-amber-500')
    expect(scheduledPart.className).toContain('repeating-linear-gradient')

    const [unavailable, free] = cellsOf(ben)
    expect(partsOf(unavailable)[0].dataset.status).toBe('unavailable')
    expect(partsOf(unavailable)[0].className).toContain('bg-text-tertiary')
    expect(unavailable).toHaveTextContent('×')
    expect(partsOf(free)).toEqual([])
  })

  it('two bookings on a day split the cell into two coloured parts with a count', async () => {
    const [anna] = await renderPlanner()
    const busy = cellsOf(anna)[2]
    expect(partsOf(busy).map((part) => [part.dataset.type, part.dataset.status])).toEqual([
      ['shoot', 'booked'],
      ['prep', 'scheduled'],
    ])
    expect(within(busy).getByTestId('crew-cell-count')).toHaveTextContent('2')
    expect(within(cellsOf(anna)[0]).queryByTestId('crew-cell-count')).toBeNull()
  })
})

describe('hover and click', () => {
  it('hover reads one line per booking: project · day type · role · status', async () => {
    const [anna, ben] = await renderPlanner()
    expect(cellsOf(anna)[0]).toHaveAttribute('title', '1000m · Shoot · DoP · booked')
    expect(cellsOf(anna)[2]).toHaveAttribute('title', '1000m · Shoot · DoP · booked\nDoku Herbst · Prep · Gaffer · scheduled')
    expect(cellsOf(ben)[0]).toHaveAttribute('title', 'Not available · Vacation')
    expect(cellsOf(ben)[1]).toHaveAttribute('title', 'free')
  })

  it('a click lists every booking of THAT day, with the way to its strip, and nothing from other days', async () => {
    const [anna] = await renderPlanner()
    fireEvent.click(cellsOf(anna)[2])
    const popup = screen.getByTestId('crew-day-popup')
    expect(popup).toHaveAccessibleName('Anna Huber, 5 December 2026')
    const entries = within(popup).getAllByTestId('crew-popup-entry')
    expect(entries.map((entry) => entry.textContent)).toEqual([
      expect.stringContaining('1000m · Main shoot'),
      expect.stringContaining('Doku Herbst · Dreh'),
    ])
    expect(entries[1]).toHaveTextContent('Prep · Gaffer · scheduled')
    expect(within(popup).getAllByTestId('crew-popup-strip-link').map((link) => link.getAttribute('href'))).toEqual([
      '/projects/p-1000?tab=calendar&strip=b-main',
      '/projects/p-doku?tab=calendar&strip=b-dreh',
    ])
    expect(popup).toHaveTextContent('more than one thing on this day')

    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByTestId('crew-day-popup')).toBeNull()

    // The 4th: only the scheduled travel day — not the 5th's bookings.
    fireEvent.click(cellsOf(anna)[1])
    const fourth = within(screen.getByTestId('crew-day-popup')).getAllByTestId('crew-popup-entry')
    expect(fourth).toHaveLength(1)
    expect(fourth[0]).toHaveTextContent('Travel · DoP · scheduled')
    expect(screen.getByTestId('crew-day-popup')).not.toHaveTextContent('Doku Herbst')
  })

  it('there is no detail bar under the grid', async () => {
    const [anna] = await renderPlanner()
    fireEvent.click(cellsOf(anna)[0])
    expect(screen.queryByTestId('crew-availability-detail')).toBeNull()
  })
})

describe('no money and no numbers in the grid', () => {
  it('has no day-rate column and no rate; the only digits are the day headers, the booking count and “+N” roles', async () => {
    await renderPlanner()
    const grid = screen.getByTestId('planner-scroll')
    expect(within(grid).queryByText('Day rate')).toBeNull()
    expect(grid.textContent).not.toContain('650')
    expect(grid.textContent).not.toContain('€')
    for (const row of within(grid).getAllByTestId('crew-availability-row')) {
      const copy = row.cloneNode(true) as HTMLElement
      copy.querySelectorAll('[data-testid="crew-cell-count"], [data-testid="crew-availability-roles"]').forEach((allowed) => allowed.remove())
      expect(copy.textContent, row.textContent ?? '').not.toMatch(/\d/)
    }
  })

  it('names at most two roles, then how many more', async () => {
    const [anna, ben] = await renderPlanner()
    expect(within(anna).getByTestId('crew-availability-roles')).toHaveTextContent(/^DoP, Gaffer \+2$/)
    expect(within(ben).getByTestId('crew-availability-roles')).toHaveTextContent(/^Sound$/)
  })
})

describe('it scales', () => {
  function crowd(count: number, days: number): CrewAvailabilityPerson[] {
    return Array.from({ length: count }, (_, n) =>
      person({
        party_id: `p${n}`,
        name: `Person ${String.fromCharCode(65 + (n % 26))}${String.fromCharCode(65 + Math.floor(n / 26))}`,
        days: Array.from({ length: days }, (_, d) => day(`2026-12-${String(d + 1).padStart(2, '0')}`, d % 3 === 0 ? [booking({})] : [])),
      }),
    )
  }

  it('60 people × 31 days renders a bounded number of rows, and scrolling brings the last person in', async () => {
    const people = crowd(60, 31)
    const rows = await renderPlanner(people)
    expect(rows.length).toBeGreaterThanOrEqual(15)
    expect(rows.length).toBeLessThan(30)
    expect(screen.getAllByTestId('crew-availability-cell').length).toBe(rows.length * 31)
    expect(screen.queryByText(people[59].name)).toBeNull()

    const box = screen.getByTestId('planner-scroll')
    box.scrollTop = 59 * 28
    fireEvent.scroll(box)
    expect(await screen.findByText(people[59].name)).toBeInTheDocument()
    expect(screen.getAllByTestId('crew-availability-row').length).toBeLessThan(30)
  })

  it('the name search and the role filter go to the API and into the address', async () => {
    await renderPlanner()
    fireEvent.change(screen.getByTestId('crew-availability-search'), { target: { value: 'Anna' } })
    fireEvent.change(screen.getByTestId('crew-availability-role'), { target: { value: 'i-dop' } })
    await waitFor(() =>
      expect(vi.mocked(api.get).mock.calls.map(([path]) => String(path)).at(-1)).toMatch(/role_item_id=i-dop.*search=Anna/),
    )
    const query = new URLSearchParams(window.location.search)
    expect([query.get('who'), query.get('planner_role')]).toEqual(['Anna', 'i-dop'])
  })

  it('a reload with ?planner_role=…&who=… asks for exactly that', async () => {
    window.history.replaceState(null, '', '/contacts?tab=crew&view=availability&planner_role=i-dop&who=Ben')
    await renderPlanner()
    const sent = new URLSearchParams(String(vi.mocked(api.get).mock.calls.find(([path]) => String(path).startsWith('/crew/availability'))![0]).split('?')[1])
    expect([sent.get('role_item_id'), sent.get('search')]).toEqual(['i-dop', 'Ben'])
    expect(screen.getByTestId('crew-availability-search')).toHaveValue('Ben')
  })
})
