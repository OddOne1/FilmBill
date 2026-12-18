/**
 * The project page's regrouped tabs (PH5): People & gear (Crew | Gear) and
 * Documents (Call sheets | Quotes | Invoices), with a second row of sub tabs.
 *
 * The real page is rendered with the real address. What is asserted is what a
 * person sees and can reach: which tabs are drawn for which rights, which sub
 * tab an address opens (new and old forms), and that a tab change moves the
 * address.
 */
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

// The Crew and Gear bodies have their own tests; what is under test here is
// the tab structure around them, so they are stood in by a marker each.
vi.mock('../[id]/crew-tab', () => ({ CrewTab: () => <div data-testid="crew-body" /> }))
vi.mock('../[id]/gear-tab', () => ({ GearTab: () => <div data-testid="gear-body" /> }))

import { api } from '@/lib/api'
import ProjectDetailPage from '../[id]/page'
import { makeProject, seedCompany } from './fixtures'

const BASE = ['projects.view', 'locations.view']
const names = () => screen.getAllByRole('tab').map((tab) => tab.textContent)
const selected = () =>
  screen
    .getAllByRole('tab')
    .filter((tab) => tab.getAttribute('aria-selected') === 'true')
    .map((tab) => tab.textContent)

async function open(search = '') {
  window.history.replaceState(null, '', `/projects/p1${search}`)
  render(<ProjectDetailPage />)
  await screen.findByText('Fetched project 1000m')
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/projects/p1') return makeProject({ name: 'Fetched project 1000m' }) as never
    if (path.startsWith('/quotes')) return { quotes: [] } as never
    if (path.startsWith('/invoices')) return { invoices: [] } as never
    return [] as never
  })
})

describe('the project tabs', () => {
  it('are nine for a producer, not twelve', async () => {
    seedCompany([...BASE, 'parties.view', 'devices.view', 'callsheets.view', 'quotes.view', 'invoices.view'])
    await open()
    expect(names()).toEqual([
      'Overview',
      'Calendar',
      'People & gear',
      'Time',
      'Locations',
      'Budgets',
      'Documents',
      'Deliverables',
      'Settings',
    ])
  })

  it('leave out what a person cannot open: no Documents without any document right', async () => {
    seedCompany(BASE)
    await open()
    expect(names()).not.toContain('Documents')
    expect(names()).not.toContain('People & gear')
    expect(names()).not.toContain('Time')
  })
})

describe('Documents', () => {
  it('opens on the first sub tab the person may see, with the row of sub tabs under it', async () => {
    seedCompany([...BASE, 'quotes.view', 'invoices.view'])
    await open('?tab=documents')
    // Call sheets are not theirs: Quotes is first.
    expect(selected()).toEqual(['Documents', 'Quotes'])
    expect(names()).toEqual(expect.arrayContaining(['Quotes', 'Invoices']))
    expect(names()).not.toContain('Call sheets')
    await waitFor(() => expect(vi.mocked(api.get)).toHaveBeenCalledWith('/quotes?project_id=p1'))
  })

  it('draws no second row when only one sub tab is open to the person', async () => {
    seedCompany([...BASE, 'invoices.view'])
    await open('?tab=documents')
    expect(screen.queryByTestId('sub-tab-strip')).toBeNull()
    await waitFor(() => expect(vi.mocked(api.get)).toHaveBeenCalledWith(expect.stringContaining('/invoices')))
  })

  it('moves the address when a sub tab is chosen, and drops it when another tab is', async () => {
    seedCompany([...BASE, 'callsheets.view', 'quotes.view', 'invoices.view'])
    await open('?tab=documents')
    fireEvent.click(screen.getByRole('tab', { name: 'Invoices' }))
    expect(window.location.search).toBe('?tab=documents&sub=invoices')
    fireEvent.click(screen.getByRole('tab', { name: 'Budgets' }))
    expect(window.location.search).toBe('?tab=budgets')
  })

  it('still opens from an address written before the regrouping', async () => {
    seedCompany([...BASE, 'callsheets.view', 'quotes.view', 'invoices.view'])
    await open('?tab=quotes')
    expect(selected()).toEqual(['Documents', 'Quotes'])
  })
})

describe('People & gear', () => {
  it('holds Crew and Gear, and an old ?tab=gear address opens Gear', async () => {
    seedCompany([...BASE, 'parties.view', 'devices.view'])
    await open('?tab=gear')
    expect(selected()).toEqual(['People & gear', 'Gear'])
    expect(names()).toEqual(expect.arrayContaining(['Crew', 'Gear']))
    expect(screen.getByTestId('gear-body')).toBeInTheDocument()
    expect(screen.queryByTestId('crew-body')).toBeNull()
    fireEvent.click(screen.getByRole('tab', { name: 'Crew' }))
    expect(window.location.search).toBe('?tab=resources&sub=crew')
    expect(screen.getByTestId('crew-body')).toBeInTheDocument()
  })

  it('shows Gear alone to someone who may not see contacts', async () => {
    seedCompany([...BASE, 'devices.view'])
    await open('?tab=resources')
    expect(selected()).toEqual(['People & gear'])
    expect(screen.queryByTestId('sub-tab-strip')).toBeNull()
    expect(screen.getByTestId('gear-body')).toBeInTheDocument()
  })
})
