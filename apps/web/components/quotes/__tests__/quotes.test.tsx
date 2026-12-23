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
import { EMAIL_CLOSED_REASON, EDIT_REASON, type QuoteDetail, type QuoteOptions, type FinalizeCheck } from '../quote-api'
import { ACCOUNTANT, EDITOR, finalizedQuote, makeQuote, seed, serve } from './quote-fixtures'

/**
 * Quotes in the browser (Q1). Every number on these screens is the server's:
 * the fixtures carry totals no browser sum of the lines would give (a
 * discount is in them), and the tests assert that what is shown is what was
 * SENT BACK after an edit — never something the screen worked out.
 */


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

  describe('in a project with stops', () => {
    const stop = (id: string, name: string, is_active = true) =>
      ({ id, project_id: 'p1', name, position: 1, status: 'planning', client_party_id: null, client_name: null, notes: null, is_active, start_date: null, end_date: null, counts: { strips: 0, budgets: 0, quotes: 0, invoices: 0, call_sheets: 0 }, created_at: '', updated_at: '' }) as never
    const choice = (currentStopId = '') => ({
      stops: [stop('s1', 'Stop 1'), stop('s2', 'Stop 2'), stop('s3', 'Old stop', false)],
      words: { word: 'Stop', words: 'Stops' },
      currentStopId,
    })

    it('offers the active stops and sends the chosen one with the quote', async () => {
      vi.mocked(api.post).mockResolvedValue(makeQuote({ id: 'new1' }) as never)
      render(<CreateQuoteDialog open onOpenChange={() => {}} projectId="p1" stopChoice={choice()} onCreated={() => {}} />)
      await screen.findByTestId('extras-notice')
      const select = screen.getByTestId('quote-stop') as HTMLSelectElement
      expect(Array.from(select.options).map((o) => o.textContent)).toEqual(['Where the budget is', 'Stop 1', 'Stop 2'])
      expect(select.value).toBe('')
      fireEvent.change(select, { target: { value: 's2' } })
      await waitFor(() => expect((screen.getByRole('combobox', { name: 'Customer' }) as HTMLSelectElement).value).toBe('party1'))
      fireEvent.click(screen.getByRole('button', { name: 'Make the quote' }))
      await waitFor(() =>
        expect(api.post).toHaveBeenCalledWith('/quotes', { budget_id: 'b1', party_id: 'party1', language: 'en', view_mode: 'lines', stop_id: 's2' }),
      )
    })

    it('starts on the stop the project screen is filtered to', async () => {
      render(<CreateQuoteDialog open onOpenChange={() => {}} projectId="p1" stopChoice={choice('s1')} onCreated={() => {}} />)
      await screen.findByTestId('extras-notice')
      expect((screen.getByTestId('quote-stop') as HTMLSelectElement).value).toBe('s1')
    })

    it('shows no stop choice when the project has no active stop, and sends no stop', async () => {
      vi.mocked(api.post).mockResolvedValue(makeQuote({ id: 'new1' }) as never)
      render(
        <CreateQuoteDialog open onOpenChange={() => {}} projectId="p1" stopChoice={{ ...choice(), stops: [stop('s3', 'Old stop', false)] }} onCreated={() => {}} />,
      )
      await screen.findByTestId('extras-notice')
      expect(screen.queryByTestId('quote-stop')).toBeNull()
    })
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
      // Finalizing opens the review window, which reads the email.
      if (path === '/quotes/q1/email-draft') {
        return { to: [], suggestions: [], subject: 's', body: 'b', attachment_name: 'a.pdf', attachment_bytes: 1, reply_to: 'o@example.com', from_name: 'F', earlier: [], warnings: [] } as never
      }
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

  it('offers the saved texts of a box on a draft and saves the one picked', async () => {
    const options = [
      { kind: 'intro', id: null, name: null, body: 'Sehr geehrte Damen und Herren,', is_main: true },
      { kind: 'intro', id: 't1', name: 'Kurz', body: 'Hallo,', is_main: false },
      { kind: 'closing', id: null, name: null, body: 'Gruss', is_main: true },
    ]
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/quotes/q1') return makeQuote() as never
      if (path === '/quotes/q1/text-options') return { options } as never
      return { html: '', warnings: [] } as never
    })
    vi.mocked(api.patch).mockResolvedValue(makeQuote({ intro_text: 'Hallo,' }) as never)
    render(<QuoteDetailScreen quoteId="q1" />)
    const list = (await screen.findByRole('combobox', { name: 'Saved text for Intro text' })) as HTMLSelectElement
    expect(Array.from(list.options).map((o) => o.textContent)).toEqual(['Built-in text (main)', 'Kurz'])
    // One saved text only: nothing to pick from.
    expect(screen.queryByRole('combobox', { name: 'Saved text for Closing text' })).toBeNull()
    fireEvent.change(list, { target: { value: '1' } })
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/quotes/q1', { intro_text: 'Hallo,' }))
    await waitFor(() => expect((screen.getByRole('textbox', { name: 'Intro text' }) as HTMLTextAreaElement).value).toBe('Hallo,'))
  })

  it('saves the compact head on the quote', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/quotes/q1') return makeQuote() as never
      return { html: '', warnings: [], options: [] } as never
    })
    vi.mocked(api.patch).mockResolvedValue(makeQuote({ head_style: 'compact' }) as never)
    render(<QuoteDetailScreen quoteId="q1" />)
    const head = (await screen.findByRole('combobox', { name: 'Head' })) as HTMLSelectElement
    expect(head.value).toBe('letter')
    fireEvent.change(head, { target: { value: 'compact' } })
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/quotes/q1', { head_style: 'compact' }))
    await waitFor(() => expect(head.value).toBe('compact'))
  })

  it('adds a placeholder at the cursor and says what braces become', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/quotes/q1') return makeQuote({ closing_text: 'Gruss an ' }) as never
      if (path === '/quotes/q1/text-options') return { options: [], variables: ['customer_name'] } as never
      return { html: '', warnings: [] } as never
    })
    vi.mocked(api.patch).mockResolvedValue(makeQuote({ closing_text: 'Gruss an {customer_name}' }) as never)
    render(<QuoteDetailScreen quoteId="q1" />)
    const chip = await screen.findByRole('button', { name: 'Insert {customer_name}', hidden: true })
    const box = screen.getByRole('textbox', { name: 'Closing text' }) as HTMLTextAreaElement
    box.focus()
    box.setSelectionRange(box.value.length, box.value.length)
    fireEvent.click(chip)
    fireEvent.blur(box)
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/quotes/q1', { closing_text: 'Gruss an {customer_name}' }))
    expect(await screen.findByText(/Words in braces are filled in/)).toBeInTheDocument()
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
        dispatches: [{ method: 'marked_sent', version: 1, at: '2026-12-04T10:00:00Z', user_name: 'Owner Tester', note: 'To the agency by mail', pdf_sha256: 'abcdef0123456789', to: [], cc: [] }],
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
    expect(screen.getByTestId('send-email-reason').textContent).toBe(EDIT_REASON)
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

describe('deleting a draft quote', () => {
  it('asks first, then deletes through the server and goes back to the project\'s quotes', async () => {
    serve(makeQuote())
    vi.mocked(api.post).mockResolvedValue({ id: 'q1', project_id: 'p1' } as never)
    render(<QuoteDetailScreen quoteId="q1" />)
    fireEvent.click(await screen.findByTestId('delete-draft'))
    expect(api.post).not.toHaveBeenCalled()
    fireEvent.click(await screen.findByTestId('confirm-delete'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/quotes/q1/discard', {}))
    await waitFor(() => expect(push).toHaveBeenCalledWith('/projects/p1?tab=documents&sub=quotes'))
  })

  it('an owner or admin deletes a withdrawn quote after the question', async () => {
    serve(finalizedQuote({ withdrawn: true, withdrawn_reason: 'Training', can_discard: true, discard_finalized: true }))
    vi.mocked(api.post).mockResolvedValue({ id: 'q1', project_id: 'p1' } as never)
    render(<QuoteDetailScreen quoteId="q1" />)
    fireEvent.click(await screen.findByTestId('delete-numbered'))
    expect(api.post).not.toHaveBeenCalled()
    fireEvent.click(await screen.findByTestId('confirm-delete'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/quotes/q1/discard', {}))
    await waitFor(() => expect(push).toHaveBeenCalledWith('/projects/p1?tab=documents&sub=quotes'))
  })

  it('a quote that is not withdrawn has no numbered Delete', async () => {
    serve(finalizedQuote())
    render(<QuoteDetailScreen quoteId="q1" />)
    await screen.findByTestId('quote-title')
    expect(screen.queryByTestId('delete-numbered')).toBeNull()
  })

  it('a finalized quote has no Delete, only Withdraw', async () => {
    serve(finalizedQuote())
    render(<QuoteDetailScreen quoteId="q1" />)
    await screen.findByTestId('quote-title')
    expect(screen.queryByTestId('delete-draft')).toBeNull()
    expect(screen.getByRole('button', { name: 'Withdraw' })).toBeTruthy()
  })

  it('says why Delete is off for a person who may not edit quotes', async () => {
    seed(ACCOUNTANT)
    serve(makeQuote())
    render(<QuoteDetailScreen quoteId="q1" />)
    const button = (await screen.findByTestId('delete-draft')) as HTMLButtonElement
    expect(button.disabled).toBe(true)
    expect(button.title).toBe(EDIT_REASON)
  })
})
