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
vi.mock('next/navigation', () => ({
  usePathname: () => '/settings/calendars',
  useRouter: () => ({ refresh: vi.fn(), push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))

import { api, ApiError } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { AddCaldav } from '../add-caldav'
import { ConnectedCalendars } from '../connected-calendars'
import type { CalendarConnection, CalendarConnections } from '@/types'

/**
 * Adding an iCloud, Nextcloud or other CalDAV calendar (CAL2b). What a person
 * sees and what is sent: iCloud's address is known and not asked for, the
 * other kinds ask for it; "Find my calendars" is dead until the three things
 * it needs are filled in, and says which is missing; the calendars found are
 * picked from and the chosen one is what is connected; a refusal shows the
 * server's own sentence; a calendar that needs a new password gets a field.
 */

const made: CalendarConnection = {
  id: 'c9', provider: 'caldav', account: 'me@icloud.example', label: 'Dreh', status: 'active',
  last_error: null, last_synced_at: null, entries: 0,
  use_for_busy: true, all_day_busy: true, tentative_busy: true, busy_synced_at: null, busy_error: null, busy_entries: 0,
}

beforeEach(() => {
  vi.clearAllMocks()
})

function fill(id: string, value: string) {
  fireEvent.change(document.getElementById(id) as HTMLInputElement, { target: { value } })
}

describe('Add a CalDAV calendar', () => {
  it('iCloud does not ask for a server address and explains the app password', () => {
    render(<AddCaldav onConnected={vi.fn()} />)
    fireEvent.click(screen.getByTestId('cal-caldav-open'))
    expect(document.getElementById('cal-caldav-server')).toBeNull()
    expect(screen.getByTestId('cal-caldav-help')).toHaveTextContent('app-specific password, not your Apple ID password')
    expect(screen.getByTestId('cal-caldav-help')).toHaveTextContent('appleid.apple.com')
  })

  it('Nextcloud and other servers ask for the address', () => {
    render(<AddCaldav onConnected={vi.fn()} />)
    fireEvent.click(screen.getByTestId('cal-caldav-open'))
    fireEvent.click(screen.getByLabelText('Nextcloud'))
    expect(document.getElementById('cal-caldav-server')).not.toBeNull()
    expect(screen.getByTestId('cal-caldav-help')).toHaveTextContent('Create new app password')
  })

  it('find is dead until everything is filled in, and the sentence beside it names what is missing', () => {
    render(<AddCaldav onConnected={vi.fn()} />)
    fireEvent.click(screen.getByTestId('cal-caldav-open'))
    expect(screen.getByTestId('cal-caldav-find')).toBeDisabled()
    expect(screen.getByTestId('cal-caldav-missing')).toHaveTextContent('Enter the user name')
    fill('cal-caldav-user', 'me@icloud.example')
    expect(screen.getByTestId('cal-caldav-missing')).toHaveTextContent('Enter the password')
    fill('cal-caldav-password', 'abcd-efgh-ijkl-mnop')
    expect(screen.getByTestId('cal-caldav-find')).toBeEnabled()
    expect(screen.queryByTestId('cal-caldav-missing')).toBeNull()
  })

  it('sends iCloud\'s own address, then connects the calendar that was picked', async () => {
    vi.mocked(api.post).mockImplementation((async (url: string) => {
      if (url.endsWith('/discover'))
        return { calendars: [{ name: 'Privat', url: 'https://p1/home/' }, { name: 'Dreh', url: 'https://p1/work/' }] }
      return made
    }) as never)
    const onConnected = vi.fn()
    render(<AddCaldav onConnected={onConnected} />)
    fireEvent.click(screen.getByTestId('cal-caldav-open'))
    fill('cal-caldav-user', ' me@icloud.example ')
    fill('cal-caldav-password', 'abcd-efgh-ijkl-mnop')
    fireEvent.click(screen.getByTestId('cal-caldav-find'))

    const list = await screen.findByTestId('cal-caldav-found')
    expect(api.post).toHaveBeenCalledWith('/me/calendar/connections/caldav/discover', {
      server_url: 'https://caldav.icloud.com', username: 'me@icloud.example', password: 'abcd-efgh-ijkl-mnop',
    })
    expect(screen.getByTestId('cal-caldav-connect')).toBeDisabled()
    expect(within(list).getByText('Choose one calendar to continue.')).toBeInTheDocument()
    fireEvent.click(within(list).getByLabelText('Dreh'))
    fireEvent.click(screen.getByTestId('cal-caldav-connect'))

    await waitFor(() => expect(onConnected).toHaveBeenCalledWith(made))
    expect(api.post).toHaveBeenLastCalledWith('/me/calendar/connections/caldav', {
      username: 'me@icloud.example', password: 'abcd-efgh-ijkl-mnop', calendar_url: 'https://p1/work/', name: 'Dreh',
    })
    expect(screen.queryByTestId('cal-caldav-form')).toBeNull()
  })

  it('a single calendar found is already chosen', async () => {
    vi.mocked(api.post).mockResolvedValue({ calendars: [{ name: 'Only', url: 'https://p1/only/' }] } as never)
    render(<AddCaldav onConnected={vi.fn()} />)
    fireEvent.click(screen.getByTestId('cal-caldav-open'))
    fill('cal-caldav-user', 'u')
    fill('cal-caldav-password', 'p')
    fireEvent.click(screen.getByTestId('cal-caldav-find'))
    await screen.findByTestId('cal-caldav-found')
    expect(screen.getByTestId('cal-caldav-connect')).toBeEnabled()
  })

  it('shows the server\'s sentence when the sign-in is refused and keeps the form', async () => {
    vi.mocked(api.post).mockRejectedValue(
      new ApiError(422, 'The calendar server did not accept this user name and password. For iCloud use an app-specific password, not your Apple ID password.'),
    )
    render(<AddCaldav onConnected={vi.fn()} />)
    fireEvent.click(screen.getByTestId('cal-caldav-open'))
    fill('cal-caldav-user', 'u')
    fill('cal-caldav-password', 'wrong')
    fireEvent.click(screen.getByTestId('cal-caldav-find'))
    expect(await screen.findByTestId('cal-caldav-error')).toHaveTextContent('did not accept this user name and password')
    expect(screen.getByTestId('cal-caldav-form')).toBeInTheDocument()
    expect(screen.queryByTestId('cal-caldav-found')).toBeNull()
  })

  it('speaks German to a German user', () => {
    render(
      <I18nProvider locale="de" messages={de as Messages}>
        <AddCaldav onConnected={vi.fn()} />
      </I18nProvider>,
    )
    fireEvent.click(screen.getByText('iCloud- oder Nextcloud-Kalender hinzufügen'))
    expect(screen.getByTestId('cal-caldav-help')).toHaveTextContent('App-spezifisches Passwort')
    expect(screen.getByTestId('cal-caldav-missing')).toHaveTextContent('Geben Sie den Benutzernamen ein')
  })
})

describe('A CalDAV calendar whose password stopped working', () => {
  const broken: CalendarConnection = {
    ...made, id: 'c1', status: 'needs_reconnect',
    last_error: 'The calendar no longer accepts this sign-in. Check the password and connect it again.',
  }
  const list = (): CalendarConnections => ({ connections: [broken], google_available: true, google_redirect_uri: 'https://x/cb' })

  it('asks for the new password, saves it, and is told it worked', async () => {
    vi.mocked(api.get).mockImplementation((async () => list()) as never)
    vi.mocked(api.post).mockResolvedValue({ ...broken, status: 'active', last_error: null } as never)
    render(<ConnectedCalendars />)
    const item = await screen.findByTestId('cal-conn-c1')
    expect(within(item).getByTestId('cal-conn-status')).toHaveTextContent('Needs to be connected again')
    expect(within(item).getByText('Save new password')).toBeDisabled()
    expect(within(item).getByText('Enter the new password to continue.')).toBeInTheDocument()
    fireEvent.change(within(item).getByLabelText('New password'), { target: { value: 'fresh-app-password' } })
    fireEvent.click(within(item).getByText('Save new password'))
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/me/calendar/connections/c1/credentials', { password: 'fresh-app-password' }),
    )
    expect(await screen.findByTestId('cal-conn-notice')).toHaveTextContent('The new password works')
  })

  it('shows the calendar\'s own name next to the account', async () => {
    vi.mocked(api.get).mockImplementation((async () => ({ ...list(), connections: [made] })) as never)
    render(<ConnectedCalendars />)
    const item = await screen.findByTestId('cal-conn-c9')
    expect(item).toHaveTextContent('CalDAV calendar · Dreh · me@icloud.example')
  })

  it('a refused new password shows the server\'s sentence and stays', async () => {
    vi.mocked(api.get).mockImplementation((async () => list()) as never)
    vi.mocked(api.post).mockRejectedValue(new ApiError(422, 'The calendar server did not accept this password.'))
    render(<ConnectedCalendars />)
    const item = await screen.findByTestId('cal-conn-c1')
    fireEvent.change(within(item).getByLabelText('New password'), { target: { value: 'nope' } })
    fireEvent.click(within(item).getByText('Save new password'))
    expect(await screen.findByTestId('cal-conn-error')).toHaveTextContent('did not accept this password')
    expect(within(await screen.findByTestId('cal-conn-c1')).getByTestId('cal-conn-status')).toHaveTextContent('Needs to be connected again')
  })
})
