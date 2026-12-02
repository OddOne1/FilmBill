import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'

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

let params: Record<string, string> = {}
vi.mock('next/navigation', () => ({
  usePathname: () => '/catalog/equipment',
  useParams: () => params,
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}))

import { api } from '@/lib/api'
import { useCompanyStore } from '@/stores/company-store'
import type { Item, ItemPage } from '@/types'
import { CatalogItemsList } from '../items-list'
import ItemDetailPage from '../[id]/page'

/**
 * UI-2: an item's names. English is required; German is optional unless
 * the company names items in German too (`GET /company` →
 * `item_name_languages`). The lists show the API's `display_name`; the
 * "German name missing" filter is the server's (`german_missing=true`).
 */

function seed() {
  useCompanyStore.setState({
    companies: [
      {
        id: 'c1',
        legal_name: 'YON Studio OG',
        trading_name: null,
        display_name: 'YON Studio OG',
        default_currency: 'EUR',
        role: 'owner',
        permissions: ['catalog.view', 'catalog.edit', 'devices.view', 'devices.edit', 'budgets.view'],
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
    people_count: null,
    sku: null,
    name_en: 'Camera dolly',
    name_de: 'Kamerawagen',
    display_name: 'Camera dolly',
    kind: 'equipment_rental',
    category_id: null,
    category_path: null,
    description_internal: null,
    description_customer: null,
    unit_id: null,
    unit_key: null,
    default_tax_class: null,
    rental_factor_group_id: null,
    rental_factor_group_name: null,
    revenue_account: null,
    expense_account: null,
    rebilled_cost: false,
    notes: null,
    is_active: true,
    rates: [],
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
    ...overrides,
  }
}

function page(items: Item[]): ItemPage {
  return { items, total: items.length, limit: 50, offset: 0 }
}

function serve(setting: 'en' | 'en+de', items: Item[] = []) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/company') return { item_name_languages: setting } as never
    if (path.startsWith('/catalog/items?')) return page(items) as never
    if (path.startsWith('/catalog/items/')) return items[0] as never
    return [] as never
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  seed()
  params = {}
})

async function openNewItem() {
  render(<CatalogItemsList tab="equipment" />)
  fireEvent.click(await screen.findByTestId('catalog-new-item'))
}

describe('New item', () => {
  it('asks for the English name (required) and the German name (optional)', async () => {
    serve('en')
    await openNewItem()
    expect(screen.getByLabelText(/^Name \(English\)/)).toBeInTheDocument()
    expect(screen.getByTestId('catalog-new-item-name-en-mark')).toHaveTextContent('required')
    expect(screen.getByLabelText(/^Name \(German\)/)).toBeInTheDocument()
    await waitFor(() => expect(api.get).toHaveBeenCalledWith('/company'))
    expect(screen.getByTestId('catalog-new-item-name-de-mark')).toHaveTextContent('optional')
  })

  it('without an English name the save is disabled and says why', async () => {
    serve('en')
    await openNewItem()
    fireEvent.change(screen.getByTestId('catalog-new-item-name-de'), { target: { value: 'Kamerawagen' } })
    expect(screen.getByTestId('catalog-new-item-save')).toBeDisabled()
    expect(screen.getByTestId('catalog-new-item-why')).toHaveTextContent('Give the item an English name')
  })

  it('sends the English name, and the German one as null when blank', async () => {
    serve('en')
    vi.mocked(api.post).mockResolvedValue(makeItem() as never)
    await openNewItem()
    fireEvent.click(screen.getByTestId('catalog-new-item-owned'))
    fireEvent.change(screen.getByTestId('catalog-new-item-name-en'), { target: { value: 'Camera dolly' } })
    fireEvent.click(screen.getByTestId('catalog-new-item-save'))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(vi.mocked(api.post).mock.calls[0][1]).toMatchObject({ name_en: 'Camera dolly', name_de: null })
  })

  it('with German switched on for the company, the German name is required too', async () => {
    serve('en+de')
    await openNewItem()
    await waitFor(() =>
      expect(screen.getByTestId('catalog-new-item-name-de-mark')).toHaveTextContent('required'),
    )
    fireEvent.change(screen.getByTestId('catalog-new-item-name-en'), { target: { value: 'Camera dolly' } })
    expect(screen.getByTestId('catalog-new-item-save')).toBeDisabled()
    expect(screen.getByTestId('catalog-new-item-why')).toHaveTextContent(
      'Your company names items in German too',
    )
    fireEvent.change(screen.getByTestId('catalog-new-item-name-de'), { target: { value: 'Kamerawagen' } })
    expect(screen.getByTestId('catalog-new-item-save')).toBeEnabled()
  })
})

describe('the list', () => {
  it('shows the display name, the German one beside it', async () => {
    serve('en', [makeItem()])
    render(<CatalogItemsList tab="equipment" />)
    expect(await screen.findByText('Camera dolly')).toBeInTheDocument()
    expect(screen.getByTestId('catalog-row-other-name')).toHaveTextContent('Kamerawagen')
  })

  it('offers "German name missing" when German is on, and the server filters', async () => {
    serve('en+de', [makeItem({ name_de: null })])
    render(<CatalogItemsList tab="equipment" />)
    fireEvent.click(await screen.findByTestId('catalog-german-missing'))
    await waitFor(() =>
      expect(
        vi.mocked(api.get).mock.calls.some(([path]) => String(path).includes('german_missing=true')),
      ).toBe(true),
    )
  })

  it('does not offer the filter while the company names items in English only', async () => {
    serve('en', [makeItem()])
    render(<CatalogItemsList tab="equipment" />)
    await screen.findByText('Camera dolly')
    await waitFor(() => expect(api.get).toHaveBeenCalledWith('/company'))
    expect(screen.queryByTestId('catalog-german-missing')).not.toBeInTheDocument()
  })
})

describe('the Details tab', () => {
  it('shows English first, required, and the header uses the display name', async () => {
    params = { id: 'i1' }
    serve('en', [makeItem()])
    render(<ItemDetailPage />)
    expect(await screen.findByTestId('item-name')).toHaveTextContent('Camera dolly')
    expect(screen.getByTestId('item-name-en')).toHaveValue('Camera dolly')
    expect(screen.getByTestId('item-name-de')).toHaveValue('Kamerawagen')
    expect(screen.getByTestId('item-name-en-mark')).toHaveTextContent('required')
  })

  it('an item saved before German was switched on can still be saved without one', async () => {
    params = { id: 'i1' }
    serve('en+de', [makeItem({ name_de: null })])
    vi.mocked(api.patch).mockResolvedValue(makeItem({ name_de: null }) as never)
    render(<ItemDetailPage />)
    await screen.findByTestId('item-name')
    await waitFor(() => expect(api.get).toHaveBeenCalledWith('/company'))
    expect(screen.getByTestId('item-name-de-mark')).toHaveTextContent('optional')
    expect(screen.getByTestId('item-save')).toBeEnabled()
    fireEvent.click(screen.getByTestId('item-save'))
    await waitFor(() => expect(api.patch).toHaveBeenCalled())
    expect(vi.mocked(api.patch).mock.calls[0][1]).toMatchObject({ name_en: 'Camera dolly', name_de: null })
  })
})
