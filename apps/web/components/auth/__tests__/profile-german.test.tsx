/**
 * Profile, two-factor settings and notification settings in German, through
 * the real provider and the real German catalogue. A string left hard-coded
 * shows up as English; a key wired to the wrong message shows up as the wrong
 * German.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

vi.mock('@/lib/api', async () => {
  const actual = await vi.importActual<typeof import('@/lib/api')>('@/lib/api')
  return {
    ...actual,
    api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() },
    setActiveLanguage: vi.fn(),
  }
})
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn(), refresh: vi.fn() }),
}))
vi.mock('@/lib/auth', () => ({ setTokens: vi.fn(), getAccessToken: () => null }))
vi.mock('@/hooks/use-site-settings', () => ({
  SITE_SETTINGS_KEY: '/site-settings',
  useSiteSettings: () => ({ requireTwoFactor: false, isLoading: false, orgName: 'FilmBill' }),
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { useAuthStore } from '@/stores/auth-store'
import ProfilePage from '@/app/(dashboard)/settings/profile/page'
import NotificationSettingsPage from '@/app/(dashboard)/settings/notifications/page'
import { TwoFactorSettings } from '../two-factor-settings'

const german = (ui: React.ReactNode, formality: 'sie' | 'du' = 'sie') => (
  <I18nProvider locale="de" messages={de as Messages} formality={formality}>
    {ui}
  </I18nProvider>
)

const USER = {
  id: 'u-1',
  email: 'mia@example.test',
  name: 'Mia Test',
  first_name: 'Mia',
  last_name: 'Test',
  two_factor_enabled: false,
  two_factor_method: null,
  backup_email_state: 'none',
  preferences: {},
}

beforeEach(() => {
  vi.clearAllMocks()
  useAuthStore.setState({
    user: USER as never,
    isAuthenticated: true,
    fetchUser: vi.fn(),
  } as never)
})

describe('profile, in German', () => {
  it('shows the headings, labels and the backup-address explanation in German', () => {
    render(german(<ProfilePage />))
    expect(screen.getByText('Profil und Kontoeinstellungen verwalten')).toBeInTheDocument()
    expect(screen.getByLabelText('Vorname')).toBeInTheDocument()
    expect(screen.getByLabelText('Nachname')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Profil speichern' })).toBeInTheDocument()
    expect(screen.getByText('Passwort ändern')).toBeInTheDocument()
    expect(screen.getByLabelText('Neues Passwort')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Abmelden' })).toBeInTheDocument()
    expect(screen.getByTestId('reset-code-destination')).toHaveTextContent(
      'Der Bestätigungscode geht an Ihre verifizierte Backup-Adresse',
    )
  })

  it('carries the Appearance section on the same page, with the du/Sie question', () => {
    render(german(<ProfilePage />))
    expect(screen.getByRole('heading', { name: 'Darstellung' })).toBeInTheDocument()
    expect(screen.getByTestId('formality-setting')).toHaveTextContent('Catering-Schlange')
    expect(screen.getByRole('radio', { name: /Aber ich bitte Sie/ })).toHaveAttribute('aria-checked', 'true')
  })

  it('uses du wording when the person chose du', () => {
    render(german(<ProfilePage />, 'du'))
    expect(screen.getByTestId('reset-code-destination')).toHaveTextContent(
      'Der Bestätigungscode geht an deine verifizierte Backup-Adresse',
    )
  })

  it('says why saving the profile is blocked, in German', async () => {
    render(german(<ProfilePage />))
    await userEvent.clear(screen.getByLabelText('Nachname'))
    await userEvent.click(screen.getByRole('button', { name: 'Profil speichern' }))
    expect(screen.getByText('Bitte einen Nachnamen eingeben')).toBeInTheDocument()
    expect(api.patch).not.toHaveBeenCalled()
  })
})

describe('two-factor settings, in German', () => {
  it('offers to turn it on, then names both methods in German', async () => {
    render(german(<TwoFactorSettings />))
    expect(screen.getByRole('heading', { name: 'Zwei-Faktor-Authentifizierung' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Zwei-Faktor-Authentifizierung aktivieren' }))
    expect(screen.getByText('Wählen Sie, wie Sie die Anmeldecodes erhalten möchten.')).toBeInTheDocument()
    expect(screen.getByText('Authenticator-App')).toBeInTheDocument()
    expect(screen.getByText(/Bei jeder Anmeldung wird ein Code an mia@example.test gesendet/)).toBeInTheDocument()
  })

  it('says which method is on, in German', () => {
    useAuthStore.setState({
      user: { ...USER, two_factor_enabled: true, two_factor_method: 'totp' } as never,
    } as never)
    render(german(<TwoFactorSettings />))
    expect(
      screen.getByText('Aktiv, per Authenticator-App. Bei jeder Anmeldung wird ein Code abgefragt.'),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Backup-Codes neu erstellen' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Ausschalten' })).toBeInTheDocument()
  })
})

describe('notification settings, in German', () => {
  it('shows the frequency choices in German', () => {
    render(german(<NotificationSettingsPage />))
    expect(screen.getByText('Häufigkeit der E-Mail-Benachrichtigungen')).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Sofort' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Stündlich' })).toBeInTheDocument()
    expect(screen.getByText(/Wichtige Verwaltungs-E-Mails/)).toBeInTheDocument()
  })
})
