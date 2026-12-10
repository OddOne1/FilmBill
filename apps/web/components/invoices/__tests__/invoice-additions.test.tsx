import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/invoices/i1',
  useParams: () => ({}),
  useRouter: () => ({ push: vi.fn() }),
}))

import { api } from '@/lib/api'
import { InvoiceDetailScreen } from '../invoice-detail'
import { BILLER, makeInvoice, seed, serve } from './invoice-fixtures'
import { treeFor } from '../../quotes/__tests__/quote-fixtures'

/**
 * Editing the lines of an invoice of a billing plan (P3b, SCOPE §8.1).
 * What may be edited is the server's decision (`lines_locked_reason`,
 * `additions_open`); the screen shows it, says why, and writes to the line
 * routes of the invoice. Every figure is the server's string.
 */

const ADDITION_GROUP = { id: 'gB', parent_id: null, position: 90, title: 'Änderungen und Ergänzungen', description: null, subtotal: '300.00', uniform_period: false }
const ADDITION_LINE = {
  id: 'lB', group_id: 'gB', position: 10, name: 'Overtime day 3', description: null, serial_text: null, kind: 'other',
  quantity: '2.0000', period_value: '1.0000', period_unit: 'flat', factor: '1.0000', unit_price: '150.0000',
  discount_mode: null, discount_value: null, net: '300.00', tax_code: 'AT-20', tax_rate: '20.0000',
  tax_proposed_code: 'AT-20', tax_proposed_rule: 'domestic', tax_override_code: null, tax_override_reason: null, from_budget: false,
} as const

function finalDraft(extra = {}) {
  const base = makeInvoice({ plan_item_label: 'Schlussrechnung', plan_kind: 'final', plan_position: 2, plan_count: 2 })
  const groups = [...base.groups, ADDITION_GROUP]
  const lines = [...base.lines, ADDITION_LINE]
  return {
    ...base,
    groups,
    lines,
    tree: treeFor(groups, lines),
    plan_quote: { id: 'q1', type: 'quote', number: 'AN-2026-0014', version: 1, status: 'finalized', display_status: 'finalized', gross: '4788.00', document_date: '2026-12-04' },
    lines_locked_reason: 'This invoice is the final invoice of a billing plan. Its lines come from the first invoice and cannot be changed; anything extra goes under “Changes and additions”.',
    additions_open: true,
    additions_group_id: 'gB',
    ...extra,
  } as ReturnType<typeof makeInvoice>
}

beforeEach(() => {
  vi.clearAllMocks()
  seed(BILLER)
})

describe('Changes and additions on a final invoice', () => {
  it('shows the additions in their own panel and the fixed block as locked, with the reason', async () => {
    serve(finalDraft())
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    const panel = await screen.findByTestId('additions-panel')
    expect(within(panel).getByTestId('addition-line')).toBeTruthy()
    expect(within(panel).getByTestId('addition-net').textContent).toContain('300.00')
    // The fixed lines are listed without inputs, and the addition is not repeated in that list.
    expect(screen.queryByRole('textbox', { name: 'Price of DoP' })).toBeNull()
    expect(screen.getAllByRole('textbox', { name: 'Name of Overtime day 3' })).toHaveLength(1)
    expect(within(panel).getByRole('textbox', { name: 'Name of Overtime day 3' })).toBeTruthy()
    expect(screen.getByTestId('plan-banner').textContent).toContain('anything extra goes under “Changes and additions”')
  })

  it('opens the group on the first addition, then adds the line into the group the server answered with', async () => {
    const empty = finalDraft({ additions_group_id: null, groups: makeInvoice().groups, lines: makeInvoice().lines })
    serve(empty)
    vi.mocked(api.post).mockImplementation(async (path: string, body?: unknown) => {
      if (path === '/invoices/i1/additions') return { ...empty, additions_group_id: 'gNEW' } as never
      if (path === '/invoices/i1/lines') return { ...empty, additions_group_id: 'gNEW', body } as never
      throw new Error(`unexpected POST ${path}`)
    })
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByTestId('add-addition'))
    await waitFor(() => expect(vi.mocked(api.post).mock.calls.map(([p]) => p)).toEqual(['/invoices/i1/additions', '/invoices/i1/lines']))
    expect(vi.mocked(api.post).mock.calls[1][1]).toMatchObject({ group_id: 'gNEW', name: 'New line' })
  })

  it('sends a minus as typed, so a correction is possible, and writes to the invoice', async () => {
    const draft = finalDraft()
    serve(draft)
    vi.mocked(api.patch).mockResolvedValue(draft as never)
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    const amount = await screen.findByRole('textbox', { name: 'Amount of Overtime day 3' })
    fireEvent.change(amount, { target: { value: '-1' } })
    fireEvent.blur(amount)
    await waitFor(() => expect(api.patch).toHaveBeenCalled())
    expect(vi.mocked(api.patch).mock.calls[0]).toEqual(['/invoices/i1/lines/lB', { quantity: '-1' }])
  })

  it('deletes an addition through the invoice', async () => {
    const draft = finalDraft()
    serve(draft)
    vi.mocked(api.post).mockResolvedValue(draft as never)
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByRole('button', { name: 'Delete Overtime day 3' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/invoices/i1/lines/lB/remove', {}))
  })

  it('has no additions panel on an invoice that cannot take them', async () => {
    serve(makeInvoice({ plan_item_label: 'Anzahlung', plan_kind: 'advance', plan_position: 1, plan_count: 2, additions_open: false }))
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    await screen.findByTestId('invoice-title')
    expect(screen.queryByTestId('additions-panel')).toBeNull()
  })
})

describe('the first invoice of a plan', () => {
  it('can be edited, and says that finalizing locks the lines', async () => {
    serve(makeInvoice({ plan_item_label: 'Anzahlung 50 %', plan_kind: 'advance', plan_position: 1, plan_count: 2, plan_quote: { id: 'q1', type: 'quote', number: 'AN-2026-0014', version: 1, status: 'finalized', display_status: 'finalized', gross: '4788.00', document_date: '2026-12-04' } }))
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    expect((await screen.findAllByRole('textbox', { name: /^Price/ }))[0]).toBeEnabled()
    expect(screen.getByTestId('plan-banner').textContent).toContain('you can still change its lines')
  })

  it('says when its service no longer equals the quote', async () => {
    serve(makeInvoice({ plan_item_label: 'Anzahlung 50 %', plan_kind: 'advance', plan_position: 1, plan_count: 2, plan_baseline_changed: true, plan_quote_net: '3990.00', plan_quote: { id: 'q1', type: 'quote', number: 'AN-2026-0014', version: 1, status: 'finalized', display_status: 'finalized', gross: '4788.00', document_date: '2026-12-04' } }))
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    expect((await screen.findByTestId('baseline-changed')).textContent).toContain('3,990.00')
  })

  it('shows a later invoice as locked with the reason beside the controls', async () => {
    const reason = 'This invoice belongs to a billing plan, so its lines come from the first invoice and cannot be changed here.'
    serve(makeInvoice({ plan_item_label: 'Teilrechnung', plan_kind: 'partial', plan_position: 2, plan_count: 3, lines_locked_reason: reason, plan_quote: { id: 'q1', type: 'quote', number: 'AN-2026-0014', version: 1, status: 'finalized', display_status: 'finalized', gross: '4788.00', document_date: '2026-12-04' } }))
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    expect(await screen.findByTestId('add-line-end')).toBeDisabled()
    expect(screen.getAllByText(reason).length).toBeGreaterThan(0)
  })
})
