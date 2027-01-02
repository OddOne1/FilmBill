import { describe, it, expect, beforeEach, vi } from 'vitest'
import { act, render, screen, fireEvent, waitFor, within } from '@testing-library/react'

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
  usePathname: () => '/settings/calendars',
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
import CalendarsPage from '@/app/(dashboard)/settings/calendars/page'
import { ProjectCalendarSync } from '../project-calendar-sync'
import type { CalendarSettings, ProjectCalendarSync as Sync } from '@/types'
import { useCompanyStore } from '@/stores/company-store'

/**
 * Calendar sync, the screens (CAL1). What is asserted is what a person sees and
 * what is sent: only the categories the API offers are drawn, a change is sent
 * as the full list, the address is shown once and never again, replacing and
 * removing ask first, and a button that cannot be used says why.
 */

function settings(overrides: Partial<CalendarSettings> = {}): CalendarSettings {
  return {
    available: ['strips', 'days', 'due_dates'],
    categories: ['strips', 'days', 'due_dates'],
    feed: null,
    calendar_feeds: [],
    feed_calendars: [],
    projects: [],
    preview: { strips: 2, days: 6, my_bookings: 0, crew: 0, equipment: 0, due_dates: 1 },
    total: 9,
    ...overrides,
  }
}

function sync(overrides: Partial<Sync> = {}): Sync {
  return {
    project_id: 'p1',
    mode: 'follow',
    categories: [],
    available: ['strips', 'days', 'due_dates'],
    global_categories: ['strips', 'days', 'due_dates'],
    effective: ['strips', 'days', 'due_dates'],
    preview: { strips: 1, days: 3, my_bookings: 0, crew: 0, equipment: 0, due_dates: 0 },
    ...overrides,
  }
}

let current: CalendarSettings

beforeEach(() => {
  vi.clearAllMocks()
  current = settings()
  useCompanyStore.setState({ loaded: true, activeCompanyId: 'co-1' })
  vi.mocked(api.get).mockImplementation((async (url: string) => {
    if (url === '/me/calendar') return current
    if (url === '/me/calendar/connections') return { connections: [], google_available: true, google_redirect_uri: 'https://x/api/cb' }
    return {}
  }) as never)
})

describe('Settings → Calendars', () => {
  it('asks for the settings only once the company is known', async () => {
    useCompanyStore.setState({ loaded: false, activeCompanyId: null })
    render(<CalendarsPage />)
    expect(api.get).not.toHaveBeenCalledWith('/me/calendar')
    act(() => useCompanyStore.setState({ loaded: true, activeCompanyId: 'co-1' }))
    expect(await screen.findByTestId('cal-cat-global-strips')).toBeInTheDocument()
    expect(api.get).toHaveBeenCalledWith('/me/calendar')
  })

  it('draws only the categories the role is offered, with the global choice ticked', async () => {
    current = settings({ available: ['due_dates'], categories: ['due_dates'] })
    render(<CalendarsPage />)
    expect(await screen.findByTestId('cal-cat-global-due_dates')).toBeChecked()
    expect(screen.queryByTestId('cal-cat-global-strips')).toBeNull()
    expect(screen.queryByTestId('cal-cat-global-my_bookings')).toBeNull()
  })

  it('a role with nothing to choose is told why instead of seeing an empty box', async () => {
    current = settings({ available: [], categories: [], preview: { strips: 0, days: 0, my_bookings: 0, crew: 0, equipment: 0, due_dates: 0 }, total: 0 })
    render(<CalendarsPage />)
    expect(await screen.findByTestId('cal-nothing')).toHaveTextContent('There is nothing to choose yet')
    expect(screen.getByTestId('cal-preview')).toHaveTextContent('Nothing would be in your calendar')
  })

  it('unticking a category sends the whole new list', async () => {
    vi.mocked(api.put).mockResolvedValue(settings({ categories: ['strips', 'due_dates'] }) as never)
    render(<CalendarsPage />)
    fireEvent.click(await screen.findByTestId('cal-cat-global-days'))
    await waitFor(() =>
      expect(api.put).toHaveBeenCalledWith('/me/calendar/categories', { categories: ['strips', 'due_dates'] }),
    )
    await waitFor(() => expect(screen.getByTestId('cal-cat-global-days')).not.toBeChecked())
  })

  it('shows the entries the feed holds now, per category', async () => {
    render(<CalendarsPage />)
    expect(await screen.findByTestId('cal-preview')).toHaveTextContent('9 entries: Project phases 2, Days with call and wrap 6, Due dates 1')
  })

  it('lists projects with their own choice and lets a person return to the global one', async () => {
    current = settings({
      projects: [
        { project_id: 'p1', project_name: 'Spot Sommer', mode: 'none', categories: [] },
        { project_id: 'p2', project_name: 'Imagefilm', mode: 'only', categories: ['due_dates'] },
      ],
    })
    vi.mocked(api.put).mockResolvedValue({} as never)
    render(<CalendarsPage />)
    expect(await screen.findByText('Nothing from this project')).toBeInTheDocument()
    expect(screen.getByText('Only: Due dates')).toBeInTheDocument()
    fireEvent.click(screen.getAllByText('Use my choice again')[0])
    await waitFor(() =>
      expect(api.put).toHaveBeenCalledWith('/projects/p1/calendar-sync', { mode: 'follow', categories: [] }),
    )
  })

  it('the address is shown once, with its warning, and never by the settings answer', async () => {
    vi.mocked(api.post).mockResolvedValue({ url: 'https://x.example/api/calendar/feed/SECRET.ics', created_at: '2026-12-13T10:00:00Z' } as never)
    render(<CalendarsPage />)
    fireEvent.click(await screen.findByTestId('cal-create'))
    const shown = await screen.findByTestId('cal-address')
    expect(within(shown).getByDisplayValue('https://x.example/api/calendar/feed/SECRET.ics')).toBeInTheDocument()
    expect(shown).toHaveTextContent('shown only this once')
    expect(api.post).toHaveBeenCalledWith('/me/calendar/feed', {})
  })

  it('an existing address is not shown again; replacing asks first and the old one stops', async () => {
    current = settings({ feed: { calendar: 'choice', created_at: '2026-12-13T10:00:00Z', last_fetched_at: null } })
    vi.mocked(api.post).mockResolvedValue({ url: 'https://x.example/api/calendar/feed/NEW.ics', created_at: '2026-12-13T11:00:00Z' } as never)
    render(<CalendarsPage />)
    fireEvent.click(await screen.findByText('Replace address'))
    expect(api.post).not.toHaveBeenCalled()
    const dialog = await screen.findByRole('dialog')
    expect(dialog).toHaveTextContent('The old address stops working at once')
    fireEvent.click(within(dialog).getByText('Make a new address'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/me/calendar/feed', {}))
    expect(await screen.findByDisplayValue('https://x.example/api/calendar/feed/NEW.ics')).toBeInTheDocument()
  })

  it('removing the address asks first, then revokes it', async () => {
    current = settings({ feed: { calendar: 'choice', created_at: '2026-12-13T10:00:00Z', last_fetched_at: '2026-12-13T12:00:00Z' } })
    vi.mocked(api.post).mockResolvedValue(settings() as never)
    render(<CalendarsPage />)
    fireEvent.click(await screen.findByText('Remove address'))
    expect(api.post).not.toHaveBeenCalled()
    const dialog = await screen.findByRole('dialog')
    fireEvent.click(within(dialog).getByText('Remove'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/me/calendar/feed/revoke', {}))
  })

  it('offers crew and equipment as choices, and says they start switched off', async () => {
    current = settings({
      available: ['strips', 'days', 'crew', 'equipment', 'due_dates'],
      categories: ['strips', 'days', 'due_dates'],
    })
    render(<CalendarsPage />)
    expect(await screen.findByTestId('cal-cat-global-crew')).not.toBeChecked()
    expect(screen.getByTestId('cal-cat-global-equipment')).not.toBeChecked()
    expect(screen.getAllByText(/Off until you switch it on/)).toHaveLength(2)
  })

  it('has no address section for a role with no dashboard calendar to follow', async () => {
    render(<CalendarsPage />)
    await screen.findByTestId('cal-cat-global-days')
    expect(screen.queryByTestId('cal-addresses')).toBeNull()
  })

  it('lists each calendar the person may follow, makes its address once, and replacing or removing asks first', async () => {
    current = settings({
      feed_calendars: ['company', 'people', 'equipment'],
      calendar_feeds: [{ calendar: 'people', created_at: '2026-12-13T10:00:00Z', last_fetched_at: null }],
    })
    vi.mocked(api.post).mockResolvedValue({ url: 'https://x.example/api/calendar/feed/EQUIP.ics', created_at: '2026-12-13T11:00:00Z' } as never)
    render(<CalendarsPage />)
    const section = await screen.findByTestId('cal-addresses')
    expect(within(within(section).getByTestId('cal-addr-people')).getByText('People')).toBeInTheDocument()
    expect(within(within(section).getByTestId('cal-addr-people')).getByText('Replace address')).toBeInTheDocument()
    expect(within(within(section).getByTestId('cal-addr-company')).getByText('No address yet.')).toBeInTheDocument()

    fireEvent.click(within(within(section).getByTestId('cal-addr-equipment')).getByText('Create address'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/me/calendar/feed?calendar=equipment', {}))
    expect(await screen.findByLabelText('Address of the Equipment calendar')).toHaveValue('https://x.example/api/calendar/feed/EQUIP.ics')
    expect(section).toHaveTextContent('shown only this once')

    vi.mocked(api.post).mockClear()
    fireEvent.click(within(within(section).getByTestId('cal-addr-people')).getByText('Remove address'))
    expect(api.post).not.toHaveBeenCalled()
    fireEvent.click(within(await screen.findByRole('dialog')).getByText('Remove'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/me/calendar/feed/revoke?calendar=people', {}))
  })

  it('a failed load says so in a sentence', async () => {
    vi.mocked(api.get).mockRejectedValue(new ApiError(500, 'boom'))
    render(<CalendarsPage />)
    expect(await screen.findByTestId('cal-error')).toHaveTextContent('could not be loaded')
  })

  it('reads in German, with the formal address', async () => {
    render(
      <I18nProvider locale="de" messages={de as Messages}>
        <CalendarsPage />
      </I18nProvider>,
    )
    expect(await screen.findByText('Projektphasen')).toBeInTheDocument()
    expect(screen.getByText('Meine Kalender-Adresse')).toBeInTheDocument()
    expect(screen.getByText(/Ihre Kalender-App abonniert diese geheime Adresse/)).toBeInTheDocument()
  })
})

describe('Project → Settings → Calendar', () => {
  it('follows the global choice by default and says what that is right now', async () => {
    vi.mocked(api.get).mockResolvedValue(sync() as never)
    render(<ProjectCalendarSync projectId="p1" />)
    expect(await screen.findByText(/Right now that is: Project phases, Days with call and wrap, Due dates/)).toBeInTheDocument()
    expect(screen.getByTestId('cal-project-save')).toBeDisabled()
    expect(screen.getByText(/4 entries from this project are in your calendar now/)).toBeInTheDocument()
  })

  it('“Nothing from this project” is saved as none', async () => {
    vi.mocked(api.get).mockResolvedValue(sync() as never)
    vi.mocked(api.put).mockResolvedValue(sync({ mode: 'none', effective: [] }) as never)
    render(<ProjectCalendarSync projectId="p1" />)
    fireEvent.click(await screen.findByLabelText('Nothing from this project'))
    fireEvent.click(screen.getByTestId('cal-project-save'))
    await waitFor(() =>
      expect(api.put).toHaveBeenCalledWith('/projects/p1/calendar-sync', { mode: 'none', categories: [] }),
    )
  })

  it('“Only these” with nothing ticked cannot be saved and says why', async () => {
    vi.mocked(api.get).mockResolvedValue(sync() as never)
    render(<ProjectCalendarSync projectId="p1" />)
    fireEvent.click(await screen.findByTestId('cal-project-only'))
    expect(screen.getByTestId('cal-project-save')).toBeDisabled()
    expect(screen.getByText('Choose at least one, or choose “Nothing from this project”.')).toBeInTheDocument()
    fireEvent.click(screen.getByTestId('cal-cat-project-due_dates'))
    expect(screen.getByTestId('cal-project-save')).not.toBeDisabled()
  })

  it('“Only these” is saved with the ticked categories, in screen order', async () => {
    vi.mocked(api.get).mockResolvedValue(sync() as never)
    vi.mocked(api.put).mockResolvedValue(sync({ mode: 'only', categories: ['strips', 'due_dates'] }) as never)
    render(<ProjectCalendarSync projectId="p1" />)
    fireEvent.click(await screen.findByTestId('cal-project-only'))
    fireEvent.click(screen.getByTestId('cal-cat-project-due_dates'))
    fireEvent.click(screen.getByTestId('cal-cat-project-strips'))
    fireEvent.click(screen.getByTestId('cal-project-save'))
    await waitFor(() =>
      expect(api.put).toHaveBeenCalledWith('/projects/p1/calendar-sync', { mode: 'only', categories: ['strips', 'due_dates'] }),
    )
  })

  it('a role with nothing to put in a calendar sees why there is nothing to choose', async () => {
    vi.mocked(api.get).mockResolvedValue(sync({ available: [], global_categories: [], effective: [], preview: { strips: 0, days: 0, my_bookings: 0, crew: 0, equipment: 0, due_dates: 0 } }) as never)
    render(<ProjectCalendarSync projectId="p1" />)
    expect(await screen.findByText(/nothing to put in a calendar, so there is nothing to choose here/)).toBeInTheDocument()
    expect(screen.queryByTestId('cal-project-save')).toBeNull()
  })

  it("the server's refusal is shown as it is", async () => {
    vi.mocked(api.get).mockResolvedValue(sync() as never)
    vi.mocked(api.put).mockRejectedValue(new ApiError(422, 'Choose at least one category for this project.'))
    render(<ProjectCalendarSync projectId="p1" />)
    fireEvent.click(await screen.findByLabelText('Nothing from this project'))
    fireEvent.click(screen.getByTestId('cal-project-save'))
    expect(await screen.findByRole('alert')).toHaveTextContent('Choose at least one category for this project.')
  })
})
