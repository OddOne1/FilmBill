import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), upload: vi.fn(), download: vi.fn() },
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
  usePathname: () => '/projects',
  useParams: () => ({}),
}))

import { api, ApiError } from '@/lib/api'
import ProjectsPage from '../page'
import type { CalendarImportEntry, CalendarImportList } from '@/types'
import { ALL_PERMISSIONS, makeProject, seedCompany } from './fixtures'

/**
 * Import from calendar (CAL4) on the New project form. What a person sees:
 * their upcoming entries with titles; picking one fills in the name and dates
 * and creates nothing; the project is made only by the usual Create button; a
 * missing calendar, an empty one, an unreadable one and a refusal each say so.
 */

const entry = (over: Partial<CalendarImportEntry> = {}): CalendarImportEntry => ({
  key: 'c1:uid1:2027-03-01', connection_id: 'c1', calendar: 'Dreh', title: 'Imagefilm Kunde X',
  start_date: '2027-03-01', end_date: '2027-03-03', all_day: true, starts_at: '', ends_at: '', location: 'Graz', ...over,
})

function mockImport(list: Partial<CalendarImportList>) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/me/calendar/import') return { entries: [], problems: [], calendars: 1, ...list } as never
    if (path.startsWith('/projects')) return { projects: [], total: 0, limit: 100, offset: 0 } as never
    if (path.startsWith('/parties')) return { parties: [], total: 0, limit: 200, offset: 0 } as never
    return [] as never
  })
}

async function openImport() {
  render(<ProjectsPage />)
  fireEvent.click(await screen.findByTestId('projects-new'))
  fireEvent.click(screen.getByTestId('cal-import-open'))
  return screen.findByTestId('cal-import')
}

beforeEach(() => {
  vi.clearAllMocks()
  seedCompany(ALL_PERMISSIONS)
})

describe('Import from calendar', () => {
  it('lists the entries with title, days, place and calendar, and picking one fills the form without creating anything', async () => {
    mockImport({ entries: [entry(), entry({ key: 'c1:u2:2027-04-02', title: 'Interview', start_date: '2027-04-02', end_date: '2027-04-02', all_day: false, starts_at: '09:00', ends_at: '11:30', location: '' })] })
    const panel = await openImport()
    const list = await within(panel).findByTestId('cal-import-list')
    expect(list).toHaveTextContent('Imagefilm Kunde X')
    expect(list).toHaveTextContent('2027-03-01 – 2027-03-03 · Graz · Dreh')
    expect(list).toHaveTextContent('2027-04-02 · 09:00–11:30')

    fireEvent.click(within(list).getAllByTestId('cal-import-pick')[0])

    expect(screen.queryByTestId('cal-import')).toBeNull()
    expect(screen.getByLabelText('Project name')).toHaveValue('Imagefilm Kunde X')
    expect(screen.getByLabelText('Start date')).toHaveValue('2027-03-01')
    expect(screen.getByLabelText('End date')).toHaveValue('2027-03-03')
    expect(api.post).not.toHaveBeenCalled()
  })

  it('a one-day entry leaves the end date empty, and Create sends what the form holds', async () => {
    mockImport({ entries: [entry({ start_date: '2027-04-02', end_date: '2027-04-02', all_day: false, starts_at: '09:00', ends_at: '11:30' })] })
    vi.mocked(api.post).mockResolvedValue(makeProject({ id: 'p9' }) as never)
    const panel = await openImport()
    fireEvent.click(await within(panel).findByTestId('cal-import-pick'))
    expect(screen.getByLabelText('End date')).toHaveValue('')

    fireEvent.change(screen.getByLabelText('Project name'), { target: { value: 'Imagefilm X (Kunde)' } })
    fireEvent.click(screen.getByText('Create project'))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(vi.mocked(api.post).mock.calls[0][0]).toBe('/projects')
    expect(vi.mocked(api.post).mock.calls[0][1]).toMatchObject({ name: 'Imagefilm X (Kunde)', start_date: '2027-04-02', end_date: null })
  })

  it('no calendar connected says so and where to connect one', async () => {
    mockImport({ calendars: 0 })
    const panel = await openImport()
    const none = await within(panel).findByTestId('cal-import-none')
    expect(none).toHaveTextContent('No calendar is connected yet.')
    expect(within(none).getByRole('link')).toHaveAttribute('href', '/settings/calendars')
  })

  it('a calendar with nothing coming up says so', async () => {
    mockImport({ calendars: 2, entries: [] })
    const panel = await openImport()
    expect(await within(panel).findByTestId('cal-import-empty')).toHaveTextContent('Nothing is coming up')
  })

  it('a calendar that could not be read is named, so the list is not taken for the whole', async () => {
    mockImport({ entries: [entry()], problems: ['The calendar “Kaputt” could not be read just now, so its entries are not listed.'] })
    const panel = await openImport()
    expect(await within(panel).findByTestId('cal-import-problem')).toHaveTextContent('“Kaputt” could not be read')
    expect(within(panel).getByTestId('cal-import-list')).toBeInTheDocument()
  })

  it('a refusal shows the server\'s own sentence and offers nothing to pick', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/me/calendar/import') throw new ApiError(429, 'Too many tries. Wait a few minutes and try again.')
      if (path.startsWith('/projects')) return { projects: [], total: 0, limit: 100, offset: 0 } as never
      return { parties: [], total: 0, limit: 200, offset: 0 } as never
    })
    const panel = await openImport()
    expect(await within(panel).findByTestId('cal-import-error')).toHaveTextContent('Too many tries')
    expect(within(panel).queryByTestId('cal-import-pick')).toBeNull()
  })
})
