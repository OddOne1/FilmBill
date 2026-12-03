import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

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
import { formatAmount } from '@/lib/money'
import BudgetPage from '../[id]/budgets/[budgetId]/page'
import type { BudgetSheet, BudgetTracking } from '@/types'
import { ALL_PERMISSIONS, makeCalculated, makeLedger, makeSheet, makeTracking, seedCompany } from './fixtures'

/**
 * UI-3 part 2 (D199): a cost typed into the line's own Ordered or Spent
 * cell. The amounts on screen are the API's tracking rows; the test swaps
 * the tracking answer after the POST and checks the cell follows it.
 */

let tracking: BudgetTracking

function mockApi(sheet: BudgetSheet = makeSheet()) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/budgets/b1') return sheet as never
    if (path === '/budgets/b1/calculated') return makeCalculated() as never
    if (path === '/budgets/b1/tracking') return tracking as never
    if (path.startsWith('/budgets/b1/ledger')) return makeLedger() as never
    if (path.startsWith('/parties')) return { parties: [], total: 0, limit: 200, offset: 0 } as never
    return {} as never
  })
}

function gafferRow() {
  return screen.getAllByTestId('phase-line-row').find((row) => row.getAttribute('data-line') === 'l-gaffer') as HTMLElement
}

async function openPhase(phase: 'committed' | 'actual') {
  render(<BudgetPage />)
  await screen.findByTestId('budget-sheet')
  fireEvent.click(screen.getByTestId(`phase-${phase}`))
  await screen.findByTestId('phase-sheet')
}

const today = new Date().toISOString().slice(0, 10)

beforeEach(() => {
  vi.clearAllMocks()
  seedCompany(ALL_PERMISSIONS)
  tracking = makeTracking()
  mockApi()
  vi.mocked(api.post).mockResolvedValue({ duplicates: [] } as never)
})

describe('One step: the amount on the line', () => {
  it('Enter adds an order for this line, dated today, and the cell and the forecast follow the API', async () => {
    await openPhase('committed')
    const cell = within(gafferRow()).getByTestId('quick-cost-cell')
    expect(cell).toHaveTextContent(formatAmount('0.00'))
    fireEvent.click(cell)

    // No section or line dropdown and no date field on this path.
    const form = within(gafferRow()).getByTestId('quick-cost-form')
    expect(within(form).queryByRole('combobox')).not.toBeInTheDocument()
    expect(form.querySelector('input[type="date"]')).toBeNull()

    tracking = makeTracking()
    tracking.lines!['l-gaffer'] = { ...tracking.lines!['l-gaffer'], committed_open: '300.00', efc: '1800.00' }
    fireEvent.change(within(form).getByTestId('quick-cost-amount'), { target: { value: '300' } })
    fireEvent.keyDown(within(form).getByTestId('quick-cost-amount'), { key: 'Enter' })

    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/budgets/b1/commitments', {
        section_id: 's-crew',
        line_id: 'l-gaffer',
        payee_text: null,
        description: null,
        reference: null,
        amount: '300',
        commitment_date: today,
      }),
    )
    await waitFor(() => expect(within(gafferRow()).getByTestId('quick-cost-cell')).toHaveTextContent(formatAmount('300.00')))

    fireEvent.click(screen.getByTestId('phase-efc'))
    await waitFor(() =>
      expect(within(gafferRow()).getByTestId('phase-line-value')).toHaveTextContent(formatAmount('1800.00')),
    )
  })

  it('on Spent it adds an actual for the line, and a German comma is read as the decimal', async () => {
    await openPhase('actual')
    fireEvent.click(within(gafferRow()).getByTestId('quick-cost-cell'))
    const amount = within(gafferRow()).getByTestId('quick-cost-amount')
    fireEvent.change(amount, { target: { value: '1.234,50' } })
    fireEvent.keyDown(amount, { key: 'Enter' })

    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        '/budgets/b1/actuals',
        expect.objectContaining({ line_id: 'l-gaffer', section_id: 's-crew', amount: '1234.50', incurred_on: today }),
      ),
    )
  })

  it('"+ details" sends payee, description and PO number, and they are empty again next time', async () => {
    await openPhase('committed')
    fireEvent.click(within(gafferRow()).getByTestId('quick-cost-cell'))
    fireEvent.click(within(gafferRow()).getByTestId('quick-cost-details-toggle'))
    fireEvent.change(within(gafferRow()).getByTestId('quick-cost-payee'), { target: { value: 'Licht GmbH' } })
    fireEvent.change(within(gafferRow()).getByTestId('quick-cost-description'), { target: { value: 'Gaffer, 3 days' } })
    fireEvent.change(within(gafferRow()).getByTestId('quick-cost-reference'), { target: { value: 'PO-77' } })
    fireEvent.change(within(gafferRow()).getByTestId('quick-cost-amount'), { target: { value: '450' } })
    fireEvent.keyDown(within(gafferRow()).getByTestId('quick-cost-amount'), { key: 'Enter' })

    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        '/budgets/b1/commitments',
        expect.objectContaining({ payee_text: 'Licht GmbH', description: 'Gaffer, 3 days', reference: 'PO-77', amount: '450' }),
      ),
    )
    await waitFor(() => expect(within(gafferRow()).queryByTestId('quick-cost-form')).not.toBeInTheDocument())
    fireEvent.click(within(gafferRow()).getByTestId('quick-cost-cell'))
    fireEvent.click(within(gafferRow()).getByTestId('quick-cost-details-toggle'))
    expect(within(gafferRow()).getByTestId('quick-cost-payee')).toHaveValue('')
    expect(within(gafferRow()).getByTestId('quick-cost-reference')).toHaveValue('')
  })

  it('Escape cancels without saving', async () => {
    await openPhase('committed')
    fireEvent.click(within(gafferRow()).getByTestId('quick-cost-cell'))
    const amount = within(gafferRow()).getByTestId('quick-cost-amount')
    fireEvent.change(amount, { target: { value: '99' } })
    fireEvent.keyDown(amount, { key: 'Escape' })
    expect(within(gafferRow()).queryByTestId('quick-cost-form')).not.toBeInTheDocument()
    expect(api.post).not.toHaveBeenCalled()
  })
})

describe('Correcting: the entries on the line, and Void', () => {
  it('"1 entry" lists date, payee and amount, and Void sends the reason', async () => {
    await openPhase('actual')
    fireEvent.click(await within(gafferRow()).findByTestId('quick-cost-entries-link'))
    const list = within(gafferRow()).getByTestId('quick-cost-entries')
    const entry = within(list).getByTestId('quick-cost-entry')
    expect(entry).toHaveTextContent('2026-06-03')
    expect(entry).toHaveTextContent('Licht GmbH')
    expect(entry).toHaveTextContent(formatAmount('1500.00'))

    fireEvent.click(within(entry).getByTestId('quick-cost-void'))
    fireEvent.change(within(entry).getByTestId('quick-cost-void-reason'), { target: { value: 'Typed twice' } })
    fireEvent.click(within(entry).getByTestId('quick-cost-void-confirm'))
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/budgets/b1/actuals/a-gaffer/void', { reason: 'Typed twice' }),
    )
  })

  it('has no "set the total" control anywhere on the sheet', async () => {
    await openPhase('actual')
    expect(screen.queryByText(/set the total/i)).not.toBeInTheDocument()
  })
})

describe('The old dialog, read-only and closed', () => {
  it('"Add another cost…" still opens the full dialog with the place dropdown and the date', async () => {
    await openPhase('committed')
    fireEvent.click(screen.getByTestId('add-another-cost'))
    const form = await screen.findByTestId('entry-form-commitment')
    expect(within(form).getByLabelText('Where it belongs')).toBeInTheDocument()
    expect(within(form).getByLabelText('Order date')).toBeInTheDocument()
  })

  it('without the edit permission the cells are text and the sheet says why', async () => {
    seedCompany(ALL_PERMISSIONS.filter((key) => key !== 'budgets.edit'))
    await openPhase('committed')
    expect(screen.queryByTestId('quick-cost-cell')).not.toBeInTheDocument()
    expect(within(gafferRow()).getByTestId('quick-cost-value')).toBeInTheDocument()
    expect(screen.getByTestId('quick-cost-read-only')).toHaveTextContent('needs the budget edit permission')
    expect(screen.queryByTestId('add-another-cost')).not.toBeInTheDocument()
  })

  it('a closed budget keeps the "reopen first" refusal', async () => {
    mockApi(makeSheet({ locked: true, closed: true }))
    await openPhase('actual')
    expect(screen.queryByTestId('quick-cost-cell')).not.toBeInTheDocument()
    expect(screen.getByTestId('quick-cost-read-only')).toHaveTextContent('This budget is closed')
    expect(screen.getByTestId('quick-cost-read-only')).toHaveTextContent('Reopen it first.')
  })
})
