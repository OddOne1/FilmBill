/**
 * The invoice screens in German: an invoice with its amounts and payments, the
 * finalize and payment windows, a draft credit note, the overdue list with its
 * reminder window, and the repeating invoices — through the real provider and
 * the real German catalogue.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, within } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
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
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { InvoiceDetailScreen } from '../invoice-detail'
import { OverdueTab } from '../overdue-tab'
import { RecurringTab } from '../recurring'
import { BILLER, finalizedInvoice, makeCreditNote, makeInvoice, seed, serve } from './invoice-fixtures'

const german = (ui: React.ReactNode, formality: 'sie' | 'du' = 'sie') => (
  <I18nProvider locale="de" messages={de as Messages} formality={formality}>
    {ui}
  </I18nProvider>
)

beforeEach(() => {
  vi.clearAllMocks()
  seed(BILLER)
})

describe('an invoice, in German', () => {
  it('names the heading, actions, amounts, payments and history in German', async () => {
    serve(finalizedInvoice())
    render(german(<InvoiceDetailScreen kind="invoice" documentId="i1" />))
    expect((await screen.findByTestId('invoice-title')).textContent).toBe('Rechnung AR-2026-0001')
    expect(screen.getByTestId('download-pdf')).toHaveTextContent('PDF herunterladen')
    expect(screen.getByTestId('send-email')).toHaveTextContent('Prüfen und senden …')
    expect(screen.getByTestId('record-payment')).toHaveTextContent('Zahlung erfassen')
    expect(screen.getByTestId('create-credit-note')).toHaveTextContent('Gutschrift erstellen')
    const amounts = screen.getByTestId('invoice-amounts')
    for (const word of ['Brutto', 'Bezahlt', 'Gutgeschrieben', 'Offen', 'Fällig']) expect(amounts).toHaveTextContent(word)
    const payments = screen.getByTestId('payments')
    expect(payments).toHaveTextContent('Überweisung')
    expect(within(payments).getByRole('button', { name: 'Zahlung stornieren' })).toBeInTheDocument()
    expect(screen.getByText(/^Finalisiert /)).toBeInTheDocument()
  })

  it('opens the payment window in German and says why Record is off', async () => {
    serve(finalizedInvoice())
    render(german(<InvoiceDetailScreen kind="invoice" documentId="i1" />))
    fireEvent.click(await screen.findByTestId('record-payment'))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('Zahlung erfassen', { selector: 'h2, [role=heading], div' })).toBeInTheDocument()
    fireEvent.change(within(dialog).getByLabelText('Betrag'), { target: { value: '' } })
    expect(screen.getByTestId('dialog-why')).toHaveTextContent('Den erhaltenen Betrag eingeben')
    expect(within(dialog).getByRole('option', { name: 'Überweisung' })).toBeInTheDocument()
  })

  it('names a draft credit note and the reason it cannot be changed, with Sie or du', async () => {
    seed(['invoices.view'])
    serve(makeCreditNote())
    render(german(<InvoiceDetailScreen kind="credit_note" documentId="k1" />))
    expect((await screen.findByTestId('invoice-title')).textContent).toBe('Gutschrift Entwurf')
    expect(screen.getAllByText(/Rechnungen zu ändern braucht das Recht/).length).toBeGreaterThan(0)
  })

  it('says in German why finalizing is blocked', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/invoices/i1') return makeInvoice() as never
      if (path === '/invoices/i1/preview') return { html: '<p/>', warnings: [] } as never
      if (path.startsWith('/invoices/i1/finalize-check'))
        return { number: 'AR-2026-0002', checks: [{ code: 'x', message: 'Server says so', blocking: true }], totals: { gross: '4788.00' }, out_of_order: null, due_date: null } as never
      throw new Error(`unexpected GET ${path}`)
    })
    render(german(<InvoiceDetailScreen kind="invoice" documentId="i1" />))
    fireEvent.click(await screen.findByTestId('finalize'))
    expect(await screen.findByTestId('dialog-why')).toHaveTextContent('Zuerst die als blockierend markierten Punkte beheben.')
    expect(screen.getByTestId('finalize-number')).toHaveTextContent('Nummer: AR-2026-0002')
    expect(screen.getByTestId('finalize-checklist')).toHaveTextContent('Blockiert: Server says so')
  })
})

describe('overdue and repeating invoices, in German', () => {
  it('names the overdue list, the due reminder and the send button', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/dunning/overdue')
        return {
          invoices: [
            { id: 'i1', number: 'AR-2026-0003', customer_name: 'ORF Enterprise', project_name: null, currency: 'EUR', gross: '4788.00', open: '3788.00', due_date: '2026-11-20', days_overdue: 22, level: 1, last_sent_at: null, suggested_level: 2, interest: null },
          ],
          settings: { level1_days: 7, level2_days: 21, level3_days: 35, interest_rate: null },
        } as never
      throw new Error(`unexpected GET ${path}`)
    })
    render(german(<OverdueTab />))
    const row = await screen.findByTestId('overdue-row')
    expect(row).toHaveTextContent('Mahnung 1 gesendet')
    expect(screen.getByTestId('reminder-due')).toHaveTextContent('Mahnung 2 ist fällig')
    expect(screen.getByTestId('send-reminder')).toHaveTextContent('Mahnung 2 senden …')
    expect(screen.getByText('Mahnzeiten und Zinsen')).toBeInTheDocument()
  })

  it('writes the interval of a repeating invoice in German', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path.startsWith('/recurring-invoices'))
        return {
          schedules: [
            { id: 's1', source_id: 'i1', source_number: 'AR-2026-0003', customer_name: 'ORF Enterprise', project_name: null, currency: 'EUR', gross: '4788.00', every_months: 3, next_run: '2027-01-01', end_date: null, is_active: false, runs: 2, last_run_on: null, last_document_id: null, last_error: null, created_at: '2026-07-01T08:00:00Z' },
          ],
        } as never
      throw new Error(`unexpected GET ${path}`)
    })
    render(german(<RecurringTab canEdit />))
    const row = await screen.findByTestId('recurring-row')
    expect(row).toHaveTextContent('Alle 3 Monate (vierteljährlich)')
    expect(screen.getByTestId('paused')).toHaveTextContent('Pausiert')
    expect(screen.getByTestId('recurring-toggle')).toHaveTextContent('Fortsetzen')
  })
})
