/**
 * Shared fixtures for the quote screens' tests (Q1 and Q2).
 */
import { vi } from 'vitest'
import { api } from '@/lib/api'
import { useCompanyStore } from '@/stores/company-store'
import type { QuoteDetail } from '../quote-api'

export const EDITOR = ['projects.view', 'budgets.view', 'budgets.edit', 'quotes.view', 'quotes.edit', 'documents.finalize']
export const ACCOUNTANT = ['projects.view', 'budgets.view', 'quotes.view', 'documents.finalize']

export function seed(permissions: string[]) {
  useCompanyStore.setState({
    companies: [
      {
        id: 'c1',
        legal_name: 'YON Studio OG',
        trading_name: null,
        display_name: 'YON Studio OG',
        default_currency: 'EUR',
        role: 'owner',
        permissions,
        expires_at: null,
      },
    ],
    activeCompanyId: 'c1',
    loaded: true,
    error: null,
  })
}

export function makeQuote(overrides: Partial<QuoteDetail> = {}): QuoteDetail {
  const base: QuoteDetail = {
    id: 'q1',
    chain_id: 'q1',
    number: null,
    version: 1,
    status: 'draft',
    display_status: 'draft',
    withdrawn: false,
    customer_name: 'ORF Enterprise',
    project_id: 'p1',
    project_name: 'Spot Sommer 2026',
    budget_id: 'b1',
    budget_name: 'Estimate',
    net: '3990.00',
    gross: '4788.00',
    currency: 'EUR',
    document_date: null,
    valid_until: '2027-01-03',
    created_at: '2026-12-04T08:00:00Z',
    language: 'de',
    view_mode: 'lines',
    head_style: 'letter',
    party_id: 'party1',
    recipient: { name: 'ORF Enterprise', lines: ['ORF Enterprise', 'Würzburggasse 30', '1136 Wien'], vat_id: 'ATU16360407', vat_verified: false, business_status: 'business', tax_country: 'AT' },
    title: 'Spot Sommer 2026',
    service_period_start: null,
    service_period_end: null,
    payment_terms_choice: 'blank',
    payment_terms_text: null,
    payment_terms_printed: null,
    intro_text: 'Sehr geehrte Damen und Herren,',
    closing_text: 'Mit freundlichen Grüßen',
    reference: null,
    contact_user_id: null,
    contact_text: null,
    contact_name: 'Owner Tester',
    tax_override_code: null,
    tax_override_reason: null,
    withdrawn_reason: null,
    can_discard: false,
    discard_finalized: false,
    discard_refusal: null,
    decided_on: null,
    decision_note: null,
    finalized_at: null,
    groups: [{ id: 'g1', parent_id: null, position: 10, title: 'Crew', description: null, subtotal: '3990.00', uniform_period: true }],
    lines: [
      {
        id: 'l1', group_id: 'g1', position: 10, name: 'DoP', description: null, serial_text: null, kind: 'labor',
        quantity: '1.0000', period_value: '3.0000', period_unit: 'day', factor: '1.0000', unit_price: '850.0000',
        discount_mode: null, discount_value: null, net: '2550.00', tax_code: 'AT-20', tax_rate: '20.0000',
        tax_proposed_code: 'AT-20', tax_proposed_rule: 'domestic', tax_override_code: null, tax_override_reason: null, from_budget: true,
      },
      {
        id: 'l2', group_id: 'g1', position: 20, name: 'Gaffer', description: null, serial_text: null, kind: 'labor',
        quantity: '1.0000', period_value: '3.0000', period_unit: 'day', factor: '1.0000', unit_price: '550.0000',
        discount_mode: null, discount_value: null, net: '1650.00', tax_code: 'AT-20', tax_rate: '20.0000',
        tax_proposed_code: 'AT-20', tax_proposed_rule: 'domestic', tax_override_code: null, tax_override_reason: null, from_budget: true,
      },
    ],
    adjustments: [],
    totals: {
      sum_positions: '3990.00',
      adjustments: [],
      net: '3990.00',
      vat: [{ code: 'AT-20', rate: '20.0000', net: '3990.00', vat: '798.00', gross: '4788.00' }],
      vat_total: '798.00',
      gross: '4788.00',
    },
    problems: [],
    warnings: [],
    tax_codes: [
      { code: 'AT-20', name: 'Normal', rate: '20.0000', category: 'S' },
      { code: 'AT-10', name: 'Reduced', rate: '10.0000', category: 'S' },
    ],
    versions: [{ id: 'q1', version: 1, status: 'draft', display_status: 'draft', number: null, finalized_at: null, finalized_by_name: null, pdf_sha256: null, pdf_bytes: null }],
    dispatches: [],
    budget_locked: false,
    tree: [],
    linked_budget: null,
    invoices: [],
    invoice_refusal: null,
    revise_refusal: null,
    budget_from_quote_reason: null,
    emails: [],
    email_pending: false,
    ...overrides,
  }
  // The order the server sends (quote_service.walk): children by position,
  // a line before a group at the same position. A test that wants another
  // order passes its own `tree`.
  return overrides.tree ? base : { ...base, tree: treeFor(base.groups, base.lines) }
}

export function treeFor(groups: QuoteDetail['groups'], lines: QuoteDetail['lines']): QuoteDetail['tree'] {
  const out: QuoteDetail['tree'] = []
  const visit = (parent: string | null, depth: number) => {
    const children = [
      ...lines.filter((l) => (l.group_id ?? null) === parent).map((l) => ({ kind: 'line' as const, id: l.id, position: l.position, rank: 0 })),
      ...groups.filter((g) => (g.parent_id ?? null) === parent).map((g) => ({ kind: 'group' as const, id: g.id, position: g.position, rank: 1 })),
    ].sort((a, b) => a.position - b.position || a.rank - b.rank)
    for (const child of children) {
      out.push({ kind: child.kind, id: child.id, depth, group_id: parent })
      if (child.kind === 'group') visit(child.id, depth + 1)
    }
  }
  visit(null, 0)
  return out
}

export function finalizedQuote(overrides: Partial<QuoteDetail> = {}): QuoteDetail {
  return makeQuote({
    number: 'AN-2026-0014',
    status: 'finalized',
    display_status: 'finalized',
    document_date: '2026-12-04',
    finalized_at: '2026-12-04T09:00:00Z',
    versions: [{ id: 'q1', version: 1, status: 'finalized', display_status: 'finalized', number: 'AN-2026-0014', finalized_at: '2026-12-04T09:00:00Z', finalized_by_name: 'Owner Tester', pdf_sha256: 'abcdef0123456789', pdf_bytes: 1234 }],
    ...overrides,
  })
}

export function serve(quote: QuoteDetail, extra: Record<string, unknown> = {}) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path in extra) return extra[path] as never
    if (path === `/quotes/${quote.id}`) return quote as never
    if (path === `/quotes/${quote.id}/preview`) return { html: '<p>page</p>', warnings: [] } as never
    throw new Error(`unexpected GET ${path}`)
  })
}

