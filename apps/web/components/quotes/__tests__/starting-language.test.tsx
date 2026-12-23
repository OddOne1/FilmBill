/** A new document starts in the project's main language, and a language picked by hand stays. */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  ApiError: class ApiError extends Error {},
}))
vi.mock('next/navigation', () => ({ useRouter: () => ({ push: vi.fn() }), usePathname: () => '/', useParams: () => ({}) }))

import { api } from '@/lib/api'
import { NewInvoiceDialog } from '../../invoices/invoices-list'
import { NewQuoteDialog } from '../quotes-list'
import { EDITOR, seed } from './quote-fixtures'

beforeEach(() => {
  vi.clearAllMocks()
  seed([...EDITOR, 'invoices.view', 'invoices.edit'])
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path.startsWith('/parties')) return { parties: [{ id: 'c1', name: 'ORF' }] } as never
    if (path.startsWith('/projects?')) return { projects: [{ id: 'p1', name: 'Spot' }] } as never
    if (path.startsWith('/projects/p1/quote-options')) return { budgets: [], default_party_id: null, default_language: 'en' } as never
    return { budgets: [], default_party_id: null, default_language: 'de' } as never
  })
  vi.mocked(api.post).mockResolvedValue({ id: 'new' } as never)
})

const language = () => screen.getByRole('combobox', { name: 'Language' }) as HTMLSelectElement
const fill = async () => {
  await screen.findByRole('option', { name: 'ORF' })
  fireEvent.change(screen.getByRole('combobox', { name: 'Customer' }), { target: { value: 'c1' } })
  fireEvent.change(screen.getByRole('textbox', { name: 'Subject' }), { target: { value: 'Spot' } })
}

describe('the language a new document starts with', () => {
  it('is the project’s on a new invoice, and is what gets sent', async () => {
    render(<NewInvoiceDialog open onOpenChange={() => {}} onCreated={() => {}} presetProjectId="p1" />)
    await waitFor(() => expect(language().value).toBe('en'))
    await fill()
    fireEvent.click(screen.getByRole('button', { name: 'Make the invoice' }))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(vi.mocked(api.post).mock.calls[0][1]).toMatchObject({ language: 'en', project_id: 'p1' })
  })

  it('stays as picked by hand when the customer is chosen afterwards', async () => {
    render(<NewQuoteDialog open onOpenChange={() => {}} onCreated={() => {}} />)
    await screen.findByRole('option', { name: 'Spot' })
    fireEvent.change(screen.getByRole('combobox', { name: 'Project' }), { target: { value: 'p1' } })
    await waitFor(() => expect(language().value).toBe('en'))
    fireEvent.change(language(), { target: { value: 'de' } })
    await fill()
    await waitFor(() => expect(api.get).toHaveBeenCalledWith('/projects/p1/quote-options?party_id=c1'))
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(language().value).toBe('de')
  })
})
