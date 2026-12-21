/**
 * Settings → Admin in tabs, with Security inside it.
 *
 * What is under test is WHO sees WHICH tab and that the company's two-factor
 * rules (moved here from Settings → Company) are still reachable by a company
 * owner who is not an installation administrator. The heavy sections (mail
 * settings, services, the user table) are replaced by markers; each is
 * covered by its own test.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'

let isSuperAdmin = true
const replace = vi.fn()

vi.mock('@/stores/auth-store', () => ({
  useAuthStore: () => ({ user: { id: 'u1', name: 'Tester' }, isSuperAdmin }),
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/settings/admin',
  useRouter: () => ({ replace, push: vi.fn() }),
}))
vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), delete: vi.fn() },
  setActiveCompanyId: vi.fn(),
  ApiError: class extends Error {},
}))
vi.mock('@/components/settings/email-settings-section', () => ({
  EmailSettingsSection: () => <div>MAIL SETTINGS</div>,
}))
vi.mock('@/components/settings/branding-section', () => ({
  BrandingSection: () => <div>BRANDING SETTINGS</div>,
}))
vi.mock('@/components/settings/services-section', () => ({
  ServicesSection: () => <div>SERVICES</div>,
}))
vi.mock('@/components/settings/require-two-factor-section', () => ({
  RequireTwoFactorSection: () => <div>INSTALLATION 2FA SWITCH</div>,
}))

import { api } from '@/lib/api'
import AdminPage from '../admin/page'
import { useCompanyStore } from '@/stores/company-store'

function seedCompany(permissions: string[]) {
  useCompanyStore.setState({
    companies: [
      {
        id: 'c1',
        legal_name: 'YON Studio OG',
        trading_name: null,
        display_name: 'YON Studio OG',
        default_currency: 'EUR',
        role: 'owner',
        permissions,
        expires_at: null,
      },
    ],
    activeCompanyId: 'c1',
    loaded: true,
    error: null,
  })
}

const company = { id: 'c1', require_2fa_roles: [], tax_advisor_reports: false }

beforeEach(() => {
  vi.clearAllMocks()
  window.history.replaceState(null, '', '/settings/admin')
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/admin/users') return []
    if (path === '/company') return company
    if (path === '/company/members') return []
    return {}
  })
})

describe('Admin tabs', () => {
  it('gives an installation administrator Users, Security, Email, Branding and System', () => {
    isSuperAdmin = true
    seedCompany(['company.view', 'company.settings.edit'])
    render(<AdminPage />)

    const names = screen.getAllByRole('tab').map((t) => t.textContent)
    expect(names).toEqual(['Users', 'Security', 'Email', 'Branding', 'System'])
  })

  it('shows only the selected tab’s content', async () => {
    isSuperAdmin = true
    seedCompany(['company.view', 'company.settings.edit'])
    render(<AdminPage />)

    expect(screen.queryByText('MAIL SETTINGS')).not.toBeInTheDocument()
    expect(screen.queryByText('SERVICES')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: 'Email' }))
    expect(await screen.findByText('MAIL SETTINGS')).toBeInTheDocument()
    expect(screen.queryByText('SERVICES')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: 'System' }))
    expect(await screen.findByText('SERVICES')).toBeInTheDocument()
    expect(screen.queryByText('MAIL SETTINGS')).not.toBeInTheDocument()
  })

  it('puts both the installation switch and the company rules under Security', async () => {
    isSuperAdmin = true
    seedCompany(['company.view', 'company.settings.edit'])
    render(<AdminPage />)

    fireEvent.click(screen.getByRole('tab', { name: 'Security' }))
    expect(await screen.findByText('INSTALLATION 2FA SWITCH')).toBeInTheDocument()
    expect(
      await screen.findByText('Roles that must use two-factor authentication'),
    ).toBeInTheDocument()
  })

  it('opens on the tab named in the address (the old Security link lands here)', async () => {
    isSuperAdmin = true
    seedCompany(['company.view', 'company.settings.edit'])
    window.history.replaceState(null, '', '/settings/admin?tab=security')
    render(<AdminPage />)

    expect(
      await screen.findByText('Roles that must use two-factor authentication'),
    ).toBeInTheDocument()
  })

  it('opens Branding from the address, where Settings → Branding used to be', async () => {
    isSuperAdmin = true
    seedCompany(['company.view', 'company.settings.edit'])
    window.history.replaceState(null, '', '/settings/admin?tab=branding')
    render(<AdminPage />)

    expect(await screen.findByText('BRANDING SETTINGS')).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Branding' })).toHaveAttribute('aria-selected', 'true')
    // On a phone the screen says it is made for a larger display (hidden from 768 px up).
    expect(screen.getByTestId('phone-hint').className.split(/\s+/)).toContain('md:hidden')
  })

  it('lets a company owner who is not an installation administrator reach the company rules, and nothing else', async () => {
    isSuperAdmin = false
    seedCompany(['company.view', 'company.settings.edit'])
    // Even when the address asks for a tab that is not theirs.
    window.history.replaceState(null, '', '/settings/admin?tab=email')
    render(<AdminPage />)

    expect(screen.getAllByRole('tab').map((t) => t.textContent)).toEqual(['Security'])
    expect(
      await screen.findByText('Roles that must use two-factor authentication'),
    ).toBeInTheDocument()
    expect(screen.queryByText('INSTALLATION 2FA SWITCH')).not.toBeInTheDocument()
    expect(screen.queryByText('MAIL SETTINGS')).not.toBeInTheDocument()
    // The user list is the installation's: it must not even be asked for.
    await waitFor(() => expect(api.get).toHaveBeenCalledWith('/company'))
    expect(api.get).not.toHaveBeenCalledWith('/admin/users')
    expect(replace).not.toHaveBeenCalled()
  })

  it('sends somebody with neither the installation role nor company settings back to the start', async () => {
    isSuperAdmin = false
    seedCompany(['company.view'])
    render(<AdminPage />)

    expect(screen.queryAllByRole('tab')).toHaveLength(0)
    await waitFor(() => expect(replace).toHaveBeenCalledWith('/'))
  })
})
