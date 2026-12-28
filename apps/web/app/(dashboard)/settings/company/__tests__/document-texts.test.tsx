import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within, act } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn() },
  setActiveCompanyId: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))

import { api } from '@/lib/api'
import DocumentTextsPage from '../document-texts/page'
import { useCompanyStore } from '@/stores/company-store'
import { seed } from '../../../../../components/quotes/__tests__/quote-fixtures'

/**
 * Settings → Company → Document texts, for quotes, invoices and credit notes (I2).
 * What is pinned: each document type has its own group, a save goes to that
 * type's address (an invoice's subject must never overwrite a quote's), and
 * the preview is asked for the same type.
 */

type Row = { document_type: string; language: string; kind: string; body: string; is_default: boolean; variables: string[] }

const rows: Row[] = ['quote', 'invoice', 'credit_note', 'purchase_order'].flatMap((document_type) =>
  ['intro', 'email_subject'].map((kind) => ({
    document_type,
    language: 'en',
    kind,
    body: `${document_type} ${kind}`,
    is_default: true,
    variables: kind === 'email_subject' && document_type === 'invoice' ? ['number', 'due_date'] : ['number'],
  })),
)

beforeEach(() => {
  vi.clearAllMocks()
  seed(['quotes.view', 'quotes.edit', 'company.settings.edit'])
  vi.mocked(api.get).mockResolvedValue({ texts: rows, variables: [] } as never)
  vi.mocked(api.post).mockResolvedValue({ text: 'preview' } as never)
})

describe('document texts', () => {
  it('has a tab for each document type and shows only the chosen one', async () => {
    render(<DocumentTextsPage />)
    const tabs = await screen.findAllByRole('tab')
    expect(tabs.map((t) => t.textContent)).toEqual(['Quotes', 'Invoices', 'Credit notes', 'Purchase orders', 'Delivery notes', 'Equipment lists', 'Order confirmations', 'Reminder letters', 'Overtime sheets', 'Letters'])
    // Quotes first: its texts are on screen, the invoice's and the credit note's are not.
    expect(screen.getByRole('tab', { name: 'Quotes' }).getAttribute('aria-selected')).toBe('true')
    expect(screen.getByRole('textbox', { name: 'Email subject, English' })).toBeTruthy()
    expect(screen.queryByRole('textbox', { name: 'Invoice Email subject, English' })).toBeNull()
    expect(screen.queryByRole('textbox', { name: 'Credit note Intro text, English' })).toBeNull()

    fireEvent.click(screen.getByRole('tab', { name: 'Invoices' }))
    const invoices = screen.getByRole('tabpanel', { name: 'Invoices' })
    expect(within(invoices).getByRole('textbox', { name: 'Invoice Email subject, English' })).toBeTruthy()
    // The invoice's email knows its due date.
    expect(within(invoices).getAllByText('{due_date}').length).toBeGreaterThan(0)
    expect(screen.queryByRole('textbox', { name: 'Email subject, English' })).toBeNull()

    fireEvent.click(screen.getByRole('tab', { name: 'Credit notes' }))
    expect(within(screen.getByRole('tabpanel', { name: 'Credit notes' })).getByRole('textbox', { name: 'Credit note Intro text, English' })).toBeTruthy()

    fireEvent.click(screen.getByRole('tab', { name: 'Purchase orders' }))
    expect(within(screen.getByRole('tabpanel', { name: 'Purchase orders' })).getByRole('textbox', { name: 'Purchase order Email subject, English' })).toBeTruthy()
  })

  it('asks for the texts only once the company is known, so a fresh tab shows no error', async () => {
    const companyId = useCompanyStore.getState().activeCompanyId
    useCompanyStore.setState({ activeCompanyId: null })
    // The server refuses the request without a company, as this does.
    vi.mocked(api.get).mockImplementation((async () => {
      if (!useCompanyStore.getState().activeCompanyId) throw new Error('X-Company-Id header is required')
      return { texts: rows, variables: [] }
    }) as never)
    render(<DocumentTextsPage />)
    await act(async () => {})
    expect(api.get).not.toHaveBeenCalled()
    act(() => useCompanyStore.setState({ activeCompanyId: companyId }))
    expect(await screen.findByRole('textbox', { name: 'Email subject, English' })).toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('keeps several texts per box: adds one, makes it the main one, deletes another', async () => {
    const main = { ...rows[0], id: 'm1', name: 'Standard', is_main: true, is_default: false }
    const other = { ...rows[0], id: 'o1', name: 'SEPA', body: 'direct debit', is_main: false, is_default: false }
    vi.mocked(api.get).mockResolvedValue({ texts: [main, other], variables: [] } as never)
    vi.mocked(api.patch).mockResolvedValue({ ...other, is_main: true } as never)
    ;(api as any).delete = vi.fn().mockResolvedValue(undefined)
    render(<DocumentTextsPage />)
    expect(await screen.findByRole('textbox', { name: 'Intro text, English: SEPA' })).toHaveProperty('value', 'direct debit')

    fireEvent.click(screen.getByRole('button', { name: 'Use as main text: Intro text, English: SEPA' }))
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/company/document-texts/o1', { is_main: true }))

    fireEvent.click(screen.getByRole('button', { name: 'Delete this text: Intro text, English: SEPA' }))
    await waitFor(() => expect((api as any).delete).toHaveBeenCalledWith('/company/document-texts/o1'))

    fireEvent.click(screen.getByRole('button', { name: 'Add another text: Intro text, English' }))
    const add = screen.getByRole('button', { name: 'Add' })
    expect(add).toHaveProperty('disabled', true)
    expect(screen.getByText('Give it a name and a text.')).toBeTruthy()
    fireEvent.change(screen.getByRole('textbox', { name: 'Name' }), { target: { value: 'Short' } })
    fireEvent.change(screen.getByRole('textbox', { name: 'Text of the new template' }), { target: { value: 'Hi.' } })
    fireEvent.click(add)
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/company/document-texts', {
        document_type: 'quote', language: 'en', kind: 'intro', name: 'Short', body: 'Hi.',
      }),
    )
  })

  it('puts a clicked variable at the cursor, replacing a selection, and carries one when dragged', async () => {
    render(<DocumentTextsPage />)
    fireEvent.click(await screen.findByRole('tab', { name: 'Invoices' }))
    const section = within(screen.getByRole('region', { name: 'Invoice Email subject, English' }))
    const box = screen.getByRole('textbox', { name: 'Invoice Email subject, English' }) as HTMLTextAreaElement
    fireEvent.change(box, { target: { value: 'Invoice for you' } })
    // Cursor after "Invoice ".
    box.setSelectionRange(8, 8)
    fireEvent.click(section.getByRole('button', { name: 'Insert {number}' }))
    expect(box.value).toBe('Invoice {number}for you')
    // A selected word is replaced.
    box.setSelectionRange(8, 16)
    fireEvent.click(section.getByRole('button', { name: 'Insert {due_date}' }))
    expect(box.value).toBe('Invoice {due_date}for you')
    // Dragging hands the browser the variable as plain text, which a text box drops at the pointer.
    const data = { setData: vi.fn() }
    fireEvent.dragStart(section.getByRole('button', { name: 'Insert {number}' }), { dataTransfer: data })
    expect(data.setData).toHaveBeenCalledWith('text/plain', '{number}')
  })

  it('shows one language at a time per document type, German first, and keeps what was typed', async () => {
    const both = rows.flatMap((r) => [{ ...r, language: 'de', body: `de ${r.body}` }, r])
    vi.mocked(api.get).mockResolvedValue({ texts: both, variables: [] } as never)
    render(<DocumentTextsPage />)
    const toggle = await screen.findByTestId('language-toggle-quote')
    expect(within(toggle).getByRole('button', { name: 'Deutsch' }).getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByRole('textbox', { name: 'Email subject, German' })).toBeTruthy()
    expect(screen.queryByRole('textbox', { name: 'Email subject, English' })).toBeNull()
    fireEvent.change(screen.getByRole('textbox', { name: 'Email subject, German' }), { target: { value: 'Typed in German' } })
    fireEvent.click(within(toggle).getByRole('button', { name: 'English' }))
    expect(screen.getByRole('textbox', { name: 'Email subject, English' })).toBeTruthy()
    expect(screen.queryByRole('textbox', { name: 'Email subject, German' })).toBeNull()
    fireEvent.click(within(toggle).getByRole('button', { name: 'Deutsch' }))
    expect((screen.getByRole('textbox', { name: 'Email subject, German' }) as HTMLTextAreaElement).value).toBe('Typed in German')
  })

  it('keeps a text that was typed and not saved when another tab is looked at', async () => {
    render(<DocumentTextsPage />)
    fireEvent.click(await screen.findByRole('tab', { name: 'Invoices' }))
    fireEvent.change(screen.getByRole('textbox', { name: 'Invoice Email subject, English' }), { target: { value: 'Typed, not saved' } })
    fireEvent.click(screen.getByRole('tab', { name: 'Quotes' }))
    fireEvent.click(screen.getByRole('tab', { name: 'Invoices' }))
    expect((screen.getByRole('textbox', { name: 'Invoice Email subject, English' }) as HTMLTextAreaElement).value).toBe('Typed, not saved')
  })

  it("saves an invoice's subject to the invoice address, and asks the preview for the same type", async () => {
    vi.mocked(api.put).mockResolvedValue({ ...rows[3], body: 'Rechnung {number}', is_default: false } as never)
    render(<DocumentTextsPage />)
    fireEvent.click(await screen.findByRole('tab', { name: 'Invoices' }))
    const box = screen.getByRole('textbox', { name: 'Invoice Email subject, English' })
    fireEvent.change(box, { target: { value: 'Rechnung {number}' } })
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        '/company/document-texts/preview',
        expect.objectContaining({ document_type: 'invoice', kind: 'email_subject', body: 'Rechnung {number}' }),
      ),
    )
    const group = screen.getByRole('tabpanel', { name: 'Invoices' })
    const saves = within(group).getAllByRole('button', { name: 'Save' })
    fireEvent.click(saves.find((b) => !(b as HTMLButtonElement).disabled)!)
    await waitFor(() => expect(api.put).toHaveBeenCalledTimes(1))
    expect(api.put).toHaveBeenCalledWith('/company/document-texts/invoice/en/email_subject', { body: 'Rechnung {number}' })
  })
})
