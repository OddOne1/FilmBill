import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, cleanup, within } from '@testing-library/react'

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
  useParams: () => ({}),
  useRouter: () => ({ push }),
}))

import { api } from '@/lib/api'
import { InvoiceDetailScreen } from '../invoice-detail'
import { QuoteDetailScreen } from '../../quotes/quote-detail'
import { EDITOR, finalizedQuote, makeQuote, seed as seedQuote, serve as serveQuote } from '../../quotes/__tests__/quote-fixtures'
import { BILLER, makeInvoice, seed as seedInvoice, serve as serveInvoice } from './invoice-fixtures'

/**
 * The quote page and the invoice page are one layout: the same fields in the
 * same order, so moving between them does not make the screen jump, and the
 * language selector on the row of the action buttons (Mathias, 2026-12-09).
 */

beforeEach(() => {
  vi.clearAllMocks()
})

/** The labels of the Details grid, in the order they are drawn. */
function detailLabels(): string[] {
  const grid = screen.getByTestId('details-grid')
  return Array.from(grid.querySelectorAll('label > span.font-medium, div[role="group"] > label > span.font-medium'))
    .map((el) => el.textContent ?? '')
    .filter((text, i, all) => all.indexOf(text) === i)
}

describe('quote and invoice share one layout', () => {
  it('draws the same detail fields in the same order, with no Language among them', async () => {
    seedQuote(EDITOR)
    serveQuote(makeQuote())
    render(<QuoteDetailScreen quoteId="q1" />)
    await screen.findByTestId('details-grid')
    const quote = detailLabels()
    cleanup()

    seedInvoice(BILLER)
    serveInvoice(makeInvoice())
    render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    await screen.findByTestId('details-grid')
    const invoice = detailLabels()

    expect(quote.length).toBeGreaterThan(8)
    // The one difference by nature: a quote is valid until a date, an invoice is due on one.
    expect(invoice.map((l) => (l === 'Due date' ? 'Valid until' : l))).toEqual(quote)
    expect(quote.slice(0, 2)).toEqual(['Customer', 'Project'])
    expect(quote).not.toContain('Language')
    expect(invoice).not.toContain('Language')
  })

  it.each([
    ['quote', 'quote-actions'],
    ['invoice', 'invoice-actions'],
  ])('puts the language on the row of the %s buttons, at its right end, and saves a change', async (which, actionsId) => {
    if (which === 'quote') {
      seedQuote(EDITOR)
      const draft = makeQuote()
      serveQuote(draft)
      vi.mocked(api.patch).mockResolvedValue({ ...draft, language: 'en' } as never)
      render(<QuoteDetailScreen quoteId="q1" />)
    } else {
      seedInvoice(BILLER)
      const draft = makeInvoice()
      serveInvoice(draft)
      vi.mocked(api.patch).mockResolvedValue({ ...draft, language: 'en' } as never)
      render(<InvoiceDetailScreen kind="invoice" documentId="i1" />)
    }
    const actions = await screen.findByTestId(actionsId)
    const select = within(actions).getByRole('combobox', { name: 'Language' }) as HTMLSelectElement
    expect(actions.lastElementChild?.contains(select)).toBe(true)
    expect(select.value).toBe('de')
    fireEvent.change(select, { target: { value: 'en' } })
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith(expect.stringMatching(/^\/(quotes|invoices)\//), { language: 'en' }))
  })

  it('switches the language off on a finalized quote and says why', async () => {
    seedQuote(EDITOR)
    serveQuote(finalizedQuote())
    render(<QuoteDetailScreen quoteId="q1" />)
    const select = within(await screen.findByTestId('quote-actions')).getByRole('combobox', { name: 'Language' }) as HTMLSelectElement
    expect(select.disabled).toBe(true)
    expect(select.closest('label')?.getAttribute('title')).toBe('This quote is finalized. Make a new version to change it.')
  })
})

describe('New version on a quote', () => {
  it('makes a separate quote and opens it, also for a withdrawn quote', async () => {
    seedQuote(EDITOR)
    serveQuote(finalizedQuote({ withdrawn: true, withdrawn_reason: 'Postponed' }))
    vi.mocked(api.post).mockResolvedValue(makeQuote({ id: 'copy1', title: 'Spot V2' }) as never)
    render(<QuoteDetailScreen quoteId="q1" />)
    const button = (await screen.findByTestId('new-version')) as HTMLButtonElement
    expect(button.disabled).toBe(false)
    fireEvent.click(button)
    await waitFor(() => expect(push).toHaveBeenCalledWith('/quotes/copy1'))
    expect(api.post).toHaveBeenCalledWith('/quotes/q1/new-version', {})
  })
})
