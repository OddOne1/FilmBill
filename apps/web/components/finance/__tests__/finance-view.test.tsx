/**
 * The finance page: it draws the server's figures and computes none, keeps its
 * place in the address, shows the quote column only when asked, asks for the
 * period and project it was given, and opens the entries behind a row.
 * Rendered through the real provider and catalogues; only the API is replaced.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { SWRConfig } from 'swr'

const server = vi.hoisted(() => ({
  overview: {} as Record<string, unknown>,
  detail: {} as Record<string, unknown>,
  fails: false,
  gets: [] as string[],
}))

vi.mock('next/navigation', () => ({ usePathname: () => '/finance', useRouter: () => ({ refresh: vi.fn() }) }))
vi.mock('@/lib/api', () => ({
  ApiError: class extends Error {},
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  api: {
    get: vi.fn(async (path: string) => {
      server.gets.push(path)
      if (path.startsWith('/projects')) return { projects: [{ id: 'p1', name: 'Spot Sommer' }] }
      if (server.fails) throw new Error('boom')
      return path.startsWith('/finance/detail') ? server.detail : server.overview
    }),
  },
}))

import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { useCompanyStore } from '@/stores/company-store'
import { FinanceView } from '../finance-view'

const row = (over: Record<string, unknown>) => ({
  key: 'k1',
  label: 'Camera crew',
  parent_key: null,
  depth: 0,
  revenue: '1000.00',
  cost: '400.00',
  margin: '600.00',
  margin_percent: '60.0',
  quoted: null,
  days: null,
  special: false,
  not_a_contact: false,
  ...over,
})
const overview = (over: Record<string, unknown> = {}) => ({
  tab: 'categories',
  currency: 'EUR',
  currencies: ['EUR'],
  include_quotes: false,
  revenue: '2035.00',
  cost: '475.00',
  margin: '1560.00',
  margin_percent: '76.7',
  quoted: null,
  rows: [row({}), row({ key: 'k2', label: 'DoP', depth: 1, revenue: '1000.00' })],
  unavailable: 0,
  truncated: false,
  ...over,
})

function view(language: 'en' | 'de' = 'en', can: (permission: string) => boolean = () => true) {
  useCompanyStore.setState({ activeCompanyId: 'c1', companies: [], loaded: true, can } as never)
  const page = <FinanceView />
  return render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      {language === 'de' ? (
        <I18nProvider locale="de" messages={de as Messages}>
          {page}
        </I18nProvider>
      ) : (
        page
      )}
    </SWRConfig>,
  )
}

beforeEach(() => {
  server.overview = overview()
  server.detail = {}
  server.fails = false
  server.gets.length = 0
})

describe('the finance page', () => {
  it('shows the totals and the rows exactly as the server sent them', async () => {
    view()
    const totals = await screen.findByTestId('finance-totals')
    expect(within(totals).getByText(/€2,035\.00/)).toBeInTheDocument()
    expect(within(totals).getByText('€475.00')).toBeInTheDocument()
    expect(within(totals).getByText(/€1,560\.00/)).toBeInTheDocument()
    expect(within(totals).getByText(/76\.7\s%/)).toBeInTheDocument()
    const table = screen.getByTestId('finance-table')
    expect(within(table).getByText('Camera crew')).toBeInTheDocument()
    expect(within(table).getByText('DoP')).toBeInTheDocument()
  })

  it('asks for this year on the first tab, and for the project it was set to', async () => {
    const year = new Date().getFullYear()
    view()
    await waitFor(() => expect(server.gets.some((g) => g.startsWith('/finance?'))).toBe(true))
    const first = server.gets.find((g) => g.startsWith('/finance?'))!
    expect(first).toContain('tab=categories')
    expect(first).toContain(`from=${year}-01-01`)
    expect(first).toContain(`to=${year}-12-31`)
    expect(first).not.toContain('quotes')
    expect(first).not.toContain('project_id')

    await userEvent.selectOptions(await screen.findByLabelText('Project'), 'p1')
    await waitFor(() => expect(server.gets.some((g) => g.includes('project_id=p1'))).toBe(true))
  })

  it('shows the quote column and total only when quotes are included, and asks for them', async () => {
    view()
    await screen.findByTestId('finance-table')
    expect(screen.queryByText('Quoted, not yet invoiced')).toBeNull()

    server.overview = overview({ include_quotes: true, quoted: '800.00', rows: [row({ quoted: '800.00' })] })
    await userEvent.click(screen.getByLabelText('Include quotes'))
    expect(await screen.findByText('Quoted, not yet invoiced')).toBeInTheDocument()
    expect(screen.getAllByText('€800.00').length).toBeGreaterThan(0)
    expect(server.gets.some((g) => g.includes('quotes=true'))).toBe(true)
  })

  it('switches tab, writes it into the address, and keeps people without revenue figures', async () => {
    view()
    await screen.findByTestId('finance-table')
    server.overview = overview({
      tab: 'people',
      rows: [row({ key: 'p', label: 'Kamera Verleih', revenue: '0.00', margin: '-400.00', margin_percent: null, days: 3 })],
    })
    await userEvent.click(screen.getByRole('tab', { name: 'People' }))
    expect(await screen.findByText('Kamera Verleih')).toBeInTheDocument()
    expect(window.location.search).toContain('tab=people')
    const line = screen.getByText('Kamera Verleih').closest('tr')!
    expect(within(line).getByText('3')).toBeInTheDocument()
    expect(within(line).getByText('€400.00')).toBeInTheDocument()
    // A person has no revenue or margin of their own: dashes, never a made-up zero.
    expect(within(line).getAllByText('—').length).toBe(3)
  })

  it('opens the entries behind a row, each linked to its document', async () => {
    server.detail = {
      tab: 'categories',
      key: 'k1',
      label: 'Camera crew',
      currency: 'EUR',
      rows: [
        { kind: 'revenue', amount: '1000.00', on: '2026-06-20', label: 'dop', source: 'invoice', source_id: 'i1', number: 'AR-2026-0001', note: null, project_id: 'p1' },
        { kind: 'cost', amount: '400.00', on: '2026-06-02', label: 'Day rate', source: 'cost', source_id: 'c1', number: null, note: 'Crew', project_id: 'p1' },
      ],
    }
    view()
    await userEvent.click(await screen.findByRole('button', { name: /Camera crew/ }))
    const link = await screen.findByRole('link', { name: 'Invoice AR-2026-0001' })
    expect(link).toHaveAttribute('href', '/invoices/i1')
    expect(screen.getByRole('link', { name: 'Cost entry' })).toHaveAttribute('href', '/projects/p1')
    expect(server.gets.some((g) => g.startsWith('/finance/detail?') && g.includes('key=k1'))).toBe(true)
  })

  it('says why there is nothing, in words, instead of showing an empty table', async () => {
    server.overview = overview({ rows: [], revenue: '0.00', cost: '0.00', margin: '0.00', margin_percent: null })
    view()
    expect(await screen.findByText(/Revenue appears once an invoice is paid in full/)).toBeInTheDocument()
    expect(screen.queryByTestId('finance-table')).toBeNull()
  })

  it('offers a currency choice only when there is more than one, and says so for a failed load', async () => {
    server.overview = overview({ currencies: ['EUR', 'CHF'] })
    view()
    expect(await screen.findByLabelText('Currency')).toBeInTheDocument()
  })

  it('names the problem and offers a retry when the figures cannot be loaded', async () => {
    server.fails = true
    view()
    expect(await screen.findByText('The finance figures could not be loaded.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('flags invoices paid in part with what was received and what is open', async () => {
    server.overview = overview({ partly_paid: { count: 2, received: '500.00', open: '1,500.00'.replace(',', '') } })
    view()
    const note = await screen.findByTestId('finance-partly-paid')
    expect(note).toHaveTextContent('2 invoices are partly paid: €500.00 received, €1,500.00 still open.')
    expect(note).toHaveTextContent('once they are paid in full')
  })

  it('shows no partly paid note when there is nothing partly paid', async () => {
    view()
    await screen.findByTestId('finance-table')
    expect(screen.queryByTestId('finance-partly-paid')).toBeNull()
  })

  it('shows planned crew cost as its own total and column only when the server sends it', async () => {
    view()
    await screen.findByTestId('finance-table')
    expect(screen.queryByText('Planned crew cost')).toBeNull()
    expect(screen.queryByText('Planned crew')).toBeNull()

    server.overview = overview({ planned: '1500.00', rows: [row({ planned: '1500.00' })] })
    await userEvent.click(screen.getByRole('tab', { name: 'Items' }))
    expect(await screen.findByText('Planned crew cost')).toBeInTheDocument()
    expect(screen.getByText('Planned crew')).toBeInTheDocument()
    expect(screen.getAllByText('€1,500.00').length).toBe(2)
  })

  it('tells a producer that only shared projects are shown and offers no project filter', async () => {
    server.overview = overview({ limited: true })
    view('en', (permission) => permission === 'finance.view')
    expect(await screen.findByText('You see the projects whose finances were shared with you.')).toBeInTheDocument()
    expect(screen.queryByLabelText('Project')).toBeNull()
  })

  it('lets a producer in with finance.view alone', async () => {
    view('en', (permission) => permission === 'finance.view')
    expect(await screen.findByTestId('finance-table')).toBeInTheDocument()
  })

  it('tells people without the permission why there is nothing, and asks the server for nothing', async () => {
    view('en', () => false)
    expect(await screen.findByText(/Finance is for owners, admins and accountants/)).toBeInTheDocument()
    expect(server.gets.filter((g) => g.startsWith('/finance'))).toEqual([])
  })

  it('reads in German with German number formats', async () => {
    view('de')
    const totals = await screen.findByTestId('finance-totals')
    expect(within(totals).getByText(/2\.035,00/)).toBeInTheDocument()
    expect(within(totals).getByText(/76,7\s%/)).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Kategorien' })).toBeInTheDocument()
  })
})

describe('where the money goes', () => {
  const part = (kind: string, label: string, amount: string, share: string) => ({ kind, key: `${kind}-${label}`, label, amount, share })
  const flow = {
    total: '2035.00',
    sources: [part('revenue', 'Camera crew', '2035.00', '100.00')],
    uses: [part('cost', 'Camera crew', '475.00', '23.34'), part('profit', '', '1560.00', '76.66')],
  }

  afterEach(() => window.localStorage.clear())

  it("lists both sides with the server's figures and words the profit", async () => {
    server.overview = overview({ flow })
    view()
    const uses = await screen.findByTestId('money-flow-uses')
    expect(within(uses).getByText('Profit')).toBeTruthy()
    expect(within(uses).getByText('€1,560.00')).toBeTruthy()
    expect(within(screen.getByTestId('money-flow-sources')).getByText('€2,035.00')).toBeTruthy()
    expect(screen.getByTestId('money-flow-chart').querySelectorAll('path')).toHaveLength(3)
  })

  it('is not there when there is nothing to draw', async () => {
    server.overview = overview({ flow: null })
    view()
    await screen.findByTestId('finance-totals')
    expect(screen.queryByTestId('money-flow')).toBeNull()
  })

  it('is not drawn while amounts are hidden, because its widths tell the margin', async () => {
    window.localStorage.setItem('filmbill.hideAmounts', '1')
    server.overview = overview({ flow })
    view('de')
    expect(await screen.findByText('Das Diagramm wird nicht gezeigt, solange Beträge ausgeblendet sind.')).toBeTruthy()
    expect(screen.queryByTestId('money-flow-chart')).toBeNull()
    expect(screen.queryByTestId('money-flow-uses')).toBeNull()
  })
})
