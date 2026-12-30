import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn(), upload: vi.fn(), download: vi.fn() },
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

let search = new URLSearchParams()
vi.mock('next/navigation', () => ({
  usePathname: () => '/settings/calendars',
  useRouter: () => ({ refresh: vi.fn(), push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => search,
}))

import { api, ApiError } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { ConnectedCalendars } from '../connected-calendars'
import type { CalendarConnection, CalendarConnections } from '@/types'

/**
 * Connected calendars (CAL2). What a person sees: each calendar with its state
 * in words, what is wrong with it, what can be done (update now, or connect
 * again when Google dropped the permission), and a Google button that is off
 * with its reason beside it when the server has no Google client.
 */

function row(overrides: Partial<CalendarConnection> = {}): CalendarConnection {
  return {
    id: 'c1',
    provider: 'google',
    account: 'mathias@gmail.example',
    status: 'active',
    last_error: null,
    last_synced_at: '2026-12-13T10:00:00Z',
    entries: 12,
    use_for_busy: true,
    all_day_busy: true,
    tentative_busy: true,
    busy_synced_at: '2026-12-13T10:05:00Z',
    busy_error: null,
    busy_entries: 3,
    ...overrides,
  }
}

let current: CalendarConnections

beforeEach(() => {
  vi.clearAllMocks()
  search = new URLSearchParams()
  current = { connections: [row()], google_available: true, google_redirect_uri: 'https://filmbill.example/api/calendar/oauth/google/callback' }
  vi.mocked(api.get).mockImplementation((async () => current) as never)
})

describe('Connected calendars', () => {
  it('shows each calendar with its state, last update and entry count', async () => {
    render(<ConnectedCalendars />)
    const item = await screen.findByTestId('cal-conn-c1')
    expect(within(item).getByText(/Google Calendar · mathias@gmail.example/)).toBeInTheDocument()
    expect(within(item).getByTestId('cal-conn-status')).toHaveTextContent('Connected')
    expect(item).toHaveTextContent('12 entries in this calendar')
  })

  it('says what is wrong in words and offers to connect again instead of updating', async () => {
    current = {
      ...current,
      connections: [row({ status: 'needs_reconnect', last_error: 'Google no longer accepts this connection. Disconnect it and connect Google again.' })],
    }
    render(<ConnectedCalendars />)
    const item = await screen.findByTestId('cal-conn-c1')
    expect(within(item).getByTestId('cal-conn-status')).toHaveTextContent('Needs to be connected again')
    expect(within(item).getByTestId('cal-conn-last-error')).toHaveTextContent('no longer accepts this connection')
    expect(within(item).queryByText('Update now')).toBeNull()
    expect(within(item).getByText('Connect again')).toBeEnabled()
  })

  it('update now asks the server to push', async () => {
    vi.mocked(api.post).mockResolvedValue({ queued: true } as never)
    render(<ConnectedCalendars />)
    fireEvent.click(await screen.findByText('Update now'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/me/calendar/connections/c1/sync', {}))
    expect(await screen.findByTestId('cal-conn-notice')).toHaveTextContent('Update started')
  })

  it('disconnecting asks first, removes the entries unless unticked, and says which was chosen', async () => {
    vi.mocked(api.delete).mockResolvedValue(undefined as never)
    render(<ConnectedCalendars />)
    fireEvent.click(await screen.findByText('Disconnect'))
    const box = await screen.findByTestId('cal-conn-leave')
    expect(within(box).getByRole('checkbox')).toBeChecked()
    fireEvent.click(within(box).getByRole('checkbox'))
    fireEvent.click(within(box).getByText('Disconnect calendar'))
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/me/calendar/connections/c1?remove_events=false'))
  })

  it('cancelling the disconnect sends nothing', async () => {
    render(<ConnectedCalendars />)
    fireEvent.click(await screen.findByText('Disconnect'))
    fireEvent.click(within(await screen.findByTestId('cal-conn-leave')).getByText('Cancel'))
    expect(screen.queryByTestId('cal-conn-leave')).toBeNull()
    expect(api.delete).not.toHaveBeenCalled()
  })

  it('without a Google client on the server the button is off and the reason, with the redirect address, is beside it', async () => {
    current = { connections: [], google_available: false, google_redirect_uri: 'https://filmbill.example/api/calendar/oauth/google/callback' }
    render(<ConnectedCalendars />)
    expect(await screen.findByTestId('cal-conn-google')).toBeDisabled()
    expect(screen.getByTestId('cal-conn-google-off')).toHaveTextContent('this server has no Google client')
    expect(screen.getByTestId('cal-conn-google-off')).toHaveTextContent('https://filmbill.example/api/calendar/oauth/google/callback')
    expect(screen.getByText('No calendar is connected yet.')).toBeInTheDocument()
  })

  it('connecting Google asks the API for the sign-in address and goes there', async () => {
    const assign = vi.fn()
    Object.defineProperty(window, 'location', { value: { ...window.location, set href(v: string) { assign(v) }, pathname: '/settings/calendars' }, writable: true })
    vi.mocked(api.post).mockResolvedValue({ url: 'https://accounts.google.com/o/oauth2/v2/auth?x=1' } as never)
    render(<ConnectedCalendars />)
    fireEvent.click(await screen.findByTestId('cal-conn-google'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/me/calendar/connections/google/start', {}))
    await waitFor(() => expect(assign).toHaveBeenCalledWith('https://accounts.google.com/o/oauth2/v2/auth?x=1'))
  })

  it('a refused start shows the server\'s sentence', async () => {
    vi.mocked(api.post).mockRejectedValue(new ApiError(409, 'Connecting Google is not set up on this server yet.'))
    render(<ConnectedCalendars />)
    fireEvent.click(await screen.findByTestId('cal-conn-google'))
    expect(await screen.findByTestId('cal-conn-error')).toHaveTextContent('not set up on this server yet')
  })

  it('coming back from Google says it worked', async () => {
    search = new URLSearchParams('calendar_connected=google')
    render(<ConnectedCalendars />)
    expect(await screen.findByTestId('cal-conn-notice')).toHaveTextContent('Google Calendar is connected')
  })

  it.each([
    ['denied', 'Google was not given permission'],
    ['expired', 'took too long'],
    ['refused', 'Google refused the sign-in'],
  ])('coming back with %s says why nothing was connected', async (reason, text) => {
    search = new URLSearchParams(`calendar_error=${reason}`)
    render(<ConnectedCalendars />)
    expect(await screen.findByTestId('cal-conn-error')).toHaveTextContent(text)
  })

  it('speaks German to a German user', async () => {
    const messages = de as Messages
    render(
      <I18nProvider locale="de" messages={messages}>
        <ConnectedCalendars />
      </I18nProvider>,
    )
    expect(await screen.findByText('Verbundene Kalender')).toBeInTheDocument()
    expect(await screen.findByTestId('cal-conn-status')).toHaveTextContent('Verbunden')
  })
})

describe('Reading when I am busy (CAL3)', () => {
  const listOf = (overrides: Partial<CalendarConnection>): CalendarConnections => ({
    connections: [row({ provider: 'caldav', ...overrides })],
    google_available: true,
    google_redirect_uri: 'https://x/cb',
  })

  it('says what is read, what it never reads, and when it last looked', async () => {
    vi.mocked(api.get).mockResolvedValue(listOf({}) as never)
    render(<ConnectedCalendars />)
    const box = await screen.findByTestId('cal-busy')
    expect(within(box).getByTestId('cal-busy-use')).toBeChecked()
    expect(box).toHaveTextContent('never the titles, places or guests')
    expect(within(box).getByTestId('cal-busy-state')).toHaveTextContent('3 stretches of busy days')
    expect(within(box).getByTestId('cal-busy-allday')).toBeChecked()
    expect(within(box).getByTestId('cal-busy-tentative')).toBeChecked()
  })

  it('a choice is sent as one change and the list is read again', async () => {
    vi.mocked(api.get).mockResolvedValue(listOf({}) as never)
    vi.mocked(api.patch).mockResolvedValue({} as never)
    render(<ConnectedCalendars />)
    const box = await screen.findByTestId('cal-busy')
    fireEvent.click(within(box).getByTestId('cal-busy-allday'))
    await waitFor(() =>
      expect(api.patch).toHaveBeenCalledWith('/me/calendar/connections/c1', { all_day_busy: false }),
    )
    await waitFor(() => expect(vi.mocked(api.get).mock.calls.length).toBeGreaterThan(1))
  })

  it('with reading switched off the two choices are dead and the sentence beside them says why', async () => {
    vi.mocked(api.get).mockResolvedValue(listOf({ use_for_busy: false, busy_synced_at: null, busy_entries: 0 }) as never)
    render(<ConnectedCalendars />)
    const box = await screen.findByTestId('cal-busy')
    expect(within(box).getByTestId('cal-busy-allday')).toBeDisabled()
    expect(within(box).getByTestId('cal-busy-tentative')).toBeDisabled()
    expect(within(box).getByTestId('cal-busy-needs-on')).toHaveTextContent('Switch on the first option')
    expect(within(box).queryByTestId('cal-busy-state')).toBeNull()
  })

  it('a calendar that could not be read says so instead of "nothing busy"', async () => {
    vi.mocked(api.get).mockResolvedValue(
      listOf({ busy_error: 'The calendar could not be read just now. FilmBill keeps what it saw last and tries again soon.' }) as never,
    )
    render(<ConnectedCalendars />)
    const box = await screen.findByTestId('cal-busy')
    expect(within(box).getByTestId('cal-busy-error')).toHaveTextContent('could not be read just now')
    expect(within(box).queryByTestId('cal-busy-state')).toBeNull()
  })

  it('a calendar not read yet says it will be', async () => {
    vi.mocked(api.get).mockResolvedValue(listOf({ busy_synced_at: null, busy_entries: 0 }) as never)
    render(<ConnectedCalendars />)
    expect(await screen.findByTestId('cal-busy-state')).toHaveTextContent('Not read yet')
  })
})
