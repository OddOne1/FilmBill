import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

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
import { seed } from '../../../../../components/quotes/__tests__/quote-fixtures'

/**
 * Settings → Company → Document texts, for quotes, invoices and credit notes (I2).
 * What is pinned: each document type has its own group, a save goes to that
 * type's address (an invoice's subject must never overwrite a quote's), and
 * the preview is asked for the same type.
 */

type Row = { document_type: string; language: string; kind: string; body: string; is_default: boolean; variables: string[] }

const rows: Row[] = ['quote', 'invoice', 'credit_note'].flatMap((document_type) =>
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
  it('has a group for each document type, with the invoice only under Invoices', async () => {
    render(<DocumentTextsPage />)
    const invoices = await screen.findByRole('group', { name: 'Invoices' })
    expect(within(invoices).getByRole('textbox', { name: 'Invoice Email subject, English' })).toBeTruthy()
    expect(within(screen.getByRole('group', { name: 'Quotes' })).getByRole('textbox', { name: 'Email subject, English' })).toBeTruthy()
    expect(within(screen.getByRole('group', { name: 'Credit notes' })).getByRole('textbox', { name: 'Credit note Intro text, English' })).toBeTruthy()
    // The invoice's email knows its due date.
    expect(within(invoices).getAllByText('{due_date}').length).toBeGreaterThan(0)
  })

  it("saves an invoice's subject to the invoice address, and asks the preview for the same type", async () => {
    vi.mocked(api.put).mockResolvedValue({ ...rows[3], body: 'Rechnung {number}', is_default: false } as never)
    render(<DocumentTextsPage />)
    const box = await screen.findByRole('textbox', { name: 'Invoice Email subject, English' })
    fireEvent.change(box, { target: { value: 'Rechnung {number}' } })
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith(
        '/company/document-texts/preview',
        expect.objectContaining({ document_type: 'invoice', kind: 'email_subject', body: 'Rechnung {number}' }),
      ),
    )
    const group = screen.getByRole('group', { name: 'Invoices' })
    const saves = within(group).getAllByRole('button', { name: 'Save' })
    fireEvent.click(saves.find((b) => !(b as HTMLButtonElement).disabled)!)
    await waitFor(() => expect(api.put).toHaveBeenCalledTimes(1))
    expect(api.put).toHaveBeenCalledWith('/company/document-texts/invoice/en/email_subject', { body: 'Rechnung {number}' })
  })
})
