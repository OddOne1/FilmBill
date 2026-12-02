import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

const replace = vi.fn()
let pathname = '/catalog/equipment'
let params: Record<string, string> = {}

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
  ApiError: class ApiError extends Error {
    status: number
    detail: string
    constructor(status: number, detail: string) {
      super(detail)
      this.name = 'ApiError'
      this.status = status
      this.detail = detail
    }
  },
}))

vi.mock('next/navigation', () => ({
  usePathname: () => pathname,
  useParams: () => params,
  useRouter: () => ({ replace, push: replace }),
}))

vi.mock('@/lib/save-file', () => ({ saveBlob: vi.fn() }))

import { api, ApiError } from '@/lib/api'
import { useCompanyStore } from '@/stores/company-store'
import type { Item, ItemPage } from '@/types'
import CatalogIndex from '../page'
import { CatalogTabs } from '../catalog-chrome'
import CatalogSettingsLayout from '../settings/layout'
import ImportExportPage from '../settings/import/page'
import { CatalogItemsList } from '../items-list'
import ItemDetailPage from '../[id]/page'
import OldGearLink from '../../gear/[id]/page'

/**
 * CAT-1 part 2: the Catalog shell. Tabs per kind and Settings, `/catalog`
 * opening Equipment or Crew & labour, the Settings column, the per-kind Add
 * with "I own this", the Import / Export page, the old `/gear/{id}` link and
 * the item page's tabs. API shapes are the generated ones (`Item`,
 * `ItemPage`); what is asserted is what goes out and what the page says.
 */

const OWNER = ['catalog.view', 'catalog.edit', 'devices.view', 'devices.edit', 'budgets.view', 'projects.view']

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

function makeItem(overrides: Partial<Item> = {}): Item {
  return {
    id: 'i1',
    ownership_visible: true,
    owned_summary: null,
    ownership: null,
    sku: null,
    name_de: 'Cooke S4 32mm',
    kind: 'equipment_rental',
    category_id: null,
    category_path: null,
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
    rates: [],
    created_at: '2026-11-29T00:00:00Z',
    updated_at: '2026-11-29T00:00:00Z',
    ...overrides,
    // UI-2: a one-name fixture is named in English, and shown so — what
    // migration 0039 did to one-name items. An explicit override wins.
    name_en: overrides.name_en ?? overrides.name_de ?? 'Cooke S4 32mm',
    display_name: overrides.display_name ?? overrides.name_en ?? overrides.name_de ?? 'Cooke S4 32mm',
  }
}

const COUNTS = {
  owned: 3, recorded: 2, active: 2, needs_check: 0, in_repair: 0, in_hand: 2,
  lost: 0, retired: 0, sold: 0, removed: 0, not_yet_recorded: 1, beyond_quantity: 0,
}

const OWNERSHIP = {
  device_id: 'd1',
  is_active: true,
  quantity_owned: 3,
  price_visible: true,
  purchase_price: '65000.00',
  purchase_date: null,
  weight_kg: null,
  length_cm: null,
  width_cm: null,
  height_cm: null,
  image_url: null,
  thumbnail_url: null,
  notes: null,
  retired_on: null,
  retired_note: null,
  available_today: 2,
  units_recorded: 2,
  units_in_hand: 2,
  units_not_yet_recorded: 1,
  units_beyond_quantity: 0,
  created_at: '2026-11-29T00:00:00Z',
}

function page(items: Item[], total = items.length): ItemPage {
  return { items, total, limit: 50, offset: 0 }
}

function lastPost() {
  return vi.mocked(api.post).mock.calls.at(-1)!
}

beforeEach(() => {
  vi.clearAllMocks()
  seed()
  pathname = '/catalog/equipment'
  params = {}
  window.history.replaceState(null, '', '/')
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path.startsWith('/catalog/items')) return page([]) as never
    return [] as never
  })
})

describe('the tabs', () => {
  it('are Crew & labour, Equipment, Spaces, Other items and Settings, each its own route', () => {
    render(<CatalogTabs />)
    const links = within(screen.getByRole('navigation', { name: 'Catalog' })).getAllByRole('link')
    expect(links.map((link) => [link.textContent, link.getAttribute('href')])).toEqual([
      ['Crew & labour', '/catalog/crew'],
      ['Equipment', '/catalog/equipment'],
      ['Spaces', '/catalog/spaces'],
      ['Other items', '/catalog/other'],
      ['Settings', '/catalog/settings'],
    ])
    expect(screen.getByTestId('catalog-tab-equipment')).toHaveAttribute('aria-current', 'page')
    expect(screen.getByTestId('catalog-tab-crew')).not.toHaveAttribute('aria-current')
  })

  it('a Settings page lights up Settings', () => {
    pathname = '/catalog/settings/units'
    render(<CatalogTabs />)
    expect(screen.getByTestId('catalog-tab-settings')).toHaveAttribute('aria-current', 'page')
  })
})

describe('/catalog itself', () => {
  it('opens Equipment when the company has an equipment item', async () => {
    vi.mocked(api.get).mockResolvedValue(page([makeItem()], 1) as never)
    render(<CatalogIndex />)
    await waitFor(() => expect(replace).toHaveBeenCalledWith('/catalog/equipment'))
    expect(vi.mocked(api.get).mock.calls[0][0]).toBe(
      '/catalog/items?kind=equipment_rental&include_inactive=true&limit=1',
    )
  })

  it('opens Crew & labour when it has none', async () => {
    vi.mocked(api.get).mockResolvedValue(page([], 0) as never)
    render(<CatalogIndex />)
    await waitFor(() => expect(replace).toHaveBeenCalledWith('/catalog/crew'))
  })

  it('an old ?kind= link lands on that kind\'s tab', async () => {
    window.history.replaceState(null, '', '/catalog?kind=labor')
    render(<CatalogIndex />)
    await waitFor(() => expect(replace).toHaveBeenCalledWith('/catalog/crew'))
    expect(api.get).not.toHaveBeenCalled()
  })

  it('a kind of Other items opens that tab filtered', async () => {
    window.history.replaceState(null, '', '/catalog?kind=fee')
    render(<CatalogIndex />)
    await waitFor(() => expect(replace).toHaveBeenCalledWith('/catalog/other?kind=fee'))
  })

  it('without catalog.view says why, and asks for nothing', async () => {
    seed([])
    render(<CatalogIndex />)
    expect(await screen.findByText(/do not have access to this company/i)).toBeInTheDocument()
    expect(api.get).not.toHaveBeenCalled()
    expect(replace).not.toHaveBeenCalled()
  })
})

describe('Settings', () => {
  it('has its own column on the left: Categories, Units, Rental factors, Import / Export, Try the engine', () => {
    pathname = '/catalog/settings/rental-factors'
    render(
      <CatalogSettingsLayout>
        <p>child</p>
      </CatalogSettingsLayout>,
    )
    const nav = screen.getByTestId('catalog-settings-nav')
    const links = within(nav).getAllByRole('link')
    expect(links.map((link) => [link.textContent, link.getAttribute('href')])).toEqual([
      ['Categories', '/catalog/settings/categories'],
      ['Units', '/catalog/settings/units'],
      ['Rental factors', '/catalog/settings/rental-factors'],
      ['Import / Export', '/catalog/settings/import'],
      ['Try the engine', '/catalog/settings/calculator'],
    ])
    expect(within(nav).getByText('Rental factors')).toHaveAttribute('aria-current', 'page')
    expect(screen.getByTestId('catalog-tab-settings')).toHaveAttribute('aria-current', 'page')
    expect(screen.getByText('child')).toBeInTheDocument()
  })

  it('Import / Export has items, what you own and crew, each exporting from its own route', async () => {
    vi.mocked(api.download).mockResolvedValue(new Blob(['x']))
    render(<ImportExportPage />)
    fireEvent.click(screen.getByTestId('items-export'))
    await waitFor(() => expect(api.download).toHaveBeenCalledWith('/catalog/items/export.csv'))
    fireEvent.click(screen.getByTestId('gear-export'))
    await waitFor(() => expect(api.download).toHaveBeenCalledWith('/devices/export.csv'))
    expect(within(screen.getByTestId('import-section-gear')).getByTestId('gear-import-file')).toBeInTheDocument()
    expect(screen.getByTestId('import-section-gear')).toHaveTextContent(
      'a line naming an item already in the catalog records that you own it',
    )
    expect(screen.getByTestId('crew-import-link')).toHaveAttribute('href', '/contacts?tab=crew')
  })

  it('Import / Export read-only: the sentence, no imports', () => {
    seed(['catalog.view', 'devices.view'])
    render(<ImportExportPage />)
    expect(screen.getByTestId('catalog-read-only')).toHaveTextContent('catalog edit permission')
    expect(screen.queryByTestId('import-file')).not.toBeInTheDocument()
    expect(screen.getByTestId('gear-import-not-allowed')).toHaveTextContent('needs the gear edit permission')
    expect(screen.getByTestId('items-export')).toBeInTheDocument()
  })
})

describe('Add on a tab', () => {
  it('Crew & labour starts the form as a labor item, without "I own this"', async () => {
    render(<CatalogItemsList tab="crew" />)
    fireEvent.click(await screen.findByTestId('catalog-new-item'))
    const form = screen.getByTestId('catalog-new-item-form')
    expect(within(form).getByDisplayValue('Crew & labour')).toBeInTheDocument()
    expect(screen.queryByTestId('catalog-new-item-ownership')).not.toBeInTheDocument()
  })

  it('Equipment: "I own this" is on, and the item and its ownership go in one call', async () => {
    vi.mocked(api.post).mockResolvedValue(makeItem() as never)
    render(<CatalogItemsList tab="equipment" />)
    fireEvent.click(await screen.findByTestId('catalog-new-item'))
    expect(screen.getByTestId('catalog-new-item-owned')).toBeChecked()
    fireEvent.change(within(screen.getByTestId('catalog-new-item-form')).getAllByRole('textbox')[0], {
      target: { value: 'Aputure 600d' },
    })
    fireEvent.change(screen.getByTestId('catalog-new-item-quantity'), { target: { value: '2' } })
    fireEvent.change(screen.getByTestId('catalog-new-item-purchase-price'), { target: { value: '1.200,00' } })
    fireEvent.click(screen.getByTestId('catalog-new-item-save'))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(lastPost()[0]).toBe('/catalog/items')
    expect(lastPost()[1]).toMatchObject({
      // UI-2: the first name field is the English one, and it is required.
      name_en: 'Aputure 600d',
      name_de: null,
      kind: 'equipment_rental',
      owned: true,
      ownership: { quantity_owned: 2, purchase_price: '1200.00', purchase_date: null },
    })
  })

  it('Equipment with "I own this" off is renting in: no ownership is sent', async () => {
    vi.mocked(api.post).mockResolvedValue(makeItem() as never)
    render(<CatalogItemsList tab="equipment" />)
    fireEvent.click(await screen.findByTestId('catalog-new-item'))
    fireEvent.click(screen.getByTestId('catalog-new-item-owned'))
    expect(screen.getByTestId('catalog-new-item-renting-in')).toHaveTextContent('Renting in')
    fireEvent.change(within(screen.getByTestId('catalog-new-item-form')).getAllByRole('textbox')[0], {
      target: { value: 'Hired crane' },
    })
    fireEvent.click(screen.getByTestId('catalog-new-item-save'))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(lastPost()[1]).not.toHaveProperty('owned')
    expect(lastPost()[1]).not.toHaveProperty('ownership')
  })

  it('an ambiguous purchase price keeps Save disabled and says why', async () => {
    render(<CatalogItemsList tab="equipment" />)
    fireEvent.click(await screen.findByTestId('catalog-new-item'))
    fireEvent.change(within(screen.getByTestId('catalog-new-item-form')).getAllByRole('textbox')[0], {
      target: { value: 'Lens' },
    })
    fireEvent.change(screen.getByTestId('catalog-new-item-purchase-price'), { target: { value: '1.500' } })
    expect(screen.getByTestId('catalog-new-item-save')).toBeDisabled()
    expect(screen.getByTestId('catalog-new-item-why')).toHaveTextContent('could mean either')
  })

  it('without devices.edit there is no "I own this"; without budgets.view no purchase price', async () => {
    seed(['catalog.view', 'catalog.edit', 'devices.view'])
    render(<CatalogItemsList tab="equipment" />)
    fireEvent.click(await screen.findByTestId('catalog-new-item'))
    expect(screen.queryByTestId('catalog-new-item-ownership')).not.toBeInTheDocument()

    seed(['catalog.view', 'catalog.edit', 'devices.view', 'devices.edit'])
    render(<CatalogItemsList tab="equipment" />)
    fireEvent.click((await screen.findAllByTestId('catalog-new-item')).at(-1)!)
    expect(screen.getAllByTestId('catalog-new-item-quantity').length).toBeGreaterThan(0)
    expect(screen.queryByTestId('catalog-new-item-purchase-price')).not.toBeInTheDocument()
  })

  it('read-only: no Add, and the sentence why', async () => {
    seed(['catalog.view'])
    render(<CatalogItemsList tab="spaces" />)
    await waitFor(() => expect(api.get).toHaveBeenCalled())
    expect(screen.queryByTestId('catalog-new-item')).not.toBeInTheDocument()
    expect(screen.getByTestId('catalog-read-only')).toHaveTextContent('catalog edit permission')
  })
})

describe('an old /gear/{device id} link', () => {
  it('opens the item the device is the ownership of', async () => {
    params = { id: 'd7' }
    vi.mocked(api.get).mockResolvedValue({ item_id: 'i9' } as never)
    render(<OldGearLink />)
    await waitFor(() => expect(replace).toHaveBeenCalledWith('/catalog/i9'))
    expect(api.get).toHaveBeenCalledWith('/catalog/items/by-device/d7')
  })

  it('an unknown id is the normal not-found page, not a loop to a list', async () => {
    params = { id: 'nope' }
    vi.mocked(api.get).mockRejectedValue(new ApiError(404, 'Device not found'))
    render(<OldGearLink />)
    expect(await screen.findByText('Page not found')).toBeInTheDocument()
    expect(replace).not.toHaveBeenCalled()
  })
})

describe('the item page by kind', () => {
  function serve(item: Item) {
    params = { id: item.id }
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === `/catalog/items/${item.id}`) return item as never
      if (path.startsWith('/devices/d1')) {
        return {
          id: 'd1',
          name: item.name_de,
          category: null,
          quantity_owned: 3,
          purchase_price: null,
          price_visible: true,
          purchase_date: null,
          catalog_item_id: item.id,
          catalog_item_name: item.name_de,
          notes: null,
          is_active: true,
          counts: {
            owned: 3, recorded: 0, active: 0, needs_check: 0, in_repair: 0, in_hand: 0,
            lost: 0, retired: 0, sold: 0, removed: 0, not_yet_recorded: 3, beyond_quantity: 0,
          },
          created_at: '2026-11-29T00:00:00Z',
          updated_at: '2026-11-29T00:00:00Z',
          units: [],
          rental: { linked: true, rates_visible: true, can_edit: true },
        } as never
      }
      return [] as never
    })
  }

  function tabNames() {
    return within(screen.getByRole('tablist', { name: 'Item' }))
      .getAllByRole('tab')
      .map((tab) => tab.textContent)
  }

  it('owned equipment: Details, Rates, Ownership, Units, Dependencies, Alternatives, Bookings', async () => {
    serve(makeItem({ ownership: OWNERSHIP, owned_summary: { device_id: 'd1', is_active: true, quantity_owned: 3, available_today: 2, thumbnail_url: null, counts: COUNTS } }))
    render(<ItemDetailPage />)
    await screen.findByTestId('item-name')
    expect(tabNames()).toEqual(['Details', 'Rates', 'Ownership', 'Units', 'Dependencies', 'Alternatives', 'Bookings'])
    expect(screen.getByTestId('item-back')).toHaveAttribute('href', '/catalog/equipment')
    fireEvent.click(screen.getByTestId('item-tab-units'))
    expect(await screen.findByTestId('units-counts')).toHaveTextContent('3 owned')
  })

  it('not owned: the Ownership tab says so, and "I own this" posts the ownership', async () => {
    serve(makeItem())
    vi.mocked(api.post).mockResolvedValue(makeItem({ ownership: OWNERSHIP }) as never)
    render(<ItemDetailPage />)
    await screen.findByTestId('item-name')
    expect(tabNames()).toEqual(['Details', 'Rates', 'Ownership'])
    fireEvent.click(screen.getByTestId('item-tab-ownership'))
    expect(screen.getByTestId('item-not-owned')).toHaveTextContent('You do not own this item.')
    expect(screen.getByTestId('item-not-owned')).toHaveTextContent('can still be priced and used in budgets')
    fireEvent.change(screen.getByTestId('item-own-quantity'), { target: { value: '2' } })
    fireEvent.click(screen.getByTestId('item-own'))
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/catalog/items/i1/ownership', { quantity_owned: 2 }),
    )
  })

  it('a crew role has no gear tabs and goes back to Crew & labour', async () => {
    serve(makeItem({ kind: 'labor', name_de: 'Producer' }))
    render(<ItemDetailPage />)
    await screen.findByTestId('item-name')
    expect(tabNames()).toEqual(['Details', 'Rates'])
    expect(screen.getByTestId('item-back')).toHaveAttribute('href', '/catalog/crew')
  })

  it('without devices.view: the item, and no ownership tabs at all', async () => {
    seed(['catalog.view'])
    serve(makeItem({ ownership_visible: false }))
    render(<ItemDetailPage />)
    await screen.findByTestId('item-name')
    expect(tabNames()).toEqual(['Details', 'Rates'])
  })
})
