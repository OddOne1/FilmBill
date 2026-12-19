import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/projects/p1',
  useParams: () => ({ id: 'p1' }),
  useRouter: () => ({ push: vi.fn() }),
}))

import { api } from '@/lib/api'
import ProjectDetailPage from '../[id]/page'
import { makeProject, seedCompany } from './fixtures'

/**
 * Project → Invoices: this project's invoices and credit notes. Drawn for the
 * people who see invoices (`invoices.view`), absent for the rest. Gated on the
 * fetched project name, so "absent" is never "not loaded yet" (rule 17b).
 */

const invoice = {
  id: 'i1', number: 'AR-2026-0003', status: 'finalized', display_status: 'partially_paid',
  customer_name: 'ORF Enterprise', project_id: 'p1', project_name: 'Fetched project 1000m',
  gross: '1200.00', open: '700.00', currency: 'EUR', document_date: '2026-12-04', due_date: '2026-12-18',
}
const creditNote = { ...invoice, id: 'k1', number: 'KR-2026-0001', display_status: 'finalized', gross: '-100.00', open: '0.00' }

beforeEach(() => {
  vi.clearAllMocks()
  window.history.replaceState({}, '', '/projects/p1')
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/projects/p1') return makeProject({ name: 'Fetched project 1000m' }) as never
    if (path.startsWith('/invoices')) return { documents: [invoice] } as never
    if (path.startsWith('/credit-notes')) return { documents: [creditNote] } as never
    return [] as never
  })
})

/** The project's Documents tab, then the sub tab named (only drawn when there is more than one). */
function openDocuments(sub: string) {
  fireEvent.click(screen.getByRole('tab', { name: 'Documents' }))
  const row = screen.queryByRole('tab', { name: sub })
  if (row) fireEvent.click(row)
}

describe('the Invoices tab', () => {
  it('is absent without the invoices permission', async () => {
    seedCompany(['projects.view', 'quotes.view'])
    render(<ProjectDetailPage />)
    await screen.findByText('Fetched project 1000m')
    expect(screen.getByRole('tab', { name: 'Calendar' })).toBeTruthy()
    expect(screen.queryByRole('tab', { name: 'Invoices' })).toBeNull()
  })

  it("lists only this project's invoices and credit notes, without a Project column", async () => {
    seedCompany(['projects.view', 'invoices.view'])
    render(<ProjectDetailPage />)
    await screen.findByText('Fetched project 1000m')
    openDocuments('Invoices')
    await waitFor(() => expect(screen.getAllByTestId('invoice-row').length).toBe(2))
    const rows = screen.getAllByTestId('invoice-row').map((r) => r.textContent)
    expect(rows[0]).toContain('AR-2026-0003')
    expect(rows[1]).toContain('KR-2026-0001')
    expect(vi.mocked(api.get)).toHaveBeenCalledWith('/invoices?project_id=p1')
    expect(vi.mocked(api.get)).toHaveBeenCalledWith('/credit-notes?project_id=p1')
    expect(screen.queryByRole('columnheader', { name: 'Project' })).toBeNull()
  })

  it('says why New invoice is off for a reader', async () => {
    seedCompany(['projects.view', 'invoices.view'])
    render(<ProjectDetailPage />)
    await screen.findByText('Fetched project 1000m')
    openDocuments('Invoices')
    await screen.findAllByTestId('invoice-row')
    expect((screen.getByTestId('new-invoice') as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByTestId('new-invoice-reason').textContent).toBeTruthy()
  })

  it('New invoice starts with this project chosen', async () => {
    seedCompany(['projects.view', 'invoices.view', 'invoices.edit'])
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/projects/p1') return makeProject({ name: 'Fetched project 1000m' }) as never
      if (path.startsWith('/invoices')) return { documents: [] } as never
      if (path.startsWith('/credit-notes')) return { documents: [] } as never
      if (path.startsWith('/parties')) return { parties: [{ id: 'c9', name: 'ORF Enterprise' }] } as never
      if (path.startsWith('/projects?')) return { projects: [{ id: 'p0', name: 'Other' }, { id: 'p1', name: 'Fetched project 1000m' }] } as never
      return [] as never
    })
    render(<ProjectDetailPage />)
    await screen.findByText('Fetched project 1000m')
    openDocuments('Invoices')
    fireEvent.click(await screen.findByTestId('new-invoice'))
    const select = (await screen.findByRole('combobox', { name: 'Project' })) as HTMLSelectElement
    await waitFor(() => expect(select.querySelectorAll('option').length).toBe(3))
    expect(select.value).toBe('p1')
  })
})
