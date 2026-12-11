import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, act, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

const refresh = vi.fn()
vi.mock('next/navigation', () => ({
  usePathname: () => '/settings/appearance',
  useRouter: () => ({ refresh, push: vi.fn(), replace: vi.fn() }),
}))
// The REAL api module, with fetch replaced underneath it: the header the
// provider sets and the PATCH the switch sends are the subject here.
const fetchMock = vi.fn()

import en from '@/lib/i18n/messages/en.json'
import de from '@/lib/i18n/messages/de.json'
import { I18nProvider, useT } from '../i18n-provider'
import { AppearanceSection as AppearancePage } from '@/components/settings/appearance-section'
import { useAuthStore } from '@/stores/auth-store'
import type { Messages } from '@/lib/i18n'
import type { User } from '@/types'

function Probe() {
  const t = useT()
  return <p data-testid="probe">{t('nav.dashboard')}</p>
}

function clearCookie() {
  document.cookie = 'fb_locale=; path=/; max-age=0'
}

const user = (preferences: Record<string, unknown>) =>
  ({ id: 'u1', name: 'Mia', email: 'mia@example.test', role: 'user', preferences }) as unknown as User

describe('I18nProvider', () => {
  beforeEach(() => {
    refresh.mockClear()
    fetchMock.mockReset()
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({}), { status: 200, headers: { 'content-type': 'application/json' } }),
    )
    vi.stubGlobal('fetch', fetchMock)
    clearCookie()
    useAuthStore.setState({ user: null, isAuthenticated: false })
  })

  it('shows the catalogue it was given', () => {
    render(
      <I18nProvider locale="de" messages={de as Messages}>
        <Probe />
      </I18nProvider>,
    )
    expect(screen.getByTestId('probe')).toHaveTextContent('Übersicht')
  })

  it('adopts the language saved on the profile, once, by cookie and refresh', async () => {
    useAuthStore.setState({ user: user({ language: 'de' }) })
    render(
      <I18nProvider locale="en" messages={en as Messages}>
        <Probe />
      </I18nProvider>,
    )
    await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1))
    expect(document.cookie).toContain('fb_locale=de')
  })

  it('does not refresh when the cookie already carries the saved language', async () => {
    document.cookie = 'fb_locale=de; path=/'
    useAuthStore.setState({ user: user({ language: 'de' }) })
    render(
      <I18nProvider locale="en" messages={en as Messages}>
        <Probe />
      </I18nProvider>,
    )
    await act(async () => {})
    expect(refresh).not.toHaveBeenCalled()
  })

  it('leaves the browser alone when the profile has no language yet', async () => {
    useAuthStore.setState({ user: user({ theme: 'dark' }) })
    render(
      <I18nProvider locale="de" messages={de as Messages}>
        <Probe />
      </I18nProvider>,
    )
    await act(async () => {})
    expect(refresh).not.toHaveBeenCalled()
    expect(document.cookie).not.toContain('fb_locale')
  })

  it('sends the language on every API request as Accept-Language', async () => {
    const { api } = await import('@/lib/api')
    render(
      <I18nProvider locale="de" messages={de as Messages}>
        <Probe />
      </I18nProvider>,
    )
    await api.get('/anything')
    const headers = fetchMock.mock.calls.at(-1)?.[1]?.headers as Record<string, string>
    expect(headers['Accept-Language']).toBe('de')
  })
})

describe('du and Sie', () => {
  beforeEach(() => {
    refresh.mockClear()
    fetchMock.mockReset()
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({}), { status: 200, headers: { 'content-type': 'application/json' } }),
    )
    vi.stubGlobal('fetch', fetchMock)
    clearCookie()
    document.cookie = 'fb_formality=; path=/; max-age=0'
    localStorage.setItem('fb_access_token', 'token')
    useAuthStore.setState({ user: user({}), isAuthenticated: true })
  })

  function Account() {
    const t = useT()
    return <p data-testid="account">{t('userMenu.label')}</p>
  }

  it('addresses with Sie unless du was chosen', () => {
    const { rerender } = render(
      <I18nProvider locale="de" messages={de as Messages}>
        <Account />
      </I18nProvider>,
    )
    expect(screen.getByTestId('account')).toHaveTextContent('Ihr Konto')
    rerender(
      <I18nProvider locale="de" messages={de as Messages} formality="du">
        <Account />
      </I18nProvider>,
    )
    expect(screen.getByTestId('account')).toHaveTextContent('Dein Konto')
  })

  it('shows the question only in German, with Sie selected by default', () => {
    const { unmount } = render(
      <I18nProvider locale="en" messages={en as Messages}>
        <AppearancePage />
      </I18nProvider>,
    )
    expect(screen.queryByTestId('formality-setting')).not.toBeInTheDocument()
    unmount()
    render(
      <I18nProvider locale="de" messages={de as Messages}>
        <AppearancePage />
      </I18nProvider>,
    )
    expect(screen.getByTestId('formality-setting')).toHaveTextContent('Catering-Schlange')
    expect(screen.getByRole('radio', { name: /Aber ich bitte Sie/ })).toHaveAttribute('aria-checked', 'true')
    expect(screen.getByRole('radio', { name: /Aber sicher/ })).toHaveAttribute('aria-checked', 'false')
  })

  it('the answer sets du for this person: cookie, refresh, profile', async () => {
    render(
      <I18nProvider locale="de" messages={de as Messages}>
        <AppearancePage />
      </I18nProvider>,
    )
    await userEvent.click(screen.getByRole('radio', { name: /Aber sicher/ }))
    expect(document.cookie).toContain('fb_formality=du')
    expect(refresh).toHaveBeenCalledTimes(1)
    await waitFor(() => {
      const patch = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/auth/me/preferences'))
      expect(JSON.parse(patch![1].body)).toEqual({ formality: 'du' })
    })
    expect(useAuthStore.getState().user?.preferences?.formality).toBe('du')
  })

  it('a new browser adopts the profile\'s du once', async () => {
    useAuthStore.setState({ user: user({ formality: 'du' }) })
    render(
      <I18nProvider locale="de" messages={de as Messages}>
        <Account />
      </I18nProvider>,
    )
    await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1))
    expect(document.cookie).toContain('fb_formality=du')
  })
})

describe('the language setting on the Appearance page', () => {
  beforeEach(() => {
    refresh.mockClear()
    fetchMock.mockReset()
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({}), { status: 200, headers: { 'content-type': 'application/json' } }),
    )
    vi.stubGlobal('fetch', fetchMock)
    clearCookie()
    localStorage.setItem('fb_access_token', 'token')
    useAuthStore.setState({ user: user({}), isAuthenticated: true })
  })

  it('marks the current language and changes it for this person only', async () => {
    render(
      <I18nProvider locale="en" messages={en as Messages}>
        <AppearancePage />
      </I18nProvider>,
    )
    const group = screen.getByTestId('language-setting')
    expect(group).toHaveTextContent('Language')
    expect(screen.getByRole('radio', { name: 'English' })).toHaveAttribute('aria-checked', 'true')
    expect(screen.getByRole('radio', { name: 'Deutsch' })).toHaveAttribute('aria-checked', 'false')

    await userEvent.click(screen.getByRole('radio', { name: 'Deutsch' }))

    // cookie for the next render, a refresh to get it, and the profile saved
    expect(document.cookie).toContain('fb_locale=de')
    expect(refresh).toHaveBeenCalledTimes(1)
    await waitFor(() => {
      const patch = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/auth/me/preferences'))
      expect(patch).toBeDefined()
      expect(patch![1].method).toBe('PATCH')
      expect(JSON.parse(patch![1].body)).toEqual({ language: 'de' })
    })
    // the profile in the store already says so, so the sync does not undo it
    expect(useAuthStore.getState().user?.preferences?.language).toBe('de')
  })

  it('shows the whole page in German when the catalogue is German', () => {
    render(
      <I18nProvider locale="de" messages={de as Messages}>
        <AppearancePage />
      </I18nProvider>,
    )
    expect(screen.getByRole('heading', { name: 'Darstellung' })).toBeInTheDocument()
    expect(screen.getByText('Dunkel')).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Deutsch' })).toHaveAttribute('aria-checked', 'true')
  })
})
