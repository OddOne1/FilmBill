/**
 * The Budget overview widget: it draws the server's figures and computes none,
 * asks for the project it was set to, keeps currencies apart, and reads the
 * same in German. Rendered through the real provider and the real catalogues;
 * only the API client is replaced.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { SWRConfig } from 'swr'

const server = vi.hoisted(() => ({
  body: { totals: [], rows: [], truncated: false, unavailable: 0 } as Record<string, unknown>,
  fails: false,
  gets: [] as string[],
}))

vi.mock('next/navigation', () => ({ usePathname: () => '/', useRouter: () => ({ refresh: vi.fn() }) }))
vi.mock('@/lib/api', () => ({
  ApiError: class extends Error {},
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  api: {
    get: vi.fn(async (path: string) => {
      server.gets.push(path)
      if (server.fails) throw new Error('boom')
      return server.body
    }),
  },
}))

import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { useCompanyStore } from '@/stores/company-store'
import { BudgetOverviewWidget } from '../widgets/budget-overview'

const row = (over: Record<string, unknown>) => ({
  budget_id: 'b1',
  project_id: 'p1',
  project_name: 'Spot Sommer',
  name: 'Estimate',
  currency: 'EUR',
  closed: false,
  estimate_cost: '1000.00',
  actual: '400.00',
  exposure: '400.00',
  efc: '1000.00',
  variance: '0.00',
  over_budget: false,
  actual_percent: '40.00',
  price: '1500.00',
  forecast_margin: '500.00',
  forecast_margin_percent: '33.33',
  ...over,
})
const total = (over: Record<string, unknown>) => ({
  currency: 'EUR',
  budgets: 1,
  over_budget: 0,
  estimate_cost: '1000.00',
  actual: '400.00',
  exposure: '400.00',
  efc: '1000.00',
  variance: '0.00',
  actual_percent: '40.00',
  price: '1500.00',
  forecast_margin: '500.00',
  forecast_margin_percent: '33.33',
  ...over,
})

function view(settings: Record<string, string | number> = { rows: 5, project: 'all' }, language: 'en' | 'de' = 'en') {
  const widget = <BudgetOverviewWidget settings={settings} />
  return render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      {language === 'de' ? (
        <I18nProvider locale="de" messages={de as Messages}>
          {widget}
        </I18nProvider>
      ) : (
        widget
      )}
    </SWRConfig>,
  )
}

beforeEach(() => {
  server.body = { totals: [], rows: [], truncated: false, unavailable: 0 }
  server.fails = false
  server.gets.length = 0
  useCompanyStore.setState({ activeCompanyId: 'c1' } as never)
})

describe('the Budget overview widget', () => {
  it('shows what is spent of the estimate with the amounts the server sent', async () => {
    server.body = { totals: [total({})], rows: [row({})], truncated: false, unavailable: 0 }
    view()
    expect((await screen.findAllByText(/€400\.00 of €1,000\.00/)).length).toBe(2)
    expect(screen.getByText(/\(40\s%\)/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Spot Sommer · Estimate/ })).toHaveAttribute('href', '/projects/p1/budgets/b1')
  })

  it('says when a budget is over its estimate, with the server\'s difference', async () => {
    server.body = {
      totals: [total({ over_budget: 1, variance: '-300.00', actual: '1300.00', actual_percent: '130.00' })],
      rows: [row({ over_budget: true, variance: '-300.00', actual: '1300.00', actual_percent: '130.00' })],
      truncated: false,
      unavailable: 0,
    }
    view()
    expect(await screen.findByText('Over the estimate, difference -€300.00')).toBeInTheDocument()
    expect(screen.getByText('1 budget is over its estimate.')).toBeInTheDocument()
  })

  it('keeps currencies apart and names each one', async () => {
    server.body = {
      totals: [total({}), total({ currency: 'CHF', estimate_cost: '2000.00', actual: '0.00', actual_percent: '0.00' })],
      rows: [],
      truncated: false,
      unavailable: 1,
    }
    view()
    expect(await screen.findByText('CHF')).toBeInTheDocument()
    expect(screen.getByText('EUR')).toBeInTheDocument()
    expect(screen.getByText(/CHF\s?0\.00 of CHF\s?2,000\.00/)).toBeInTheDocument()
    expect(screen.getByText('1 budget could not be calculated and is left out.')).toBeInTheDocument()
  })

  it('asks for the project it was set to, and for all projects otherwise', async () => {
    view({ rows: 5, project: 'p9' })
    await waitFor(() => expect(server.gets).toContain('/dashboard/budget-overview?project_id=p9'))
    view({ rows: 5, project: 'all' })
    await waitFor(() => expect(server.gets).toContain('/dashboard/budget-overview'))
  })

  it('shows only as many budgets as the rows option and says how many are left', async () => {
    server.body = {
      totals: [total({ budgets: 3 })],
      rows: [row({ budget_id: 'b1', name: 'One' }), row({ budget_id: 'b2', name: 'Two' }), row({ budget_id: 'b3', name: 'Three' })],
      truncated: false,
      unavailable: 0,
    }
    view({ rows: 3, project: 'all' })
    expect(await screen.findByText(/Spot Sommer · Three/)).toBeInTheDocument()
    expect(screen.queryByText(/more budget/)).not.toBeInTheDocument()
  })

  it('says how many budgets are not shown when the rows option is smaller', async () => {
    server.body = {
      totals: [total({ budgets: 4 })],
      rows: [1, 2, 3, 4].map((n) => row({ budget_id: `b${n}`, name: `B${n}` })),
      truncated: false,
      unavailable: 0,
    }
    view({ rows: 3, project: 'all' })
    expect(await screen.findByText(/1 more budget not shown/)).toBeInTheDocument()
    expect(screen.queryByText(/Spot Sommer · B4/)).not.toBeInTheDocument()
  })

  it('says there is nothing yet instead of showing zeros', async () => {
    view()
    expect(await screen.findByText('No open budgets yet.')).toBeInTheDocument()
    view({ rows: 5, project: 'p1' })
    expect(await screen.findByText('This project has no budget yet.')).toBeInTheDocument()
  })

  it('offers a retry when the figures cannot be loaded', async () => {
    server.fails = true
    view()
    expect(await screen.findByText('This widget could not be loaded.')).toBeInTheDocument()
    server.fails = false
    server.body = { totals: [total({})], rows: [row({})], truncated: false, unavailable: 0 }
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect((await screen.findAllByText(/of €1,000\.00/)).length).toBeGreaterThan(0)
  })

  it('reads in German with the German number format', async () => {
    server.body = { totals: [total({})], rows: [row({})], truncated: false, unavailable: 0 }
    view({ rows: 5, project: 'all' }, 'de')
    expect((await screen.findAllByText(/€\s400,00 von €\s1\.000,00/)).length).toBe(2)
    expect(screen.getByText(/\(40\s%\)/)).toBeInTheDocument()
  })
})
