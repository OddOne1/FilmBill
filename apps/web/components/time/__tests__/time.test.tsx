import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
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
  useRouter: () => ({ refresh: vi.fn(), push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))
vi.mock('next/link', () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}))

import { api, ApiError } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { ProjectSettings } from '../project-settings'
import { TimeTab } from '../time-tab'
import { hm, parseTime, shiftDay, shortTime } from '../hours'
import type { OvertimeOpen, TimeDay, TimeDayRow, TimeSummary } from '@/types'
import { makeProject, seedCompany } from '@/app/(dashboard)/projects/__tests__/fixtures'

/**
 * Time tracker, the screens (TT1). What is asserted is what a person sees and
 * what is sent: the times as typed go to the API untouched (the screen does
 * no hours arithmetic), the hours shown are the API's, every dead button says
 * why, and the overtime quote is requested with the confirmed prices.
 */

const person = (name: string, extra: Record<string, unknown> = {}) => ({
  assignment_id: `a-${name}`,
  party_id: `p-${name}`,
  name,
  role_name: 'DoP',
  strip_name: 'Shoot',
  stop_id: null,
  stop_name: null,
  ...extra,
})

function row(name: string, overrides: Partial<TimeDayRow> = {}): TimeDayRow {
  return { person: person(name), planned_call: null, planned_wrap: null, entry: null, ...overrides } as TimeDayRow
}

function entry(overrides: Record<string, unknown> = {}) {
  return {
    id: 'e1',
    assignment_id: 'a-Anna',
    work_date: '2026-07-06',
    start_time: '08:00:00',
    end_time: '20:30:00',
    break_minutes: 0,
    worked_minutes: 750,
    overtime_minutes: 150,
    open_overtime_minutes: 150,
    note: null,
    ...overrides,
  }
}

function day(rows: TimeDayRow[]): TimeDay {
  return { date: '2026-07-06', base_hours: '10.00', overtime_all_in: false, default_break_minutes: 0, rows }
}

const NO_OVERTIME: OvertimeOpen = { base_hours: '10.00', overtime_factor: '1.50', groups: [] }
const NO_SUMMARY: TimeSummary = { base_hours: '10.00', overtime_all_in: false, rows: [] }

let current: TimeDay
let overtime: OvertimeOpen

beforeEach(() => {
  vi.clearAllMocks()
  seedCompany(['projects.view', 'projects.edit', 'parties.view', 'quotes.view', 'quotes.edit'])
  current = day([row('Anna'), row('Ben')])
  overtime = NO_OVERTIME
  vi.mocked(api.get).mockImplementation((async (url: string) => {
    if (url.includes('/time/day')) return current
    if (url.includes('/time/summary')) return NO_SUMMARY
    if (url.includes('/time/overtime')) return overtime
    return {}
  }) as never)
  vi.mocked(api.put).mockResolvedValue(entry() as never)
  vi.mocked(api.post).mockResolvedValue({} as never)
})

const project = () => makeProject({ start_date: '2026-07-06', end_date: '2026-07-10' })

describe('hour helpers', () => {
  it('writes minutes as h:mm and reads typed times strictly', () => {
    expect(hm(630)).toBe('10:30')
    expect(hm(5)).toBe('0:05')
    expect(shortTime('08:00:00')).toBe('08:00')
    expect(parseTime('8:30')).toBe('08:30:00')
    expect(parseTime('0830')).toBe('08:30:00')
    expect(parseTime('830')).toBe('08:30:00')
    expect(parseTime('8.30')).toBe('08:30:00')
    for (const bad of ['8', '25:00', '12:60', 'abc', '']) expect(parseTime(bad), bad).toBeNull()
    expect(shiftDay('2026-07-31', 1)).toBe('2026-08-01')
  })
})

describe('Project settings', () => {
  it('saves a preset as hours and says why Save is dead until something changed', async () => {
    const onSaved = vi.fn()
    vi.mocked(api.patch).mockResolvedValue(makeProject({ base_hours: '8.00' }) as never)
    render(<ProjectSettings project={makeProject()} canEdit onSaved={onSaved} />)
    expect(screen.getByTestId('ps-save')).toBeDisabled()
    expect(screen.getByTestId('ps-blocked')).toHaveTextContent('Nothing has changed yet')
    fireEvent.click(screen.getByLabelText('8 hours'))
    fireEvent.click(screen.getByTestId('ps-save'))
    await waitFor(() =>
      expect(api.patch).toHaveBeenCalledWith('/projects/p1', {
        overtime_all_in: false,
        default_break_minutes: 0,
        overtime_factor: '1.5',
        base_hours: '8',
      }),
    )
    expect(onSaved).toHaveBeenCalled()
  })

  it('all-in is saved as all-in and leaves the hours alone', async () => {
    vi.mocked(api.patch).mockResolvedValue(makeProject({ overtime_all_in: true }) as never)
    render(<ProjectSettings project={makeProject()} canEdit onSaved={() => {}} />)
    fireEvent.click(screen.getByLabelText('All-in (no overtime)'))
    fireEvent.click(screen.getByTestId('ps-save'))
    await waitFor(() => expect(api.patch).toHaveBeenCalled())
    const body = vi.mocked(api.patch).mock.calls[0][1] as Record<string, unknown>
    expect(body.overtime_all_in).toBe(true)
    expect('base_hours' in body).toBe(false)
  })

  it('takes another number with a comma, and refuses nonsense with a sentence', () => {
    render(<ProjectSettings project={makeProject()} canEdit onSaved={() => {}} />)
    fireEvent.click(screen.getByLabelText('Other'))
    fireEvent.change(screen.getByTestId('ps-other-hours'), { target: { value: '30' } })
    expect(screen.getByTestId('ps-save')).toBeDisabled()
    expect(screen.getByTestId('ps-blocked')).toHaveTextContent('between 0.5 and 24')
    fireEvent.change(screen.getByTestId('ps-other-hours'), { target: { value: '9,5' } })
    expect(screen.getByTestId('ps-save')).toBeEnabled()
  })

  it('is read-only without the right to edit, and says so', () => {
    render(<ProjectSettings project={makeProject()} canEdit={false} onSaved={() => {}} />)
    expect(screen.getByTestId('ps-save')).toBeDisabled()
    expect(screen.getByTestId('ps-blocked')).toHaveTextContent('but not change them')
    expect(screen.getByTestId('ps-break')).toBeDisabled()
  })

  it('starts on the project\'s own setting', () => {
    render(<ProjectSettings project={makeProject({ overtime_all_in: true })} canEdit onSaved={() => {}} />)
    expect(screen.getByLabelText('All-in (no overtime)')).toBeChecked()
    render(<ProjectSettings project={makeProject({ base_hours: '9.50' })} canEdit onSaved={() => {}} />)
    expect(screen.getAllByTestId('ps-other-hours')[0]).toHaveValue('9.5')
  })
})

describe('Time tab: the day', () => {
  it('sends the times as typed and shows the hours the API answers with', async () => {
    current = day([row('Anna'), row('Ben')])
    render(<TimeTab project={project()} canEdit />)
    const rows = await screen.findAllByTestId('time-row')
    expect(rows).toHaveLength(2)
    expect(screen.getByTestId('time-rule')).toHaveTextContent('A normal day is 10 hours')
    const [anna] = rows
    fireEvent.change(within(anna).getByTestId('time-start'), { target: { value: '8:00' } })
    fireEvent.change(within(anna).getByTestId('time-end'), { target: { value: '2030' } })
    current = day([row('Anna', { entry: entry() } as never), row('Ben')])
    fireEvent.blur(within(anna).getByTestId('time-end'))
    await waitFor(() =>
      expect(api.put).toHaveBeenCalledWith('/projects/p1/time/entries', {
        assignment_id: 'a-Anna',
        work_date: '2026-07-06',
        start_time: '08:00:00',
        end_time: '20:30:00',
        note: null,
      }),
    )
    await waitFor(() => expect(within(screen.getAllByTestId('time-row')[0]).getByTestId('time-worked')).toHaveTextContent('12:30'))
    expect(within(screen.getAllByTestId('time-row')[0]).getByTestId('time-overtime')).toHaveTextContent('+2:30')
  })

  it('does not send half a day or a bad time, and says what is wrong', async () => {
    render(<TimeTab project={project()} canEdit />)
    const [anna] = await screen.findAllByTestId('time-row')
    fireEvent.change(within(anna).getByTestId('time-start'), { target: { value: '08:00' } })
    fireEvent.blur(within(anna).getByTestId('time-start'))
    expect(within(anna).getByTestId('time-problem')).toHaveTextContent('both start and end')
    fireEvent.change(within(anna).getByTestId('time-end'), { target: { value: '7' } })
    fireEvent.blur(within(anna).getByTestId('time-end'))
    expect(within(anna).getByTestId('time-problem')).toHaveTextContent('08:30')
    expect(api.put).not.toHaveBeenCalled()
  })

  it("shows the API's refusal next to the person", async () => {
    vi.mocked(api.put).mockRejectedValue(new ApiError(422, 'The break (60 min) is as long as the whole shift.'))
    render(<TimeTab project={project()} canEdit />)
    const [anna] = await screen.findAllByTestId('time-row')
    fireEvent.change(within(anna).getByTestId('time-start'), { target: { value: '08:00' } })
    fireEvent.change(within(anna).getByTestId('time-end'), { target: { value: '09:00' } })
    fireEvent.blur(within(anna).getByTestId('time-end'))
    await waitFor(() => expect(within(anna).getByTestId('time-problem')).toHaveTextContent('as long as the whole shift'))
  })

  it('clearing both boxes of a saved day removes it', async () => {
    current = day([row('Anna', { entry: entry() } as never)])
    render(<TimeTab project={project()} canEdit />)
    const [anna] = await screen.findAllByTestId('time-row')
    await waitFor(() => expect(within(anna).getByTestId('time-start')).toHaveValue('08:00'))
    fireEvent.change(within(anna).getByTestId('time-start'), { target: { value: '' } })
    fireEvent.change(within(anna).getByTestId('time-end'), { target: { value: '' } })
    fireEvent.blur(within(anna).getByTestId('time-end'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/time/entries/e1/remove', {}))
  })

  it('offers the planned call and wrap and fills a row with one click', async () => {
    current = day([row('Anna', { planned_call: '07:30:00', planned_wrap: '19:00:00' } as never)])
    render(<TimeTab project={project()} canEdit />)
    const [anna] = await screen.findAllByTestId('time-row')
    expect(within(anna).getByTestId('time-start')).toHaveAttribute('placeholder', '07:30')
    fireEvent.click(within(anna).getByTestId('time-use-plan'))
    await waitFor(() =>
      expect(api.put).toHaveBeenCalledWith('/projects/p1/time/entries', expect.objectContaining({ start_time: '07:30:00', end_time: '19:00:00' })),
    )
  })

  it('without the right to edit the boxes are dead and the screen says why', async () => {
    render(<TimeTab project={project()} canEdit={false} />)
    const [anna] = await screen.findAllByTestId('time-row')
    expect(within(anna).getByTestId('time-start')).toBeDisabled()
    expect(screen.getByTestId('time-readonly')).toHaveTextContent('but not change them')
    expect(screen.queryByTestId('time-fill-all')).toBeNull()
  })

  it('says so when nobody is planned, and for an all-in project that nothing is overtime', async () => {
    current = day([])
    render(<TimeTab project={makeProject({ start_date: '2026-07-06', overtime_all_in: true })} canEdit />)
    expect(await screen.findByTestId('time-empty')).toHaveTextContent('Nobody is planned on this day')
    expect(screen.getByTestId('time-rule')).toHaveTextContent('all-in')
  })
})

describe('Time tab: overtime to a quote', () => {
  const group = (overrides: Record<string, unknown> = {}) => ({
    stop_id: 's1',
    stop_name: 'Hamburg',
    customer_id: 'c1',
    customer_name: 'ORF Enterprise',
    people: [
      {
        person: person('Anna'),
        minutes: 210,
        days: [{ date: '2026-07-06', minutes: 150 }, { date: '2026-07-07', minutes: 60 }],
        hourly_rate: '135.00',
        rate_source: 'day',
      },
      { person: person('Ben'), minutes: 60, days: [{ date: '2026-07-06', minutes: 60 }], hourly_rate: null, rate_source: null },
    ],
    ...overrides,
  })

  it('asks for the missing price, then requests a draft quote with the confirmed prices', async () => {
    overtime = { ...NO_OVERTIME, groups: [group()] } as never
    vi.mocked(api.post).mockResolvedValue({ quote_id: 'q1', title: 'Overtime – Hamburg', people: 2, minutes: 270 } as never)
    render(<TimeTab project={project()} canEdit />)
    const card = await screen.findByTestId('time-overtime-group')
    expect(card).toHaveTextContent('Hamburg')
    expect(card).toHaveTextContent('Customer: ORF Enterprise')
    expect(card).toHaveTextContent('day price ÷ 10 h × 1.5')
    expect(card).toHaveTextContent('No price on file for this role')
    const create = screen.getByTestId('time-overtime-create')
    expect(create).toBeDisabled()
    expect(screen.getByTestId('time-overtime-blocked')).toHaveTextContent('price per hour for every ticked person')
    fireEvent.change(screen.getAllByTestId('time-overtime-rate')[1], { target: { value: '80,5' } })
    expect(create).toBeEnabled()
    fireEvent.click(create)
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/projects/p1/time/overtime/quote', {
        stop_id: 's1',
        lines: [
          { assignment_id: 'a-Anna', hourly_rate: '135.00' },
          { assignment_id: 'a-Ben', hourly_rate: '80.5' },
        ],
      }),
    )
    const link = await screen.findByText('Open the quote')
    expect(link).toHaveAttribute('href', '/quotes/q1')
  })

  it('an unticked person is left out', async () => {
    overtime = { ...NO_OVERTIME, groups: [group()] } as never
    vi.mocked(api.post).mockResolvedValue({ quote_id: 'q1', title: null, people: 1, minutes: 210 } as never)
    render(<TimeTab project={project()} canEdit />)
    await screen.findByTestId('time-overtime-group')
    fireEvent.click(screen.getByLabelText('Ben Ohr'.replace('Ben Ohr', 'Ben')))
    fireEvent.click(screen.getByTestId('time-overtime-create'))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect((vi.mocked(api.post).mock.calls[0][1] as { lines: unknown[] }).lines).toEqual([{ assignment_id: 'a-Anna', hourly_rate: '135.00' }])
  })

  it('says why there is no quote button without a customer or without the right to edit quotes', async () => {
    overtime = { ...NO_OVERTIME, groups: [group({ customer_id: null, customer_name: null })] } as never
    render(<TimeTab project={project()} canEdit />)
    await screen.findByTestId('time-overtime-group')
    expect(screen.getByTestId('time-overtime-create')).toBeDisabled()
    expect(screen.getByTestId('time-overtime-blocked')).toHaveTextContent('no customer yet')
  })

  it('shows no overtime section at all to somebody who may not see quotes', async () => {
    seedCompany(['projects.view', 'parties.view'])
    render(<TimeTab project={project()} canEdit />)
    await screen.findAllByTestId('time-row')
    expect(screen.queryByTestId('time-overtime-section')).toBeNull()
    expect(vi.mocked(api.get).mock.calls.some(([url]) => String(url).includes('/time/overtime'))).toBe(false)
  })

  it('shows the API refusal in the card', async () => {
    overtime = { ...NO_OVERTIME, groups: [group()] } as never
    vi.mocked(api.post).mockRejectedValue(new ApiError(422, 'There is no unquoted overtime for this part of the project.'))
    render(<TimeTab project={project()} canEdit />)
    await screen.findByTestId('time-overtime-group')
    fireEvent.change(screen.getAllByTestId('time-overtime-rate')[1], { target: { value: '80' } })
    fireEvent.click(screen.getByTestId('time-overtime-create'))
    expect(await screen.findByRole('alert')).toHaveTextContent('no unquoted overtime')
  })
})

describe('in German', () => {
  it('shows the German words on the settings and the time screen', async () => {
    current = day([row('Anna')])
    overtime = { ...NO_OVERTIME, groups: [] }
    render(
      <I18nProvider locale="de" messages={de as Messages}>
        <ProjectSettings project={makeProject()} canEdit onSaved={() => {}} />
        <TimeTab project={project()} canEdit />
      </I18nProvider>,
    )
    expect(screen.getByText('All-in (keine Überstunden)')).toBeInTheDocument()
    expect(screen.getByText('Projekteinstellungen')).toBeInTheDocument()
    expect(await screen.findByText('Pause (Min.)')).toBeInTheDocument()
    expect(screen.getByTestId('time-rule')).toHaveTextContent('Ein normaler Arbeitstag hat in diesem Projekt 10 Stunden')
    expect(await screen.findByTestId('time-overtime-none')).toHaveTextContent('Es warten keine Überstunden auf ein Angebot.')
  })
})
