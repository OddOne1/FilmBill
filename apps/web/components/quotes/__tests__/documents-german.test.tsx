/**
 * The quote and invoice lists, pages and "new" dialogs in German, through the
 * real provider and the real German catalogue.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'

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
  usePathname: () => '/quotes',
  useParams: () => ({}),
  useRouter: () => ({ push: vi.fn() }),
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import QuotesPage from '@/app/(dashboard)/quotes/page'
import InvoicesPage from '@/app/(dashboard)/invoices/page'
import { CreateQuoteDialog, NewQuoteDialog } from '../quotes-list'
import { NewInvoiceDialog } from '../../invoices/invoices-list'
import { EDITOR, seed } from './quote-fixtures'

const german = (ui: React.ReactNode, formality: 'sie' | 'du' = 'sie') => (
  <I18nProvider locale="de" messages={de as Messages} formality={formality}>
    {ui}
  </I18nProvider>
)

const quote = {
  id: 'q1', number: 'AN-2026-001', customer_name: 'ORF', project_name: 'Spot', budget_id: null, budget_name: null,
  display_status: 'sent', withdrawn: true, net: '100.00', gross: '120.00', currency: 'EUR', valid_until: '2026-12-31', version: 2,
}
const invoice = {
  id: 'i1', number: null, customer_name: 'ORF', project_name: null, display_status: 'partially_paid', status: 'finalized',
  gross: '120.00', open: '60.00', currency: 'EUR', document_date: '2026-12-01', due_date: '2026-12-15',
}

beforeEach(() => {
  vi.clearAllMocks()
  seed([...EDITOR, 'invoices.view', 'invoices.edit'])
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path.startsWith('/quotes')) return { quotes: [quote] } as never
    if (path.startsWith('/invoices')) return { documents: [invoice] } as never
    if (path.startsWith('/credit-notes')) return { documents: [] } as never
    if (path.startsWith('/parties')) return { parties: [], total: 0, limit: 200, offset: 0 } as never
    if (path.startsWith('/projects')) return { projects: [], total: 0, limit: 200, offset: 0 } as never
    return {} as never
  })
})

describe('quotes, in German', () => {
  it('shows the page, the table heads and the status words in German', async () => {
    render(german(<QuotesPage />))
    expect(await screen.findByTestId('quote-row')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Angebote' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Neues Angebot/ })).toBeInTheDocument()
    expect(screen.getByText('Gültig bis')).toBeInTheDocument()
    expect(screen.getByText('Brutto')).toBeInTheDocument()
    expect(screen.getByTestId('quote-status')).toHaveTextContent('Versendet')
    expect(screen.getByText('Zurückgezogen')).toBeInTheDocument()
    expect(screen.getByTestId('quote-budget')).toHaveTextContent('Kein Budget')
    expect(screen.getByLabelText('Angebote durchsuchen')).toBeInTheDocument()
  })

  it('says why a new quote cannot be made yet, in German', async () => {
    render(german(<NewQuoteDialog open onOpenChange={() => {}} onCreated={() => {}} />))
    expect(await screen.findByTestId('new-quote-why')).toHaveTextContent('Es gibt noch keinen Kunden.')
    expect(screen.getByRole('option', { name: 'Kein Projekt' })).toBeInTheDocument()
  })

  it('names the extras with the right German number form', async () => {
    const options = {
      budgets: [
        { id: 'b1', name: 'Estimate', is_primary: true, locked: true, extras_count: 1, net: '10.00', currency: 'EUR' },
        { id: 'b2', name: 'Alt', is_primary: false, locked: true, extras_count: 2, net: '10.00', currency: 'EUR' },
      ],
      default_party_id: null,
      default_language: 'de',
    }
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/projects/p1/quote-options') return options as never
      return { parties: [] } as never
    })
    render(german(<CreateQuoteDialog open onOpenChange={() => {}} projectId="p1" onCreated={() => {}} />))
    expect((await screen.findByTestId('extras-notice')).textContent).toContain('1 Extra, das nicht im Angebot steht')
    fireEvent.change(screen.getByRole('combobox', { name: 'Budget' }), { target: { value: 'b2' } })
    expect(screen.getByTestId('extras-notice').textContent).toContain('2 Extras, die nicht im Angebot stehen')
  })
})

describe('invoices, in German', () => {
  it('shows the tabs, the table heads and the payment state in German', async () => {
    render(german(<InvoicesPage />))
    expect(await screen.findByTestId('invoice-row')).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Gutschriften' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Überfällig' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Wiederkehrend' })).toBeInTheDocument()
    expect(screen.getByTestId('invoice-status')).toHaveTextContent('Teilbezahlt')
    expect(screen.getByText('Fällig')).toBeInTheDocument()
    expect(screen.getByTestId('invoice-row')).toHaveTextContent('Entwurf')
  })

  it('says why a new invoice cannot be made yet, with du or Sie', async () => {
    render(german(<NewInvoiceDialog open onOpenChange={() => {}} onCreated={() => {}} />))
    expect(await screen.findByTestId('new-invoice-why')).toHaveTextContent('Es gibt noch keinen Kunden.')
    expect(screen.getByRole('button', { name: 'Rechnung erstellen' })).toBeDisabled()
  })
})
