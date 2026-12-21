/**
 * The Overview's money card: Sold, Billed, Cost and the margin of the whole
 * project, from the API's figures. Rendered with the real component and the
 * real catalogues; the API is the one thing stood in, and what it answers is
 * what is asserted on screen: the numbers as sent (the card computes none),
 * "No quote yet" / "No budget yet" where a part does not exist (never 0), the
 * status in words, nothing at all for a role that sees no money, and the
 * German words.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, within } from '@testing-library/react'

vi.mock('next/navigation', () => ({
  usePathname: () => '/projects/p1',
  useRouter: () => ({ refresh: vi.fn(), push: vi.fn() }),
}))
vi.mock('@/lib/api', () => ({
  api: { get: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  ApiError: class ApiError extends Error {},
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { MoneyCard } from '../money-card'
import { makeProject } from '@/app/(dashboard)/projects/__tests__/fixtures'
import type { ProjectFigures, StopFigures } from '@/types'

const NO_INVOICES = { count: 0, invoiced_net: '0.00', credited_net: '0.00', invoiced_gross: '0.00', paid: '0.00', open: '0.00', overdue: '0.00' }

function total(extra: Partial<StopFigures> = {}): StopFigures {
  return {
    stop_id: null, name: null, budget: null,
    quotes: { count: 0, quoted_net: '0.00', accepted_net: '0.00' }, invoices: NO_INVOICES,
    sold: { source: 'none', quoted_net: '0.00', from_budget_net: '0.00', extras_agreed_net: '0.00', total_net: null },
    billed: { invoiced_net: '0.00', credited_net: '0.00', billed_net: '0.00', paid: '0.00', open: '0.00', overdue: '0.00', to_bill_net: null, billed_above_sold: false },
    margin: null, status: { level: 'none' },
    ...extra,
  }
}

const BUDGET = {
  budget_id: 'b1', budget_name: 'Budget', budget_count: 1, baseline_net: '10000.00', net_with_extras: '10500.00',
  estimate_cost: '6000.00', extras_proposed: '0.00', extras_accepted: '500.00', committed_open: '0.00',
  actual: '3000.00', remaining: '3500.00', forecast_cost: '6500.00', forecast_margin: '4000.00',
}

const FULL = total({
  budget: BUDGET,
  sold: { source: 'quotes', quoted_net: '10000.00', from_budget_net: '0.00', extras_agreed_net: '500.00', total_net: '10500.00' },
  billed: { invoiced_net: '5000.00', credited_net: '0.00', billed_net: '5000.00', paid: '2000.00', open: '3000.00', overdue: '0.00', to_bill_net: '5500.00', billed_above_sold: false },
  margin: { forecast_net: '4000.00', forecast_percent: '38.1', so_far_net: '2000.00', so_far_percent: '40.0' },
  status: { level: 'over', over_by: '500.00', spent_percent: '50.0' },
})

function serve(figures: StopFigures) {
  const body: ProjectFigures = {
    currency: 'EUR', stops: [], project_level: figures, total: figures,
    overall_quoted_net: null, stops_quoted_net: null, difference_net: null,
  }
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/projects/p1/stops/figures') return body as never
    throw new Error(`unexpected ${path}`)
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  window.history.replaceState(null, '', '/projects/p1')
})

describe('The Overview money card', () => {
  it('shows what was sold, billed and what it costs, the margin, and the status in words', async () => {
    serve(FULL)
    render(<MoneyCard project={makeProject()} />)
    expect(await screen.findByTestId('money-sold-value')).toHaveTextContent('10,500.00')
    expect(screen.getByTestId('money-billed-value')).toHaveTextContent('5,000.00')
    expect(screen.getByTestId('money-to-bill')).toHaveTextContent('5,500.00')
    expect(screen.getByTestId('money-cost-value')).toHaveTextContent('6,500.00')
    expect(screen.getByTestId('money-margin')).toHaveTextContent('4,000.00')
    expect(screen.getByTestId('money-margin')).toHaveTextContent('38.1')
    expect(screen.getByTestId('fig-status')).toHaveTextContent('Over budget')
    expect(screen.getByTestId('money-sentence')).toHaveTextContent('500.00')
  })

  it('says "No quote yet" and "No budget yet" instead of showing zero, and still draws the card', async () => {
    serve(total())
    render(<MoneyCard project={makeProject()} />)
    expect(await screen.findByTestId('money-sold-value')).toHaveTextContent('No quote yet')
    expect(screen.getByTestId('money-sold-value')).not.toHaveTextContent('0.00')
    expect(screen.getByTestId('money-cost-value')).toHaveTextContent('No budget yet')
    expect(screen.getByTestId('money-margin')).toHaveTextContent('Needs a quote')
    expect(screen.queryByTestId('fig-status')).toBeNull()
  })

  it('says a sold budget is from the budget, and "billed above the quote" instead of a negative', async () => {
    serve(
      total({
        budget: BUDGET,
        sold: { source: 'budget', quoted_net: '0.00', from_budget_net: '10000.00', extras_agreed_net: '0.00', total_net: '10000.00' },
        billed: { invoiced_net: '12000.00', credited_net: '0.00', billed_net: '12000.00', paid: '0.00', open: '12000.00', overdue: '0.00', to_bill_net: '0.00', billed_above_sold: true },
      }),
    )
    render(<MoneyCard project={makeProject()} />)
    expect(await screen.findByTestId('money-sold')).toHaveTextContent('From the budget')
    expect(screen.getByTestId('money-to-bill')).toHaveTextContent('Billed above the quote')
  })

  it('draws nothing at all for a role that sees none of the three parts', async () => {
    serve(total({ budget: null, quotes: null, invoices: null, sold: null, billed: null, margin: null }))
    const { container } = render(<MoneyCard project={makeProject()} />)
    await vi.waitFor(() => expect(api.get).toHaveBeenCalled())
    expect(container).toBeEmptyDOMElement()
  })

  it('opens the tab where each group is worked on', async () => {
    serve(FULL)
    render(<MoneyCard project={makeProject()} />)
    fireEvent.click(await screen.findByTestId('money-billed'))
    expect(window.location.search).toContain('tab=documents')
    expect(window.location.search).toContain('sub=invoices')
    fireEvent.click(screen.getByTestId('money-cost'))
    expect(window.location.search).toContain('tab=budgets')
  })

  it('opens the details with the figures the card leaves out, as a labelled toggle', async () => {
    serve(FULL)
    render(<MoneyCard project={makeProject()} />)
    const toggle = await screen.findByRole('button', { name: 'Show details' })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(toggle)
    expect(screen.getByRole('button', { name: 'Hide details' })).toHaveAttribute('aria-expanded', 'true')
    expect(within(screen.getByTestId('figure-details')).getByTestId('det-paid')).toHaveTextContent('2,000.00')
  })

  it('says so when the figures cannot be loaded', async () => {
    vi.mocked(api.get).mockRejectedValue(new Error('boom'))
    render(<MoneyCard project={makeProject()} />)
    expect(await screen.findByTestId('money-failed')).toBeInTheDocument()
  })

  it('is in German with the words Verkauft, Verrechnet, Kosten, Marge, and Sie-neutral sentences', async () => {
    serve(FULL)
    render(
      <I18nProvider locale="de" messages={de as Messages}>
        <MoneyCard project={makeProject()} />
      </I18nProvider>,
    )
    await screen.findByTestId('money-sold-value')
    const card = screen.getByTestId('money-card')
    for (const word of ['Geld', 'Verkauft', 'Verrechnet', 'Kosten', 'Marge', 'Über dem Budget', 'Noch zu verrechnen']) {
      expect(card).toHaveTextContent(word)
    }
    expect(screen.getByTestId('money-sentence')).toHaveTextContent('über der Kostenschätzung')
    // German number format, from the same amounts.
    expect(screen.getByTestId('money-sold-value')).toHaveTextContent('10.500,00')
  })
})
