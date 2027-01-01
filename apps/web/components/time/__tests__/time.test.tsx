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

const RULES = {
  pack: 'at', name: 'Österreich', confirmed: false, normal_daily_minutes: 480, max_daily_minutes: 720,
  overtime_surcharge_percent: '50.00', rest_day_surcharge_percent: '100.00', source: '',
}
const NO_OVERTIME: OvertimeOpen = {
  blocked_reason: null, tracking: true, all_in: false, base_hours: '10.00', overtime_factor: '1.50', rules: RULES, groups: [], sheets: [],
}
const NO_SUMMARY: TimeSummary = { base_hours: '10.00', overtime_all_in: false, rows: [] }

let current: TimeDay
let overtime: OvertimeOpen

beforeEach(() => {
  vi.clearAllMocks()
  seedCompany(['projects.view', 'projects.edit', 'parties.view', 'quotes.view', 'quotes.edit', 'invoices.edit'])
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
        time_tracking: true,
        overtime_all_in: false,
        default_break_minutes: 0,
        overtime_factor: '1.5',
        base_hours: '8',
        charge_night: true,
        charge_weekend: true,
      }),
    )
    expect(onSaved).toHaveBeenCalled()
  })

  it('all-in is saved as all-in and leaves the hours alone', async () => {
    vi.mocked(api.patch).mockResolvedValue(makeProject({ overtime_all_in: true }) as never)
    render(<ProjectSettings project={makeProject()} canEdit onSaved={() => {}} />)
    fireEvent.click(screen.getByLabelText('All-in contract'))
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

  it('switches all three charges off with all-in, and lets one be switched back on', async () => {
    vi.mocked(api.patch).mockResolvedValue(makeProject({ overtime_all_in: true }) as never)
    render(<ProjectSettings project={makeProject()} canEdit onSaved={() => {}} />)
    fireEvent.click(screen.getByLabelText('All-in contract'))
    expect(screen.getByTestId('ps-charge-overtime')).not.toBeChecked()
    expect(screen.getByTestId('ps-charge-night')).not.toBeChecked()
    expect(screen.getByTestId('ps-charge-weekend')).not.toBeChecked()
    fireEvent.click(screen.getByTestId('ps-charge-night'))
    fireEvent.click(screen.getByTestId('ps-save'))
    await waitFor(() => expect(api.patch).toHaveBeenCalled())
    const body = vi.mocked(api.patch).mock.calls[0][1] as Record<string, unknown>
    expect([body.overtime_all_in, body.charge_night, body.charge_weekend]).toEqual([true, true, false])
  })

  it('switches weekend rates off and leaves overtime and night on', async () => {
    vi.mocked(api.patch).mockResolvedValue(makeProject({ charge_weekend: false }) as never)
    render(<ProjectSettings project={makeProject()} canEdit onSaved={() => {}} />)
    fireEvent.click(screen.getByTestId('ps-charge-weekend'))
    expect(screen.getByTestId('ps-charge-overtime')).toBeChecked()
    expect(screen.getByTestId('ps-charge-night')).toBeChecked()
    fireEvent.click(screen.getByTestId('ps-save'))
    await waitFor(() => expect(api.patch).toHaveBeenCalled())
    const body = vi.mocked(api.patch).mock.calls[0][1] as Record<string, unknown>
    expect([body.overtime_all_in, body.charge_night, body.charge_weekend]).toEqual([false, true, false])
  })

  it('starts on the project\'s own setting', () => {
    render(<ProjectSettings project={makeProject({ overtime_all_in: true })} canEdit onSaved={() => {}} />)
    expect(screen.getByLabelText('All-in contract')).toBeChecked()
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

describe('Time tab: the overtime sheet', () => {
  const group = { stop_id: 's1', stop_name: 'Hamburg', people: 2, days: 3, minutes: 270 }
  const line = (overrides: Record<string, unknown> = {}) => ({
    id: 'l1', assignment_id: 'a-Anna', work_date: '2026-07-06', person_name: 'Anna', role_name: 'DoP', worked_minutes: 750,
    overtime_minutes: 150, kind: 'overtime', day_kind: 'weekday', surcharge_percent: '50.00', hourly_rate: '90.00', rate_source: 'day',
    unit_price: '135.00', included: true, over_limit: true, ...overrides,
  })
  const sheet = (overrides: Record<string, unknown> = {}) => ({
    id: 'sh1', title: 'Overtime – Hamburg', stop_id: 's1', stop_name: 'Hamburg', status: 'draft', line_count: 1, total: '337.50',
    currency: 'EUR', approved_at: null, invoice_id: null, invoice_title: null, base_hours: '10', agreed_factor: '1.50', rules: RULES,
    lines: [line(), line({ id: 'l2', assignment_id: 'a-Ben', person_name: 'Ben', hourly_rate: null, rate_source: null, unit_price: null, over_limit: false })],
    charges: [{ assignment_id: 'a-Anna', person_name: 'Anna', role_name: 'DoP', surcharge_percent: '50.00', kind: 'overtime', quantity: '2.5000', minutes: 150, unit_price: '135.00', amount: '337.50' }],
    ...overrides,
  })
  const summary = (overrides: Record<string, unknown> = {}) => {
    const { lines: _l, charges: _c, rules: _r, base_hours: _b, agreed_factor: _a, ...rest } = sheet(overrides)
    return rest
  }
  let detail: ReturnType<typeof sheet>
  beforeEach(() => {
    detail = sheet()
    vi.mocked(api.get).mockImplementation((async (url: string) => {
      if (url.includes('/time/day')) return current
      if (url.includes('/time/summary')) return NO_SUMMARY
      if (url.endsWith('/invoices')) return [{ id: 'i1', title: 'Rechnung Hamburg', stop_id: null, plan_final: true }]
      if (url.includes('/overtime/sheets/')) return detail
      if (url.includes('/time/overtime')) return overtime
      return {}
    }) as never)
  })

  it('shows the law that applies, says that its numbers are unconfirmed, and offers a sheet per stop', async () => {
    overtime = { ...NO_OVERTIME, groups: [group] } as never
    vi.mocked(api.post).mockResolvedValue(detail as never)
    render(<TimeTab project={project()} canEdit />)
    const rules = await screen.findByTestId('time-overtime-rules')
    expect(rules).toHaveTextContent('Österreich')
    expect(rules).toHaveTextContent('overtime +50 %, Sundays and public holidays +100 %, at most 12 h a day')
    expect(screen.getByTestId('time-overtime-unconfirmed')).toHaveTextContent('not been checked')
    expect(screen.getByTestId('time-overtime-group')).toHaveTextContent('Hamburg')
    fireEvent.click(screen.getByTestId('time-overtime-create'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/time/overtime/sheets', { stop_id: 's1' }))
  })

  it('says the two steps and the night rule when the rules have them', async () => {
    overtime = {
      ...NO_OVERTIME,
      rules: { ...RULES, overtime_first_minutes: 120, overtime_later_surcharge_percent: '100.00', night_start: '22:00', night_end: '06:00', night_overtime_surcharge_percent: '100.00' },
    } as never
    render(<TimeTab project={project()} canEdit />)
    const rules = await screen.findByTestId('time-overtime-rules')
    expect(rules).toHaveTextContent("the first 2 overtime hours after this project's daily hours +50 %, every hour after that +100 %")
    expect(rules).toHaveTextContent('Overtime between 22:00 and 06:00: +100 %.')
  })

  it('shows the worked hours of a day once when the day has two surcharges', async () => {
    detail = sheet({
      lines: [line({ overtime_minutes: 120 }), line({ id: 'l2', overtime_minutes: 30, surcharge_percent: '100.00', unit_price: '180.00' })],
    }) as never
    overtime = { ...NO_OVERTIME, sheets: [summary()] } as never
    render(<TimeTab project={project()} canEdit />)
    fireEvent.click(await screen.findByTestId('time-overtime-open'))
    const [first, second] = await screen.findAllByTestId('time-sheet-line')
    expect(first).toHaveTextContent('12:30')
    expect(second).toHaveTextContent('+100 %')
    expect(second).not.toHaveTextContent('12:30')
    expect(screen.getAllByTestId('time-sheet-limit')).toHaveLength(1)
  })

  it('prices a Sunday surcharge per day and offers no per-person exception', async () => {
    detail = sheet({
      rules: { ...RULES, saturday_surcharge_percent: '100.00', saturday_from: '15:00', saturday_after_minutes: 240, rest_day_rate_surcharge_percent: '100.00' },
      lines: [line({ id: 'd1', kind: 'day', day_kind: 'rest_day', surcharge_percent: '100.00', overtime_minutes: 600, hourly_rate: null, rate_source: null, over_limit: false })],
      charges: [],
    }) as never
    overtime = { ...NO_OVERTIME, sheets: [summary()] } as never
    vi.mocked(api.put).mockResolvedValue(detail as never)
    render(<TimeTab project={project()} canEdit />)
    fireEvent.click(await screen.findByTestId('time-overtime-open'))
    const row = await screen.findByTestId('time-sheet-line')
    expect(row).toHaveTextContent('Surcharge on the day price')
    expect(row).toHaveTextContent('1 day')
    expect(screen.queryByTestId('time-sheet-rate')).toBeNull()
    expect(screen.getByTestId('time-sheet-blocked')).toHaveTextContent('price per day for Anna')
    const price = screen.getByTestId('time-sheet-day-rate')
    fireEvent.change(price, { target: { value: '900' } })
    fireEvent.blur(price)
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/projects/p1/time/overtime/sheets/sh1/rate', { assignment_id: 'a-Anna', hourly_rate: '900', per: 'day' }))
    expect(screen.queryByText(/short engagement/i)).toBeNull()
  })

  it('says why a sheet cannot be made: the API reason, or the missing permission', async () => {
    overtime = { ...NO_OVERTIME, blocked_reason: 'Your company has no country yet, so the overtime law to apply is unknown.', rules: null } as never
    const { unmount } = render(<TimeTab project={project()} canEdit />)
    expect(await screen.findByTestId('time-overtime-blocked-reason')).toHaveTextContent('no country yet')
    expect(screen.queryByTestId('time-overtime-create')).toBeNull()
    unmount()
    seedCompany(['projects.view', 'parties.view', 'quotes.view'])
    overtime = { ...NO_OVERTIME, groups: [group] } as never
    render(<TimeTab project={project()} canEdit />)
    await screen.findByTestId('time-overtime-group')
    expect(screen.getByTestId('time-overtime-create')).toBeDisabled()
    expect(screen.getByTestId('time-overtime-blocked')).toHaveTextContent('needs permission to edit quotes')
  })

  it('lists the days with the surcharge and the limit warning, and keeps Approve dead, with the reason, until every price is typed', async () => {
    overtime = { ...NO_OVERTIME, sheets: [summary()] } as never
    render(<TimeTab project={project()} canEdit />)
    fireEvent.click(await screen.findByTestId('time-overtime-open'))
    const rows = await screen.findAllByTestId('time-sheet-line')
    expect(rows[0]).toHaveTextContent('+50 %')
    expect(rows[0]).toHaveTextContent('Weekday')
    expect(within(rows[0]).getByTestId('time-sheet-limit')).toHaveTextContent('More than 12 h in one day')
    expect(screen.getByTestId('time-sheet-approve')).toBeDisabled()
    expect(screen.getByTestId('time-sheet-blocked')).toHaveTextContent('price per hour for Ben')
    expect(screen.getByTestId('time-sheet-total')).toHaveTextContent('337.50 EUR')
  })

  it('sends a typed price to the API and shows the sheet the API answers with', async () => {
    overtime = { ...NO_OVERTIME, sheets: [summary()] } as never
    vi.mocked(api.put).mockResolvedValue(sheet({ total: '457.50' }) as never)
    render(<TimeTab project={project()} canEdit />)
    fireEvent.click(await screen.findByTestId('time-overtime-open'))
    const rate = (await screen.findAllByTestId('time-sheet-rate'))[1]
    fireEvent.change(rate, { target: { value: '80,5' } })
    fireEvent.blur(rate)
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/projects/p1/time/overtime/sheets/sh1/rate', { assignment_id: 'a-Ben', hourly_rate: '80.5', per: 'hour' }))
    expect(await screen.findByText(/457\.50 EUR/)).toBeInTheDocument()
  })

  it('approves, then offers the draft invoices, and adds the sheet to the one chosen', async () => {
    detail = sheet({ status: 'approved', lines: [line()] }) as never
    overtime = { ...NO_OVERTIME, sheets: [summary({ status: 'approved' })] } as never
    vi.mocked(api.post).mockResolvedValue({ invoice_id: 'i1', lines: 1, sheet: sheet({ status: 'approved', invoice_id: 'i1', invoice_title: 'Rechnung Hamburg' }) } as never)
    render(<TimeTab project={project()} canEdit />)
    fireEvent.click(await screen.findByTestId('time-overtime-open'))
    const select = await screen.findByTestId('time-sheet-target')
    expect(select).toHaveTextContent('Rechnung Hamburg (final invoice: goes under Changes and additions)')
    expect(screen.getByTestId('time-sheet-reopen')).toBeEnabled()
    fireEvent.click(screen.getByTestId('time-sheet-add'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/time/overtime/sheets/sh1/invoice', { invoice_id: 'i1' }))
    const done = await screen.findByTestId('time-sheet-invoiced')
    expect(done).toHaveTextContent('on this invoice')
    expect(screen.queryByTestId('time-sheet-reopen')).toBeNull()
  })

  it('offers nothing to charge without permission to edit invoices, and says so', async () => {
    seedCompany(['projects.view', 'projects.edit', 'parties.view', 'quotes.view', 'quotes.edit'])
    detail = sheet({ status: 'approved', lines: [line()] }) as never
    overtime = { ...NO_OVERTIME, sheets: [summary({ status: 'approved' })] } as never
    render(<TimeTab project={project()} canEdit />)
    fireEvent.click(await screen.findByTestId('time-overtime-open'))
    expect(await screen.findByTestId('time-sheet-invoice')).toHaveTextContent('needs permission to edit invoices')
    expect(screen.queryByTestId('time-sheet-add')).toBeNull()
  })

  it('shows the API refusal on the sheet', async () => {
    overtime = { ...NO_OVERTIME, sheets: [summary()] } as never
    detail = sheet({ lines: [line()] }) as never
    vi.mocked(api.post).mockRejectedValue(new ApiError(422, 'The hourly price is missing for Ben. Type it in before you approve the sheet.'))
    render(<TimeTab project={project()} canEdit />)
    fireEvent.click(await screen.findByTestId('time-overtime-open'))
    fireEvent.click(await screen.findByTestId('time-sheet-approve'))
    expect(await screen.findByRole('alert')).toHaveTextContent('price is missing for Ben')
  })

  it('shows no overtime section at all to somebody who may not see quotes, and none when tracking is off', async () => {
    seedCompany(['projects.view', 'parties.view'])
    const { unmount } = render(<TimeTab project={project()} canEdit />)
    await screen.findAllByTestId('time-row')
    expect(screen.queryByTestId('time-overtime-section')).toBeNull()
    expect(vi.mocked(api.get).mock.calls.some(([url]) => String(url).includes('/time/overtime'))).toBe(false)
    unmount()
    render(<TimeTab project={makeProject({ time_tracking: false })} canEdit />)
    expect(await screen.findByTestId('time-tab-off')).toHaveTextContent('switched off')
    expect(screen.queryByTestId('time-overtime-section')).toBeNull()
  })
})

describe('Project settings: time tracking', () => {
  it('switches tracking off, and greys the hours out while it is off', async () => {
    vi.mocked(api.patch).mockResolvedValue(makeProject({ time_tracking: false }) as never)
    render(<ProjectSettings project={makeProject()} canEdit onSaved={() => {}} />)
    fireEvent.click(screen.getByTestId('ps-tracking'))
    expect(screen.getByLabelText('8 hours')).toBeDisabled()
    fireEvent.click(screen.getByTestId('ps-save'))
    await waitFor(() => expect(vi.mocked(api.patch).mock.calls[0][1]).toMatchObject({ time_tracking: false }))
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
    expect(screen.getByText('All-in-Vertrag')).toBeInTheDocument()
    expect(screen.getByText('Projekteinstellungen')).toBeInTheDocument()
    expect(await screen.findByText('Pause (Min.)')).toBeInTheDocument()
    expect(screen.getByTestId('time-rule')).toHaveTextContent('Ein normaler Arbeitstag hat in diesem Projekt 10 Stunden')
    expect(await screen.findByTestId('time-overtime-none')).toHaveTextContent('Nichts wartet auf eine Liste.')
  })
})
