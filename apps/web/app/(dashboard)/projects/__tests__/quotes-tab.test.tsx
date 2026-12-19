import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/projects/p1',
  useParams: () => ({ id: 'p1' }),
  useRouter: () => ({ push: vi.fn() }),
}))

import { api } from '@/lib/api'
import ProjectDetailPage from '../[id]/page'
import { BudgetQuotesLine } from '@/components/quotes/quotes-list'
import { makeProject, seedCompany } from './fixtures'

/**
 * Project → Quotes (Q1): drawn for the people who see budget prices
 * (`quotes.view`), absent for staff. Gated on the fetched project name, so
 * "absent" is never "not loaded yet" (rule 17b).
 */

const quote = {
  id: 'q1', chain_id: 'q1', number: 'AN-2026-0014', version: 2, status: 'sent', display_status: 'sent', withdrawn: false,
  customer_name: 'ORF Enterprise', project_id: 'p1', project_name: 'Fetched project 1000m', budget_id: 'b1', budget_name: 'Estimate',
  net: '3990.00', gross: '4788.00', currency: 'EUR', document_date: '2026-12-04', valid_until: '2027-01-03', created_at: '2026-12-04T08:00:00Z',
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/projects/p1') return makeProject({ name: 'Fetched project 1000m' }) as never
    if (path.startsWith('/quotes')) return { quotes: [quote] } as never
    return [] as never
  })
})

/** The project's Documents tab, then the sub tab named (only drawn when there is more than one). */
function openDocuments(sub: string) {
  fireEvent.click(screen.getByRole('tab', { name: 'Documents' }))
  const row = screen.queryByRole('tab', { name: sub })
  if (row) fireEvent.click(row)
}

describe('the Quotes tab', () => {
  it('is absent for staff', async () => {
    seedCompany(['projects.view', 'locations.view'])
    render(<ProjectDetailPage />)
    await screen.findByText('Fetched project 1000m')
    expect(screen.getByRole('tab', { name: 'Calendar' })).toBeTruthy()
    expect(screen.queryByRole('tab', { name: 'Quotes' })).toBeNull()
  })

  it("lists the project's quotes, and says why a reader cannot create one", async () => {
    seedCompany(['projects.view', 'budgets.view', 'quotes.view'])
    render(<ProjectDetailPage />)
    await screen.findByText('Fetched project 1000m')
    openDocuments('Quotes')
    expect((await screen.findByTestId('quote-row')).textContent).toContain('AN-2026-0014')
    expect(vi.mocked(api.get)).toHaveBeenCalledWith('/quotes?project_id=p1')
    expect((screen.getByTestId('create-quote') as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByTestId('create-quote-reason').textContent).toContain('quote editing permission')
  })
})

describe('Quotes from this budget', () => {
  it('names each quote with its version and status', async () => {
    seedCompany(['projects.view', 'budgets.view', 'quotes.view'])
    render(<BudgetQuotesLine budgetId="b1" />)
    expect((await screen.findByTestId('budget-quotes')).textContent).toBe('Quotes from this budget: AN-2026-0014 · Version 2 (sent)')
    expect(vi.mocked(api.get)).toHaveBeenCalledWith('/quotes?budget_id=b1')
  })
})
