import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'
import { SWRConfig } from 'swr'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
const push = vi.fn()
vi.mock('next/navigation', () => ({
  usePathname: () => '/quotes/q1',
  useParams: () => ({}),
  useRouter: () => ({ push }),
}))

import { api } from '@/lib/api'
import type { components } from '@/types/api.gen'
import { BillingPlanPanel } from '../billing-plan'
import { Totals } from '../quote-detail'
import { INVOICE_EDIT_REASON, invoiceApi } from '../../invoices/invoice-api'
import { InvoiceDetailScreen } from '../../invoices/invoice-detail'
import { BILLER, finalizedInvoice, makeInvoice, seed, serve } from '../../invoices/__tests__/invoice-fixtures'

type Plan = components['schemas']['BillingPlanOut']

/**
 * Billing a quote in parts in the browser (P3). The web app types
 * percentages and shows what the server answers; it adds up nothing.
 */

const SUGGESTION: Plan['suggestion'] = [
  { kind: 'advance', label: 'Anzahlung 50 %', percent: '50', trigger: 'manual', due_on: null },
  { kind: 'final', label: 'Schlussrechnung', percent: null, trigger: 'manual', due_on: null },
]

const NO_PLAN: Plan = { exists: false, id: null, items: [], refusal: null, replaceable: true, service_gross: '4788.00', service_net: '3990.00', suggestion: SUGGESTION }

const WITH_PLAN: Plan = {
  exists: true,
  id: 'plan1',
  replaceable: false,
  refusal: null,
  service_gross: '4788.00',
  service_net: '3990.00',
  suggestion: SUGGESTION,
  items: [
    { id: 'it1', position: 1, kind: 'advance', label: 'Anzahlung 50 %', percent: '50', trigger: 'manual', due_on: null, net: '1995.00', gross: '2394.00', invoice: { id: 'i1', type: 'invoice', number: 'AR-2026-0001', version: 1, status: 'finalized', display_status: 'finalized', gross: '2394.00', document_date: '2026-12-08' }, blocked_reason: null },
    { id: 'it2', position: 2, kind: 'final', label: 'Schlussrechnung', percent: null, trigger: 'manual', due_on: null, net: '1995.00', gross: '2394.00', invoice: null, blocked_reason: null },
  ],
}

function panel(plan: Plan, canEdit = true, stopList?: unknown) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/quotes/q1/billing-plan') return plan as never
    if (path === '/projects/p1/stops' && stopList !== undefined) return stopList as never
    throw new Error(`unexpected GET ${path}`)
  })
  return render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      <BillingPlanPanel quoteId="q1" currency="EUR" canEdit={canEdit} projectId={stopList === undefined ? undefined : 'p1'} />
    </SWRConfig>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  seed(BILLER)
})

describe('the billing plan panel', () => {
  it('offers the 50/50 suggestion and saves exactly what was typed', async () => {
    panel(NO_PLAN)
    fireEvent.click(await screen.findByTestId('plan-start'))
    const rows = screen.getAllByTestId('plan-row')
    expect(rows).toHaveLength(2)
    expect((screen.getByLabelText('Share of invoice 1 in percent') as HTMLInputElement).value).toBe('50')
    // The final invoice has no percentage field: it takes the rest.
    expect(within(rows[1]).queryByLabelText(/Share of invoice/)).toBeNull()
    expect(within(rows[1]).getByText('the rest')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Share of invoice 1 in percent'), { target: { value: '30' } })
    vi.mocked(api.put).mockResolvedValue(WITH_PLAN as never)
    fireEvent.click(screen.getByTestId('plan-save'))
    await waitFor(() => expect(api.put).toHaveBeenCalledTimes(1))
    const [path, body] = vi.mocked(api.put).mock.calls[0] as [string, { items: Array<{ kind: string; percent: string | null }> }]
    expect(path).toBe('/quotes/q1/billing-plan')
    expect(body.items.map((i) => [i.kind, i.percent])).toEqual([
      ['advance', '30'],
      ['final', null],
    ])
  })

  it('can bill a fixed net amount instead of a share, and saves the amount with no percentage', async () => {
    panel(NO_PLAN)
    fireEvent.click(await screen.findByTestId('plan-start'))
    fireEvent.change(screen.getByLabelText('How invoice 1 is worked out'), { target: { value: 'amount' } })
    expect(screen.queryByLabelText('Share of invoice 1 in percent')).toBeNull()
    fireEvent.change(screen.getByLabelText('Net amount of invoice 1'), { target: { value: '1.250,50' } })
    vi.mocked(api.put).mockResolvedValue(WITH_PLAN as never)
    fireEvent.click(screen.getByTestId('plan-save'))
    await waitFor(() => expect(api.put).toHaveBeenCalledTimes(1))
    const [, body] = vi.mocked(api.put).mock.calls[0] as [string, { items: Array<{ kind: string; percent: string | null; amount?: string | null }> }]
    expect(body.items.map((i) => [i.kind, i.percent, i.amount ?? null])).toEqual([
      ['advance', null, '1250.50'],
      ['final', null, null],
    ])
  })

  it('shows a fixed amount as an amount, net', async () => {
    panel({ ...WITH_PLAN, items: [{ ...WITH_PLAN.items[0], label: 'Anzahlung', percent: null, amount: '1995.00' }, WITH_PLAN.items[1]] })
    const items = await screen.findAllByTestId('plan-item')
    expect(items[0].textContent).toContain('1,995.00')
    expect(items[0].textContent).toContain('net')
    expect(items[0].textContent).not.toContain('%')
  })

  it('can add a partial invoice before the final one', async () => {
    panel(NO_PLAN)
    fireEvent.click(await screen.findByTestId('plan-start'))
    fireEvent.click(screen.getByTestId('plan-add'))
    const rows = screen.getAllByTestId('plan-row')
    expect(rows).toHaveLength(3)
    expect(within(rows[1]).getByText('Partial')).toBeTruthy()
    expect(within(rows[2]).getByText('Final')).toBeTruthy()
  })

  it('shows the server’s refusal beside the disabled button', async () => {
    panel({ ...NO_PLAN, refusal: 'Invoice AR-2026-0001 was already made from this quote without a plan. Billing it again in parts would bill it twice.' })
    const start = await screen.findByTestId('plan-start')
    expect((start as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByTestId('plan-reason').textContent).toContain('would bill it twice')
  })

  it('says why a reader cannot set up a plan', async () => {
    panel(NO_PLAN, false)
    expect(((await screen.findByTestId('plan-start')) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByTestId('plan-reason').textContent).toBe(INVOICE_EDIT_REASON)
  })

  it('lists the milestones, links the made invoice and creates the next one from its own route', async () => {
    panel(WITH_PLAN)
    const items = await screen.findAllByTestId('plan-item')
    expect(items).toHaveLength(2)
    expect(within(items[0]).getByTestId('plan-item-invoice').getAttribute('href')).toBe('/invoices/i1')
    expect(within(items[0]).queryByTestId('plan-item-create')).toBeNull()
    // A plan with an invoice cannot be replaced or removed.
    expect(screen.queryByTestId('plan-edit')).toBeNull()
    vi.mocked(api.post).mockResolvedValue({ id: 'i2' } as never)
    fireEvent.click(within(items[1]).getByTestId('plan-item-create'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/quotes/q1/billing-plan/items/it2/invoice', {}))
    await waitFor(() => expect(push).toHaveBeenCalledWith('/invoices/i2'))
  })

  it('says why a milestone cannot be invoiced yet', async () => {
    const blocked: Plan = {
      ...WITH_PLAN,
      items: [WITH_PLAN.items[0], { ...WITH_PLAN.items[1], blocked_reason: 'Invoice AR-2026-0001 of this plan is still a draft. Finalize it first.' }],
    }
    panel(blocked)
    const items = await screen.findAllByTestId('plan-item')
    expect((within(items[1]).getByTestId('plan-item-create') as HTMLButtonElement).disabled).toBe(true)
    expect(within(items[1]).getByTestId('plan-item-reason').textContent).toContain('Finalize it first')
  })

  it('shows the server’s message when saving is refused', async () => {
    panel(NO_PLAN)
    fireEvent.click(await screen.findByTestId('plan-start'))
    const { ApiError } = await import('@/lib/api')
    const error = new (ApiError as unknown as new () => Error)() as Error & { status: number; detail: string }
    error.detail = 'The share of “Anzahlung” must be above 0 and below 100 percent.'
    vi.mocked(api.put).mockRejectedValue(error)
    fireEvent.click(screen.getByTestId('plan-save'))
    expect((await screen.findByTestId('plan-error')).textContent).toContain('must be above 0')
  })
})

describe('the totals of an invoice of a plan', () => {
  const billing = (kind: 'advance' | 'final' | 'credit', extra = {}) => ({
    kind,
    share: kind === 'advance' ? '50' : null,
    label: 'x',
    position: 1,
    count: 2,
    deductions: [] as components['schemas']['BillingDeduction'][],
    ...extra,
  })
  const doc = (b: ReturnType<typeof billing>) =>
    makeInvoice({
      totals: {
        sum_positions: '3990.00',
        adjustments: [],
        net: '1995.00',
        vat: [{ code: 'AT20', rate: '20', net: '1995.00', vat: '399.00', gross: '2394.00' }],
        vat_total: '399.00',
        gross: '2394.00',
        service_total: { sum_positions: '3990.00', adjustments: [], net: '3990.00', vat: [], vat_total: '798.00', gross: '4788.00' },
        billing: b,
      },
    })

  it('shows the whole service and the share an advance bills, from server figures only', () => {
    render(<Totals quote={doc(billing('advance'))} />)
    expect(screen.getByTestId('service-gross').textContent).toContain('4,788.00')
    expect(screen.getByTestId('billing-caption').textContent).toBe('This invoice bills 50 % of the service.')
    expect(screen.getByTestId('total-gross').textContent).toContain('2,394.00')
    expect(screen.queryByText('Sum of positions')).toBeNull()
  })

  it('says a fixed amount in money, not as a percentage', () => {
    render(<Totals quote={doc(billing('advance', { share: null, amount: '1500.00' }))} />)
    expect(screen.getByTestId('billing-caption').textContent).toBe('This invoice bills €1,500.00 net of the service.')
  })

  it('shows what the final invoice deducts, with the number of the earlier invoice', () => {
    const final = billing('final', { deductions: [{ number: 'AR-2026-0001', date: '2026-12-08', label: 'Anzahlung 50 %', gross: '2394.00', rows: [] }] })
    render(<Totals quote={doc(final)} />)
    const row = screen.getByTestId('billing-deduction')
    expect(row.parentElement?.textContent).toContain('Less AR-2026-0001 (Anzahlung 50 %)')
    expect(row.textContent).toContain('2,394.00')
    expect(screen.getByTestId('billing-caption').textContent).toBe('This invoice bills what is left of the service.')
  })

  it('says a credit note cancels its invoice in full', () => {
    render(<Totals quote={doc(billing('credit', { label: 'AR-2026-0001' }))} />)
    expect(screen.getByTestId('billing-caption').textContent).toBe('This credit note cancels invoice AR-2026-0001 in full.')
  })
})

describe('an invoice of a plan', () => {
  it('names the plan, links the quote and discards a draft through its own route', async () => {
    const draft = makeInvoice({
      plan_item_label: 'Anzahlung 50 %',
      plan_kind: 'advance',
      plan_quote: { id: 'q9', type: 'quote', number: 'AN-2026-0014', version: 1, status: 'finalized', display_status: 'finalized', gross: '4788.00', document_date: '2026-12-04' },
      can_discard: true,
    })
    serve(draft)
    vi.mocked(api.post).mockResolvedValue(draft as never)
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    const banner = await screen.findByTestId('plan-banner')
    expect(banner.textContent).toContain('Anzahlung 50 %')
    expect(screen.getByTestId('plan-quote-link').getAttribute('href')).toBe('/quotes/q9')
    fireEvent.click(screen.getByTestId('discard-draft'))
    // Nothing is deleted by the first click: the window asks first.
    expect(api.post).not.toHaveBeenCalled()
    fireEvent.click(await screen.findByTestId('confirm-delete'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/invoices/i1/discard', {}))
    // Back to the invoices (Mathias, 2026-12-11), not to the quote the plan belongs to.
    await waitFor(() => expect(push).toHaveBeenCalledWith(expect.stringMatching(/^\/(invoices|projects\/[^/]+\?tab=documents&sub=invoices)$/)))
  })

  it('has no discard button on an issued invoice and no banner on an ordinary one', async () => {
    serve(finalizedInvoice())
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    await screen.findByTestId('invoice-title')
    expect(screen.queryByTestId('plan-banner')).toBeNull()
    expect(screen.queryByTestId('discard-draft')).toBeNull()
    expect(typeof invoiceApi.discard).toBe('function')
  })
})

describe('the billing plan panel, in German', () => {
  it('names the rows, fields and buttons in German and still saves exactly what was typed', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/quotes/q1/billing-plan') return NO_PLAN as never
      throw new Error(`unexpected GET ${path}`)
    })
    render(
      <I18nProvider locale="de" messages={de as Messages} formality="sie">
        <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
          <BillingPlanPanel quoteId="q1" currency="EUR" canEdit />
        </SWRConfig>
      </I18nProvider>,
    )
    fireEvent.click(await screen.findByTestId('plan-start'))
    const rows = screen.getAllByTestId('plan-row')
    expect(within(rows[0]).getByText('Anzahlung')).toBeTruthy()
    expect(within(rows[1]).getByText('Schluss')).toBeTruthy()
    expect(within(rows[1]).getByText('der Rest')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Anteil der Rechnung 1 in Prozent'), { target: { value: '30' } })
    vi.mocked(api.put).mockResolvedValue(WITH_PLAN as never)
    fireEvent.click(screen.getByTestId('plan-save'))
    await waitFor(() => expect(api.put).toHaveBeenCalledTimes(1))
    const [, body] = vi.mocked(api.put).mock.calls[0] as [string, { items: Array<{ kind: string; percent: string | null }> }]
    expect(body.items.map((i) => [i.kind, i.percent])).toEqual([
      ['advance', '30'],
      ['final', null],
    ])
  })
})


describe('the billing plan panel in a project with stops', () => {
  const STOPS = {
    stops: [
      { id: 's1', name: 'Stop 1 – Hamburg', is_active: true },
      { id: 's2', name: 'Stop 2 – Köln', is_active: true },
      { id: 's3', name: 'Stop 3 – Old', is_active: false },
    ],
    stop_label: null,
    stop_label_plural: null,
  }

  it('offers each invoice a stop (not a retired one) and sends the choice', async () => {
    vi.mocked(api.put).mockResolvedValue(NO_PLAN as never)
    panel(NO_PLAN, true, STOPS)
    fireEvent.click(await screen.findByTestId('plan-start'))
    const selects = await screen.findAllByTestId('plan-stop')
    expect(selects).toHaveLength(2)
    expect(Array.from((selects[0] as HTMLSelectElement).options).map((o) => o.textContent)).toEqual([
      'Where the quote is',
      'Stop 1 – Hamburg',
      'Stop 2 – Köln',
    ])
    fireEvent.change(selects[0], { target: { value: 's2' } })
    fireEvent.click(screen.getByTestId('plan-save'))
    await waitFor(() => expect(api.put).toHaveBeenCalled())
    const sent = vi.mocked(api.put).mock.calls[0][1] as { items: { stop_id: string | null }[] }
    expect(sent.items.map((i) => i.stop_id)).toEqual(['s2', null])
  })

  it('shows no stop choice for a project without stops', async () => {
    panel(NO_PLAN, true, { stops: [], stop_label: null, stop_label_plural: null })
    fireEvent.click(await screen.findByTestId('plan-start'))
    await screen.findAllByTestId('plan-row')
    expect(screen.queryByTestId('plan-stop')).toBeNull()
  })

  it('says under which stop each invoice of a made plan is listed', async () => {
    const plan: Plan = {
      ...WITH_PLAN,
      items: [
        { ...WITH_PLAN.items[0], stop_id: 's1', stop_name: 'Stop 1 – Hamburg' },
        { ...WITH_PLAN.items[1], stop_id: null, stop_name: null },
      ],
    }
    panel(plan, true, STOPS)
    const items = await screen.findAllByTestId('plan-item')
    expect(within(items[0]).getByTestId('plan-item-stop')).toHaveTextContent('in Stop 1 – Hamburg')
    expect(within(items[1]).queryByTestId('plan-item-stop')).toBeNull()
  })

  describe('splitting the rest by stop', () => {
    const SPLIT = {
      items: [
        { label: 'Anzahlung 50 %', kind: 'advance', percent: '50', amount: null, trigger: 'manual', due_on: null, stop_id: null },
        { label: 'Teilrechnung – Stop 1 – Hamburg', kind: 'partial', percent: '12.5', amount: null, trigger: 'manual', due_on: null, stop_id: 's1' },
        { label: 'Schlussrechnung – Stop 2 – Köln', kind: 'final', percent: null, amount: null, trigger: 'manual', due_on: null, stop_id: 's2' },
      ],
      shares: [
        { stop_id: 's1', stop_name: 'Stop 1 – Hamburg', source: 'group', source_name: 'Stop 1 – Hamburg', net: '1000.00', share_percent: '25.0000' },
        { stop_id: 's2', stop_name: 'Stop 2 – Köln', source: 'quotes', source_name: '2', net: '3000.00', share_percent: '75.0000' },
      ],
      notes: ['Stop 4 is left out: it has neither a group nor a quote.'],
    }

    it('shows the server’s proposal first, and only a click puts it into the plan', async () => {
      vi.mocked(api.post).mockResolvedValue(SPLIT as never)
      panel(NO_PLAN, true, STOPS)
      fireEvent.click(await screen.findByTestId('plan-start'))
      await screen.findAllByTestId('plan-row')
      fireEvent.click(screen.getByTestId('plan-split'))
      await waitFor(() =>
        expect(api.post).toHaveBeenCalledWith('/quotes/q1/billing-plan/split-by-stop', {
          items: [expect.objectContaining({ kind: 'advance', percent: '50' }), expect.objectContaining({ kind: 'final' })],
        }),
      )
      const preview = await screen.findByTestId('plan-split-preview')
      const shares = within(preview).getAllByTestId('plan-split-share')
      expect(shares[0]).toHaveTextContent('Group “Stop 1 – Hamburg”')
      expect(shares[0]).toHaveTextContent('25.0000 % of what is left')
      expect(shares[1]).toHaveTextContent('Its own quotes (2)')
      expect(within(preview).getByTestId('plan-split-note')).toHaveTextContent('Stop 4 is left out')
      // Still the two rows of the editor until the proposal is accepted.
      expect(screen.getAllByTestId('plan-row')).toHaveLength(2)
      fireEvent.click(within(preview).getByTestId('plan-split-use'))
      await waitFor(() => expect(screen.getAllByTestId('plan-row')).toHaveLength(3))
      expect(screen.queryByTestId('plan-split-preview')).toBeNull()
      expect(screen.getAllByTestId('plan-stop').map((s) => (s as HTMLSelectElement).value)).toEqual(['', 's1', 's2'])
      // The rows are saved as they came: the web app computed nothing.
      vi.mocked(api.put).mockResolvedValue(NO_PLAN as never)
      fireEvent.click(screen.getByTestId('plan-save'))
      await waitFor(() => expect(api.put).toHaveBeenCalled())
      expect(vi.mocked(api.put).mock.calls[0][1]).toEqual({ items: SPLIT.items })
    })

    it('says why it could not split, in the server’s words', async () => {
      const { ApiError } = await import('@/lib/api')
      const error = new (ApiError as unknown as new () => Error)() as Error & { status: number; detail: string }
      error.detail = 'Fewer than two stops have a group named like the stop.'
      vi.mocked(api.post).mockRejectedValue(error)
      panel(NO_PLAN, true, STOPS)
      fireEvent.click(await screen.findByTestId('plan-start'))
      await screen.findAllByTestId('plan-row')
      fireEvent.click(screen.getByTestId('plan-split'))
      expect((await screen.findByTestId('plan-error')).textContent).toContain('Fewer than two stops')
      expect(screen.queryByTestId('plan-split-preview')).toBeNull()
    })

    it('is not offered when the project has fewer than two active stops', async () => {
      panel(NO_PLAN, true, { stops: [STOPS.stops[0], STOPS.stops[2]], stop_label: null, stop_label_plural: null })
      fireEvent.click(await screen.findByTestId('plan-start'))
      await screen.findAllByTestId('plan-row')
      expect(screen.queryByTestId('plan-split')).toBeNull()
    })
  })
})
