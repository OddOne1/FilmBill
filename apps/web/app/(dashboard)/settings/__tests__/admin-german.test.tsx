/** Settings → Admin (users, security, email, system) in German. */
import * as React from 'react'
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'
import { SWRConfig } from 'swr'

let isSuperAdmin = true
vi.mock('@/stores/auth-store', () => {
  const state = () => ({ user: { id: 'u1', name: 'Mathias', email: 'root@yon.studio' }, isSuperAdmin })
  return { useAuthStore: (selector?: (s: ReturnType<typeof state>) => unknown) => (selector ? selector(state()) : state()) }
})
vi.mock('next/navigation', () => ({
  usePathname: () => '/settings/admin',
  useParams: () => ({}),
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))
vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), delete: vi.fn() },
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
let requireTwoFactor = false
vi.mock('@/hooks/use-site-settings', () => ({
  SITE_SETTINGS_KEY: '/site-settings',
  useSiteSettings: () => ({
    timezone: 'Europe/Vienna',
    updateTimezone: vi.fn(),
    requireTwoFactor,
    updateRequireTwoFactor: vi.fn(),
  }),
}))

import { api, ApiError } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import AdminPage from '../admin/page'
import { useCompanyStore } from '@/stores/company-store'

const german = (ui: React.ReactNode, formality: 'sie' | 'du' = 'sie') => (
  <I18nProvider locale="de" messages={de as Messages} formality={formality}>
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>{ui}</SWRConfig>
  </I18nProvider>
)

function seedCompany(permissions: string[]) {
  useCompanyStore.setState({
    companies: [
      {
        id: 'c1', legal_name: 'YON Studio OG', trading_name: null, display_name: 'YON Studio OG',
        default_currency: 'EUR', role: 'owner', permissions, expires_at: null,
      },
    ],
    activeCompanyId: 'c1',
    loaded: true,
    error: null,
  })
}

const USERS = [
  {
    id: 'u1', name: 'Mathias', email: 'root@yon.studio', role: 'superadmin', status: 'active',
    created_at: '2026-12-01T10:00:00Z', two_factor_enabled: true, must_set_password: false, backup_email_state: 'verified',
  },
  {
    id: 'u2', name: 'Eva', email: 'eva@example.com', role: 'user', status: 'pending_invite', invite_token: 'tok',
    created_at: '2026-12-02T10:00:00Z', two_factor_enabled: false, must_set_password: true, backup_email_state: 'missing',
  },
  {
    id: 'u3', name: 'Paul', email: 'paul@example.com', role: 'user', status: 'active',
    created_at: '2026-12-03T10:00:00Z', two_factor_enabled: true, must_set_password: false, backup_email_state: 'verified',
  },
]

beforeEach(() => {
  vi.clearAllMocks()
  isSuperAdmin = true
  requireTwoFactor = false
  window.history.replaceState(null, '', '/settings/admin')
  seedCompany(['company.view', 'company.settings.edit', 'company.members.manage'])
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/admin/users') return USERS
    if (path === '/company') return { id: 'c1', require_2fa_roles: [], tax_advisor_reports: false }
    if (path === '/company/members') return [
      { id: 'm1', name: 'Anna', role: 'accountant', is_active: true, two_factor_enabled: false },
    ]
    if (path === '/health/services') {
      return { services: [{ key: 'osm', name: 'Hospital search', state: 'not_reachable', detail: null, checked_at: null, hosts: [] }] }
    }
    return {}
  })
})

describe('Admin in German', () => {
  it('names the tabs, the user table and the row actions in German', async () => {
    render(german(<AdminPage />))

    expect(screen.getAllByRole('tab').map((x) => x.textContent)).toEqual(['Benutzer:innen', 'Sicherheit', 'E-Mail', 'Branding', 'System'])
    expect(await screen.findByText('Benutzer:innen der Plattform')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Mehrere einladen/ })).toBeInTheDocument()
    expect(screen.getByPlaceholderText('Nach Name oder E-Mail suchen')).toBeInTheDocument()

    await screen.findByText('Eva')
    expect(screen.getByText('Ausstehend')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Einladungslink kopieren/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Einrichtungssperre aufheben/ })).toBeInTheDocument()
    // Paul is an active member: he can be made an admin or deactivated, and says so in German.
    expect(screen.getAllByRole('button', { name: 'Admin-Rechte geben' }).length).toBeGreaterThan(0)
    expect(screen.getByRole('button', { name: 'Deaktivieren' })).toBeInTheDocument()
    expect(screen.getByText('Sie')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /2FA zurücksetzen/ })).toBeInTheDocument()
    // The banner for a single administrator, in German.
    expect(screen.getByText('Diese Installation hat nur eine Administrator:in')).toBeInTheDocument()
  })

  it('asks before clearing the setup block, in German and with the person named', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
    render(german(<AdminPage />))
    fireEvent.click(await screen.findByRole('button', { name: /Einrichtungssperre aufheben/ }))
    expect(confirm).toHaveBeenCalledTimes(1)
    const text = confirm.mock.calls[0][0] as string
    expect(text).toContain('eva@example.com ohne abgeschlossene Kontoeinrichtung wieder in die App lassen?')
    expect(api.patch).not.toHaveBeenCalled()
  })

  it('opens the bulk invite window in German and reports the result in German', async () => {
    vi.mocked(api.post).mockImplementation(async () => ({}))
    render(german(<AdminPage />))
    fireEvent.click(await screen.findByRole('button', { name: /Mehrere einladen/ }))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('Mehrere Benutzer:innen einladen')).toBeInTheDocument()
    fireEvent.change(within(dialog).getByRole('textbox'), { target: { value: 'a@example.com, b@example.com' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Einladungen senden' }))
    expect(await within(dialog).findByText('2 Einladung(en) gesendet')).toBeInTheDocument()
  })

  it('counts an address that is already registered by the status, whatever language the API answers in', async () => {
    vi.mocked(api.post).mockImplementation(async (_path: string, body?: unknown) => {
      const email = (body as { email: string }).email
      if (email === 'a@example.com') throw new ApiError(409, 'Diese E-Mail-Adresse ist bereits registriert')
      return {}
    })
    render(german(<AdminPage />))
    fireEvent.click(await screen.findByRole('button', { name: /Mehrere einladen/ }))
    const dialog = await screen.findByRole('dialog')
    fireEvent.change(within(dialog).getByRole('textbox'), { target: { value: 'a@example.com, b@example.com' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Einladungen senden' }))
    const done = await within(dialog).findByText(/1 Einladung\(en\) gesendet/)
    expect(done).toHaveTextContent('1 bereits registriert')
    expect(done.textContent).not.toMatch(/fehlgeschlagen/)
  })

  it('says in German what the company two-factor rules will do before saving', async () => {
    window.history.replaceState(null, '', '/settings/admin?tab=security')
    render(german(<AdminPage />))

    expect(await screen.findByText('Zwei-Faktor-Regeln für YON Studio OG')).toBeInTheDocument()
    expect(screen.getByText('Zwei-Faktor-Authentifizierung verlangen')).toBeInTheDocument()
    fireEvent.click(await screen.findByLabelText('Buchhaltung'))
    const box = await screen.findByTestId('require-2fa-consequence')
    expect(within(box).getByText('Mit dem Speichern wird die Zwei-Faktor-Einrichtung bei der nächsten Anmeldung erzwungen.')).toBeInTheDocument()
    // The person it affects is named inside the German sentence.
    expect(within(box).getByText('Anna')).toBeInTheDocument()
    expect(box.textContent).toContain('Das betrifft Anna. Stellen Sie sicher')
    expect(screen.getByRole('button', { name: 'Speichern und Zwei-Faktor verlangen' })).toBeInTheDocument()
    expect(screen.getByText(/Derzeit/)).toHaveTextContent('Derzeit freiwillig für alle Benutzer:innen.')
  })

  it('uses du in the consequence when the person asked for it', async () => {
    window.history.replaceState(null, '', '/settings/admin?tab=security')
    render(german(<AdminPage />, 'du'))
    fireEvent.click(await screen.findByLabelText('Buchhaltung'))
    const box = await screen.findByTestId('require-2fa-consequence')
    expect(box.textContent).toContain('Stell sicher')
  })

  it('shows the services and the timezone in German', async () => {
    window.history.replaceState(null, '', '/settings/admin?tab=system')
    render(german(<AdminPage />))
    expect(await screen.findByText('Zeitzone')).toBeInTheDocument()
    expect(screen.getByText('Zeitzone der Plattform')).toBeInTheDocument()
    const line = await screen.findByTestId('admin-service')
    await waitFor(() => expect(line).toHaveTextContent('nicht erreichbar'))
    expect(line).toHaveTextContent('keine festgelegt')
  })
})
