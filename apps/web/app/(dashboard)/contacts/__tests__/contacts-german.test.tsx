/**
 * The contacts screens in German: the list, and a contact's Basics, Tax,
 * Addresses and Banking tabs — through the real provider and the real German
 * catalogue.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, within } from '@testing-library/react'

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
  useParams: () => ({ id: 'p1' }),
  usePathname: () => '/contacts/p1',
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import PartyDetailPage from '../[id]/page'
import PartiesPage from '../page'
import { useCompanyStore } from '@/stores/company-store'

const german = (ui: React.ReactNode) => (
  <I18nProvider locale="de" messages={de as Messages} formality="sie">
    {ui}
  </I18nProvider>
)

const CHECK = {
  id: 'c1',
  tax_id_id: 't1',
  vat_id: 'DE123456789',
  country: 'DE',
  kind: 'vat',
  provider: 'vies',
  trigger_kind: 'manual',
  qualified: false,
  status: 'valid',
  response: {},
  consultation_ref: null,
  registered_name: 'Berlin Produktion Gesellschaft m.b.H.',
  registered_address: null,
  name_match: 'partial',
  address_match: null,
  registration_active: null,
  gst_registered: null,
  manual_note: null,
  evidence_reference: null,
  valid_until: null,
  change_detected: null,
  checked_at: '2026-10-24T10:00:00Z',
  detail: '',
  trader_name: null,
  trader_address: null,
}

const TAX_ID = {
  id: 't1',
  kind: 'vat',
  country: 'DE',
  value: 'DE123456789',
  value_as_entered: 'DE123456789',
  is_primary: true,
  is_active: true,
  notes: null,
  replaces_id: null,
  verifiable: true,
  initial_checks_done: 1,
  next_check_at: '2027-01-22T10:00:00Z',
  unavailable_streak: 0,
  needs_attention: false,
  needs_attention_reason: null,
  latest_check: CHECK,
  created_at: '2026-10-24T00:00:00Z',
  updated_at: '2026-10-24T00:00:00Z',
}

const PARTY = {
  is_team_member: false,
  team_user_id: null,
  team_login_email: null,
  id: 'p1',
  type: 'organisation',
  parent_id: null,
  name: 'Berlin Produktion GmbH',
  trading_name: null,
  legal_form: null,
  register_number: null,
  register_court: null,
  title: null,
  position: null,
  is_customer: true,
  is_supplier: false,
  is_partner: false,
  is_crew: false,
  tags: [],
  party_number: 'K-0002',
  language: null,
  default_currency: null,
  payment_terms_days: 14,
  payment_terms_text: null,
  po_reference: null,
  notes: null,
  business_status: 'auto',
  tax_country: 'DE',
  tax_status_note: null,
  name_not_split: false,
  is_sole_proprietor: false,
  needs_attention_reasons: [],
  restricted_withheld: false,
  recheck_interval_days: null,
  tax_override: null,
  einvoice_routing: {},
  is_active: true,
  created_at: '2026-10-24T00:00:00Z',
  updated_at: '2026-10-24T00:00:00Z',
  vat_verified: true,
  latest_vat_check: null,
  buyer_type: 'business',
  buyer_type_reason: 'organisation',
  tax_ids: [TAX_ID],
  addresses: [],
  contact_points: [
    { id: 'cp1', kind: 'email', purpose: 'invoice', value: 'buchhaltung@berlin.example', is_primary: true },
  ],
  bank_accounts: [],
  children: [],
  duplicates: [],
}

const field = (value: unknown, source: string | null) => ({ value, source })
const RESOLVED = {
  own_level: 'organisation',
  ids: { organisation: 'p1' },
  names: { organisation: 'Berlin Produktion GmbH' },
  contact_name: field('Berlin Produktion GmbH', 'organisation'),
  invoice_name: field('Berlin Produktion GmbH', 'organisation'),
  billing_address: field(null, null),
  vat_id: field('DE123456789', 'organisation'),
  vat_verified: field(true, 'organisation'),
  tax_id_kind: field('vat', 'organisation'),
  tax_status_note: field(null, null),
  tax_id_evidence: field(null, null),
  tax_country: field('DE', 'organisation'),
  business_status: field('auto', 'organisation'),
  tax_override: field(null, null),
  language: field(null, null),
  default_currency: field(null, null),
  payment_terms_days: field(14, 'organisation'),
  payment_terms_text: field(null, null),
  po_reference: field(null, null),
  email: field(null, null),
  phone: field(null, null),
  einvoice_routing: field(null, null),
  buyer_type: 'business',
  buyer_type_reason: 'organisation',
  is_sole_proprietor: false,
  owner_name: { value: null, source: null },
}

const PREVIEW = {
  seller_country: 'AT',
  treatment: 'eu_reverse_charge',
  treatment_label: 'Reverse charge (EU)',
  code: 'EU-AE',
  rate: '0.0000',
  legal_note: null,
  applied_rule: 'Rule 30',
  applied_rule_position: 30,
  reasons: [],
  warnings: [],
  blocking: false,
  would_have_applied: null,
}

function seedCompany() {
  useCompanyStore.setState({
    companies: [
      {
        id: 'c1',
        legal_name: 'YON Studio OG',
        trading_name: null,
        display_name: 'YON Studio OG',
        default_currency: 'EUR',
        role: 'owner',
        permissions: ['parties.view', 'parties.edit'],
        expires_at: null,
      },
    ],
    activeCompanyId: 'c1',
    loaded: true,
    error: null,
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  seedCompany()
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/parties/p1') return PARTY as never
    if (path === '/parties/p1/resolved') return RESOLVED as never
    if (path.includes('/checks')) return [CHECK] as never
    if (path.startsWith('/parties')) {
      return { parties: [PARTY], total: 1, limit: 50, offset: 0 } as never
    }
    return [] as never
  })
  vi.mocked(api.post).mockImplementation(async (path: string) =>
    (path.endsWith('/tax-preview') ? PREVIEW : {}) as never,
  )
})

describe('the contacts list, in German', () => {
  it('names the heading, roles and status chips in German', async () => {
    render(german(<PartiesPage />))
    expect(await screen.findByText('Berlin Produktion GmbH')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Kontakte' })).toBeInTheDocument()
    expect(screen.getByTestId('party-chip-verified-p1')).toHaveTextContent('USt geprüft')
    expect(screen.getByText('Kunde')).toBeInTheDocument()
  })
})

describe('a contact, in German', () => {
  it('names the tabs, the basics and the payment terms in German', async () => {
    render(german(<PartyDetailPage />))
    expect(await screen.findByText('← Kontakte')).toBeInTheDocument()
    for (const name of ['Grunddaten', 'Adressen', 'Telefon und E-Mail', 'Steuer', 'Bank']) {
      expect(screen.getByRole('tab', { name })).toBeInTheDocument()
    }
    expect(await screen.findByText('Rollen – ein Kontakt kann mehrere gleichzeitig sein')).toBeInTheDocument()
  })

  it('shows the tax tab, its identifier states and the document panel in German', async () => {
    render(german(<PartyDetailPage />))
    await screen.findByTestId('party-resolved-panel')
    expect(
      within(screen.getByTestId('party-resolved-panel')).getByText('Was ein Dokument verwenden würde'),
    ).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: 'Steuer' }))
    expect(await screen.findByTestId('party-verified-flag')).toHaveTextContent(
      'Steuerlich geprüft: ein Reverse Charge kann vorgeschlagen werden.',
    )
    expect(screen.getByTestId('tax-id-status-valid-t1')).toHaveTextContent('Bestätigt')
    expect(screen.getByTestId('tax-id-name-partial-t1')).toHaveTextContent('Name ist ähnlich')
    expect(screen.getByTestId('tax-id-t1')).toHaveTextContent('Geprüft am')
    expect(screen.getByTestId('tax-id-t1')).toHaveTextContent('nächste Prüfung am')
    expect(screen.getByTestId('tax-id-party-name-t1')).toHaveTextContent(
      'Kontakt sagt: Berlin Produktion GmbH',
    )
    expect(screen.getByTestId('tax-id-check-t1')).toHaveTextContent('Jetzt prüfen')
    expect(screen.getByTestId('party-buyer-type')).toHaveTextContent(
      'Behandelt als Unternehmen — eine Organisation',
    )
    expect(await screen.findByTestId('party-tax-preview')).toHaveTextContent('mit 0.0000 %')
  })

  it('writes dates in the German format', async () => {
    render(german(<PartyDetailPage />))
    await screen.findByTestId('party-resolved-panel')
    fireEvent.click(screen.getByRole('tab', { name: 'Steuer' }))
    // 22 January 2027 in the German form, not 1/22/2027.
    expect(await screen.findByText(/nächste Prüfung am 22\.1\.2027/)).toBeInTheDocument()
  })

  it('names the address and phone/email forms in German', async () => {
    render(german(<PartyDetailPage />))
    await screen.findByTestId('party-resolved-panel')
    fireEvent.click(screen.getByRole('tab', { name: 'Adressen' }))
    expect(await screen.findByText('Eine Adresse hinzufügen')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Adresse hinzufügen' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: 'Telefon und E-Mail' }))
    expect(await screen.findByText('Eine Telefonnummer oder E-Mail hinzufügen')).toBeInTheDocument()
    expect(screen.getByText(/E-Mail · Rechnungen/)).toBeInTheDocument()
  })

  it('names the banking tab in German', async () => {
    render(german(<PartyDetailPage />))
    await screen.findByTestId('party-resolved-panel')
    fireEvent.click(screen.getByRole('tab', { name: 'Bank' }))
    expect(await screen.findByText('Kein Konto hinterlegt.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Konto hinzufügen' })).toBeInTheDocument()
  })
})
