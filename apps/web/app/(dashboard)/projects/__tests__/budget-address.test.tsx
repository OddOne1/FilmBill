import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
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
vi.mock('next/navigation', () => ({
  usePathname: () => '/projects/p1/budgets/b1',
  useParams: () => ({ id: 'p1', budgetId: 'b1' }),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}))

import { api } from '@/lib/api'
import BudgetPage from '../[id]/budgets/[budgetId]/page'
import { ALL_PERMISSIONS, makeCalculated, makeLedger, makeSheet, makeTracking, seedCompany } from './fixtures'

/**
 * UI-3 part 5 (D202): the budget page keeps its tab and its phase in the
 * address. A reload is a render with the query string.
 */

beforeEach(() => {
  vi.clearAllMocks()
  seedCompany(ALL_PERMISSIONS)
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/budgets/b1') return makeSheet() as never
    if (path === '/budgets/b1/calculated') return makeCalculated() as never
    if (path === '/budgets/b1/tracking') return makeTracking() as never
    if (path.startsWith('/budgets/b1/ledger')) return makeLedger() as never
    if (path.startsWith('/parties')) return { parties: [], total: 0, limit: 200, offset: 0 } as never
    return [] as never
  })
})

describe('the budget page after a reload', () => {
  it('?tab=costs opens the Costs tab', async () => {
    window.history.replaceState(null, '', '/projects/p1/budgets/b1?tab=costs')
    render(<BudgetPage />)
    expect(await screen.findByTestId('costs-tab')).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Costs' })).toHaveAttribute('aria-selected', 'true')
  })

  it('?phase=actual opens the sheet on Spent', async () => {
    window.history.replaceState(null, '', '/projects/p1/budgets/b1?phase=actual')
    render(<BudgetPage />)
    await screen.findByTestId('phase-sheet')
    expect(screen.getByTestId('phase-actual')).toHaveAttribute('aria-checked', 'true')
    expect(screen.getByTestId('phase-estimate')).toHaveAttribute('aria-checked', 'false')
  })

  it('choosing a phase writes it; an unknown phase falls back to the estimate', async () => {
    window.history.replaceState(null, '', '/projects/p1/budgets/b1?phase=nonsense')
    render(<BudgetPage />)
    await screen.findByTestId('budget-sheet')
    expect(screen.getByTestId('phase-estimate')).toHaveAttribute('aria-checked', 'true')
    fireEvent.click(screen.getByTestId('phase-efc'))
    await waitFor(() => expect(new URLSearchParams(window.location.search).get('phase')).toBe('efc'))
  })
})
