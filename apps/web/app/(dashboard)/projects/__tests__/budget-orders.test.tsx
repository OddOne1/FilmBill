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

import { api, ApiError } from '@/lib/api'
import { EMAIL_POLL_MS, OrdersTab } from '../[id]/budgets/[budgetId]/budget-orders'
import type { PurchaseOrder } from '@/types'
import { makeSheet } from './fixtures'

/**
 * PO1 — the Orders tab. The screen shows the amounts the API worked out and
 * never multiplies a quantity by a price; a draft says what it lacks.
 */

function order(overrides: Partial<PurchaseOrder> = {}): PurchaseOrder {
  return {
    id: 'o1',
    project_id: 'p1',
    budget_id: 'b1',
    party_id: 'sup1',
    supplier_name: 'Kamera Verleih',
    number: null,
    revision: 1,
    status: 'draft',
    order_date: '2026-06-02',
    delivery_note: null,
    payment_terms: 'NET30',
    notes_to_supplier: null,
    cancel_reason: null,
    issued_at: null,
    cancelled_at: null,
    total: '1400.00',
    created_at: '2026-06-01T10:00:00Z',
    lines: [
      {
        id: 'ol1', position: 0, description: 'Camera package, 2 days', quantity: '2.0000', unit: 'day', unit_price: '700.0000',
        amount: '1400.00', section_id: 's-eq', section_name: 'Equipment', line_id: 'l-alexa', line_description: 'Alexa 35', commitment_id: null,
      },
    ],
    ...overrides,
  } as PurchaseOrder
}

let orders: PurchaseOrder[] = []

function mockApi() {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/projects/p1/purchase-orders') return { orders, tax_codes: [{ id: 'tc20', code: 'AT-20', name: '20 % USt', rate: '20.0000' }] } as never
    if (path.startsWith('/parties')) return { parties: [{ id: 'sup1', name: 'Kamera Verleih' }], total: 1 } as never
    return {} as never
  })
}

function renderTab(props: Partial<React.ComponentProps<typeof OrdersTab>> = {}) {
  const onChange = vi.fn()
  render(<OrdersTab sheet={makeSheet()} canEdit closed={false} canPickParty onChange={onChange} {...props} />)
  return onChange
}

beforeEach(() => {
  vi.clearAllMocks()
  orders = []
  mockApi()
})

describe('the Orders tab', () => {
  it('lists only this budget’s orders, with the totals the API sent and a draft marked as one', async () => {
    orders = [order(), order({ id: 'o2', budget_id: 'other', total: '5.00' })]
    renderTab()
    const rows = await screen.findAllByTestId('po-row')
    expect(rows).toHaveLength(1)
    expect(within(rows[0]).getByText('Draft (no number yet)')).toBeInTheDocument()
    expect(within(rows[0]).getByTestId('po-total').textContent).toContain('1')
    expect(within(rows[0]).getByTestId('po-status').textContent).toBe('Draft')
  })

  it('offers the order as a PDF to anyone who can see it, and saves what the API sends', async () => {
    URL.createObjectURL = vi.fn(() => 'blob:x')
    URL.revokeObjectURL = vi.fn()
    vi.mocked(api.download).mockResolvedValue(new Blob(['%PDF']) as never)
    orders = [order({ id: 'o1', status: 'issued', number: 'BE-2026-0001' })]
    renderTab({ canEdit: false })
    fireEvent.click(await screen.findByTestId('po-pdf'))
    await waitFor(() => expect(api.download).toHaveBeenCalledWith('/purchase-orders/o1/pdf'))
    await waitFor(() => expect(URL.createObjectURL).toHaveBeenCalled())
  })

  it('says why when the PDF cannot be made', async () => {
    vi.mocked(api.download).mockRejectedValue(new ApiError(502, 'The PDF service did not answer.') as never)
    orders = [order({ id: 'o1' })]
    renderTab()
    fireEvent.click(await screen.findByTestId('po-pdf'))
    expect(await screen.findByRole('alert')).toHaveTextContent('The PDF service did not answer.')
  })

  it('sends an issued order from the same window as a quote, and follows it until the mail server answers', async () => {
    URL.createObjectURL = vi.fn(() => 'blob:x')
    URL.revokeObjectURL = vi.fn()
    vi.mocked(api.download).mockResolvedValue(new Blob(['%PDF']) as never)
    orders = [order({ status: 'issued', number: 'BE-2026-0001' })]
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/projects/p1/purchase-orders') return { orders, tax_codes: [] } as never
      if (path === '/purchase-orders/o1/email-draft')
        return {
          to: ['bestellung@verleih.example'], suggestions: [], subject: 'Bestellung BE-2026-0001', body: 'Guten Tag', attachment_name: 'BE-2026-0001.pdf',
          attachment_bytes: 2048, reply_to: 'me@yon.example', from_name: 'YON', earlier: [], warnings: [],
        } as never
      return { parties: [], total: 0 } as never
    })
    const sent = { id: 'm1', at: '2026-06-03T10:00:00Z', version: 1, status: 'queued', to: 'bestellung@verleih.example', attempts: 0 }
    vi.mocked(api.post).mockResolvedValue(order({ status: 'issued', number: 'BE-2026-0001', emails: [sent] as never, email_pending: true }) as never)
    renderTab()
    fireEvent.click(await screen.findByTestId('po-send'))
    expect(await screen.findByText('Review and send purchase order BE-2026-0001')).toBeInTheDocument()
    await screen.findByText('BE-2026-0001.pdf')
    // What the mail server said arrives with the next read of the list.
    orders = [order({ status: 'issued', number: 'BE-2026-0001', emails: [{ ...sent, status: 'sent' }] as never, email_pending: false })]
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/purchase-orders/o1/send-email', expect.objectContaining({ to: ['bestellung@verleih.example'], send_again: false })),
    )
    expect(await screen.findByTestId('email-row')).toHaveTextContent('bestellung@verleih.example')
    await waitFor(() => expect(screen.getByTestId('email-row')).toHaveTextContent('Accepted'), { timeout: EMAIL_POLL_MS + 2000 })
  }, 15000)

  it('offers no send button for a draft or a cancelled order, nor to a reader', async () => {
    orders = [order(), order({ id: 'o3', status: 'cancelled', number: 'BE-2026-0002' })]
    renderTab()
    await screen.findAllByTestId('po-row')
    expect(screen.queryByTestId('po-send')).toBeNull()
  })

  it('offers a reader no send button on an issued order', async () => {
    orders = [order({ status: 'issued', number: 'BE-2026-0001' })]
    renderTab({ canEdit: false })
    await screen.findByTestId('po-pdf')
    expect(screen.queryByTestId('po-send')).toBeNull()
  })

  it('prefills a draft’s intro and closing text, and sends only what was changed for this order', async () => {
    orders = [order({ intro_text: null, closing_text: null })]
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/projects/p1/purchase-orders') return { orders, tax_codes: [] } as never
      if (path === '/projects/p1/purchase-order-texts?party_id=sup1')
        return {
          options: [
            { kind: 'intro', id: null, name: null, body: 'Guten Tag, wir bestellen:', is_main: true },
            { kind: 'intro', id: 't2', name: 'Kurz', body: 'Bitte liefern:', is_main: false },
            { kind: 'closing', id: null, name: null, body: 'Bitte bestätigen.', is_main: true },
          ],
        } as never
      return { parties: [{ id: 'sup1', name: 'Kamera Verleih' }], total: 1 } as never
    })
    vi.mocked(api.put).mockResolvedValue(order() as never)
    renderTab()
    fireEvent.click(await screen.findByTestId('po-edit'))
    const intro = (await screen.findByRole('textbox', { name: 'Intro text' })) as HTMLTextAreaElement
    expect(intro.value).toBe('Guten Tag, wir bestellen:')
    fireEvent.change(screen.getByLabelText('Saved Intro text'), { target: { value: '1' } })
    expect(intro.value).toBe('Bitte liefern:')
    fireEvent.click(screen.getByTestId('po-save'))
    await waitFor(() =>
      expect(api.put).toHaveBeenCalledWith('/purchase-orders/o1', expect.objectContaining({ intro_text: 'Bitte liefern:', closing_text: null })),
    )
  })

  it('says why a new order cannot be started when there is no supplier to pick', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path.startsWith('/parties')) return { parties: [], total: 0 } as never
      return { orders: [] } as never
    })
    renderTab()
    const button = await screen.findByTestId('po-new')
    expect(button).toBeDisabled()
    expect(await screen.findByText(/no supplier in Contacts yet/i)).toBeInTheDocument()
  })

  it('names what is missing until it can be saved, then posts decimals and the budget place', async () => {
    renderTab()
    fireEvent.click(await screen.findByTestId('po-new'))
    const form = await screen.findByTestId('po-form')
    expect(within(form).getByTestId('po-save')).toBeDisabled()
    expect(within(form).getByTestId('po-missing').textContent).toContain('who it is ordered from')

    fireEvent.change(await within(form).findByLabelText('Supplier'), { target: { value: 'sup1' } })
    fireEvent.change(within(form).getByLabelText('What is ordered'), { target: { value: 'Lens set' } })
    fireEvent.change(within(form).getByLabelText('Price per unit'), { target: { value: '1.250,50' } })
    expect(within(form).getByTestId('po-save')).not.toBeDisabled()

    vi.mocked(api.post).mockResolvedValue(order() as never)
    fireEvent.click(within(form).getByTestId('po-save'))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    const [path, body] = vi.mocked(api.post).mock.calls[0] as [string, Record<string, unknown>]
    expect(path).toBe('/projects/p1/purchase-orders')
    expect(body.budget_id).toBe('b1')
    expect(body.party_id).toBe('sup1')
    const line = (body.lines as Record<string, unknown>[])[0]
    expect(line.unit_price).toBe('1250.50')
    expect(line.quantity).toBe('1')
    expect(line.section_id).toBeTruthy()
  })

  it('issues a draft with one POST and asks the budget to refresh', async () => {
    orders = [order()]
    const onChange = renderTab()
    vi.mocked(api.post).mockResolvedValue(order({ status: 'issued', number: 'BE-2026-0001' }) as never)
    fireEvent.click(await screen.findByTestId('po-issue'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/purchase-orders/o1/issue', {}))
    await waitFor(() => expect(onChange).toHaveBeenCalled())
  })

  it('shows the API’s sentence when issuing is refused', async () => {
    orders = [order()]
    renderTab()
    vi.mocked(api.post).mockRejectedValue(new ApiError(409, 'The budget is closed, so this order cannot be issued.'))
    fireEvent.click(await screen.findByTestId('po-issue'))
    expect(await screen.findByRole('alert')).toHaveTextContent('The budget is closed')
  })

  it('will not cancel without a reason, and sends the reason it was given', async () => {
    orders = [order({ status: 'issued', number: 'BE-2026-0001' })]
    renderTab()
    fireEvent.click(await screen.findByTestId('po-cancel'))
    const form = await screen.findByTestId('po-cancel-form')
    const confirm = within(form).getByRole('button', { name: 'Cancel this order' })
    expect(confirm).toBeDisabled()
    expect(form.textContent).toContain('a reason')
    fireEvent.change(within(form).getByLabelText('Why is this order cancelled?'), { target: { value: 'Rental house is booked out' } })
    vi.mocked(api.post).mockResolvedValue(order({ status: 'cancelled' }) as never)
    fireEvent.click(confirm)
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/purchase-orders/o1/cancel', { reason: 'Rental house is booked out' }))
  })

  it('offers no buttons to a reader, and none once the budget is closed', async () => {
    orders = [order()]
    const { unmount } = render(<OrdersTab sheet={makeSheet()} canEdit={false} closed={false} canPickParty onChange={vi.fn()} />)
    await screen.findByTestId('po-row')
    expect(screen.queryByTestId('po-new')).toBeNull()
    expect(screen.queryByTestId('po-issue')).toBeNull()
    unmount()
    render(<OrdersTab sheet={makeSheet({ closed: true })} canEdit closed canPickParty onChange={vi.fn()} />)
    await screen.findByTestId('po-row')
    expect(screen.queryByTestId('po-issue')).toBeNull()
    expect(screen.getByText(/budget is closed/i)).toBeInTheDocument()
  })

  it('shows net, VAT and gross as the API sent them, and says when VAT is not known yet', async () => {
    orders = [
      order({ vat: '280.00', gross: '1680.00' } as Partial<PurchaseOrder>),
      order({ id: 'o2', vat: null, gross: null } as Partial<PurchaseOrder>),
    ]
    renderTab()
    const notes = await screen.findAllByTestId('po-gross')
    expect(notes[0].textContent).toMatch(/VAT/)
    expect(notes[0].textContent).toMatch(/Gross/)
    expect(notes[1].textContent).toMatch(/once every line has a tax code/)
  })

  it('sends the chosen tax code with the line, and a line with none sends null', async () => {
    renderTab()
    fireEvent.click(await screen.findByTestId('po-new'))
    const form = await screen.findByTestId('po-form')
    fireEvent.change(await within(form).findByLabelText('Supplier'), { target: { value: 'sup1' } })
    fireEvent.change(within(form).getByLabelText('What is ordered'), { target: { value: 'Lens set' } })
    fireEvent.change(within(form).getByLabelText('Price per unit'), { target: { value: '100' } })
    expect(within(form).getByLabelText('Tax code')).toHaveValue('')
    vi.mocked(api.post).mockResolvedValue(order() as never)
    fireEvent.click(within(form).getByTestId('po-save'))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(((vi.mocked(api.post).mock.calls[0][1] as { lines: Record<string, unknown>[] }).lines[0]).tax_code_id).toBeNull()

    vi.mocked(api.post).mockClear()
    fireEvent.click(await screen.findByTestId('po-new'))
    const second = await screen.findByTestId('po-form')
    fireEvent.change(await within(second).findByLabelText('Supplier'), { target: { value: 'sup1' } })
    fireEvent.change(within(second).getByLabelText('What is ordered'), { target: { value: 'Lens set' } })
    fireEvent.change(within(second).getByLabelText('Price per unit'), { target: { value: '100' } })
    fireEvent.change(within(second).getByLabelText('Tax code'), { target: { value: 'tc20' } })
    fireEvent.click(within(second).getByTestId('po-save'))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(((vi.mocked(api.post).mock.calls[0][1] as { lines: Record<string, unknown>[] }).lines[0]).tax_code_id).toBe('tc20')
  })
})
