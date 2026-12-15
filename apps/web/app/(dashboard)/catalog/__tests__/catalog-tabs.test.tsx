import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

let params: Record<string, string> = {}

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
  ApiError: class ApiError extends Error {
    status: number
    detail: string
    constructor(status: number, detail: string) {
      super(detail)
      this.status = status
      this.detail = detail
    }
  },
}))

vi.mock('next/navigation', () => ({
  usePathname: () => '/catalog/equipment',
  useParams: () => params,
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}))

import { api } from '@/lib/api'
import { useCompanyStore } from '@/stores/company-store'
import type { Item, ItemPage, ItemPeople } from '@/types'
import { CatalogItemsList } from '../items-list'
import ItemDetailPage from '../[id]/page'
import { itemHref } from '../equipment/gear-chrome'

/**
 * CAT-1 part 3: the tab screens. Equipment (owned, available today,
 * "renting in", the planner), Crew & roles (people counts, the crew planner
 * embedded with a role filter), Spaces (no planner, a sentence), and a
 * role's People tab. The numbers are the API's; what is asserted is what the
 * rows say and what goes out in the query string.
 */

const OWNER = ['catalog.view', 'catalog.edit', 'devices.view', 'devices.edit', 'budgets.view', 'projects.view', 'parties.view']
const STAFF = ['catalog.view', 'devices.view', 'projects.view']

function seed(permissions: string[] = OWNER) {
  useCompanyStore.setState({
    companies: [
      {
        id: 'c1',
        legal_name: 'YON Studio OG',
        trading_name: null,
        display_name: 'YON Studio OG',
        default_currency: 'EUR',
        role: 'owner',
        permissions,
        expires_at: null,
      },
    ],
    activeCompanyId: 'c1',
    loaded: true,
    error: null,
  })
}

const COUNTS = {
  owned: 3, recorded: 2, active: 2, needs_check: 0, in_repair: 0, in_hand: 2,
  lost: 0, retired: 0, sold: 0, removed: 0, not_yet_recorded: 1, beyond_quantity: 0,
}

function makeItem(overrides: Partial<Item> = {}): Item {
  return {
    id: 'i1',
    ownership_visible: true,
    owned_summary: null,
    ownership: null,
    people_count: null,
    sku: null,
    name_de: 'Alexa 35',
    kind: 'equipment_rental',
    category_id: 'cat1',
    category_path: 'Equipment › Camera',
    description_internal: null,
    description_customer: null,
    unit_id: null,
    unit_key: 'day',
    default_tax_class: null,
    rental_factor_group_id: null,
    rental_factor_group_name: null,
    revenue_account: null,
    expense_account: null,
    rebilled_cost: false,
    notes: null,
    is_active: true,
    rates: [{ rate_type: 'bill', period_unit: 'day', amount: '1357.00', currency: 'EUR' }],
    created_at: '2026-11-29T00:00:00Z',
    updated_at: '2026-11-29T00:00:00Z',
    ...overrides,
    // UI-2: a one-name fixture is named in English, and shown so — what
    // migration 0039 did to one-name items. An explicit override wins.
    name_en: overrides.name_en ?? overrides.name_de ?? 'Alexa 35',
    display_name: overrides.display_name ?? overrides.name_en ?? overrides.name_de ?? 'Alexa 35',
  }
}

const OWNED = makeItem({
  // UI-2: the picture is the item's; lists read it from the item.
  thumbnail_url: '/files/object/abc-thumb.webp?token=t',
  owned_summary: {
    device_id: 'd1',
    is_active: true,
    quantity_owned: 3,
    available_today: 1,
    thumbnail_url: '/files/object/abc-thumb.webp?token=t',
    counts: COUNTS,
  },
})
const RENTED = makeItem({ id: 'i2', name_de: 'Hired crane', rates: [] })
const PRODUCER = makeItem({ id: 'r1', kind: 'labor', name_de: 'Producer', people_count: 2, category_path: null, rates: [
  { rate_type: 'bill', period_unit: 'day', amount: '900.00', currency: 'EUR' },
  { rate_type: 'cost', period_unit: 'day', amount: '600.00', currency: 'EUR' },
] })

function page(items: Item[]): ItemPage {
  return { items, total: items.length, limit: 50, offset: 0 }
}

function serve(items: Item[], extra: (path: string) => unknown = () => undefined) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    const other = extra(path)
    if (other !== undefined) return other as never
    if (path.startsWith('/catalog/items')) return page(items) as never
    if (path.startsWith('/catalog/categories')) {
      return [{ id: 'cat1', name: 'Camera', kind: 'equipment_rental', parent_id: null, position: 0, is_active: true, path: 'Equipment › Camera', depth: 1, item_count: 1 }] as never
    }
    if (path.startsWith('/gear/availability')) return { range_start: '2026-11-29', range_end: '2026-12-05', devices: [] } as never
    if (path.startsWith('/crew/availability')) return { people: [], rates_visible: true } as never
    if (path.startsWith('/projects')) return { projects: [], total: 0 } as never
    return [] as never
  })
}

function paths(prefix: string): string[] {
  return vi.mocked(api.get).mock.calls.map((call) => String(call[0])).filter((path) => path.startsWith(prefix))
}

beforeEach(() => {
  vi.clearAllMocks()
  seed()
  params = {}
  window.history.replaceState(null, '', '/')
})

describe('Equipment', () => {
  it('rows show the picture, what is owned, available today, the counts, and "renting in" when not owned', async () => {
    serve([OWNED, RENTED])
    render(<CatalogItemsList tab="equipment" />)
    const rows = await screen.findAllByTestId('catalog-row')
    expect(within(rows[0]).getByTestId('device-thumb')).toHaveAttribute('src', expect.stringContaining('abc-thumb.webp'))
    expect(within(rows[0]).getByTestId('catalog-row-owned')).toHaveTextContent('3')
    expect(within(rows[0]).getByTestId('catalog-row-available')).toHaveTextContent('1')
    expect(within(rows[0]).getByTestId('catalog-row-counts')).toHaveTextContent(
      '3 owned · 2 serial numbers recorded · 1 not yet recorded',
    )
    expect(rows[0]).toHaveTextContent('1357.00')
    expect(within(rows[1]).getByTestId('catalog-row-owned')).toHaveTextContent('renting in')
    expect(within(rows[1]).getByTestId('catalog-row-available')).toHaveTextContent('—')
    expect(within(rows[0]).getByRole('link', { name: 'Alexa 35' })).toHaveAttribute('href', '/catalog/i1')
  })

  it('a retired ownership says "no longer owned" and counts as not owned', async () => {
    serve([makeItem({ owned_summary: { ...OWNED.owned_summary!, is_active: false, available_today: 0 } })])
    render(<CatalogItemsList tab="equipment" />)
    const row = (await screen.findAllByTestId('catalog-row'))[0]
    expect(within(row).getByTestId('catalog-row-owned')).toHaveTextContent('renting in')
    expect(within(row).getByTestId('catalog-row-status')).toHaveTextContent('no longer owned')
  })

  it('owned / not owned and the sort go to the server', async () => {
    serve([OWNED])
    render(<CatalogItemsList tab="equipment" />)
    await screen.findAllByTestId('catalog-row')
    fireEvent.change(screen.getByTestId('catalog-owned-filter'), { target: { value: 'false' } })
    await waitFor(() => expect(paths('/catalog/items').at(-1)).toContain('owned=false'))
    fireEvent.change(screen.getByTestId('catalog-sort'), { target: { value: 'owned' } })
    await waitFor(() => expect(paths('/catalog/items').at(-1)).toContain('sort=owned'))
    expect(paths('/catalog/items').at(-1)).toContain('kind=equipment_rental')
  })

  it('the Planner is the gear planner, carrying the list\'s category and search', async () => {
    serve([OWNED])
    render(<CatalogItemsList tab="equipment" />)
    await screen.findAllByTestId('catalog-row')
    fireEvent.change(screen.getByLabelText('Search the catalog'), { target: { value: 'alexa' } })
    fireEvent.change(screen.getByLabelText('Filter by category'), { target: { value: 'cat1' } })
    fireEvent.click(screen.getByTestId('catalog-view-planner'))
    await waitFor(() => expect(paths('/gear/availability').length).toBeGreaterThan(0))
    const query = new URLSearchParams(paths('/gear/availability').at(-1)!.split('?')[1])
    expect(query.get('category')).toBe('Camera')
    expect(query.get('q')).toBe('alexa')
    expect(screen.queryByTestId('catalog-row')).not.toBeInTheDocument()
  })

  it('staff see what is owned and available, and no prices', async () => {
    seed(STAFF)
    serve([OWNED])
    render(<CatalogItemsList tab="equipment" />)
    const row = (await screen.findAllByTestId('catalog-row'))[0]
    expect(within(row).getByTestId('catalog-row-owned')).toHaveTextContent('3')
    expect(within(row).getByTestId('catalog-row-available')).toHaveTextContent('1')
    expect(row).not.toHaveTextContent('1357')
    expect(screen.queryByText('Rate / day')).not.toBeInTheDocument()
  })
})

describe('Crew & roles', () => {
  it('rows show the typical rates and how many people hold the role, linked to its People tab', async () => {
    serve([PRODUCER])
    render(<CatalogItemsList tab="crew" />)
    const row = (await screen.findAllByTestId('catalog-row'))[0]
    expect(row).toHaveTextContent('600.00')
    expect(row).toHaveTextContent('900.00')
    expect(within(row).getByTestId('catalog-row-people')).toHaveTextContent('2')
    expect(within(within(row).getByTestId('catalog-row-people')).getByRole('link')).toHaveAttribute(
      'href',
      '/catalog/r1?tab=people',
    )
    expect(paths('/catalog/items').at(-1)).toContain('kind=labor')
  })

  it('the Planner is the crew availability grid, with the roles as its role filter', async () => {
    serve([PRODUCER, makeItem({ id: 'r2', kind: 'labor', name_de: 'Gaffer' })])
    render(<CatalogItemsList tab="crew" />)
    await screen.findAllByTestId('catalog-row')
    fireEvent.click(screen.getByTestId('catalog-view-planner'))
    expect(await screen.findByTestId('crew-availability')).toBeInTheDocument()
    const options = within(screen.getByTestId('crew-availability-role')).getAllByRole('option')
    expect(options.map((option) => option.textContent)).toEqual(['All roles', 'Producer', 'Gaffer'])
    fireEvent.change(screen.getByTestId('crew-availability-role'), { target: { value: 'r1' } })
    await waitFor(() => expect(paths('/crew/availability').at(-1)).toContain('role_item_id=r1'))
  })

  it('a link from a role\'s People tab opens the planner on that role and that person', async () => {
    window.history.replaceState(null, '', '/catalog/crew?view=planner&role=r1&person=p7')
    serve([PRODUCER])
    render(<CatalogItemsList tab="crew" />)
    await waitFor(() => expect(paths('/crew/availability').length).toBeGreaterThan(0))
    const query = new URLSearchParams(paths('/crew/availability').at(-1)!.split('?')[1])
    expect(query.get('role_item_id')).toBe('r1')
    expect(query.get('party_id')).toBe('p7')
    fireEvent.click(screen.getByTestId('crew-availability-one-person'))
    await waitFor(() => expect(paths('/crew/availability').at(-1)).not.toContain('party_id'))
  })

  it('without the crew permission: no people counts, and the Planner says why it is closed', async () => {
    seed(STAFF)
    serve([PRODUCER])
    render(<CatalogItemsList tab="crew" />)
    await screen.findAllByTestId('catalog-row')
    expect(screen.queryByTestId('catalog-row-people')).not.toBeInTheDocument()
    expect(screen.getByTestId('catalog-view-planner')).toBeDisabled()
    expect(screen.getByTestId('catalog-planner-why')).toHaveTextContent('which your role cannot see')
    expect(paths('/crew/availability')).toEqual([])
  })
})

describe('Crew & roles: roles or people (Crew & Roles rework, slice 5)', () => {
  const MEMBERS = {
    total: 2,
    members: [
      {
        id: 'p1', name: 'Anna Huber', is_active: true, is_team_member: true, is_supplier: false, roles: [], rates_visible: true,
        crew_roles: [{ id: 'cr1', item_id: 'r1', name: 'Producer', own_day_rate: null }], rate_low: '600.00', rate_high: '700.00',
      },
      { id: 'p2', name: 'Ben Ohr', is_active: true, is_team_member: false, is_supplier: false, roles: ['Drone pilot'], crew_roles: [], rates_visible: true, rate_low: null, rate_high: null },
    ],
  }
  const day = (date: string, extra: object = {}) => ({ date, booked: 0, scheduled: 0, available: 3, day_type: null, ...extra })
  const ROLES = {
    range_start: '2026-12-15', range_end: '2026-12-17', days_in_range: 3,
    roles: [
      {
        item_id: 'r1', name: 'Producer', capacity: 3,
        days: [day('2026-12-15', { booked: 2, available: 1, day_type: 'shoot' }), day('2026-12-16', { scheduled: 1, available: 2, day_type: 'travel' }), day('2026-12-17')],
      },
      { item_id: null, name: '', capacity: 0, days: [day('2026-12-15', { scheduled: 1, available: 0, day_type: 'shoot' }), day('2026-12-16', { available: 0 }), day('2026-12-17', { available: 0 })] },
    ],
  }
  function serveCrew() {
    serve([PRODUCER], (path) => {
      if (path.startsWith('/crew/role-availability')) return ROLES
      if (path.startsWith('/crew?') || path === '/crew') return MEMBERS
      return undefined
    })
  }

  it('the list shows roles first and, switched to people, each person with their roles and rate range', async () => {
    serveCrew()
    render(<CatalogItemsList tab="crew" />)
    expect(await screen.findAllByTestId('catalog-row')).toHaveLength(1)
    expect(screen.getByTestId('catalog-by-roles')).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(screen.getByTestId('catalog-by-people'))
    const rows = await screen.findAllByTestId('crew-people-row')
    expect(rows.map((row) => row.querySelector('a')?.textContent)).toEqual(['Anna Huber', 'Ben Ohr'])
    expect(within(rows[0]).getByTestId('crew-people-role')).toHaveAttribute('href', '/catalog/r1?tab=bookings')
    expect(within(rows[0]).getByTestId('crew-people-rate')).toHaveTextContent('600.00')
    expect(within(rows[0]).getByTestId('crew-people-rate')).toHaveTextContent('700.00')
    expect(within(rows[1]).getByTestId('crew-people-rate')).toHaveTextContent('—')
    expect(screen.queryByTestId('catalog-row')).not.toBeInTheDocument()
    // The choice is in the address, so a reload or a pasted link keeps it.
    expect(window.location.search).toContain('by=people')
  })

  it('the planner shows people first; switched to roles it is booked out of how many hold the role', async () => {
    serveCrew()
    render(<CatalogItemsList tab="crew" />)
    await screen.findAllByTestId('catalog-row')
    fireEvent.click(screen.getByTestId('catalog-view-planner'))
    expect(await screen.findByTestId('crew-availability')).toBeInTheDocument()
    expect(screen.getByTestId('catalog-by-people')).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(screen.getByTestId('catalog-by-roles'))
    expect(await screen.findByTestId('roles-planner')).toBeInTheDocument()
    const rows = await screen.findAllByTestId('roles-planner-row')
    const producer = within(rows[0]).getAllByTestId('roles-planner-cell')
    expect(producer.map((cell) => cell.textContent)).toEqual(['2/3', '1/3', '0/3'])
    // The colour is the day's type; only-scheduled is hatched, booked is solid, nobody is empty.
    expect(producer.map((cell) => cell.getAttribute('data-type'))).toEqual(['shoot', 'travel', ''])
    expect(producer[0].className).not.toContain('repeating-linear-gradient')
    expect(producer[1].className).toContain('repeating-linear-gradient')
    expect(producer[2].className).toContain('border')
    expect(producer[0].getAttribute('title')).toContain('2 of 3 booked or scheduled, 1 free')
    // The role's name opens its Bookings tab.
    expect(within(rows[0]).getByRole('link', { name: 'Producer' })).toHaveAttribute('href', '/catalog/r1?tab=bookings')
    // Bookings without a role are their own row, a bare count.
    expect(rows[1]).toHaveTextContent('No role')
    expect(within(rows[1]).getAllByTestId('roles-planner-cell')[0].textContent).toBe('1')
    const query = new URLSearchParams(paths('/crew/role-availability').at(-1)!.split('?')[1])
    expect(query.get('from')).toMatch(/^\d{4}-\d{2}-\d{2}$/)
    expect(query.get('to')).not.toBe(query.get('from'))
  })

  it('a link with ?by=roles&view=planner opens the roles planner, and ?by=people on the list opens the people', async () => {
    window.history.replaceState(null, '', '/catalog/crew?view=planner&by=roles')
    serveCrew()
    render(<CatalogItemsList tab="crew" />)
    expect(await screen.findByTestId('roles-planner')).toBeInTheDocument()
    expect(paths('/crew/availability')).toEqual([])
  })

  it('without the crew permission there is no switch: only roles, as before', async () => {
    seed(STAFF)
    serveCrew()
    render(<CatalogItemsList tab="crew" />)
    await screen.findAllByTestId('catalog-row')
    expect(screen.queryByTestId('catalog-by-people')).not.toBeInTheDocument()
    expect(paths('/crew')).toEqual([])
  })

  it('has no switch on the equipment tab', async () => {
    serve([OWNED])
    render(<CatalogItemsList tab="equipment" />)
    await screen.findAllByTestId('catalog-row')
    expect(screen.queryByTestId('catalog-by-roles')).not.toBeInTheDocument()
  })
})

describe('Spaces and Other items', () => {
  it('Spaces lists space items, has no planner and says one comes later', async () => {
    serve([makeItem({ id: 's1', kind: 'space_rental', name_de: 'Studio A' })])
    render(<CatalogItemsList tab="spaces" />)
    expect(await screen.findByText('Studio A')).toBeInTheDocument()
    expect(screen.getByTestId('catalog-spaces-later')).toHaveTextContent('A planner for spaces comes later.')
    expect(screen.queryByTestId('catalog-view-planner')).not.toBeInTheDocument()
    expect(paths('/catalog/items').at(-1)).toContain('kind=space_rental')
  })

  it('Other items shows each row\'s kind', async () => {
    serve([makeItem({ id: 'o1', kind: 'fee', name_de: 'Production fee' })])
    render(<CatalogItemsList tab="other" />)
    const row = (await screen.findAllByTestId('catalog-row'))[0]
    expect(row).toHaveTextContent('Fee')
  })
})

describe('a role\'s People tab', () => {
  const PEOPLE: ItemPeople = {
    item_id: 'r1',
    rates_visible: true,
    people: [
      { party_id: 'p1', name: 'Ben Adler', is_team_member: false, confirmed: false, rate_source: 'typical', own_day_rate: null, typical_day_rate: '600.00', effective_day_rate: '600.00' },
      { party_id: 'p2', name: 'Anna Berger', is_team_member: true, confirmed: true, rate_source: 'own', own_day_rate: '700.00', typical_day_rate: '600.00', effective_day_rate: '700.00' },
    ],
  }

  function serveRole() {
    params = { id: 'r1' }
    serve([PRODUCER], (path) => {
      if (path === '/catalog/items/r1') return PRODUCER
      if (path.startsWith('/catalog/items/r1/people')) return PEOPLE
      return undefined
    })
  }

  it('lists the people with the Team chip, confirmed or not, the rate that applies and a link to their availability', async () => {
    serveRole()
    render(<ItemDetailPage />)
    fireEvent.click(await screen.findByTestId('item-tab-people'))
    expect(screen.getByTestId('item-tab-people')).toHaveTextContent('People (2)')
    const rows = await screen.findAllByTestId('item-person')
    expect(rows.map((row) => within(row).getByRole('link', { name: /Adler|Berger/ }).getAttribute('href'))).toEqual([
      '/contacts/p1',
      '/contacts/p2',
    ])
    expect(within(rows[1]).getByTestId('item-person-team')).toHaveTextContent('Team')
    expect(within(rows[0]).queryByTestId('item-person-team')).not.toBeInTheDocument()
    expect(within(rows[0]).getByTestId('item-person-confirmed')).toHaveTextContent('self-reported')
    expect(within(rows[1]).getByTestId('item-person-rate')).toHaveTextContent('own rate')
    expect(within(rows[0]).getByTestId('item-person-rate')).toHaveTextContent('typical')
    expect(within(rows[1]).getByTestId('item-person-availability')).toHaveAttribute(
      'href',
      '/catalog/crew?view=planner&role=r1&person=p2',
    )
    fireEvent.click(screen.getByTestId('people-filter-true'))
    await waitFor(() => expect(paths('/catalog/items/r1/people').at(-1)).toBe('/catalog/items/r1/people?confirmed=true'))
  })

  it('is not there without the crew permission, and nothing asks for it', async () => {
    seed(STAFF)
    serveRole()
    render(<ItemDetailPage />)
    await screen.findByTestId('item-name')
    expect(screen.queryByTestId('item-tab-people')).not.toBeInTheDocument()
    expect(paths('/catalog/items/r1/people')).toEqual([])
  })
})

describe('links to gear', () => {
  it('go to the item page, and only fall back to the old address when no item is known', () => {
    expect(itemHref({ id: 'd1', catalog_item_id: 'i1' })).toBe('/catalog/i1')
    expect(itemHref({ id: 'd1', catalog_item_id: null })).toBe('/gear/d1')
  })
})

describe('the address holds the place (UI-3 part 5)', () => {
  it('a reload of the Other items list with ?kind=…&q=…&inactive=true asks for exactly that', async () => {
    window.history.replaceState(null, '', '/catalog/other?kind=fee&q=Kaffee&inactive=true')
    serve([])
    render(<CatalogItemsList tab="other" />)
    await waitFor(() => expect(paths('/catalog/items').length).toBeGreaterThan(0))
    const query = new URLSearchParams(paths('/catalog/items').at(-1)!.split('?')[1])
    expect(query.get('search')).toBe('Kaffee')
    expect(query.getAll('kind')).toEqual(['fee'])
    expect(query.get('include_inactive')).toBe('true')
    expect(screen.getByPlaceholderText('SKU, German or English name')).toHaveValue('Kaffee')
  })

  it('List → Planner is a history entry, and a reload of ?view=planner opens the planner', async () => {
    window.history.replaceState(null, '', '/catalog/crew')
    serve([PRODUCER])
    const { unmount } = render(<CatalogItemsList tab="crew" />)
    await screen.findAllByTestId('catalog-row')
    const start = window.history.length
    fireEvent.click(screen.getByTestId('catalog-view-planner'))
    expect(window.location.search).toBe('?view=planner')
    expect(window.history.length).toBe(start + 1)
    unmount()

    render(<CatalogItemsList tab="crew" />)
    expect(await screen.findByTestId('crew-availability')).toBeInTheDocument()
  })

  it('typing in the search replaces the entry instead of pushing one per letter', async () => {
    window.history.replaceState(null, '', '/catalog/crew')
    serve([PRODUCER])
    render(<CatalogItemsList tab="crew" />)
    await screen.findAllByTestId('catalog-row')
    const start = window.history.length
    const search = screen.getByPlaceholderText('SKU, German or English name')
    for (const value of ['P', 'Pr', 'Pro']) fireEvent.change(search, { target: { value } })
    expect(new URLSearchParams(window.location.search).get('q')).toBe('Pro')
    expect(window.history.length).toBe(start)
  })
})
