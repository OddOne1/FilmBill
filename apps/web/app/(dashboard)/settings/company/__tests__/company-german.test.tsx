/** Company settings (General, Bank accounts, Accounting, Number series, Document texts) in German. */
import * as React from 'react'
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/settings/company',
  useParams: () => ({}),
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import CompanyGeneralPage from '../page'
import BankAccountsPage from '../bank-accounts/page'
import AccountingPage from '../accounting/page'
import NumberSeriesPage from '../number-series/page'
import DocumentTextsPage from '../document-texts/page'
import { seed } from '../../../../../components/quotes/__tests__/quote-fixtures'

const german = (ui: React.ReactNode, formality: 'sie' | 'du' = 'sie') => (
  <I18nProvider locale="de" messages={de as Messages} formality={formality}>
    {ui}
  </I18nProvider>
)

beforeEach(() => {
  vi.clearAllMocks()
  seed(['company.view', 'company.settings.edit', 'number_series.manage', 'quotes.view', 'quotes.edit'])
})

describe('Company settings in German', () => {
  it('names the general fields, the months and the production fee in German', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/company') {
        return {
          id: 'c1', legal_name: 'YON Studio OG', address_country: 'AT', default_currency: 'EUR', default_language: 'de',
          timezone: 'Europe/Vienna', fiscal_year_start_month: 1, item_name_languages: 'en',
        } as never
      }
      if (path === '/company/production-fee') return { percent: '10', kinds: ['labor'] } as never
      throw new Error(`unexpected GET ${path}`)
    })
    render(german(<CompanyGeneralPage />))
    await waitFor(() => expect(screen.getByDisplayValue('YON Studio OG')).toBeInTheDocument())
    expect(screen.getByText('Firmenwortlaut')).toBeInTheDocument()
    expect(screen.getByText('Firmenbuchnummer')).toBeInTheDocument()
    expect(screen.getByText('Posten auch auf Deutsch benennen')).toBeInTheDocument()
    // The month list follows the language: Jänner is what the German locale of Austria calls January.
    expect(screen.getByRole('option', { name: 'Jänner' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Dezember' })).toBeInTheDocument()
    expect(screen.getByText('Standard-Produktionsgebühr')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Änderungen speichern' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Ändern …' })).toBeInTheDocument()
  })

  it('opens the country dialog in German and shows the confirm button with the code', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/company') {
        return { id: 'c1', legal_name: 'YON Studio OG', address_country: 'AT', default_currency: 'EUR', default_language: 'de', timezone: 'Europe/Vienna', fiscal_year_start_month: 1, item_name_languages: 'en' } as never
      }
      return { percent: null, kinds: [] } as never
    })
    render(german(<CompanyGeneralPage />))
    fireEvent.click(await screen.findByTestId('company-change-country'))
    expect(await screen.findByText(/Land ändern von/)).toBeInTheDocument()
    expect(screen.getByText('Die Sätze des neuen Landes einrichten (empfohlen)')).toBeInTheDocument()
    expect(screen.getByTestId('change-country-confirm')).toHaveTextContent('Land eingeben')
  })

  it('shows the bank accounts page with the default marker and the remove action in German', async () => {
    vi.mocked(api.get).mockResolvedValue([
      { id: 'b1', iban_formatted: 'AT61 1904 3002 3457 3201', label: null, bank_name: null, bic: null, is_default: true },
      { id: 'b2', iban_formatted: 'DE89 3704 0044 0532 0130 00', label: 'Gehälter', bank_name: 'Bank', bic: null, is_default: false },
    ] as never)
    render(german(<BankAccountsPage />))
    expect(await screen.findByText('Zum Standard machen')).toBeInTheDocument()
    expect(screen.getByText('Konto hinzufügen')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /Entfernen/ })).toHaveLength(2)
    expect(screen.getByText('Leerzeichen sind in Ordnung – einfügen, wie es gedruckt ist.')).toBeInTheDocument()
  })

  it('says in German that the accounting answers are recorded and not applied, and the advisor hint follows du', async () => {
    vi.mocked(api.get).mockResolvedValue({
      id: 'c1', bookkeeping_mode: 'ear', vat_timing: 'soll', kleinunternehmer: false, chart_of_accounts_template: null,
      export_format: null, archive_date_basis: 'invoice_date', month_approval_enabled: false,
    } as never)
    const { unmount } = render(german(<AccountingPage />))
    expect(await screen.findAllByText('Legen Sie das mit Ihrer Steuerberatung fest.')).not.toHaveLength(0)
    expect(screen.getByText('erfasst, aber nicht angewendet')).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Österreich – Einheitskontenrahmen (Platzhalter)' })).toBeInTheDocument()
    unmount()
    render(german(<AccountingPage />, 'du'))
    expect(await screen.findAllByText('Lege das mit deiner Steuerberatung fest.')).not.toHaveLength(0)
  })

  it('shows a number series card with its German count line, turn-of-year choices and the no-changes button', async () => {
    vi.mocked(api.get).mockResolvedValue([
      {
        id: 's1', document_type: 'invoice', name: 'Ausgangsrechnungen', pattern: 'AR-{YYYY}-{SEQ}', reset: 'yearly',
        next_value: 5, current_period: null, padding: 4, is_active: true, created_at: '2026-01-01T00:00:00Z', updated_at: null,
        allocated_count: 4, latest_number: 'AR-2026-0004',
      },
    ] as never)
    vi.mocked(api.post).mockResolvedValue({ number: 'AR-2026-0005', starts_new_period: false, warnings: [] } as never)
    render(german(<NumberSeriesPage />))
    expect(await screen.findByText('4 vergeben, zuletzt AR-2026-0004')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Ausgangsrechnungen/ }))
    expect(await screen.findByText('Jedes Jahr neu beginnen')).toBeInTheDocument()
    expect(screen.getByText('Ohne Neubeginn weiterzählen')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Keine Änderungen' })).toBeDisabled()
    // The pattern tokens stay as they are: they are what the server substitutes.
    expect(screen.getByText(/Platzhalter: \{YYYY\}, \{YY\}, \{MM\}, \{SEQ\}/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('radio', { name: /Ohne Neubeginn weiterzählen/ }))
    expect(await screen.findByText(/Der Wechsel zu „Ohne Neubeginn weiterzählen“/)).toBeInTheDocument()
  })

  it('labels the document texts by type and language in German', async () => {
    vi.mocked(api.get).mockResolvedValue({
      texts: [
        { document_type: 'quote', language: 'de', kind: 'intro', body: 'Hallo', is_default: true, variables: ['number'] },
        { document_type: 'quote', language: 'en', kind: 'intro', body: 'Hello', is_default: false, variables: ['number'] },
        { document_type: 'invoice', language: 'de', kind: 'email_subject', body: 'Betreff', is_default: true, variables: ['number'] },
      ],
      variables: [],
    } as never)
    vi.mocked(api.post).mockResolvedValue({ text: 'Vorschau' } as never)
    render(german(<DocumentTextsPage />))
    const tabs = await screen.findAllByRole('tab')
    expect(tabs.map((tab) => tab.textContent)).toEqual(['Angebote', 'Rechnungen', 'Gutschriften', 'Bestellungen', 'Lieferscheine', 'Gerätelisten', 'Auftragsbestätigungen', 'Mahnschreiben', 'Überstundennachweise', 'Briefe'])
    expect(await screen.findByRole('textbox', { name: 'Einleitungstext (Deutsch)' })).toBeInTheDocument()
    expect(screen.getAllByText('Mitgelieferter Text').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Variablen – anklicken oder in den Text ziehen:').length).toBeGreaterThan(0)
    fireEvent.click(screen.getByRole('tab', { name: 'Rechnungen' }))
    expect(screen.getByRole('textbox', { name: 'Rechnung: E-Mail-Betreff (Deutsch)' })).toBeInTheDocument()
  })
})
