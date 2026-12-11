import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'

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
const saved = vi.hoisted(() => vi.fn())
vi.mock('@/lib/save-file', () => ({ saveBlob: saved }))

import { api } from '@/lib/api'
import { InvoiceDetailScreen } from '../invoice-detail'
import { BILLER, finalizedInvoice, makeCreditNote, makeInvoice, seed, serve } from './invoice-fixtures'

/**
 * The structured invoice next to the PDF (P5). What these pin: a button only
 * appears when the server says the XML exists, it fetches that document's own
 * route, and an invoice that went out without the XML says why on the page.
 */

beforeEach(() => {
  vi.clearAllMocks()
  seed(BILLER)
  vi.mocked(api.download).mockResolvedValue(new Blob(['<xml/>']))
})

describe('the e-invoice downloads', () => {
  it('offers the embedded XML and fetches it from the invoice route', async () => {
    serve(finalizedInvoice({ e_invoice: { embedded: true, xrechnung: false, pdf_conformance: 'PDF/A-3b', note: null } }))
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByTestId('download-einvoice-xml'))
    await waitFor(() => expect(api.download).toHaveBeenCalledWith('/invoices/i1/e-invoice.xml'))
    expect(saved).toHaveBeenCalledWith(expect.any(Blob), 'AR-2026-0001-factur-x.xml')
    expect(screen.queryByTestId('download-xrechnung-xml')).toBeNull()
    expect(screen.queryByTestId('einvoice-note')).toBeNull()
  })

  it('offers the XRechnung file only when there is one', async () => {
    serve(finalizedInvoice({ e_invoice: { embedded: true, xrechnung: true, pdf_conformance: 'PDF/A-3b', note: null } }))
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    fireEvent.click(await screen.findByTestId('download-xrechnung-xml'))
    await waitFor(() => expect(api.download).toHaveBeenCalledWith('/invoices/i1/xrechnung.xml'))
    expect(saved).toHaveBeenCalledWith(expect.any(Blob), 'AR-2026-0001-xrechnung.xml')
  })

  it('uses the credit note routes for a credit note', async () => {
    serve(makeCreditNote({ number: 'KR-2026-0001', status: 'finalized', display_status: 'finalized', e_invoice: { embedded: true, xrechnung: false, pdf_conformance: 'PDF/A-3b', note: null } }))
    render(<InvoiceDetailScreen kind="credit_note" documentId="k1" />)
    fireEvent.click(await screen.findByTestId('download-einvoice-xml'))
    await waitFor(() => expect(api.download).toHaveBeenCalledWith('/credit-notes/k1/e-invoice.xml'))
  })

  it('says why there is no XML instead of showing a dead button', async () => {
    const note = 'Your company has neither a VAT ID nor a tax number. Add one in Settings → Company.'
    serve(finalizedInvoice({ e_invoice: { embedded: false, xrechnung: false, pdf_conformance: 'PDF/A-3b', note } }))
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    expect((await screen.findByTestId('einvoice-note')).textContent).toBe(note)
    expect(screen.queryByTestId('download-einvoice-xml')).toBeNull()
  })

  it('shows no e-invoice controls on a draft', async () => {
    serve(makeInvoice())
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    await screen.findByTestId('finalize')
    expect(screen.queryByTestId('download-einvoice-xml')).toBeNull()
  })
})
