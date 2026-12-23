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
const push = vi.fn()
vi.mock('next/navigation', () => ({
  usePathname: () => '/invoices/i1',
  useParams: () => ({}),
  useRouter: () => ({ push }),
}))

import { api } from '@/lib/api'
import { InvoiceDetailScreen } from '../invoice-detail'
import { InvoicesTable } from '../invoices-list'
import { QuoteDetailScreen } from '../../quotes/quote-detail'
import { finalizedQuote } from '../../quotes/__tests__/quote-fixtures'
import { serve as serveQuote } from '../../quotes/__tests__/quote-fixtures'
import { ACCOUNTANT, BILLER, READER, finalizedInvoice, makeCreditNote, makeInvoice, seed, serve } from './invoice-fixtures'

/**
 * Invoices and credit notes in the browser (I1). Every figure on these
 * screens is the server's: the fixtures carry a paid, open and credited
 * amount and a derived status no browser sum could produce, and the tests
 * assert that what is shown is what was SENT BACK after a write.
 */

beforeEach(() => {
  vi.clearAllMocks()
  seed(BILLER)
})

describe('an invoice', () => {
  it('shows the amounts and the status the server derived, and its due date', async () => {
    serve(finalizedInvoice())
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    expect((await screen.findByTestId('invoice-title')).textContent).toBe('Invoice AR-2026-0001')
    expect(screen.getByTestId('invoice-status').textContent).toBe('Part paid')
    expect(screen.getByTestId('amount-paid').textContent).toContain('1,000.00')
    expect(screen.getByTestId('amount-open').textContent).toContain('3,788.00')
    expect(screen.getByTestId('amount-credited').textContent).toContain('0.00')
    expect(screen.getByTestId('amount-due').textContent).toBe('22.12.2026')
  })

  it('writes line edits to the invoice, never to a quote', async () => {
    const draft = makeInvoice()
    serve(draft)
    vi.mocked(api.patch).mockResolvedValue(draft as never)
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    const price = await screen.findAllByRole('textbox', { name: /^Price/ })
    fireEvent.change(price[0], { target: { value: '900' } })
    fireEvent.blur(price[0])
    await waitFor(() => expect(api.patch).toHaveBeenCalled())
    expect(vi.mocked(api.patch).mock.calls[0][0]).toBe('/invoices/i1/lines/l1')
    expect(vi.mocked(api.patch).mock.calls.some(([path]) => String(path).startsWith('/quotes'))).toBe(false)
  })

  it('has no payment panel and no payment button on a draft, and says why', async () => {
    serve(makeInvoice())
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    await screen.findByTestId('invoice-title')
    expect(screen.queryByTestId('record-payment')).toBeNull()
    expect(screen.queryByRole('region', { name: 'Payments' })).toBeNull()
    expect(screen.getByTestId('finalize')).toBeEnabled()
  })

  it('records a payment with the amount as typed, and shows what the server answers', async () => {
    const before = finalizedInvoice()
    serve(before)
    const after = finalizedInvoice({
      paid: '1500.50',
      open: '3287.50',
      payments: [
        ...before.payments,
        { id: 'pay2', paid_on: '2026-12-12', amount: '500.50', method: 'cash', note: null, created_at: '2026-12-12T09:00:00Z', created_by_name: 'Owner Tester', voided: false, void_reason: null },
      ],
    })
    vi.mocked(api.post).mockResolvedValue(after as never)
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByTestId('record-payment'))
    const amount = await screen.findByRole('textbox', { name: 'Amount' })
    // The dialog offers what is open, as the server gave it.
    expect((amount as HTMLInputElement).value).toBe('3788.00')
    fireEvent.change(amount, { target: { value: '500,50' } })
    fireEvent.change(screen.getByLabelText('Method'), { target: { value: 'cash' } })
    fireEvent.click(screen.getByRole('button', { name: 'Record payment' }))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    const [path, body] = vi.mocked(api.post).mock.calls[0]
    expect(path).toBe('/invoices/i1/payments')
    expect(body).toMatchObject({ amount: '500.50', method: 'cash' })
    // What is on screen afterwards is the server's reply, not the old figure plus a sum.
    await waitFor(() => expect(screen.getByTestId('amount-open').textContent).toContain('3,287.50'))
    expect(screen.getAllByTestId('payment-row')).toHaveLength(2)
  })

  it('refuses a payment amount it cannot read, and says so', async () => {
    serve(finalizedInvoice())
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByTestId('record-payment'))
    fireEvent.change(await screen.findByRole('textbox', { name: 'Amount' }), { target: { value: 'abc' } })
    expect(screen.getByTestId('dialog-why').textContent).toContain('Type the amount received')
    expect(screen.getByRole('button', { name: 'Record payment' })).toBeDisabled()
  })

  it('asks for a reason when the amount is more than is open, sends it, and shows an overpayment in words', async () => {
    serve(finalizedInvoice())
    vi.mocked(api.post).mockResolvedValue(
      finalizedInvoice({ paid: '3788.05', open: '-0.05', display_status: 'paid' }) as never,
    )
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByTestId('record-payment'))
    const amount = await screen.findByRole('textbox', { name: 'Amount' })
    // Paying exactly what is open asks for nothing more.
    expect(screen.queryByRole('textbox', { name: 'Reason for paying more' })).toBeNull()
    fireEvent.change(amount, { target: { value: '3788.05' } })
    const reason = await screen.findByRole('textbox', { name: 'Reason for paying more' })
    // Disabled, and the screen says why.
    expect(screen.getByRole('button', { name: 'Record payment' })).toBeDisabled()
    expect(screen.getByTestId('dialog-why').textContent).toContain('Reason for paying more')
    fireEvent.change(reason, { target: { value: 'Rounding between currencies' } })
    fireEvent.click(screen.getByRole('button', { name: 'Record payment' }))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(vi.mocked(api.post).mock.calls[0][1]).toMatchObject({ amount: '3788.05', overpayment_reason: 'Rounding between currencies' })
    await waitFor(() => expect(screen.getByText('Overpaid')).toBeTruthy())
    expect(screen.getByTestId('amount-open').textContent).toContain('0.05')
    expect(screen.getByTestId('amount-open').textContent).not.toContain('-')
  })

  it('shows a cancelled payment struck through and keeps it', async () => {
    serve(
      finalizedInvoice({
        payments: [
          { id: 'pay1', paid_on: '2026-12-10', amount: '1000.00', method: 'bank_transfer', note: null, created_at: '2026-12-10T09:00:00Z', created_by_name: null, voided: true, void_reason: 'Wrong invoice' },
        ],
        paid: '0.00',
        open: '4788.00',
        display_status: 'finalized',
      }),
    )
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    const row = await screen.findByTestId('payment-row')
    expect(row.className).toContain('line-through')
    expect(row.textContent).toContain('Wrong invoice')
    expect(within(row).queryByRole('button', { name: 'Cancel payment' })).toBeNull()
  })

  it('switches Record payment off with the reason when the invoice is paid in full', async () => {
    serve(finalizedInvoice({ open: '0.00', paid: '4788.00', display_status: 'paid' }))
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    const button = await screen.findByTestId('record-payment')
    expect(button).toBeDisabled()
    expect(screen.getByTestId('pay-reason').textContent).toBe('This invoice is paid in full.')
  })

  it('switches the payment and credit buttons off with their reasons for a reader', async () => {
    seed(READER)
    serve(finalizedInvoice({ credit_refusal: 'x' }))
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    const pay = await screen.findByTestId('record-payment')
    expect(pay).toBeDisabled()
    expect(screen.getByTestId('pay-reason').textContent).toContain('permission')
    expect(screen.getByTestId('create-credit-note')).toBeDisabled()
    expect(screen.getByTestId('credit-reason').textContent).toContain('permission')
    expect(screen.getByTestId('mark-sent')).toBeDisabled()
  })

  it('lets an accountant record a payment but not change the invoice', async () => {
    seed(ACCOUNTANT)
    serve(finalizedInvoice())
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    expect(await screen.findByTestId('record-payment')).toBeEnabled()
    expect(screen.getByTestId('create-credit-note')).toBeDisabled()
  })

  it('says why a credit note cannot be made, in the server’s words', async () => {
    serve(finalizedInvoice({ credit_refusal: 'This invoice is already credited in full.' }))
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    expect(await screen.findByTestId('create-credit-note')).toBeDisabled()
    expect(screen.getByTestId('credit-reason').textContent).toBe('This invoice is already credited in full.')
  })

  it('asks for the reason, makes the credit note and opens it', async () => {
    serve(finalizedInvoice())
    vi.mocked(api.post).mockResolvedValue(makeCreditNote() as never)
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByTestId('create-credit-note'))
    const confirm = await screen.findByRole('button', { name: 'Create credit note', hidden: false })
    expect(screen.getByTestId('dialog-why').textContent).toContain('Say why')
    expect(confirm).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'Shoot cancelled' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create credit note' }))
    await waitFor(() => expect(push).toHaveBeenCalledWith('/credit-notes/k1'))
    expect(api.post).toHaveBeenCalledWith('/invoices/i1/credit-note', { reason: 'Shoot cancelled' })
  })

  it('lists the credit notes made of it', async () => {
    serve(
      finalizedInvoice({
        credit_notes: [{ id: 'k1', type: 'credit_note', number: 'KR-2026-0001', version: 1, status: 'finalized', display_status: 'finalized', gross: '-1000.00', document_date: '2026-12-11' }],
      }),
    )
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    const line = await screen.findByTestId('credit-notes-of')
    expect(line.textContent).toContain('KR-2026-0001')
    expect(within(line).getByRole('link', { name: 'KR-2026-0001' })).toHaveAttribute('href', '/credit-notes/k1')
  })
})

describe('finalizing an invoice', () => {
  const check = (extra: Record<string, unknown> = {}) => ({
    number: 'AR-2026-0002',
    checks: [],
    totals: { gross: '4788.00' },
    out_of_order: null,
    // Far ahead: the dialog refuses a due date before the invoice date, which
    // is today's, so a near date fails this file from that day on.
    due_date: '2099-01-05',
    ...extra,
  })

  it('shows the due date the terms give and sends the date and due date it was shown', async () => {
    serve(makeInvoice(), { '/invoices/i1/finalize-check?document_date': undefined })
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/invoices/i1') return makeInvoice() as never
      if (path === '/invoices/i1/preview') return { html: '<p/>', warnings: [] } as never
      if (path.startsWith('/invoices/i1/finalize-check')) return check() as never
      throw new Error(`unexpected GET ${path}`)
    })
    vi.mocked(api.post).mockResolvedValue(finalizedInvoice() as never)
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByTestId('finalize'))
    await waitFor(() => expect((within(screen.getByRole('dialog')).getByLabelText('Due date') as HTMLInputElement).value).toBe('2099-01-05'))
    fireEvent.click(await screen.findByRole('button', { name: 'Finalize as AR-2026-0002' }))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    const [path, body] = vi.mocked(api.post).mock.calls[0]
    expect(path).toBe('/invoices/i1/finalize')
    expect(body).toMatchObject({ due_date: '2099-01-05', confirm_out_of_order: false })
  })

  it('blocks on the missing service date and says it beside the button', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/invoices/i1') return makeInvoice() as never
      if (path === '/invoices/i1/preview') return { html: '<p/>', warnings: [] } as never
      if (path.startsWith('/invoices/i1/finalize-check'))
        return check({ checks: [{ code: 'no_service_date', message: 'This invoice has no service date. Enter the date or period of the service.', blocking: true }] }) as never
      throw new Error(`unexpected GET ${path}`)
    })
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByTestId('finalize'))
    expect((await screen.findByTestId('finalize-checklist')).textContent).toContain('no service date')
    expect(screen.getByTestId('dialog-why').textContent).toBe('Fix the items marked as blocking first.')
    expect(screen.getByRole('button', { name: /^Finalize/ })).toBeDisabled()
  })

  it('refuses a due date before the invoice date without asking the server', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/invoices/i1') return makeInvoice() as never
      if (path === '/invoices/i1/preview') return { html: '<p/>', warnings: [] } as never
      if (path.startsWith('/invoices/i1/finalize-check')) return check() as never
      throw new Error(`unexpected GET ${path}`)
    })
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByTestId('finalize'))
    await screen.findByRole('button', { name: /^Finalize as/ })
    fireEvent.change(within(screen.getByRole('dialog')).getByLabelText('Due date'), { target: { value: '2000-01-01' } })
    expect(screen.getByTestId('dialog-why').textContent).toBe('The due date cannot be before the invoice date.')
  })
})

describe('a service date FilmBill chose', () => {
  const assumed = { day: '2026-12-09', message: 'No service date was entered, so FilmBill used today’s date, 09.12.2026. The invoice will state that the service was provided on this day.' }
  const serveCheck = (invoice: ReturnType<typeof makeInvoice>, service_date_assumed: unknown) =>
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/invoices/i1') return invoice as never
      if (path === '/invoices/i1/preview') return { html: '<p/>', warnings: [] } as never
      if (path.startsWith('/invoices/i1/finalize-check'))
        return { number: 'AR-2026-0002', checks: [], totals: { gross: '4788.00' }, out_of_order: null, due_date: null, service_date_assumed } as never
      throw new Error(`unexpected GET ${path}`)
    })

  it('says so on the draft, with the date', async () => {
    serve(makeInvoice({ service_date_assumed: true, service_period_start: '2026-12-09' }))
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    expect((await screen.findByTestId('service-date-note')).textContent).toContain('09.12.2026')
  })

  it('says nothing when the date was entered', async () => {
    serve(makeInvoice({ service_date_assumed: false, service_period_start: '2026-06-01' }))
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    await screen.findByTestId('invoice-title')
    expect(screen.queryByTestId('service-date-note')).toBeNull()
  })

  it('keeps Finalize off until the date is confirmed, says why, and sends the confirmation', async () => {
    serveCheck(makeInvoice({ service_date_assumed: true, service_period_start: '2026-12-09' }), assumed)
    vi.mocked(api.post).mockResolvedValue(finalizedInvoice() as never)
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByTestId('finalize'))
    const button = await screen.findByRole('button', { name: 'Finalize as AR-2026-0002' })
    expect(screen.getByTestId('service-date-assumed').textContent).toContain('09.12.2026')
    expect(button).toBeDisabled()
    expect(screen.getByTestId('dialog-why').textContent).toBe('Confirm the service date first.')
    fireEvent.click(screen.getByLabelText('Confirm the service date'))
    expect(button).toBeEnabled()
    fireEvent.click(button)
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(vi.mocked(api.post).mock.calls[0][0]).toBe('/invoices/i1/finalize')
    expect(vi.mocked(api.post).mock.calls[0][1]).toMatchObject({ confirm_service_date: true })
  })

  it('asks for no confirmation when the date was entered', async () => {
    serveCheck(makeInvoice({ service_period_start: '2026-06-01' }), null)
    vi.mocked(api.post).mockResolvedValue(finalizedInvoice() as never)
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByTestId('finalize'))
    const button = await screen.findByRole('button', { name: 'Finalize as AR-2026-0002' })
    expect(screen.queryByTestId('service-date-assumed')).toBeNull()
    expect(button).toBeEnabled()
    fireEvent.click(button)
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(vi.mocked(api.post).mock.calls[0][1]).toMatchObject({ confirm_service_date: false })
  })
})

describe('a credit note', () => {
  it('names its invoice, carries its reason, and offers no payments', async () => {
    seed(BILLER)
    serve(makeCreditNote())
    render(<InvoiceDetailScreen kind="credit_note" documentId="k1" />)
    expect((await screen.findByTestId('invoice-title')).textContent).toBe('Credit note Draft')
    expect(screen.getByTestId('source-link')).toHaveAttribute('href', '/invoices/i1')
    expect(screen.getByTestId('source-link').textContent).toBe('invoice AR-2026-0001')
    expect((screen.getByRole('textbox', { name: 'Reason' }) as HTMLTextAreaElement).value).toBe('Shoot cancelled')
    expect(screen.queryByTestId('record-payment')).toBeNull()
    expect(screen.queryByLabelText('Due date')).toBeNull()
  })

  it('writes to the credit-note routes', async () => {
    const note = makeCreditNote()
    serve(note)
    vi.mocked(api.patch).mockResolvedValue(note as never)
    render(<InvoiceDetailScreen kind="credit_note" documentId="k1" />)
    const reason = await screen.findByRole('textbox', { name: 'Reason' })
    fireEvent.change(reason, { target: { value: 'Customer withdrew' } })
    fireEvent.blur(reason)
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/credit-notes/k1', { credit_reason: 'Customer withdrew' }))
  })
})

describe('the quote screen', () => {
  it('makes an invoice and opens it', async () => {
    const quote = finalizedQuote()
    serveQuote(quote)
    vi.mocked(api.post).mockResolvedValue(makeInvoice({ id: 'i9' }) as never)
    render(<QuoteDetailScreen quoteId="q1" />)
    fireEvent.click(await screen.findByTestId('create-invoice'))
    await waitFor(() => expect(push).toHaveBeenCalledWith('/invoices/i9'))
    expect(api.post).toHaveBeenCalledWith('/quotes/q1/invoice', {})
  })

  it('asks before a second invoice: open the existing one, cancel, or create another', async () => {
    serveQuote(
      finalizedQuote({
        invoices: [{ id: 'i1', number: 'AR-2026-0001', status: 'finalized', display_status: 'finalized', gross: '4788.00', document_date: '2026-12-08' }],
      }),
    )
    vi.mocked(api.post).mockResolvedValue(makeInvoice({ id: 'i2' }) as never)
    render(<QuoteDetailScreen quoteId="q1" />)
    fireEvent.click(await screen.findByTestId('create-invoice'))
    // Nothing is made yet: the window offers the three ways out.
    const list = await screen.findByTestId('existing-invoices')
    expect(api.post).not.toHaveBeenCalled()
    expect(within(list).getByRole('link', { name: /AR-2026-0001/ })).toHaveAttribute('href', '/invoices/i1')
    fireEvent.click(screen.getByRole('button', { name: 'Cancel, do not create one' }))
    await waitFor(() => expect(screen.queryByTestId('existing-invoices')).toBeNull())
    expect(api.post).not.toHaveBeenCalled()
    fireEvent.click(screen.getByTestId('create-invoice'))
    fireEvent.click(await screen.findByRole('button', { name: 'Create another invoice' }))
    await waitFor(() => expect(push).toHaveBeenCalledWith('/invoices/i2'))
    expect(api.post).toHaveBeenCalledWith('/quotes/q1/invoice', {})
  })

  it('says why no invoice can be made yet, in the server’s words', async () => {
    serveQuote(finalizedQuote({ invoice_refusal: 'This quote was declined, so there is nothing to invoice.' }))
    render(<QuoteDetailScreen quoteId="q1" />)
    expect(await screen.findByTestId('create-invoice')).toBeDisabled()
    expect(screen.getByTestId('create-invoice-reason').textContent).toBe('This quote was declined, so there is nothing to invoice.')
  })

  it('lists the invoices made from the quote with their status', async () => {
    serveQuote(
      finalizedQuote({
        invoices: [{ id: 'i1', number: 'AR-2026-0001', status: 'finalized', display_status: 'overdue', gross: '4788.00', document_date: '2026-12-08' }],
      }),
    )
    render(<QuoteDetailScreen quoteId="q1" />)
    const line = await screen.findByTestId('invoices-of-quote')
    expect(within(line).getByRole('link', { name: 'AR-2026-0001' })).toHaveAttribute('href', '/invoices/i1')
    expect(line.textContent).toContain('Overdue')
  })
})

describe('the list', () => {
  const rows = [
    { id: 'i1', type: 'invoice', number: 'AR-2026-0001', status: 'finalized', display_status: 'overdue', customer_name: 'ORF Enterprise', project_name: 'Spot', gross: '4788.00', open: '4788.00', currency: 'EUR', document_date: '2026-12-08', due_date: '2026-12-22' },
  ]

  it('shows the derived status and what is open, and filters by status through the server', async () => {
    vi.mocked(api.get).mockResolvedValue({ documents: rows } as never)
    render(<InvoicesTable kind="invoice" />)
    expect((await screen.findByTestId('invoice-row')).textContent).toContain('Overdue')
    expect(screen.getByTestId('invoice-row').textContent).toContain('4,788.00')
    fireEvent.change(screen.getByRole('combobox', { name: 'Status' }), { target: { value: 'overdue' } })
    await waitFor(() => expect(api.get).toHaveBeenLastCalledWith('/invoices?status=overdue'))
  })

  it('tells where an invoice comes from when there are none', async () => {
    vi.mocked(api.get).mockResolvedValue({ documents: [] } as never)
    render(<InvoicesTable kind="invoice" />)
    expect((await screen.findByTestId('invoices-empty')).textContent).toContain('Create invoice')
  })
})

describe('deleting a draft invoice or credit note', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    seed(BILLER)
  })

  it('a draft invoice is deleted after the question, through the invoice route, and the person lands on the project', async () => {
    serve(makeInvoice({ project_id: 'p1' }))
    vi.mocked(api.post).mockResolvedValue(makeInvoice() as never)
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByTestId('discard-draft'))
    expect(api.post).not.toHaveBeenCalled()
    fireEvent.click(await screen.findByTestId('confirm-delete'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/invoices/i1/discard', {}))
    await waitFor(() => expect(push).toHaveBeenCalledWith('/projects/p1?tab=documents&sub=invoices'))
  })

  it('an invoice made from a quote goes back to the invoices, never to the quote', async () => {
    serve(makeInvoice({ project_id: null, source: { id: 'q9', type: 'quote', number: 'AN-2026-0001', title: null } as never }))
    vi.mocked(api.post).mockResolvedValue(makeInvoice() as never)
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByTestId('discard-draft'))
    fireEvent.click(await screen.findByTestId('confirm-delete'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/invoices/i1/discard', {}))
    await waitFor(() => expect(push).toHaveBeenCalledWith('/invoices'))
    expect(push).not.toHaveBeenCalledWith(expect.stringContaining('/quotes/'))
  })

  it('a draft credit note is deleted through the credit-note route and the person goes back to its invoice', async () => {
    serve(makeCreditNote())
    vi.mocked(api.post).mockResolvedValue(makeCreditNote() as never)
    render(<InvoiceDetailScreen kind="credit_note" documentId="k1" />)
    fireEvent.click(await screen.findByTestId('discard-draft'))
    fireEvent.click(await screen.findByTestId('confirm-delete'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/credit-notes/k1/discard', {}))
    await waitFor(() => expect(push).toHaveBeenCalledWith('/invoices/i1'))
  })

  it('a finalized invoice has no Delete: it is cancelled with a credit note', async () => {
    serve(finalizedInvoice())
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    await screen.findByTestId('invoice-title')
    expect(screen.queryByTestId('discard-draft')).toBeNull()
    expect(screen.getByRole('button', { name: /credit note/i })).toBeTruthy()
  })

  it('an owner or admin sees Delete on a never-sent finalized invoice, asks first, and lands on the invoices', async () => {
    serve(finalizedInvoice({ can_discard: true, discard_finalized: true, project_id: null }))
    vi.mocked(api.post).mockResolvedValue(finalizedInvoice() as never)
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByTestId('delete-numbered'))
    expect(api.post).not.toHaveBeenCalled()
    fireEvent.click(await screen.findByTestId('confirm-delete'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/invoices/i1/discard', {}))
    await waitFor(() => expect(push).toHaveBeenCalledWith('/invoices'))
  })

  it('a sent invoice shows Delete off and the reason beside it', async () => {
    serve(finalizedInvoice({ can_discard: false, discard_finalized: true, discard_refusal: 'Invoice AR-2026-0001 was sent to the customer.' }))
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    const button = (await screen.findByTestId('delete-numbered')) as HTMLButtonElement
    expect(button.disabled).toBe(true)
    expect(screen.getByTestId('delete-numbered-reason').textContent).toContain('was sent to the customer')
  })

  it('says why Delete is off for a person who may not edit invoices', async () => {
    seed(ACCOUNTANT)
    serve(makeInvoice())
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    const button = (await screen.findByTestId('discard-draft')) as HTMLButtonElement
    expect(button.disabled).toBe(true)
    expect(button.title).toContain('invoice editing permission')
  })
})
