/**
 * Fixtures for the invoice and credit-note screens (I1). An invoice is a
 * quote's shape plus its own fields, so these start from `makeQuote`.
 */
import { vi } from 'vitest'
import { api } from '@/lib/api'
import { makeQuote } from '../../quotes/__tests__/quote-fixtures'
import type { InvoiceDetail } from '../invoice-api'

export { seed } from '../../quotes/__tests__/quote-fixtures'

export const BILLER = ['projects.view', 'quotes.view', 'invoices.view', 'invoices.edit', 'payments.record', 'documents.finalize']
export const READER = ['invoices.view']
export const ACCOUNTANT = ['invoices.view', 'payments.record', 'documents.finalize']

const own = { additions_open: false, additions_group_id: null, plan_baseline_changed: false, plan_position: null, plan_count: null, lines_locked_reason: null, plan_quote_net: null, can_discard: false, discard_finalized: false, discard_refusal: null, plan_quote: null, plan_item_label: null, plan_kind: null, payments: [], credit_notes: [], source: null, credit_refusal: null, creditable: null, credit_reason: null, service_date_assumed: false, due_date: null, paid: null, credited: null, open: null }

export function makeInvoice(overrides: Partial<InvoiceDetail> = {}): InvoiceDetail {
  const q = makeQuote({ id: 'i1', chain_id: 'i1', budget_id: null, budget_name: null, ...(overrides as object) })
  return { ...q, type: 'invoice', ...own, ...(overrides as object) } as InvoiceDetail
}

/** A finalized invoice with the figures the SERVER derived: 4 788.00 gross, 1 000.00 paid, 3 788.00 open. */
export function finalizedInvoice(overrides: Partial<InvoiceDetail> = {}): InvoiceDetail {
  return makeInvoice({
    number: 'AR-2026-0001',
    status: 'finalized',
    display_status: 'partially_paid',
    document_date: '2026-12-08',
    due_date: '2026-12-22',
    finalized_at: '2026-12-08T09:00:00Z',
    paid: '1000.00',
    credited: '0.00',
    open: '3788.00',
    creditable: '4788.00',
    payments: [
      { id: 'pay1', paid_on: '2026-12-10', amount: '1000.00', method: 'bank_transfer', note: 'Anzahlung', created_at: '2026-12-10T09:00:00Z', created_by_name: 'Owner Tester', voided: false, void_reason: null },
    ],
    versions: [{ id: 'i1', version: 1, status: 'finalized', display_status: 'finalized', number: 'AR-2026-0001', finalized_at: '2026-12-08T09:00:00Z', finalized_by_name: 'Owner Tester', pdf_sha256: 'abcdef0123456789', pdf_bytes: 1234 }],
    ...overrides,
  })
}

export function makeCreditNote(overrides: Partial<InvoiceDetail> = {}): InvoiceDetail {
  return makeInvoice({
    id: 'k1',
    chain_id: 'k1',
    type: 'credit_note',
    title: 'Spot Sommer 2026',
    credit_reason: 'Shoot cancelled',
    source: { id: 'i1', type: 'invoice', number: 'AR-2026-0001', version: 1, status: 'finalized', display_status: 'finalized', gross: '4788.00', document_date: '2026-12-08' },
    ...overrides,
  })
}

/** Answer GETs for one document and its preview, whichever prefix it lives under. */
export function serve(doc: InvoiceDetail, extra: Record<string, unknown> = {}) {
  const prefix = doc.type === 'credit_note' ? '/credit-notes' : '/invoices'
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path in extra) return extra[path] as never
    if (path === `${prefix}/${doc.id}`) return doc as never
    if (path === `${prefix}/${doc.id}/preview`) return { html: '<p>page</p>', warnings: [] } as never
    throw new Error(`unexpected GET ${path}`)
  })
}
