/**
 * Company + Bank accounts and Accounting + Tax share one sidebar entry each
 * and switch with a tab bar. The bar lists only what the person may open, so
 * no tab leads to a refusal, and the tax / audit screens use the full window
 * while short forms keep a readable width.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'

vi.mock('next/navigation', () => ({
  usePathname: () => '/settings/company/tax',
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}))

import { CompanySection } from '@/components/settings/company-section'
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

beforeEach(() => seedCompany(['company.view', 'company.settings.edit']))

function tabLinks() {
  return screen
    .getByTestId('settings-group-tabs')
    .querySelectorAll('a')
}

describe('settings group tabs', () => {
  it('titles the page with the group and lists both tabs, marking the current one', () => {
    render(
      <CompanySection
        title="Tax"
        group="accounting-tax"
        tab="/settings/company/tax"
        permission="company.view"
      >
        <p>body</p>
      </CompanySection>,
    )

    expect(screen.getByRole('heading', { name: 'Accounting & tax' })).toBeInTheDocument()
    const links = Array.from(tabLinks())
    expect(links.map((a) => a.textContent)).toEqual(['Accounting', 'Tax'])
    expect(links.map((a) => a.getAttribute('href'))).toEqual([
      '/settings/company/accounting',
      '/settings/company/tax',
    ])
    expect(links[1].getAttribute('aria-current')).toBe('page')
    expect(links[0].getAttribute('aria-current')).toBeNull()
  })

  it('offers a tax advisor only the Tax tab', () => {
    seedCompany(['company.view', 'audit.view'])
    render(
      <CompanySection
        title="Tax"
        group="accounting-tax"
        tab="/settings/company/tax"
        permission="company.view"
      >
        <p>body</p>
      </CompanySection>,
    )

    expect(Array.from(tabLinks()).map((a) => a.textContent)).toEqual(['Tax'])
  })

  it('lists General and Bank accounts for the Company group', () => {
    render(
      <CompanySection title="Company" group="company" tab="/settings/company">
        <p>body</p>
      </CompanySection>,
    )
    expect(Array.from(tabLinks()).map((a) => a.textContent)).toEqual([
      'General',
      'Bank accounts',
    ])
  })
})

describe('width', () => {
  it('keeps a short form at a readable width and lets a wide screen use the window', () => {
    const { container, rerender } = render(
      <CompanySection title="Number series" permission="company.view">
        <p>body</p>
      </CompanySection>,
    )
    expect((container.firstChild as HTMLElement).className).toContain('max-w-3xl')

    rerender(
      <CompanySection title="Audit log" permission="company.view" width="wide">
        <p>body</p>
      </CompanySection>,
    )
    expect((container.firstChild as HTMLElement).className).not.toContain('max-w')
  })
})
