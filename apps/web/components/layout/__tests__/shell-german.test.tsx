/**
 * The shell in German: the sidebar, the settings navigation, the user menu,
 * the bell. Rendered through the real provider with the real German
 * catalogue, so a key that is wired to the wrong message, or still a
 * hard-coded English string, shows as English here.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

vi.mock('next/navigation', () => ({
  usePathname: () => '/settings/profile',
  useRouter: () => ({ refresh: vi.fn() }),
}))
vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(() => Promise.resolve(null)), patch: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  ApiError: class extends Error {},
}))
vi.mock('@/hooks/use-site-settings', () => ({
  useSiteSettings: () => ({ orgName: 'FilmBill', logoDarkUrl: null, logoLightUrl: null }),
}))

import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { Sidebar } from '../sidebar'
import { UserMenu } from '../user-menu'
import { NotificationBell } from '../notification-popover'
import { Header } from '../header'
import SettingsLayout from '@/app/(dashboard)/settings/layout'
import { useCompanyStore } from '@/stores/company-store'
import { useNotificationStore } from '@/stores/notification-store'
import { useAuthStore } from '@/stores/auth-store'
import type { User } from '@/types'

const inGerman = (ui: React.ReactNode) => (
  <I18nProvider locale="de" messages={de as Messages}>
    {ui}
  </I18nProvider>
)

beforeEach(() => {
  useNotificationStore.setState({ unreadCount: 3, fetchNotifications: vi.fn(), notifications: [] } as never)
  useAuthStore.setState({
    user: { id: 'u', name: 'Mia Berger', email: 'mia@example.test', role: 'superadmin', preferences: {} } as unknown as User,
    isSuperAdmin: true,
  })
  useCompanyStore.setState({
    companies: [
      {
        id: 'c1',
        legal_name: 'YON Studio OG',
        trading_name: null,
        display_name: 'YON Studio OG',
        default_currency: 'EUR',
        role: 'owner',
        permissions: ['projects.view', 'quotes.view', 'invoices.view', 'catalog.view', 'parties.view', 'company.settings.edit', 'company.view', 'number_series.manage', 'quotes.edit', 'audit.view', 'design.view', 'company.members.manage'],
        expires_at: null,
      },
    ],
    activeCompanyId: 'c1',
    loaded: true,
    error: null,
  })
})

describe('the shell in German', () => {
  it('names the sidebar entries in German', () => {
    render(inGerman(<Sidebar collapsed={false} onToggle={() => {}} />))
    for (const word of ['Übersicht', 'Projekte', 'Finanzen', 'Katalog', 'Kontakte', 'Einstellungen', 'Einklappen']) {
      expect(screen.getByText(word)).toBeInTheDocument()
    }
    expect(screen.queryByText('Quotes')).not.toBeInTheDocument()
    expect(screen.queryByText('Collapse')).not.toBeInTheDocument()
  })

  it('names the settings navigation in German', () => {
    render(inGerman(<SettingsLayout>x</SettingsLayout>))
    // The current section's name and "Einstellungen" are also drawn in the
    // phone bar, so a word may appear twice: it must appear.
    for (const word of ['Einstellungen', 'Profil', 'Benachrichtigungen', 'Firma', 'Buchhaltung & Steuer', 'Nummernkreise', 'Dokumenttexte', 'Prüfprotokoll', 'Administration']) {
      expect(screen.getAllByText(word).length).toBeGreaterThan(0)
    }
    expect(screen.queryByText('Number series')).not.toBeInTheDocument()
  })

  it('names the user menu and the bell in German', async () => {
    render(inGerman(<><UserMenu /><NotificationBell /></>))
    expect(screen.getByLabelText('Benachrichtigungen, 3 ungelesen')).toBeInTheDocument()
    await userEvent.click(screen.getByLabelText('Ihr Konto'))
    expect(screen.getByRole('menuitem', { name: /Profil/ })).toBeInTheDocument()
  })

  it('translates the breadcrumb and the search button in the top bar', () => {
    render(inGerman(<Header onSearchOpen={() => {}} />))
    expect(screen.getByText('Suchen')).toBeInTheDocument()
    // /settings/profile
    expect(screen.getByText('Einstellungen')).toBeInTheDocument()
    expect(screen.getByText('Profil')).toBeInTheDocument()
  })
})
