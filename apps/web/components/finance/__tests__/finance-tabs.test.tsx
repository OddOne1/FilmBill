import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn() },
  setActiveCompanyId: vi.fn(),
  ApiError: class extends Error {},
}))
const push = vi.fn()
vi.mock('next/navigation', () => ({
  usePathname: () => '/quotes/11111111-1111-1111-1111-111111111111',
  useRouter: () => ({ push }),
}))

import { FinanceTabs } from '../finance-tabs'
import { Header } from '@/components/layout/header'
import { useCompanyStore } from '@/stores/company-store'
import type { CompanySummary } from '@/types'

/** The Finance section's tabs: each page keeps its own permission. */
function seed(permissions: string[]) {
  useCompanyStore.setState({
    companies: [
      {
        id: 'a',
        legal_name: 'Klientin OG',
        trading_name: null,
        display_name: 'Klientin OG',
        default_currency: 'EUR',
        role: 'producer',
        permissions,
        expires_at: null,
      } as CompanySummary,
    ],
    activeCompanyId: 'a',
    loaded: true,
    error: null,
  })
}

const names = () => screen.queryAllByRole('tab').map((el) => el.textContent)

describe('Finance tabs', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('shows Overview, Quotes and Invoices to somebody who may open all three', () => {
    seed(['finance.view', 'quotes.view', 'invoices.view'])
    render(<FinanceTabs current="quotes" />)
    expect(names()).toEqual(['Overview', 'Quotes', 'Invoices'])
    expect(screen.getByRole('tab', { name: 'Quotes' })).toHaveAttribute('aria-selected', 'true')
  })

  it('leaves out the overview without the finance keys, and still switches', async () => {
    seed(['quotes.view', 'invoices.view'])
    render(<FinanceTabs current="quotes" />)
    expect(names()).toEqual(['Quotes', 'Invoices'])
    await userEvent.click(screen.getByRole('tab', { name: 'Invoices' }))
    expect(push).toHaveBeenCalledWith('/invoices')
  })

  it('draws no lone tab', () => {
    seed(['quotes.view'])
    render(<FinanceTabs current="quotes" />)
    expect(names()).toEqual([])
  })

  it('still offers the way on to somebody on a page they may not open', () => {
    seed(['quotes.view'])
    render(<FinanceTabs current="overview" />)
    expect(names()).toEqual(['Quotes'])
  })

  it('puts Finance in front of the trail on a quote, leading to the first page allowed', () => {
    seed(['quotes.view'])
    render(<Header onSearchOpen={() => {}} />)
    expect(screen.getByRole('link', { name: 'Finance' })).toHaveAttribute('href', '/quotes')
  })
})
