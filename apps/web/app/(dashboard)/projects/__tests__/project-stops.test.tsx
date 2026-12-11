import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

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
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}))

import { api } from '@/lib/api'
import ProjectDetailPage from '../[id]/page'
import { BudgetsTab } from '../[id]/budgets-tab'
import type { Budget, ProjectStop, ProjectStopList } from '@/types'
import { ALL_PERMISSIONS, makeProject, seedCompany } from './fixtures'

/**
 * Multi-stop projects on the project page: the stop list on the Overview,
 * the picker, and the tabs showing only what belongs to the stop in the
 * address. Everything is read from what the mocked API sent, so a screen
 * that filtered on something it invented would show the wrong rows here.
 */

function stop(id: string, name: string, extra: Partial<ProjectStop> = {}): ProjectStop {
  return {
    id,
    project_id: 'p1',
    name,
    position: 1,
    status: 'planning',
    client_party_id: null,
    client_name: null,
    notes: null,
    is_active: true,
    start_date: null,
    end_date: null,
    counts: { strips: 0, budgets: 0, quotes: 0, invoices: 0, call_sheets: 0 },
    created_at: '2026-12-10T00:00:00Z',
    updated_at: '2026-12-10T00:00:00Z',
    ...extra,
  }
}

const HAMBURG = stop('s1', 'Stop 1 – Hamburg')
const KOELN = stop('s2', 'Stop 2 – Köln')

function quote(id: string, number: string, stopId: string | null, stopName: string | null) {
  return {
    id, chain_id: id, number, version: 1, status: 'finalized', display_status: 'finalized', withdrawn: false,
    customer_name: 'ORF Enterprise', project_id: 'p1', project_name: 'Spring campaign', stop_id: stopId, stop_name: stopName,
    budget_id: null, budget_name: null, net: '100.00', gross: '120.00', currency: 'EUR', document_date: '2026-12-04',
    valid_until: '2027-01-03', created_at: '2026-12-04T08:00:00Z',
  }
}

function budget(id: string, name: string, stopId: string | null): Budget {
  return {
    id, project_id: 'p1', stop_id: stopId, name, currency: 'EUR', notes: null, is_primary: false, is_active: true,
    locked_at: null, is_locked: false, closed_at: null, closed_by: null, close_note: null, is_closed: false,
    section_count: 1, line_count: 1, created_at: '2026-11-24T00:00:00Z', updated_at: '2026-11-24T00:00:00Z',
  }
}

function serve(stops: ProjectStop[], extra: Record<string, unknown> = {}, project = makeProject()) {
  const body: ProjectStopList = {
    stops,
    stop_label: project.stop_label ?? null,
    stop_label_plural: project.stop_label_plural ?? null,
    project_level: { strips: 0, budgets: 0, quotes: 0, invoices: 0, call_sheets: 0 },
  }
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path in extra) return extra[path] as never
    if (path === '/projects/p1') return project as never
    if (path.startsWith('/projects/p1/stops')) return body as never
    return [] as never
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  window.history.replaceState(null, '', '/projects/p1')
  seedCompany([...ALL_PERMISSIONS, 'quotes.view', 'quotes.edit', 'invoices.view', 'invoices.edit'])
})
afterEach(() => window.history.replaceState(null, '', '/'))

describe('Overview', () => {
  it("lists the project's stops under the project's own word", async () => {
    serve([HAMBURG, KOELN], {}, makeProject({ stop_label: 'Drehblock', stop_label_plural: 'Drehblöcke' }))
    render(<ProjectDetailPage />)
    const panel = await screen.findByTestId('stops-panel')
    await waitFor(() => expect(within(panel).getAllByTestId('stop-row')).toHaveLength(2))
    expect(within(panel).getByRole('heading', { name: 'Drehblöcke' })).toBeInTheDocument()
    expect(within(panel).getByTestId('stop-add')).toHaveTextContent('Add Drehblock')
  })

  it('sends the word for a stop with the rest of the project, and fills the plural of a known word', async () => {
    serve([])
    vi.mocked(api.patch).mockResolvedValue(makeProject() as never)
    render(<ProjectDetailPage />)
    const singular = await screen.findByTestId('stop-label-singular')
    fireEvent.change(singular, { target: { value: 'Drehblock' } })
    expect(screen.getByTestId('stop-label-plural')).toHaveValue('Drehblöcke')
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() =>
      expect(api.patch).toHaveBeenCalledWith('/projects/p1', { stop_label: 'Drehblock', stop_label_plural: 'Drehblöcke' }),
    )
  })

  it('draws no picker while the project has no stops, and one once it has', async () => {
    serve([])
    const first = render(<ProjectDetailPage />)
    await screen.findByTestId('stops-panel')
    await waitFor(() => expect(screen.getByTestId('stops-empty')).toBeInTheDocument())
    expect(screen.queryByTestId('stop-picker')).toBeNull()
    first.unmount()
    serve([HAMBURG, KOELN])
    render(<ProjectDetailPage />)
    const picker = await screen.findByTestId('stop-picker')
    expect(Array.from((picker as HTMLSelectElement).options).map((o) => o.textContent)).toEqual([
      'All Stops',
      'Stop 1 – Hamburg',
      'Stop 2 – Köln',
      'Project level',
    ])
  })
})

describe('Quotes of one stop', () => {
  const quotes = {
    quotes: [quote('q1', 'AN-2026-0001', null, null), quote('q2', 'AN-2026-0002', 's1', HAMBURG.name), quote('q3', 'AN-2026-0003', 's2', KOELN.name)],
  }
  const open = async () => {
    render(<ProjectDetailPage />)
    await screen.findByTestId('stop-picker')
    fireEvent.click(screen.getByRole('tab', { name: 'Quotes' }))
    await screen.findAllByTestId('quote-row')
  }
  const numbers = () => screen.getAllByTestId('quote-row').map((row) => row.textContent ?? '')

  it('shows every quote with the stop it is listed under when no stop is chosen', async () => {
    serve([HAMBURG, KOELN], { '/quotes?project_id=p1': quotes })
    await open()
    expect(numbers()).toHaveLength(3)
    const rows = screen.getAllByTestId('quote-row')
    expect(within(rows[0]).getByTestId('stop-name')).toHaveTextContent('Project level')
    expect(within(rows[1]).getByTestId('stop-name')).toHaveTextContent('Stop 1 – Hamburg')
  })

  it('shows only the quotes of the stop in the address', async () => {
    window.history.replaceState(null, '', '/projects/p1?stop=s1')
    serve([HAMBURG, KOELN], { '/quotes?project_id=p1': quotes })
    await open()
    expect(numbers()).toHaveLength(1)
    expect(numbers()[0]).toContain('AN-2026-0002')
  })

  it('shows only the project-level quotes for "Project level"', async () => {
    window.history.replaceState(null, '', '/projects/p1?stop=none')
    serve([HAMBURG, KOELN], { '/quotes?project_id=p1': quotes })
    await open()
    expect(numbers()).toHaveLength(1)
    expect(numbers()[0]).toContain('AN-2026-0001')
  })

  it('has no Stop column on a project without stops', async () => {
    serve([], { '/quotes?project_id=p1': { quotes: [quote('q1', 'AN-2026-0001', null, null)] } })
    render(<ProjectDetailPage />)
    await screen.findByTestId('stops-empty')
    fireEvent.click(screen.getByRole('tab', { name: 'Quotes' }))
    await screen.findAllByTestId('quote-row')
    expect(screen.queryByTestId('stop-name')).toBeNull()
  })
})

describe('Budgets of one stop', () => {
  const rows = [budget('b1', 'Overall estimate', null), budget('b2', 'Hamburg budget', 's1')]

  it('lists the budgets of the stop in the address and creates new ones inside it', async () => {
    window.history.replaceState(null, '', '/projects/p1?stop=s1')
    serve([HAMBURG, KOELN], { '/projects/p1/budgets': rows })
    render(<BudgetsTab project={makeProject()} stops={[HAMBURG, KOELN]} stopFilter="s1" />)
    const shown = await screen.findAllByTestId('budget-row')
    expect(shown).toHaveLength(1)
    expect(shown[0]).toHaveTextContent('Hamburg budget')
    expect(within(shown[0]).getByTestId('stop-name')).toHaveTextContent('Stop 1 – Hamburg')

    vi.mocked(api.post).mockResolvedValue({} as never)
    fireEvent.change(screen.getByLabelText('New budget name'), { target: { value: 'Hamburg v2' } })
    fireEvent.click(screen.getByRole('button', { name: /Create$/ }))
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/projects/p1/budgets', { name: 'Hamburg v2', is_primary: false, stop_id: 's1' }),
    )
  })

  it('creates at project level when no stop is chosen', async () => {
    serve([HAMBURG], { '/projects/p1/budgets': rows })
    render(<BudgetsTab project={makeProject()} stops={[HAMBURG]} stopFilter="" />)
    await screen.findAllByTestId('budget-row')
    vi.mocked(api.post).mockResolvedValue({} as never)
    fireEvent.change(screen.getByLabelText('New budget name'), { target: { value: 'Overall v2' } })
    fireEvent.click(screen.getByRole('button', { name: /Create$/ }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/budgets', { name: 'Overall v2', is_primary: false }))
  })
})
