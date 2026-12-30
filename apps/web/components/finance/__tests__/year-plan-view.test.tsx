/**
 * The year plan page: it draws the server's figures for the basis chosen and
 * computes none, sends what a person typed as the API reads it, and saves
 * nothing when nothing was changed. Only the API is replaced.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, within, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { SWRConfig } from 'swr'

const server = vi.hoisted(() => ({
  plan: {} as Record<string, unknown>,
  gets: [] as string[],
  puts: [] as [string, unknown][],
  posts: [] as [string, unknown][],
}))

vi.mock('next/navigation', () => ({ usePathname: () => '/finance/year-plan', useRouter: () => ({ refresh: vi.fn(), push: vi.fn() }) }))
vi.mock('@/lib/api', () => ({
  ApiError: class extends Error {},
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  api: {
    get: vi.fn(async (path: string) => {
      server.gets.push(path)
      return server.plan
    }),
    put: vi.fn(async (path: string, body: unknown) => {
      server.puts.push([path, body])
    }),
    post: vi.fn(async (path: string, body: unknown) => {
      server.posts.push([path, body])
    }),
    delete: vi.fn(),
  },
}))

import { useCompanyStore } from '@/stores/company-store'
import { financePageAt } from '@/lib/finance-pages'
import { typedAmount } from '../year-plan-dialogs'
import { YearPlanView } from '../year-plan-view'

const cell = (month: number, over: Record<string, unknown> = {}) => ({
  month,
  net: '0.00',
  gross: '0.00',
  edited: false,
  auto_net: '0.00',
  auto_gross: '0.00',
  items: [] as unknown[],
  ...over,
})
const months = (fill: (month: number) => Record<string, unknown> = () => ({})) =>
  Array.from({ length: 12 }, (_, i) => cell(i + 1, fill(i + 1)))
const twelve = (value: string) => Array.from({ length: 12 }, () => value)
const totals = (net: string, gross: string) => ({ net: twelve(net), gross: twelve(gross), total_net: net, total_gross: gross })

const plan = () => ({
  year: 2027,
  currency: 'EUR',
  currencies: ['EUR'],
  starting_balance: '22000.00',
  include_sent_quotes: false,
  project_tax_rate: null,
  current_month: 0,
  rows: [
    {
      key: 'invoices',
      kind: 'invoices',
      direction: 'in',
      label: '',
      entry_id: null,
      total_net: '18000.00',
      total_gross: '21600.00',
      cells: months((m) =>
        m === 2
          ? { net: '18000.00', gross: '21600.00', auto_net: '18000.00', auto_gross: '21600.00', items: [{ label: 'RE-7 · ORF', net: '18000.00', gross: '21600.00' }] }
          : {},
      ),
    },
  ],
  total_in: totals('18000.00', '21600.00'),
  total_out: totals('0.00', '0.00'),
  result: totals('18000.00', '21600.00'),
  balance: { net: twelve('-500.00'), gross: twelve('3100.00') },
  sent_net: '31500.00',
  sent_gross: '37800.00',
  entries: [],
})

function view(can: (permission: string) => boolean = () => true) {
  useCompanyStore.setState({ activeCompanyId: 'c1', companies: [], loaded: true, can } as never)
  return render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      <YearPlanView />
    </SWRConfig>,
  )
}

beforeEach(() => {
  server.plan = plan()
  server.gets = []
  server.puts = []
  server.posts = []
  window.history.replaceState(null, '', '/finance/year-plan?year=2027')
})

describe('YearPlanView', () => {
  it('shows the figures of the chosen basis, as sent', async () => {
    view()
    const row = await screen.findByTestId('year-row-invoices')
    expect(within(row).getByRole('button', { name: 'Invoices, February' }).textContent).toBe('18,000.00')
    expect(screen.getByTestId('year-plan-balance').textContent).toContain('-500.00')
    expect(screen.getByTestId('year-plan-start').textContent).toContain('22,000.00')
    expect(server.gets[0]).toBe('/year-plan?year=2027')

    await userEvent.click(screen.getByRole('checkbox', { name: 'With taxes' }))
    await waitFor(() => expect(within(row).getByRole('button', { name: 'Invoices, February' }).textContent).toBe('21,600.00'))
    expect(screen.getByTestId('year-plan-balance').textContent).toContain('3,100.00')
    expect(screen.getByRole('status').textContent).toContain('Project costs are without tax')
  })

  it('types over one month, and saves nothing when nothing was changed', async () => {
    view()
    await userEvent.click(await screen.findByRole('button', { name: 'Invoices, February' }))
    expect(screen.getByText('RE-7 · ORF')).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(server.puts).toEqual([])

    await userEvent.click(screen.getByRole('button', { name: 'Invoices, March' }))
    await userEvent.type(screen.getByLabelText('Amount without tax (EUR)'), '1.500,50')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() =>
      expect(server.puts).toEqual([
        ['/year-plan/cells', { year: 2027, currency: 'EUR', row_key: 'invoices', month: 3, net: '1500.50', gross: null }],
      ]),
    )
  })

  it('adds a fixed cost with the months it runs in', async () => {
    view()
    await userEvent.click(await screen.findByRole('button', { name: 'Add cost' }))
    await userEvent.type(screen.getByLabelText('Name'), 'Salaries')
    await userEvent.type(screen.getByLabelText('Amount without tax (EUR)'), '9800')
    await userEvent.selectOptions(screen.getByLabelText('How often'), 'salary14')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() =>
      expect(server.posts).toEqual([
        [
          '/year-plan/entries',
          {
            direction: 'out',
            label: 'Salaries',
            currency: 'EUR',
            amount: '9800',
            tax_rate: '0',
            frequency: 'salary14',
            first_month: '2027-01-01',
            last_month: null,
            extra_month_1: 6,
            extra_month_2: 11,
          },
        ],
      ]),
    )
  })

  it('counts sent quotes only when switched on, keeping the other settings', async () => {
    view()
    await userEvent.click(await screen.findByRole('checkbox', { name: /Count sent quotes .*31,500\.00/ }))
    await waitFor(() =>
      expect(server.puts).toEqual([
        [
          '/year-plan/settings',
          { year: 2027, currency: 'EUR', starting_balance: '22000.00', include_sent_quotes: true, project_tax_rate: null },
        ],
      ]),
    )
  })

  it('tells anybody else who may see it, and asks the server nothing', () => {
    view((permission) => permission === 'finance.view')
    expect(screen.getByText(/The year plan is for owners, admins and accountants/)).toBeTruthy()
    expect(server.gets).toEqual([])
  })
})

describe('typedAmount', () => {
  it.each([
    ['22.000', '22000'],
    ['22.000,50', '22000.50'],
    ['22000.50', '22000.50'],
    [' 1 200 ', '1200'],
    ['-3.500,00', '-3500.00'],
    ['12,5', '12.5'],
  ])('reads %s as %s', (typed, sent) => {
    expect(typedAmount(typed)).toBe(sent)
  })
})

describe('the year plan address', () => {
  it('is its own page, although it lies under the overview', () => {
    expect(financePageAt('/finance/year-plan')?.key).toBe('year-plan')
    expect(financePageAt('/finance')?.key).toBe('overview')
  })
})
