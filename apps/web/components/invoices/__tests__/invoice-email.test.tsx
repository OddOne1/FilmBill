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
import type { EmailDraft } from '../../quotes/quote-api'
import { INVOICE_EDIT_REASON } from '../invoice-api'
import { ACCOUNTANT, BILLER, READER, finalizedInvoice, makeCreditNote, makeInvoice, seed, serve } from './invoice-fixtures'

/**
 * Emailing an invoice and a credit note in the browser (I2). The composer is
 * the quote's; what these tests pin is that it talks to the document's own
 * routes, says what the document is, and that every control that is off says why.
 */

const DRAFT: EmailDraft = {
  needs_approval: false,
  to: ['einkauf@orf.example'],
  suggestions: [{ address: 'einkauf@orf.example', label: 'ORF Enterprise' }],
  subject: 'Rechnung AR-2026-0001 – Spot Sommer 2026',
  body: 'Guten Tag,\n\nanbei unsere Rechnung.\n\nFreundliche Grüße\nOwner Tester',
  attachment_name: 'AR-2026-0001.pdf',
  attachment_bytes: 61440,
  reply_to: 'owner@example.com',
  from_name: 'YON Studio OG',
  earlier: [],
  warnings: [],
}

function toBubbles(): string[] {
  return within(screen.getByRole('group', { name: 'To addresses' }))
    .queryAllByTestId('address-bubble')
    .map((b) => (b.textContent ?? '').replace('×', '').trim())
}

beforeEach(() => {
  vi.clearAllMocks()
  seed(BILLER)
})

describe('emailing an invoice', () => {
  it('opens the composer from the invoice route and queues to the invoice route', async () => {
    const invoice = finalizedInvoice()
    serve(invoice, { '/invoices/i1/email-draft': DRAFT })
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByTestId('send-email'))
    expect((await screen.findByRole('heading', { name: 'Review and send invoice AR-2026-0001' })).textContent).toContain('invoice')
    await waitFor(() => expect(toBubbles()).toEqual(['einkauf@orf.example']))
    expect(screen.getByTestId('email-attachment').textContent).toContain('AR-2026-0001.pdf · 60 KB')

    vi.mocked(api.post).mockResolvedValue(finalizedInvoice({ email_pending: true }) as never)
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(1))
    expect(api.post).toHaveBeenCalledWith('/invoices/i1/send-email', {
      to: ['einkauf@orf.example'],
      cc: [],
      subject: DRAFT.subject,
      body: DRAFT.body.trim(),
      copy_to_me: false,
      send_again: false,
      confirm_large: false,
    })
    expect(vi.mocked(api.post).mock.calls.some(([path]) => String(path).startsWith('/quotes'))).toBe(false)
    await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Email subject' })).toBeNull())
  })

  it('finalizing opens the review window on the invoice, with its stored PDF and no email sent', async () => {
    globalThis.URL.createObjectURL = vi.fn(() => 'blob:invoice-pdf')
    globalThis.URL.revokeObjectURL = vi.fn()
    vi.mocked(api.download).mockResolvedValue(new Blob(['%PDF']) as never)
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/invoices/i1') return makeInvoice() as never
      if (path === '/invoices/i1/preview') return { html: '<p/>', warnings: [] } as never
      if (path.startsWith('/invoices/i1/finalize-check')) {
        return { number: 'AR-2026-0001', checks: [], totals: { gross: '4788.00' }, out_of_order: null, due_date: null } as never
      }
      if (path === '/invoices/i1/email-draft') return DRAFT as never
      throw new Error(`unexpected GET ${path}`)
    })
    vi.mocked(api.post).mockResolvedValue(finalizedInvoice() as never)
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByTestId('finalize'))
    fireEvent.click(await screen.findByRole('button', { name: 'Finalize as AR-2026-0001' }))
    expect(await screen.findByRole('heading', { name: 'Review and send invoice AR-2026-0001' })).toBeTruthy()
    expect((await screen.findByTitle('invoice PDF')).getAttribute('src')).toBe('blob:invoice-pdf')
    expect(api.download).toHaveBeenCalledWith('/invoices/i1/pdf?log_download=false')
    await waitFor(() => expect(toBubbles()).toEqual(['einkauf@orf.example']))
    expect(vi.mocked(api.post).mock.calls.map(([p]) => p)).toEqual(['/invoices/i1/finalize'])
  })

  it('names the credit note, and uses the credit-note route', async () => {
    const note = makeCreditNote({ number: 'KR-2026-0001', status: 'finalized', display_status: 'finalized' })
    serve(note, { '/credit-notes/k1/email-draft': { ...DRAFT, subject: 'Gutschrift KR-2026-0001', attachment_name: 'KR-2026-0001.pdf' } })
    render(<InvoiceDetailScreen kind="credit_note" documentId="k1" />)
    fireEvent.click(await screen.findByTestId('send-email'))
    await screen.findByRole('heading', { name: 'Review and send credit note KR-2026-0001' })
    await waitFor(() => expect((screen.getByRole('textbox', { name: 'Email subject' }) as HTMLInputElement).value).toBe('Gutschrift KR-2026-0001'))
    vi.mocked(api.post).mockResolvedValue(note as never)
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/credit-notes/k1/send-email', expect.objectContaining({ to: ['einkauf@orf.example'] })))
  })

  it('an invoice that was already emailed needs Send again, and says that it is an invoice', async () => {
    serve(finalizedInvoice({ status: 'sent' }), {
      '/invoices/i1/email-draft': { ...DRAFT, earlier: [{ at: '2026-12-09T09:30:00Z', to: ['einkauf@orf.example'], user_name: 'Owner Tester' }] },
    })
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByTestId('send-email'))
    await screen.findByRole('textbox', { name: 'Email subject' })
    await waitFor(() => expect(toBubbles()).not.toEqual([]))
    expect((screen.getByRole('button', { name: 'Send' }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByTestId('dialog-why').textContent).toBe('This invoice was already emailed. Tick “Send again” to send it once more.')
  })

  it('lists the emails and says what became of a failed one', async () => {
    serve(
      finalizedInvoice({
        emails: [
          { id: 'm1', at: '2026-12-09T10:00:00Z', version: 1, status: 'failed', to: 'einkauf@orf.example', user_name: 'Owner Tester', attempts: 4, detail: 'Mailbox unavailable' },
          { id: 'm0', at: '2026-12-08T10:00:00Z', version: 1, status: 'sent', to: 'einkauf@orf.example', user_name: 'Owner Tester', attempts: 1, detail: null },
        ],
      }),
    )
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    const rows = await screen.findAllByTestId('email-row')
    expect(rows).toHaveLength(2)
    expect(rows[0].textContent).toContain('Not sent: Mailbox unavailable')
    expect(rows[1].textContent).toContain('Accepted by the mail server')
  })

  it('asks again while a mail is waiting, and stops when it is settled', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      const waiting = finalizedInvoice({
        email_pending: true,
        emails: [{ id: 'm1', at: new Date().toISOString(), version: 1, status: 'queued', to: 'a@b.example', user_name: null, attempts: 0, detail: null }],
      })
      const settled = finalizedInvoice({
        email_pending: false,
        emails: [{ id: 'm1', at: new Date().toISOString(), version: 1, status: 'sent', to: 'a@b.example', user_name: null, attempts: 1, detail: null }],
      })
      let calls = 0
      vi.mocked(api.get).mockImplementation(async (path: string) => {
        if (path === '/invoices/i1') return (calls++ === 0 ? waiting : settled) as never
        if (path === '/invoices/i1/preview') return { html: '<p>page</p>', warnings: [] } as never
        throw new Error(`unexpected GET ${path}`)
      })
      render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
      await screen.findByText('Waiting to send…')
      await vi.advanceTimersByTimeAsync(3500)
      await screen.findByText('Accepted by the mail server')
      const before = vi.mocked(api.get).mock.calls.length
      await vi.advanceTimersByTimeAsync(10000)
      expect(vi.mocked(api.get).mock.calls.length).toBe(before)
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('the button that leads to it', () => {
  it('is off for a person who may not edit invoices, with the reason beside it', async () => {
    seed(ACCOUNTANT)
    serve(finalizedInvoice())
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    const button = (await screen.findByTestId('send-email')) as HTMLButtonElement
    expect(button.disabled).toBe(true)
    expect(button.title).toBe(INVOICE_EDIT_REASON)
    expect(screen.getByTestId('email-reason').textContent).toBe(INVOICE_EDIT_REASON)
    seed(READER)
  })

  it('is not offered on a draft: a draft has no stored PDF to send', async () => {
    serve(makeInvoice())
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    await screen.findByTestId('invoice-title')
    expect(screen.queryByTestId('send-email')).toBeNull()
    expect(screen.getByTestId('finalize')).toBeEnabled()
  })
})
