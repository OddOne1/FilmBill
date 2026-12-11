/**
 * The sign-in, setup and invitation screens in German, through the real
 * provider and the real German catalogue. A string left hard-coded shows up
 * here as English; a key wired to the wrong message shows up as the wrong
 * German.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

vi.mock('@/lib/api', async () => {
  const actual = await vi.importActual<typeof import('@/lib/api')>('@/lib/api')
  return {
    ...actual,
    api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
    setActiveLanguage: vi.fn(),
  }
})
const refresh = vi.fn()
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn(), refresh }),
}))
vi.mock('@/lib/auth', () => ({ setTokens: vi.fn(), getAccessToken: () => null }))
vi.mock('@/hooks/use-site-settings', () => ({
  SITE_SETTINGS_KEY: '/site-settings',
  useSiteSettings: () => ({ requireTwoFactor: false, isLoading: false, orgName: 'FilmBill' }),
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import en from '@/lib/i18n/messages/en.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { LoginForm } from '../login-form'
import { SetupWizard } from '../setup-wizard'
import { InviteAccept } from '../invite-accept'
import { AuthFooter } from '../auth-footer'
import { PasswordField } from '../password-field'
import { BackupCodes } from '../backup-codes'
import { useAuthStore } from '@/stores/auth-store'

const german = (ui: React.ReactNode, formality: 'sie' | 'du' = 'sie') => (
  <I18nProvider locale="de" messages={de as Messages} formality={formality}>
    {ui}
  </I18nProvider>
)

beforeEach(() => {
  vi.clearAllMocks()
  useAuthStore.setState({ user: null, isAuthenticated: false })
  document.cookie = 'fb_locale=; path=/; max-age=0'
})

describe('sign in, in German', () => {
  it('asks for the email in German and validates in German', async () => {
    render(german(<LoginForm />))
    expect(screen.getByRole('heading', { name: 'Bei FilmBill anmelden' })).toBeInTheDocument()
    expect(screen.getByLabelText('E-Mail-Adresse')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Anmeldecode senden' }))
    expect(screen.getByText('Bitte eine E-Mail-Adresse eingeben')).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('E-Mail-Adresse'), 'a@b')
    await userEvent.click(screen.getByRole('button', { name: 'Anmeldecode senden' }))
    expect(screen.getByText('Bitte eine gültige E-Mail-Adresse eingeben')).toBeInTheDocument()
  })

  it('names the code step in German, with the address in the sentence', async () => {
    vi.mocked(api.post).mockResolvedValueOnce({})
    render(german(<LoginForm />))
    await userEvent.type(screen.getByLabelText('E-Mail-Adresse'), 'mia@example.test')
    await userEvent.click(screen.getByRole('button', { name: 'Anmeldecode senden' }))
    await waitFor(() =>
      expect(
        screen.getByText('Wir haben einen 6-stelligen Code an mia@example.test gesendet'),
      ).toBeInTheDocument(),
    )
    expect(screen.getByLabelText('Ziffer 1')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Code bestätigen' })).toBeInTheDocument()
  })

  it('password sign-in, with Sie by default and du when chosen', async () => {
    const { unmount } = render(german(<LoginForm />))
    await userEvent.click(screen.getByRole('button', { name: 'Stattdessen mit Passwort anmelden' }))
    expect(screen.getByPlaceholderText('Ihr Passwort')).toBeInTheDocument()
    unmount()
    render(german(<LoginForm />, 'du'))
    await userEvent.click(screen.getByRole('button', { name: 'Stattdessen mit Passwort anmelden' }))
    expect(screen.getByPlaceholderText('Dein Passwort')).toBeInTheDocument()
  })
})

describe('the other first-contact screens, in German', () => {
  it('the setup wizard', async () => {
    render(german(<SetupWizard />))
    expect(screen.getByRole('heading', { name: 'Willkommen bei FilmBill' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Administratorkonto erstellen' }))
    expect(screen.getByText('Bitte einen Nachnamen eingeben')).toBeInTheDocument()
  })

  it('an invitation', async () => {
    vi.mocked(api.get).mockResolvedValueOnce({ email: 'neu@example.test', org_name: 'YON Studio', inviter_name: 'Mathias' })
    render(german(<InviteAccept token="t1" />))
    expect(await screen.findByRole('heading', { name: 'Einladung annehmen' })).toBeInTheDocument()
    expect(screen.getByText('Einladung zu')).toBeInTheDocument()
    expect(screen.getByLabelText('Vollständiger Name')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Konto erstellen und beitreten' })).toBeDisabled()
    // the reason the button is dead is on screen, in German (rule 17c)
    expect(screen.getByTestId('submit-block-reason')).toHaveTextContent('Bitte ein Passwort eingeben.')
  })

  it('an invitation that cannot be found', async () => {
    const { ApiError } = await import('@/lib/api')
    vi.mocked(api.get).mockRejectedValueOnce(new ApiError(404, 'x'))
    render(german(<InviteAccept token="t1" />))
    expect(await screen.findByText('Dieser Einladungslink ist ungültig oder abgelaufen.')).toBeInTheDocument()
  })
})

describe('shared pieces, in German', () => {
  it('the password rules and strength words', async () => {
    render(german(<PasswordField value="abc" onChange={() => {}} />))
    expect(screen.getByLabelText('Passwort')).toBeInTheDocument()
    expect(screen.getByText('Mindestens 12 Zeichen')).toBeInTheDocument()
    expect(screen.getByText('Ein Großbuchstabe')).toBeInTheDocument()
    expect(screen.getByText('Ein Sonderzeichen')).toBeInTheDocument()
  })

  it('the backup codes', () => {
    render(german(<BackupCodes codes={['AAAA-BBBB']} onAcknowledge={() => {}} />))
    expect(screen.getByText('Backup-Codes speichern')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Ich habe die Codes gespeichert' })).toBeInTheDocument()
  })
})

describe('the language links under the sign-in card', () => {
  it('change the language signed out: cookie and refresh, no profile call', async () => {
    render(
      <I18nProvider locale="en" messages={en as Messages}>
        <AuthFooter />
      </I18nProvider>,
    )
    await userEvent.click(screen.getByRole('button', { name: 'Deutsch' }))
    expect(document.cookie).toContain('fb_locale=de')
    expect(refresh).toHaveBeenCalledTimes(1)
    expect(api.patch).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'English' })).toHaveAttribute('aria-pressed', 'true')
  })
})
