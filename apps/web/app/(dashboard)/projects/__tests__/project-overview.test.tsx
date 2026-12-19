/**
 * The project's Overview is a summary (Mathias, 2026-12-18); its name, client,
 * dates and the rest are edited in Settings.
 *
 * The real page is rendered. What is asserted: the Overview has no form
 * fields, shows the facts and counts a person needs, draws only the cards
 * they may see, and the edit form is in Settings and saves from there.
 */
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { render, screen, waitFor, fireEvent, within } from '@testing-library/react'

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

// The other sections of the Settings tab have their own tests; here they are
// stood in by nothing so the page shows only what is under test.
vi.mock('@/components/time/project-settings', () => ({ ProjectSettings: () => null }))
vi.mock('@/components/finance/finance-access', () => ({ FinanceAccessSection: () => null }))
vi.mock('@/components/calendar-sync/project-calendar-sync', () => ({ ProjectCalendarSync: () => null }))

import { api } from '@/lib/api'
import ProjectDetailPage from '../[id]/page'
import { makeProject, seedCompany } from './fixtures'

const TODAY = new Date().toISOString().slice(0, 10)
const day = (offset: number) => new Date(Date.now() + offset * 86400000).toISOString().slice(0, 10)

const quote = (status: string) => ({ id: `q-${status}`, display_status: status, status })
const invoice = (open: string, due: string) => ({ id: `i-${due}`, open, due_date: due, display_status: 'sent' })

beforeEach(() => {
  vi.clearAllMocks()
  window.history.replaceState(null, '', '/projects/p1')
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/projects/p1')
      return makeProject({ name: 'Fetched project 1000m', client_name: 'ORF Enterprise', description: 'Winter spot' }) as never
    if (path === '/projects/p1/days')
      return {
        days: [
          { id: 'd0', date: day(-3), type: 'shoot', location: 'Past place', is_active: true },
          { id: 'd1', date: day(2), type: 'shoot', location: 'Kitzbühel', is_active: true },
          { id: 'd2', date: day(3), type: 'travel', location: null, is_active: true },
        ],
      } as never
    if (path.startsWith('/quotes')) return { quotes: [quote('sent'), quote('sent'), quote('accepted')] } as never
    if (path.startsWith('/invoices'))
      return { documents: [invoice('100.00', day(-5)), invoice('40.00', day(-2)), invoice('0.00', day(-9)), invoice('50.00', day(10))] } as never
    if (path.includes('/deliverables'))
      return {
        deliverables: [
          { id: 'x1', status: 'delivered', is_active: true, late: false },
          { id: 'x2', status: 'in_progress', is_active: true, late: true },
        ],
      } as never
    return [] as never
  })
})
afterEach(() => window.history.replaceState(null, '', '/'))

describe('the Overview', () => {
  it('is a summary: facts and counts, and no form fields', async () => {
    seedCompany(['projects.view', 'projects.edit', 'quotes.view', 'invoices.view'])
    render(<ProjectDetailPage />)
    const basics = await screen.findByTestId('ov-basics')
    expect(within(basics).getByText('ORF Enterprise')).toBeInTheDocument()
    expect(within(basics).getByText('Winter spot')).toBeInTheDocument()
    // The name, status and client fields are Settings now.
    expect(screen.queryByLabelText('Name')).toBeNull()
    expect(screen.queryByLabelText('Client')).toBeNull()
    expect(screen.getByTestId('project-overview').querySelectorAll('[data-testid=ov-basics] input, [data-testid=ov-basics] select').length).toBe(0)
  })

  it('lists only the coming days, soonest first', async () => {
    seedCompany(['projects.view'])
    render(<ProjectDetailPage />)
    const card = await screen.findByTestId('ov-days')
    await waitFor(() => expect(within(card).getByText(/Kitzbühel/)).toBeInTheDocument())
    expect(within(card).queryByText(/Past place/)).toBeNull()
    expect(card.textContent!.indexOf(day(2))).toBeLessThan(card.textContent!.indexOf(day(3)))
    expect(TODAY).toBeTruthy()
  })

  it('counts quotes waiting, open invoices and overdue ones (paid ones are not open)', async () => {
    seedCompany(['projects.view', 'quotes.view', 'invoices.view'])
    render(<ProjectDetailPage />)
    await waitFor(() => expect(screen.getByTestId('ov-quotes')).toHaveTextContent('3 quotes, 2 waiting for the customer'))
    expect(screen.getByTestId('ov-invoices')).toHaveTextContent('4 invoices, 3 open')
    expect(screen.getByTestId('ov-overdue')).toHaveTextContent('2 overdue')
  })

  it('shows the Documents card to nobody who may not see a document', async () => {
    seedCompany(['projects.view'])
    render(<ProjectDetailPage />)
    await screen.findByTestId('ov-basics')
    expect(screen.queryByTestId('ov-documents')).toBeNull()
  })

  it('counts deliveries and says how many are late', async () => {
    seedCompany(['projects.view'])
    render(<ProjectDetailPage />)
    const card = await screen.findByTestId('ov-deliverables')
    await waitFor(() => expect(card).toHaveTextContent('1 of 2 delivered'))
    expect(screen.getByTestId('ov-late')).toHaveTextContent('1 late')
  })

  it('opens the tab a card names', async () => {
    seedCompany(['projects.view', 'quotes.view', 'invoices.view'])
    render(<ProjectDetailPage />)
    const card = await screen.findByTestId('ov-documents')
    fireEvent.click(within(card).getByRole('button', { name: 'Open documents' }))
    expect(window.location.search).toBe('?tab=documents')
  })
})

describe('the project details', () => {
  it('are edited in Settings, and saved from there', async () => {
    seedCompany(['projects.view', 'projects.edit'])
    vi.mocked(api.patch).mockResolvedValue(makeProject({ name: 'Renamed' }) as never)
    window.history.replaceState(null, '', '/projects/p1?tab=settings')
    render(<ProjectDetailPage />)
    const name = await screen.findByLabelText('Name')
    fireEvent.change(name, { target: { value: 'Renamed' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/projects/p1', { name: 'Renamed' }))
  })
})
