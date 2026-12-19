/**
 * Settings on a phone (PH3): the second column of links becomes a bar that
 * names the section you are in and opens the list.
 *
 * The real SettingsLayout is rendered; jsdom has no CSS, so what is asserted
 * is what the layout DECIDES: the bar names the current section, its
 * `aria-expanded` follows the taps, the list it controls holds every entry
 * the person may use, and moving to another page closes it again.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

let pathname = '/settings/company/tax'
vi.mock('next/navigation', () => ({ usePathname: () => pathname, useRouter: () => ({ refresh: vi.fn() }) }))
vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(() => Promise.resolve(null)), patch: vi.fn() },
  setActiveCompanyId: vi.fn(),
  ApiError: class extends Error {},
}))

import SettingsLayout from '../layout'
import { useCompanyStore } from '@/stores/company-store'
import { useAuthStore } from '@/stores/auth-store'
import type { User } from '@/types'

beforeEach(() => {
  pathname = '/settings/company/tax'
  useAuthStore.setState({
    user: { id: 'u', name: 'Mia Berger', email: 'm@example.test', role: 'member', preferences: {} } as unknown as User,
    isSuperAdmin: false,
  })
  useCompanyStore.setState({
    companies: [
      {
        id: 'c1',
        legal_name: 'YON',
        trading_name: null,
        display_name: 'YON',
        default_currency: 'EUR',
        role: 'owner',
        permissions: ['company.view', 'company.settings.edit', 'quotes.edit', 'number_series.manage', 'tax.view', 'tax.edit'],
        expires_at: null,
      },
    ],
    activeCompanyId: 'c1',
    loaded: true,
    error: null,
  })
})

describe('the Settings menu on a phone', () => {
  it('names the section you are in and starts closed', () => {
    render(<SettingsLayout>page</SettingsLayout>)
    const bar = screen.getByTestId('settings-menu-toggle')
    expect(bar).toHaveTextContent('Accounting & tax')
    expect(bar).toHaveAttribute('aria-expanded', 'false')
  })

  it('opens and closes from the bar, and the list it controls holds the entries', async () => {
    render(<SettingsLayout>page</SettingsLayout>)
    const bar = screen.getByTestId('settings-menu-toggle')
    const list = document.getElementById(bar.getAttribute('aria-controls')!)!
    expect(list.className).toContain('max-md:hidden')
    await userEvent.click(bar)
    expect(bar).toHaveAttribute('aria-expanded', 'true')
    expect(list.className).not.toContain('max-md:hidden')
    expect(list.querySelectorAll('a').length).toBeGreaterThan(3)
    await userEvent.click(bar)
    expect(bar).toHaveAttribute('aria-expanded', 'false')
  })

  it('closes when the person moves to another page', async () => {
    const view = render(<SettingsLayout>page</SettingsLayout>)
    await userEvent.click(screen.getByTestId('settings-menu-toggle'))
    expect(screen.getByTestId('settings-menu-toggle')).toHaveAttribute('aria-expanded', 'true')
    pathname = '/settings/profile'
    view.rerender(<SettingsLayout>page</SettingsLayout>)
    expect(screen.getByTestId('settings-menu-toggle')).toHaveAttribute('aria-expanded', 'false')
    expect(screen.getByTestId('settings-menu-toggle')).toHaveTextContent('Profile')
  })
})
