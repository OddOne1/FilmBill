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

// The other sections of the Settings tab have their own tests; here they are
// stood in by nothing so the page shows only what is under test.
vi.mock('@/components/time/project-settings', () => ({ ProjectSettings: () => null }))
vi.mock('@/components/finance/finance-access', () => ({ FinanceAccessSection: () => null }))
vi.mock('@/components/calendar-sync/project-calendar-sync', () => ({ ProjectCalendarSync: () => null }))

import { api } from '@/lib/api'
import ProjectDetailPage from '../[id]/page'
import { BudgetsTab } from '../[id]/budgets-tab'
import type { Budget, ProjectFigures, ProjectStop, ProjectStopList, StopFigures } from '@/types'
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

const NOTHING = { count: 0, quoted_net: '0.00', accepted_net: '0.00' }
const NO_INVOICES = {
  count: 0, invoiced_net: '0.00', credited_net: '0.00', invoiced_gross: '0.00', paid: '0.00', open: '0.00', overdue: '0.00',
}

function figs(stopId: string | null, name: string | null, extra: Partial<StopFigures> = {}): StopFigures {
  return {
    stop_id: stopId, name, budget: null, quotes: NOTHING, invoices: NO_INVOICES,
    sold: { source: 'none', quoted_net: '0.00', from_budget_net: '0.00', extras_agreed_net: '0.00', total_net: null },
    billed: { invoiced_net: '0.00', credited_net: '0.00', billed_net: '0.00', paid: '0.00', open: '0.00', overdue: '0.00', to_bill_net: null, billed_above_sold: false },
    margin: null, status: { level: 'none' },
    ...extra,
  }
}

function emptyFigures(stops: ProjectStop[]): ProjectFigures {
  return {
    currency: 'EUR',
    stops: stops.map((s) => figs(s.id, s.name)),
    project_level: figs(null, null),
    total: figs(null, null),
    overall_quoted_net: null,
    stops_quoted_net: null,
    difference_net: null,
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
    if (path === '/projects/p1/stops/figures') return emptyFigures(stops) as never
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

/** The project's Documents tab, then the sub tab named (only drawn when there is more than one). */
function openDocuments(sub: string) {
  fireEvent.click(screen.getByRole('tab', { name: 'Documents' }))
  const row = screen.queryByRole('tab', { name: sub })
  if (row) fireEvent.click(row)
}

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
    // The word is a setting of the project: it lives in Settings, not on the Overview.
    window.history.replaceState(null, '', '/projects/p1?tab=settings')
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

  it('puts the picker between the name and the status, named for a screen reader only, and the number last', async () => {
    serve([HAMBURG, KOELN])
    render(<ProjectDetailPage />)
    const picker = await screen.findByRole('combobox', { name: 'Show' })
    expect(picker).toBe(screen.getByTestId('stop-picker'))
    // No visible word beside it.
    expect(screen.queryByText('Show')).toBeNull()
    const row = [
      screen.getByRole('heading', { level: 1 }),
      picker,
      screen.getByTestId('project-status'),
      screen.getByTestId('project-number'),
    ]
    // One row, in this order.
    expect(new Set(row.map((element) => element.parentElement)).size).toBe(1)
    const children = Array.from(row[0].parentElement!.children)
    expect(row.map((element) => children.indexOf(element))).toEqual([1, 2, 3, 4])
  })
})

describe('Quotes of one stop', () => {
  const quotes = {
    quotes: [quote('q1', 'AN-2026-0001', null, null), quote('q2', 'AN-2026-0002', 's1', HAMBURG.name), quote('q3', 'AN-2026-0003', 's2', KOELN.name)],
  }
  const open = async () => {
    render(<ProjectDetailPage />)
    await screen.findByTestId('stop-picker')
    openDocuments('Quotes')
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
    openDocuments('Quotes')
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


describe('Figures per stop', () => {
  const HIDDEN = { quotes: null, invoices: null, sold: null, billed: null, margin: null } as const
  const budgetOf = (net: string) => ({
    budget_id: 'b9', budget_name: 'Hamburg budget', budget_count: 1, baseline_net: net, net_with_extras: net,
    estimate_cost: '3000.00', extras_proposed: '0.00', extras_accepted: '500.00', committed_open: '0.00',
    actual: '1200.00', remaining: '800.00', forecast_cost: '2000.00', forecast_margin: '0.00',
  })

  const open = async (figures: ProjectFigures) => {
    serve([HAMBURG, KOELN], { '/projects/p1/stops/figures': figures })
    render(<ProjectDetailPage />)
    return screen.findByTestId('stop-figures')
  }

  /** Hamburg is sold, part billed, and forecast to earn 2 800; Köln has nothing yet. */
  const hamburgFigures = (): StopFigures =>
    figs('s1', HAMBURG.name, {
      budget: budgetOf('5000.00'),
      quotes: { count: 1, quoted_net: '4800.00', accepted_net: '4800.00' },
      invoices: { ...NO_INVOICES, count: 1, invoiced_net: '2400.00', paid: '1000.00', open: '1880.00' },
      sold: { source: 'quotes', quoted_net: '4800.00', from_budget_net: '0.00', extras_agreed_net: '500.00', total_net: '5300.00' },
      billed: { invoiced_net: '2400.00', credited_net: '0.00', billed_net: '2400.00', paid: '1000.00', open: '1880.00', overdue: '0.00', to_bill_net: '2900.00', billed_above_sold: false },
      margin: { forecast_net: '3300.00', forecast_percent: '62.3', so_far_net: '1200.00', so_far_percent: '50.0' },
      status: { level: 'watch', over_by: null, spent_percent: '92.0' },
    })

  it('shows each stop its own numbers, "No quote" and "No budget" where there is none, and the project total', async () => {
    const figures: ProjectFigures = {
      ...emptyFigures([HAMBURG, KOELN]),
      stops: [hamburgFigures(), figs('s2', KOELN.name)],
      total: hamburgFigures(),
    }
    const table = await open(figures)
    const hamburg = within(table).getByTestId('figure-row-s1')
    expect(within(hamburg).getByTestId('fig-sold')).toHaveTextContent('5,300.00')
    expect(within(hamburg).getByTestId('fig-invoiced')).toHaveTextContent('2,400.00')
    expect(within(hamburg).getByTestId('fig-open')).toHaveTextContent('1,880.00')
    expect(within(hamburg).getByTestId('fig-to-bill')).toHaveTextContent('2,900.00')
    expect(within(hamburg).getByTestId('fig-estimate')).toHaveTextContent('3,000.00')
    expect(within(hamburg).getByTestId('fig-forecast')).toHaveTextContent('2,000.00')
    expect(within(hamburg).getByTestId('fig-margin')).toHaveTextContent('3,300.00')
    expect(within(hamburg).getByTestId('fig-margin-percent')).toHaveTextContent('62.3')
    // The status is words, not only a colour.
    expect(within(hamburg).getByTestId('fig-status')).toHaveTextContent('Watch')
    // A stop with nothing sold and no budget says so, and shows no zero in its place.
    const koeln = within(table).getByTestId('figure-row-s2')
    expect(within(koeln).getByTestId('fig-sold')).toHaveTextContent('No quote')
    expect(within(koeln).getByTestId('fig-estimate')).toHaveTextContent('No budget')
    expect(within(koeln).getByTestId('fig-estimate')).not.toHaveTextContent('0.00')
    expect(within(koeln).getByTestId('fig-margin')).toHaveTextContent('—')
    expect(within(table).getByTestId('figure-row-total')).toBeInTheDocument()
  })

  it('opens the details of a row with the figures the row leaves out, and says why a stop is on watch', async () => {
    const figures: ProjectFigures = { ...emptyFigures([HAMBURG, KOELN]), stops: [hamburgFigures(), figs('s2', KOELN.name)] }
    const table = await open(figures)
    const row = within(table).getByTestId('figure-row-s1')
    const toggle = within(row).getByRole('button', { name: `Details for ${HAMBURG.name}` })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(within(table).queryByTestId('figure-details')).toBeNull()
    fireEvent.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    const details = within(table).getByTestId('figure-details')
    expect(within(details).getByTestId('det-paid')).toHaveTextContent('1,000.00')
    expect(within(details).getByTestId('det-budget-price')).toHaveTextContent('5,000.00')
    expect(within(details).getByTestId('det-remaining')).toHaveTextContent('800.00')
    expect(within(details).getByTestId('figure-status-sentence')).toHaveTextContent('92')
  })

  it('says "billed above the quote" instead of a negative amount to bill', async () => {
    const above = figs('s1', HAMBURG.name, {
      sold: { source: 'quotes', quoted_net: '1000.00', from_budget_net: '0.00', extras_agreed_net: '0.00', total_net: '1000.00' },
      billed: { invoiced_net: '1500.00', credited_net: '0.00', billed_net: '1500.00', paid: '0.00', open: '1500.00', overdue: '0.00', to_bill_net: '0.00', billed_above_sold: true },
    })
    const table = await open({ ...emptyFigures([HAMBURG, KOELN]), stops: [above, figs('s2', KOELN.name)], total: above })
    expect(within(within(table).getByTestId('figure-row-s1')).getByTestId('fig-to-bill')).toHaveTextContent('Billed above the quote')
  })

  it('draws a card per stop for a phone with the margin as headline, and the details one tap away', async () => {
    const figures: ProjectFigures = { ...emptyFigures([HAMBURG, KOELN]), stops: [hamburgFigures(), figs('s2', KOELN.name)] }
    const table = await open(figures)
    const card = within(table).getByTestId('figure-card-s1')
    expect(within(card).getByTestId('card-margin')).toHaveTextContent('3,300.00')
    expect(within(card).getByTestId('card-sold')).toHaveTextContent('5,300.00')
    expect(within(card).getByTestId('card-to-bill')).toHaveTextContent('2,900.00')
    expect(within(card).getByTestId('card-forecast')).toHaveTextContent('2,000.00')
    // One sentence when something is wrong, one bar, and the bar is not the only carrier of the number.
    expect(within(card).getByTestId('card-sentence')).toHaveTextContent('92')
    expect(within(card).getByTestId('card-bar')).toHaveTextContent('92')
    const toggle = within(card).getByRole('button', { name: 'Show details' })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(toggle)
    expect(within(card).getByTestId('det-paid')).toHaveTextContent('1,000.00')
    // A stop with nothing yet says so in the card too.
    const koeln = within(table).getByTestId('figure-card-s2')
    expect(within(koeln).getByTestId('card-sold')).toHaveTextContent('No quote')
    expect(within(koeln).getByTestId('card-margin')).toHaveTextContent('Needs a quote')
  })

  it('folds the finished stops on a phone under a button that says how many it hides, and unfolds them', async () => {
    serve([HAMBURG, { ...KOELN, status: 'done' }], {
      '/projects/p1/stops/figures': { ...emptyFigures([HAMBURG, KOELN]), stops: [hamburgFigures(), figs('s2', KOELN.name)] },
    })
    render(<ProjectDetailPage />)
    const table = await screen.findByTestId('stop-figures')
    const cards = within(await within(table).findByTestId('figure-cards'))
    expect(cards.queryByTestId('figure-card-s2')).toBeNull()
    const fold = cards.getByRole('button', { name: 'Show 1 finished Stops' })
    expect(fold).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(fold)
    expect(cards.getByTestId('figure-card-s2')).toBeInTheDocument()
    expect(cards.getByRole('button', { name: 'Hide 1 finished Stops' })).toHaveAttribute('aria-expanded', 'true')
  })

  it('puts the overall quote beside the stop quotes with the difference', async () => {
    const figures: ProjectFigures = {
      ...emptyFigures([HAMBURG, KOELN]),
      overall_quoted_net: '10000.00', stops_quoted_net: '4800.00', difference_net: '5200.00',
    }
    const table = await open(figures)
    const sentence = within(table).getByTestId('figure-overall')
    expect(sentence).toHaveTextContent('10,000.00')
    expect(sentence).toHaveTextContent('4,800.00')
    expect(sentence).toHaveTextContent('5,200.00')
  })

  it('leaves out the columns of a part the person may not see', async () => {
    const figures: ProjectFigures = {
      ...emptyFigures([HAMBURG, KOELN]),
      stops: [figs('s1', HAMBURG.name, HIDDEN), figs('s2', KOELN.name, HIDDEN)],
      project_level: figs(null, null, HIDDEN),
      total: figs(null, null, HIDDEN),
    }
    const table = await open(figures)
    expect(within(table).queryByText('Invoiced')).toBeNull()
    expect(within(table).queryByTestId('fig-sold')).toBeNull()
    expect(within(table).queryByTestId('fig-invoiced')).toBeNull()
  })

  it('says when the figures could not be loaded instead of drawing an empty table', async () => {
    serve([HAMBURG], {})
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/projects/p1/stops/figures') throw new Error('boom')
      if (path === '/projects/p1') return makeProject() as never
      if (path.startsWith('/projects/p1/stops')) {
        return { stops: [HAMBURG], stop_label: null, stop_label_plural: null, project_level: HAMBURG.counts } as never
      }
      return [] as never
    })
    render(<ProjectDetailPage />)
    expect(await screen.findByTestId('figures-failed')).toBeInTheDocument()
    expect(screen.queryByTestId('stop-figures')).toBeNull()
  })
})
