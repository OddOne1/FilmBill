/** Settings → Company → Tax in German: the three tabs, the proposal sentences and the du wording. */
import * as React from 'react'
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), delete: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/settings/company/tax',
  useParams: () => ({}),
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import TaxPage from '../tax/page'
import { seed } from '../../../../../components/quotes/__tests__/quote-fixtures'

const german = (ui: React.ReactNode, formality: 'sie' | 'du' = 'sie') => (
  <I18nProvider locale="de" messages={de as Messages} formality={formality}>
    {ui}
  </I18nProvider>
)

const code = (over: Record<string, unknown>) => ({
  id: 'c', code: 'AT-20', name: '20 % USt', rate: '20.0000', category: 'S', legal_notes: {}, notes_reviewed: false,
  reporting_mapping: {}, revenue_account: null, is_active: true, origin_pack: 'at', created_at: '', updated_at: '', notices: [], ...over,
})

beforeEach(() => {
  vi.clearAllMocks()
  window.history.replaceState(null, '', '/settings/company/tax')
  seed(['company.view', 'company.settings.edit', 'parties.view'])
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/company/tax/codes') {
      return [
        code({ id: 'c20' }),
        code({ id: 'cae', code: 'EU-AE', name: 'Reverse charge', rate: '0.0000', category: 'AE', legal_notes: { de: 'Steuerschuld geht über.' } }),
        code({ id: 'cstd', code: 'EU-STD', name: 'Standard', rate: '0.0000', is_active: false }),
      ] as never
    }
    if (path === '/company/tax/classes') {
      return [
        { id: 'k1', key: 'standard', label: 'Normalsteuersatz', code_id: 'c20', code: 'AT-20', rate: '20.0000', category: 'S', code_is_active: true, is_active: true, position: 1, origin_pack: 'at', is_custom: true },
        { id: 'k2', key: 'std2', label: 'Eigener Satz', code_id: 'cstd', code: 'EU-STD', rate: '0.0000', category: 'S', code_is_active: false, is_active: false, position: 2, origin_pack: null, is_custom: false },
      ] as never
    }
    if (path === '/company/tax/rules') return [{ id: 'r', position: 30, name: 'Reverse charge für EU', conditions: {}, outcome: {}, origin_pack: 'x', is_active: true }] as never
    if (path === '/company/tax/no-tax-categories') return [{ category: 'AE', labels: { en: 'Reverse charge — the recipient accounts for the tax.', de: 'Reverse Charge — die Steuerschuld geht auf den Empfänger über.' } }] as never
    if (path.startsWith('/parties')) return { parties: [], total: 0, limit: 200, offset: 0 } as never
    if (path === '/company/tax/id-check-policy') {
      return {
        initial_check_offsets: [0, 1, 7], recheck_interval_days: 90, max_check_age_days: 180,
        interval_choices: [7, 90, null], defaults: { initial_check_offsets: [0, 1, 7], recheck_interval_days: 90, max_check_age_days: 180 },
      } as never
    }
    throw new Error(`unexpected GET ${path}`)
  })
  vi.mocked(api.post).mockResolvedValue({
    seller_country: 'AT', treatment: 'eu_reverse_charge', treatment_label: 'Reverse charge (EU)', code: 'EU-AE', rate: '0.0000',
    legal_note: null, applied_rule: 'Reverse charge für EU', applied_rule_position: 30, reasons: ['x'], warnings: [], blocking: false,
    would_have_applied: { code: 'AT-20', rate: '20.0000', treatment_label: 'Inland', applied_rule: 'Inland', applied_rule_position: 10 },
  } as never)
})

describe('The tax settings in German', () => {
  it('names the codes tab sections, the rate status and the no-tax kind in German', async () => {
    render(german(<TaxPage />))
    expect(await screen.findByText('Sätze')).toBeInTheDocument()
    expect(screen.getByText('Fälle ohne Steuer')).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Fall testen' })).toBeInTheDocument()
    expect(screen.getByText('hier hinzugefügt')).toBeInTheDocument()
    expect(screen.getByText('Satz hinzufügen')).toBeInTheDocument()
    // The kind's label comes from the server in both languages; the German screen shows the German one.
    expect(screen.getByText(/Reverse Charge — die Steuerschuld/)).toBeInTheDocument()
    expect(screen.getByText('Hinweis nicht geprüft')).toBeInTheDocument()
    expect(screen.getAllByText(/Legen Sie Ihren Satz fest/).length).toBeGreaterThan(0)
  })

  it('opens the add-rate panel in German', async () => {
    render(german(<TaxPage />))
    fireEvent.click(await screen.findByTestId('tax-add-rate'))
    expect(await screen.findByRole('dialog', { name: 'Satz hinzufügen' })).toBeInTheDocument()
    expect(screen.getByText('Über 0 und unter 100.')).toBeInTheDocument()
    expect(screen.getByText('Code (optional)')).toBeInTheDocument()
  })

  it('asks the server and words the answer in German on the test tab', async () => {
    render(german(<TaxPage />))
    fireEvent.click(await screen.findByRole('tab', { name: 'Fall testen' }))
    expect(await screen.findByText('Land des Verkäufers')).toBeInTheDocument()
    expect(await screen.findByText(/Entschieden durch Regel 30/)).toBeInTheDocument()
    expect(screen.getByText(/Ohne die Ausnahme wäre es/)).toBeInTheDocument()
    expect(screen.getByText('Wie es dazu kam')).toBeInTheDocument()
    expect(screen.getAllByRole('option', { name: 'Inlandssatz für ausländische Geschäftskunden' })).toHaveLength(2)
  })

  it('words the ID checks tab in German and in du', async () => {
    const { unmount } = render(german(<TaxPage />))
    fireEvent.click(await screen.findByRole('tab', { name: 'ID-Prüfungen' }))
    expect(await screen.findByText('Prüfungen in den ersten Tagen')).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Aus' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: '90 Tage' })).toBeInTheDocument()
    unmount()
    render(german(<TaxPage />, 'du'))
    fireEvent.click(await screen.findByRole('tab', { name: 'Fall testen' }))
    expect(await screen.findByText(/Das Land deines Unternehmens/)).toBeInTheDocument()
  })
})
