import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within, act } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/quotes/q1',
  useParams: () => ({ quoteId: 'q1' }),
  useRouter: () => ({ push: vi.fn() }),
}))

import { api } from '@/lib/api'
import { QuoteDetailScreen } from '../quote-detail'
import { EMAIL_ACCEPTED_NOTE, EMAIL_CLOSED_REASON, EDIT_REASON, type EmailDraft, type FinalizeCheck } from '../quote-api'
import { EDITOR, ACCOUNTANT, finalizedQuote, makeQuote, seed } from './quote-fixtures'

/**
 * Emailing a quote in the browser (Q3). What is sent is what the composer
 * shows; every control that is off says why; the page follows the mail until
 * it is sent or failed.
 */

const DRAFT: EmailDraft = {
  needs_approval: false,
  to: ['einkauf@orf.example'],
  suggestions: [
    { address: 'einkauf@orf.example', label: 'ORF Enterprise · Einkauf' },
    { address: 'chef@orf.example', label: 'ORF Enterprise' },
  ],
  subject: 'Angebot AN-2026-0014 – Spot Sommer 2026',
  body: 'Guten Tag,\n\nanbei unser Angebot.\n\nFreundliche Grüße\nOwner Tester',
  attachment_name: 'AN-2026-0014.pdf',
  attachment_bytes: 86016,
  reply_to: 'owner@example.com',
  from_name: 'YON Studio OG',
  earlier: [],
  warnings: [],
}

function serveWith(quote: ReturnType<typeof finalizedQuote>, draft: EmailDraft = DRAFT, extra: Record<string, unknown> = {}) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path in extra) return extra[path] as never
    if (path === `/quotes/${quote.id}`) return quote as never
    if (path === `/quotes/${quote.id}/preview`) return { html: '<p>page</p>', warnings: [] } as never
    if (path === `/quotes/${quote.id}/email-draft`) return draft as never
    throw new Error(`unexpected GET ${path}`)
  })
}

/** The addresses shown as bubbles in the To or Cc field, without their crosses. */
function bubbles(field: 'To' | 'Cc'): string[] {
  return within(screen.getByRole('group', { name: `${field} addresses` }))
    .queryAllByTestId('address-bubble')
    .map((b) => (b.textContent ?? '').replace('×', '').trim())
}

async function openComposer() {
  fireEvent.click(await screen.findByTestId('send-email'))
  await screen.findByRole('textbox', { name: 'Email subject' })
  await waitFor(() => expect(bubbles('To')).not.toEqual([]))
}

beforeEach(() => {
  vi.clearAllMocks()
  seed(EDITOR)
})

describe('the composer', () => {
  it('gives the message a tall box, not the one line every field has (Mathias, 2026-12-10)', async () => {
    serveWith(finalizedQuote())
    render(<QuoteDetailScreen quoteId="q1" />)
    await openComposer()
    // The shared field style fixes the height at one line (h-8); a second height class
    // next to it does not win, which is how this box came out one line tall.
    const box = screen.getByRole('textbox', { name: 'Email message' })
    expect(box.className.split(/\s+/)).not.toContain('h-8')
    expect(box.className).toMatch(/min-h-\[1[0-9]rem\]/)
  })

  it('makes a finished address a bubble after five seconds alone, but leaves a half-typed one', async () => {
    serveWith(finalizedQuote())
    render(<QuoteDetailScreen quoteId="q1" />)
    await openComposer()
    vi.useFakeTimers()
    try {
      const to = screen.getByRole('textbox', { name: 'To' })
      fireEvent.change(to, { target: { value: 'anna@orf' } })
      act(() => void vi.advanceTimersByTime(6000))
      expect(bubbles('To')).toEqual(['einkauf@orf.example'])
      expect((to as HTMLInputElement).value).toBe('anna@orf')

      fireEvent.change(to, { target: { value: 'anna@orf.example' } })
      act(() => void vi.advanceTimersByTime(4000))
      expect(bubbles('To')).toEqual(['einkauf@orf.example'])
      // Typing again starts the five seconds over.
      fireEvent.change(to, { target: { value: 'anna@orf.example ' } })
      act(() => void vi.advanceTimersByTime(4000))
      expect(bubbles('To')).toEqual(['einkauf@orf.example'])
      act(() => void vi.advanceTimersByTime(1500))
      expect(bubbles('To')).toEqual(['einkauf@orf.example', 'anna@orf.example'])
      expect((to as HTMLInputElement).value).toBe('')
    } finally {
      vi.useRealTimers()
    }
  })

  it('starts with what the server wrote, names the attachment, and sends exactly what it shows', async () => {
    serveWith(finalizedQuote())
    render(<QuoteDetailScreen quoteId="q1" />)
    await openComposer()
    expect(bubbles('To')).toEqual(['einkauf@orf.example'])
    expect((screen.getByRole('textbox', { name: 'Email subject' }) as HTMLInputElement).value).toBe(DRAFT.subject)
    expect((screen.getByRole('textbox', { name: 'Email message' }) as HTMLTextAreaElement).value).toBe(DRAFT.body)
    expect(screen.getByTestId('email-attachment').textContent).toContain('AN-2026-0014.pdf · 84 KB')
    expect(screen.getByTestId('email-attachment').textContent).toContain('replies go to owner@example.com')

    // The second address on file is offered, the first (already there) is not.
    const offered = within(screen.getByTestId('email-suggestions'))
    expect(offered.queryByText(/einkauf@orf.example/)).toBeNull()
    fireEvent.click(offered.getByRole('button', { name: /Add chef@orf.example/ }))
    expect(bubbles('To')).toEqual(['einkauf@orf.example', 'chef@orf.example'])

    fireEvent.change(screen.getByRole('textbox', { name: 'Cc' }), { target: { value: 'buchhaltung@orf.example; me@x.example' } })
    // A semicolon ends an address; the last one is still being typed and counts.
    fireEvent.change(screen.getByRole('textbox', { name: 'Email subject' }), { target: { value: 'Unser Angebot' } })
    fireEvent.click(screen.getByRole('checkbox', { name: 'Send me a copy' }))
    vi.mocked(api.post).mockResolvedValue(finalizedQuote({ email_pending: true }) as never)
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(1))
    expect(api.post).toHaveBeenCalledWith('/quotes/q1/send-email', {
      to: ['einkauf@orf.example', 'chef@orf.example'],
      cc: ['buchhaltung@orf.example', 'me@x.example'],
      subject: 'Unser Angebot',
      body: DRAFT.body.trim(),
      copy_to_me: true,
      send_again: false,
      confirm_large: false,
    })
    await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Email subject' })).toBeNull())
  })

  it('says why Send is off — no address, no subject, no text — and never leaves it silent', async () => {
    serveWith(finalizedQuote(), { ...DRAFT, to: [], warnings: ['The customer has no email address on file. Type one below, or add it on the customer.'] })
    render(<QuoteDetailScreen quoteId="q1" />)
    fireEvent.click(await screen.findByTestId('send-email'))
    expect((await screen.findByTestId('email-warning')).textContent).toContain('no email address on file')
    const send = screen.getByRole('button', { name: 'Send' }) as HTMLButtonElement
    expect(send.disabled).toBe(true)
    expect(screen.getByTestId('dialog-why').textContent).toBe('Add at least one address in To.')
    fireEvent.change(screen.getByRole('textbox', { name: 'To' }), { target: { value: 'a@b.example' } })
    fireEvent.change(screen.getByRole('textbox', { name: 'Email subject' }), { target: { value: '  ' } })
    expect(screen.getByTestId('dialog-why').textContent).toBe('Add a subject.')
    fireEvent.change(screen.getByRole('textbox', { name: 'Email subject' }), { target: { value: 'Hi' } })
    fireEvent.change(screen.getByRole('textbox', { name: 'Email message' }), { target: { value: '' } })
    expect(screen.getByTestId('dialog-why').textContent).toBe('Write a short message.')
    fireEvent.change(screen.getByRole('textbox', { name: 'Email message' }), { target: { value: 'Text' } })
    expect(send.disabled).toBe(false)
    expect(screen.queryByTestId('dialog-why')).toBeNull()
  })

  it('a quote that was already emailed needs "Send again", and says to whom', async () => {
    serveWith(finalizedQuote({ status: 'sent', display_status: 'sent' }), {
      ...DRAFT,
      earlier: [{ at: '2026-12-05T09:30:00Z', to: ['einkauf@orf.example'], user_name: 'Owner Tester' }],
    })
    render(<QuoteDetailScreen quoteId="q1" />)
    await openComposer()
    expect(screen.getByTestId('email-earlier').textContent).toContain('Already emailed to einkauf@orf.example')
    expect(screen.getByTestId('email-earlier').textContent).toContain('by Owner Tester')
    expect((screen.getByRole('button', { name: 'Send' }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByTestId('dialog-why').textContent).toContain('Tick “Send again”')
    fireEvent.click(screen.getByRole('checkbox', { name: 'Send again' }))
    vi.mocked(api.post).mockResolvedValue(finalizedQuote({ email_pending: true }) as never)
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/quotes/q1/send-email', expect.objectContaining({ send_again: true })))
  })

  it("shows the server's refusal in the dialog and keeps what was typed", async () => {
    serveWith(finalizedQuote())
    render(<QuoteDetailScreen quoteId="q1" />)
    await openComposer()
    const refusal = Object.assign(new Error('x'), { detail: 'An email for this quote is already waiting to go out.' })
    vi.mocked(api.post).mockRejectedValue(refusal)
    fireEvent.change(screen.getByRole('textbox', { name: 'Email subject' }), { target: { value: 'My own subject' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    expect((await screen.findByRole('alert')).textContent).toBe('An email for this quote is already waiting to go out.')
    expect((screen.getByRole('textbox', { name: 'Email subject' }) as HTMLInputElement).value).toBe('My own subject')
  })
})

describe('the buttons that lead to it', () => {
  it('Send via email is off with its reason for a reader, and for a quote that is no longer the live one', async () => {
    seed(ACCOUNTANT)
    serveWith(finalizedQuote())
    const { unmount } = render(<QuoteDetailScreen quoteId="q1" />)
    await screen.findByText('Quote AN-2026-0014')
    expect((screen.getByTestId('send-email') as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByTestId('send-email-reason').textContent).toBe(EDIT_REASON)
    unmount()

    seed(EDITOR)
    serveWith(finalizedQuote({ display_status: 'superseded' }))
    render(<QuoteDetailScreen quoteId="q1" />)
    await screen.findByText('Quote AN-2026-0014')
    expect((screen.getByTestId('send-email') as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByTestId('send-email-reason').textContent).toBe(EMAIL_CLOSED_REASON)
  })

  describe('"Finalize & …"', () => {
    const check: FinalizeCheck = {
      number: 'AN-2026-0014', document_date: '2026-12-04', valid_until: '2027-01-03', out_of_order: null, checks: [], totals: makeQuote().totals,
    }
    function draftScreen() {
      vi.mocked(api.get).mockImplementation(async (path: string) => {
        if (path.startsWith('/quotes/q1/finalize-check')) return check as never
        if (path === '/quotes/q1') return makeQuote() as never
        if (path === '/quotes/q1/email-draft') return DRAFT as never
        return { html: '', warnings: [] } as never
      })
      render(<QuoteDetailScreen quoteId="q1" />)
    }

    beforeEach(() => {
      globalThis.URL.createObjectURL = vi.fn(() => 'blob:stored-pdf')
      globalThis.URL.revokeObjectURL = vi.fn()
      vi.mocked(api.download).mockResolvedValue(new Blob(['%PDF']) as never)
    })

    async function finalizeIt() {
      draftScreen()
      fireEvent.click(await screen.findByTestId('finalize'))
      await screen.findByTestId('finalize-number')
      vi.mocked(api.post).mockResolvedValue(finalizedQuote() as never)
      // One button now: there is no "after finalizing" choice to make first.
      expect(screen.queryByRole('radio')).toBeNull()
      fireEvent.click(screen.getByRole('button', { name: 'Finalize as AN-2026-0014' }))
      await waitFor(() => expect(api.post).toHaveBeenCalledWith('/quotes/q1/finalize', expect.anything()))
    }

    it('finalizing opens the review window with the stored PDF and the address already in: nothing is sent, nothing is logged as a download', async () => {
      await finalizeIt()
      expect(await screen.findByRole('textbox', { name: 'Email subject' })).toBeTruthy()
      expect(screen.getByText(/Review and send quote/)).toBeTruthy()
      expect(bubbles('To')).toEqual(['einkauf@orf.example'])
      const frame = await screen.findByTitle('quote PDF')
      expect(frame.getAttribute('src')).toBe('blob:stored-pdf')
      // Looking at the file is the quiet fetch; the logged download is only the Download button.
      expect(api.download).toHaveBeenCalledWith('/quotes/q1/pdf?log_download=false')
      expect(api.download).not.toHaveBeenCalledWith('/quotes/q1/pdf')
      expect(vi.mocked(api.post).mock.calls.some(([p]) => String(p).endsWith('/send-email'))).toBe(false)
    })

    it('Download fetches the logged PDF, Print prints the file on screen, and neither sends anything', async () => {
      await finalizeIt()
      const frame = (await screen.findByTitle('quote PDF')) as HTMLIFrameElement
      const print = vi.fn()
      Object.defineProperty(frame, 'contentWindow', { value: { focus: vi.fn(), print }, configurable: true })
      fireEvent.click(screen.getByTestId('review-print'))
      expect(print).toHaveBeenCalledTimes(1)
      fireEvent.click(screen.getByTestId('review-download'))
      await waitFor(() => expect(api.download).toHaveBeenCalledWith('/quotes/q1/pdf'))
      expect(vi.mocked(api.post).mock.calls.some(([p]) => String(p).endsWith('/send-email'))).toBe(false)
    })

    it('Print opens the PDF in a tab where the browser will not print the frame', async () => {
      await finalizeIt()
      const frame = (await screen.findByTitle('quote PDF')) as HTMLIFrameElement
      Object.defineProperty(frame, 'contentWindow', {
        value: { focus: vi.fn(), print: () => { throw new Error('blocked') } },
        configurable: true,
      })
      const open = vi.spyOn(window, 'open').mockReturnValue(null)
      fireEvent.click(screen.getByTestId('review-print'))
      expect(open).toHaveBeenCalledWith('blob:stored-pdf', '_blank')
      open.mockRestore()
    })

    it('closing the window sends nothing, and "Review and send…" brings it back', async () => {
      await finalizeIt()
      await screen.findByRole('textbox', { name: 'Email subject' })
      fireEvent.click(screen.getByRole('button', { name: 'Close' }))
      await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Email subject' })).toBeNull())
      expect(vi.mocked(api.post).mock.calls.some(([p]) => String(p).endsWith('/send-email'))).toBe(false)
      fireEvent.click(await screen.findByTestId('send-email'))
      expect(await screen.findByRole('textbox', { name: 'Email subject' })).toBeTruthy()
    })
  })
})

describe('the Emails list', () => {
  const email = (over: Record<string, unknown>) => ({
    id: 'm1', at: '2026-12-05T09:30:00Z', version: 1, status: 'sent', to: 'einkauf@orf.example', user_name: 'Owner Tester', attempts: 1, detail: null, ...over,
  })

  it('says what became of each mail, with the server error for a failure and the honest note about "accepted"', async () => {
    serveWith(
      finalizedQuote({
        emails: [
          email({ id: 'm3', status: 'failed', attempts: 4, detail: '550 5.1.1 Mailbox unavailable', at: '2026-12-06T09:30:00Z' }),
          email({ id: 'm2', status: 'sent' }),
        ] as never,
      }),
    )
    render(<QuoteDetailScreen quoteId="q1" />)
    const rows = within(await screen.findByTestId('quote-emails')).getAllByTestId('email-row')
    expect(rows[0].textContent).toContain('Not sent: 550 5.1.1 Mailbox unavailable')
    expect(rows[1].textContent).toContain('Accepted by the mail server')
    expect(screen.getByTestId('quote-emails').textContent).toContain(EMAIL_ACCEPTED_NOTE)
    expect(screen.queryByTestId('email-stuck')).toBeNull()
  })

  it('a quote with no emails shows no Emails box', async () => {
    serveWith(finalizedQuote())
    render(<QuoteDetailScreen quoteId="q1" />)
    await screen.findByText('Quote AN-2026-0014')
    expect(screen.queryByTestId('quote-emails')).toBeNull()
  })

  it('a mail waiting for a long time says the worker may not be running', async () => {
    serveWith(finalizedQuote({ emails: [email({ status: 'queued', at: '2026-12-05T09:30:00Z' })] as never, email_pending: true }))
    render(<QuoteDetailScreen quoteId="q1" />)
    expect((await screen.findByTestId('email-stuck')).textContent).toContain('whether the mail worker is running')
    expect(screen.getByTestId('email-row').textContent).toContain('Waiting to send…')
  })

  describe('while a mail is waiting', () => {
    afterEach(() => vi.useRealTimers())

    it('asks again every three seconds until it is settled, then stops', async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true })
      const waiting = finalizedQuote({ emails: [email({ status: 'queued', at: new Date().toISOString() })] as never, email_pending: true })
      const settled = finalizedQuote({ status: 'sent', display_status: 'sent', emails: [email({ status: 'sent' })] as never, email_pending: false })
      let current = waiting
      vi.mocked(api.get).mockImplementation(async (path: string) => {
        if (path === '/quotes/q1') return current as never
        if (path === '/quotes/q1/preview') return { html: '', warnings: [] } as never
        throw new Error(`unexpected GET ${path}`)
      })
      render(<QuoteDetailScreen quoteId="q1" />)
      expect((await screen.findByTestId('email-row')).textContent).toContain('Waiting to send…')
      const quoteGets = () => vi.mocked(api.get).mock.calls.filter(([p]) => p === '/quotes/q1').length
      const before = quoteGets()

      await act(async () => {
        await vi.advanceTimersByTimeAsync(3100)
      })
      expect(quoteGets()).toBe(before + 1)

      current = settled
      await act(async () => {
        await vi.advanceTimersByTimeAsync(3100)
      })
      await waitFor(() => expect(screen.getByTestId('email-row').textContent).toContain('Accepted by the mail server'))
      const afterSettled = quoteGets()
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10_000)
      })
      expect(quoteGets()).toBe(afterSettled)
    })
  })

  it('the history names who an emailed copy went to', async () => {
    serveWith(
      finalizedQuote({
        status: 'sent',
        display_status: 'sent',
        dispatches: [
          { method: 'emailed', version: 1, at: '2026-12-05T09:30:00Z', user_name: 'Owner Tester', note: null, pdf_sha256: 'abcdef0123456789', to: ['einkauf@orf.example'], cc: ['buchhaltung@orf.example'] },
        ],
      }),
    )
    render(<QuoteDetailScreen quoteId="q1" />)
    expect((await screen.findByTestId('quote-dispatches')).textContent).toContain('emailed to einkauf@orf.example, buchhaltung@orf.example by Owner Tester')
  })
})

describe('addresses as bubbles', () => {
  it('turns Enter, a comma or leaving the box into a bubble; a cross removes one, the preselected too', async () => {
    serveWith(finalizedQuote())
    render(<QuoteDetailScreen quoteId="q1" />)
    await openComposer()
    const to = screen.getByRole('textbox', { name: 'To' })
    fireEvent.change(to, { target: { value: 'chef@orf.example' } })
    fireEvent.keyDown(to, { key: 'Enter' })
    expect(bubbles('To')).toEqual(['einkauf@orf.example', 'chef@orf.example'])
    expect((to as HTMLInputElement).value).toBe('')
    fireEvent.change(to, { target: { value: 'dritter@orf.example,' } })
    expect(bubbles('To')).toEqual(['einkauf@orf.example', 'chef@orf.example', 'dritter@orf.example'])
    fireEvent.change(to, { target: { value: 'vierter@orf.example' } })
    fireEvent.blur(to)
    expect(bubbles('To')).toHaveLength(4)
    // The same address twice is one bubble.
    fireEvent.change(to, { target: { value: 'CHEF@orf.example' } })
    fireEvent.keyDown(to, { key: 'Enter' })
    expect(bubbles('To')).toHaveLength(4)

    // The preselected address can be deleted from there.
    fireEvent.click(screen.getByRole('button', { name: 'Remove einkauf@orf.example' }))
    expect(bubbles('To')).toEqual(['chef@orf.example', 'dritter@orf.example', 'vierter@orf.example'])
    // ...and offered again as a suggestion.
    expect(within(screen.getByTestId('email-suggestions')).getByRole('button', { name: /Add einkauf@orf.example/ })).toBeTruthy()
  })

  it('what is typed but not yet a bubble is still sent, and removing every bubble says why Send is off', async () => {
    serveWith(finalizedQuote())
    render(<QuoteDetailScreen quoteId="q1" />)
    await openComposer()
    fireEvent.click(screen.getByRole('button', { name: 'Remove einkauf@orf.example' }))
    expect(screen.getByTestId('dialog-why').textContent).toBe('Add at least one address in To.')
    fireEvent.change(screen.getByRole('textbox', { name: 'To' }), { target: { value: 'tippt@orf.example' } })
    expect(screen.queryByTestId('dialog-why')).toBeNull()
    vi.mocked(api.post).mockResolvedValue(finalizedQuote({ email_pending: true }) as never)
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/quotes/q1/send-email', expect.objectContaining({ to: ['tippt@orf.example'] })))
  })
})
