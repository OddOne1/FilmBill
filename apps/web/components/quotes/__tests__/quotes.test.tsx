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
  usePathname: () => '/quotes/q1',
  useParams: () => ({ quoteId: 'q1' }),
  useRouter: () => ({ push }),
}))

import { api } from '@/lib/api'
import { useCompanyStore } from '@/stores/company-store'
import { QuoteDetailScreen } from '../quote-detail'
import { CreateQuoteDialog } from '../quotes-list'
import { EMAIL_REASON, EDIT_REASON, type QuoteDetail, type QuoteOptions, type FinalizeCheck } from '../quote-api'

/**
 * Quotes in the browser (Q1). Every number on these screens is the server's:
 * the fixtures carry totals no browser sum of the lines would give (a
 * discount is in them), and the tests assert that what is shown is what was
 * SENT BACK after an edit — never something the screen worked out.
 */

const EDITOR = ['projects.view', 'budgets.view', 'budgets.edit', 'quotes.view', 'quotes.edit', 'documents.finalize']
const ACCOUNTANT = ['projects.view', 'budgets.view', 'quotes.view', 'documents.finalize']

function seed(permissions: string[]) {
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

function makeQuote(overrides: Partial<QuoteDetail> = {}): QuoteDetail {
  return {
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
    party_id: 'party1',
    recipient: { name: 'ORF Enterprise', lines: ['ORF Enterprise', 'Würzburggasse 30', '1136 Wien'], vat_id: 'ATU16360407', vat_verified: false, business_status: 'business', tax_country: 'AT' },
    title: 'Spot Sommer 2026',
    service_period_start: null,
    service_period_end: null,
    payment_terms: null,
    intro_text: 'Sehr geehrte Damen und Herren,',
    closing_text: 'Mit freundlichen Grüßen',
    reference: null,
    contact_user_id: null,
    contact_text: null,
    contact_name: 'Owner Tester',
    tax_override_code: null,
    tax_override_reason: null,
    withdrawn_reason: null,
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
    ...overrides,
  }
}

function finalizedQuote(overrides: Partial<QuoteDetail> = {}): QuoteDetail {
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

function serve(quote: QuoteDetail, extra: Record<string, unknown> = {}) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path in extra) return extra[path] as never
    if (path === `/quotes/${quote.id}`) return quote as never
    if (path === `/quotes/${quote.id}/preview`) return { html: '<p>page</p>', warnings: [] } as never
    throw new Error(`unexpected GET ${path}`)
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  seed(EDITOR)
})

describe('Create quote', () => {
  const options: QuoteOptions = {
    budgets: [
      { id: 'b1', name: 'Estimate', is_primary: true, locked: true, extras_count: 2, net: '12517.20', currency: 'EUR' },
      { id: 'b2', name: 'Alternative', is_primary: false, locked: true, extras_count: 0, net: '9000.00', currency: 'EUR' },
    ],
    default_party_id: 'party1',
    default_language: 'en',
  }

  beforeEach(() => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/projects/p1/quote-options') return options as never
      if (path.startsWith('/parties')) return { parties: [{ id: 'party1', name: 'ORF Enterprise' }], total: 1, limit: 200, offset: 0 } as never
      throw new Error(`unexpected GET ${path}`)
    })
  })

  it('says how many extras stay off the quote, and goes when a budget has none', async () => {
    render(<CreateQuoteDialog open onOpenChange={() => {}} projectId="p1" onCreated={() => {}} />)
    expect((await screen.findByTestId('extras-notice')).textContent).toContain('This budget has 2 extras that are not on the quote.')
    fireEvent.change(screen.getByRole('combobox', { name: 'Budget' }), { target: { value: 'b2' } })
    expect(screen.queryByTestId('extras-notice')).toBeNull()
  })

  it('takes the defaults the server gave and sends them', async () => {
    vi.mocked(api.post).mockResolvedValue(makeQuote({ id: 'new1' }) as never)
    const created = vi.fn()
    render(<CreateQuoteDialog open onOpenChange={() => {}} projectId="p1" onCreated={created} />)
    await screen.findByTestId('extras-notice')
    await waitFor(() => expect((screen.getByRole('combobox', { name: 'Customer' }) as HTMLSelectElement).value).toBe('party1'))
    expect((screen.getByRole('combobox', { name: 'Language' }) as HTMLSelectElement).value).toBe('en')
    fireEvent.click(screen.getByRole('button', { name: 'Make the quote' }))
    await waitFor(() => expect(created).toHaveBeenCalledWith('new1'))
    expect(api.post).toHaveBeenCalledWith('/quotes', { budget_id: 'b1', party_id: 'party1', language: 'en', view_mode: 'lines' })
  })

  it('says why it cannot make a quote when no budget is offered', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/projects/p1/quote-options') return { ...options, budgets: [] } as never
      return { parties: [], total: 0, limit: 200, offset: 0 } as never
    })
    render(<CreateQuoteDialog open onOpenChange={() => {}} projectId="p1" onCreated={() => {}} />)
    expect((await screen.findByTestId('create-why')).textContent).toContain('Make a budget primary or lock one first')
    expect((screen.getByRole('button', { name: 'Make the quote' }) as HTMLButtonElement).disabled).toBe(true)
  })
})

describe('the quote screen', () => {
  it('shows the totals the server sends back after an edit, not a sum of its own', async () => {
    serve(makeQuote())
    render(<QuoteDetailScreen quoteId="q1" />)
    expect((await screen.findByTestId('total-net')).textContent).toContain('3,990.00')
    // The server re-priced: its net is deliberately NOT 1 × 3 × 900 + 1650.
    vi.mocked(api.patch).mockResolvedValue(
      makeQuote({
        lines: [{ ...makeQuote().lines[0], unit_price: '900.0000', net: '2700.00' }, makeQuote().lines[1]],
        totals: { ...makeQuote().totals!, net: '4111.11', gross: '4933.33' },
      }) as never,
    )
    const price = screen.getByRole('textbox', { name: 'Price of DoP' })
    fireEvent.blur(price, { target: { value: '900' } })
    await waitFor(() => expect(screen.getByTestId('total-net').textContent).toContain('4,111.11'))
    expect(api.patch).toHaveBeenCalledWith('/quotes/q1/lines/l1', { unit_price: '900' })
    expect(screen.getByTestId('total-gross').textContent).toContain('4,933.33')
  })

  it('asks for a reason before a tax code other than the proposed one is used', async () => {
    serve(makeQuote())
    render(<QuoteDetailScreen quoteId="q1" />)
    await screen.findByTestId('quote-title')
    fireEvent.change(screen.getByRole('combobox', { name: 'VAT of DoP' }), { target: { value: 'AT-10' } })
    const warning = screen.getByTestId('tax-override-warning')
    expect(warning.textContent).toContain('The tax engine proposed AT-20 (domestic)')
    const use = within(warning).getByRole('button', { name: 'Use AT-10' }) as HTMLButtonElement
    expect(use.disabled).toBe(true)
    expect(warning.textContent).toContain('Say why first. The reason is kept in the audit log.')
    vi.mocked(api.patch).mockResolvedValue(makeQuote() as never)
    fireEvent.change(within(warning).getByRole('textbox', { name: 'Reason for DoP' }), { target: { value: 'Book printing' } })
    fireEvent.click(use)
    expect(api.patch).toHaveBeenCalledWith('/quotes/q1/lines/l1', { tax_override_code: 'AT-10', tax_override_reason: 'Book printing' })
  })

  it('finalize lists the warnings and needs the earlier date confirmed', async () => {
    const check: FinalizeCheck = {
      number: 'AN-2026-0014',
      document_date: '2026-12-04',
      valid_until: '2027-01-03',
      out_of_order: { message: 'AN-2026-0013 is dated 10.12.2026, later than this quote.', latest_number: 'AN-2026-0013', latest_date: '2026-12-10' },
      checks: [
        { code: 'vat_id_not_verified', message: "The customer's VAT ID is not verified.", blocking: false },
        { code: 'budget_changed', message: 'The budget changed since the quote was made. The budget total is now €4,500.00, the quote €3,990.00.', blocking: false },
      ],
      totals: makeQuote().totals,
    }
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path.startsWith('/quotes/q1/finalize-check')) return check as never
      if (path === '/quotes/q1') return makeQuote() as never
      return { html: '', warnings: [] } as never
    })
    render(<QuoteDetailScreen quoteId="q1" />)
    fireEvent.click(await screen.findByTestId('finalize'))
    const list = await screen.findByTestId('finalize-checklist')
    expect(list.textContent).toContain("The customer's VAT ID is not verified.")
    expect(list.textContent).toContain('The budget total is now €4,500.00, the quote €3,990.00.')
    const go = screen.getByRole('button', { name: 'Finalize as AN-2026-0014' }) as HTMLButtonElement
    expect(go.disabled).toBe(true)
    expect(screen.getByTestId('dialog-why').textContent).toBe('Confirm the earlier date first.')
    fireEvent.click(screen.getByRole('checkbox', { name: 'Confirm the earlier date' }))
    expect(go.disabled).toBe(false)
    vi.mocked(api.post).mockResolvedValue(finalizedQuote() as never)
    fireEvent.click(go)
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/quotes/q1/finalize', expect.objectContaining({ confirm_out_of_order: true })))
    expect(await screen.findByText('Quote AN-2026-0014')).toBeTruthy()
  })

  it('marks a finalized quote sent and shows it in the history', async () => {
    serve(finalizedQuote())
    render(<QuoteDetailScreen quoteId="q1" />)
    fireEvent.click(await screen.findByTestId('mark-sent'))
    fireEvent.change(screen.getByRole('textbox', { name: 'Note' }), { target: { value: 'To the agency by mail' } })
    vi.mocked(api.post).mockResolvedValue(
      finalizedQuote({
        status: 'sent',
        display_status: 'sent',
        dispatches: [{ method: 'marked_sent', version: 1, at: '2026-12-04T10:00:00Z', user_name: 'Owner Tester', note: 'To the agency by mail', pdf_sha256: 'abcdef0123456789' }],
      }) as never,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Mark sent' }))
    expect((await screen.findByTestId('quote-dispatches')).textContent).toContain('marked as sent by Owner Tester — To the agency by mail')
    expect(api.post).toHaveBeenCalledWith('/quotes/q1/mark-sent', { note: 'To the agency by mail' })
  })

  it('accepting offers to lock the budget, and sends the choice', async () => {
    serve(finalizedQuote({ status: 'sent', display_status: 'sent' }))
    render(<QuoteDetailScreen quoteId="q1" />)
    fireEvent.click(await screen.findByTestId('accept'))
    const lock = screen.getByRole('checkbox', { name: 'Lock budget Estimate now' }) as HTMLInputElement
    expect(lock.checked).toBe(false) // offered, never forced
    fireEvent.click(lock)
    vi.mocked(api.post).mockResolvedValue({ quote: finalizedQuote({ status: 'accepted', display_status: 'accepted', budget_locked: true }), expired_when_accepted: false, locked_budget: 'Estimate' } as never)
    fireEvent.click(screen.getByRole('button', { name: 'Mark accepted' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/quotes/q1/accept', expect.objectContaining({ lock_budget: true })))
  })

  it('warns when accepting an expired quote', async () => {
    serve(finalizedQuote({ status: 'sent', display_status: 'expired', valid_until: '2026-11-01' }))
    render(<QuoteDetailScreen quoteId="q1" />)
    fireEvent.click(await screen.findByTestId('accept'))
    expect(screen.getByTestId('expired-warning').textContent).toContain('You can still mark it accepted')
  })

  it('lists every version with its stored file, the old one superseded', async () => {
    serve(
      finalizedQuote({
        id: 'q2',
        version: 2,
        versions: [
          { id: 'q1', version: 1, status: 'sent', display_status: 'superseded', number: 'AN-2026-0014', finalized_at: '2026-12-01T09:00:00Z', finalized_by_name: 'Owner Tester', pdf_sha256: '1111aaaa2222bbbb', pdf_bytes: 10 },
          { id: 'q2', version: 2, status: 'finalized', display_status: 'finalized', number: 'AN-2026-0014', finalized_at: '2026-12-04T09:00:00Z', finalized_by_name: 'Owner Tester', pdf_sha256: '3333cccc4444dddd', pdf_bytes: 12 },
        ],
      }),
    )
    render(<QuoteDetailScreen quoteId="q2" />)
    expect(await screen.findByText('Quote AN-2026-0014 · Version 2')).toBeTruthy()
    const rows = within(screen.getByTestId('quote-versions')).getAllByRole('row').slice(1)
    expect(rows[0].textContent).toContain('Superseded')
    expect(rows[0].textContent).toContain('PDF · 1111aaaa')
    expect(rows[1].textContent).toContain('PDF · 3333cccc')
    vi.mocked(api.download).mockResolvedValue(new Blob(['%PDF']) as never)
    globalThis.URL.createObjectURL = vi.fn(() => 'blob:x')
    globalThis.URL.revokeObjectURL = vi.fn()
    fireEvent.click(within(rows[0]).getByRole('button', { name: 'PDF · 1111aaaa' }))
    await waitFor(() => expect(api.download).toHaveBeenCalledWith('/quotes/q1/pdf'))
  })

  it('says why email is off, and why a reader cannot change anything', async () => {
    seed(ACCOUNTANT)
    serve(finalizedQuote())
    render(<QuoteDetailScreen quoteId="q1" />)
    await screen.findByText('Quote AN-2026-0014')
    expect((screen.getByTestId('send-email') as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByTestId('send-email-reason').textContent).toBe(EMAIL_REASON)
    expect((screen.getByTestId('mark-sent') as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByTestId('after-send-reason').textContent).toBe(EDIT_REASON)
  })

  it('a draft is read-only for a reader, and says so', async () => {
    seed(ACCOUNTANT)
    serve(makeQuote())
    render(<QuoteDetailScreen quoteId="q1" />)
    await screen.findByTestId('quote-title')
    expect(screen.queryByRole('textbox', { name: 'Price of DoP' })).toBeNull()
    expect(screen.getAllByText(EDIT_REASON).length).toBeGreaterThan(0)
    expect((screen.getByTestId('finalize') as HTMLButtonElement).disabled).toBe(true)
  })
})
