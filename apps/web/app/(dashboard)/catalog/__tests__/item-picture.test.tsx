import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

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
  usePathname: () => '/catalog/i1',
  useParams: () => ({ id: 'i1' }),
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}))

import { api, ApiError } from '@/lib/api'
import { useCompanyStore } from '@/stores/company-store'
import type { Item } from '@/types'
import ItemDetailPage from '../[id]/page'

/**
 * UI-2: a picture on every item, on its Details tab — owned equipment,
 * rented-in equipment and a crew role alike. What is under test is what is
 * SENT (the file, to the item's own route) and that the API's sentence is
 * shown on a refusal; the type check itself is the API's
 * (`test_item_pictures.py`).
 */

const PICTURED = {
  image_url: '/files/object/items/c1/i1/abc.webp?token=t',
  thumbnail_url: '/files/object/items/c1/i1/abc-thumb.webp?token=t',
}

function seed(permissions: string[]) {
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

const EDITOR = ['catalog.view', 'catalog.edit', 'devices.view', 'devices.edit', 'budgets.view', 'parties.view']
const STAFF = ['catalog.view', 'devices.view', 'projects.view']

function makeItem(overrides: Partial<Item> = {}): Item {
  return {
    id: 'i1',
    ownership_visible: true,
    owned_summary: null,
    ownership: null,
    people_count: null,
    sku: null,
    name_en: 'Hired crane',
    name_de: null,
    display_name: 'Hired crane',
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
    image_url: null,
    thumbnail_url: null,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
    ...overrides,
  }
}

function serve(item: Item) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/company') return { item_name_languages: 'en' } as never
    if (path.startsWith('/catalog/items/i1/people')) return { item_id: 'i1', rates_visible: false, people: [] } as never
    if (path.startsWith('/catalog/items/')) return item as never
    return [] as never
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  seed(EDITOR)
})

async function openDetails(item: Item) {
  serve(item)
  render(<ItemDetailPage />)
  return screen.findByTestId('item-picture')
}

describe('the picture on the Details tab', () => {
  it.each([
    ['rented-in equipment', makeItem()],
    ['a crew role', makeItem({ kind: 'labor', name_en: 'Producer', display_name: 'Producer', ownership_visible: false })],
    ['a space', makeItem({ kind: 'space_rental', name_en: 'Studio A', display_name: 'Studio A', ownership_visible: false })],
  ])('%s can be given a picture: the file goes to the item’s own route', async (_label, item) => {
    await openDetails(item)
    expect(screen.getByTestId('item-picture-placeholder')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Upload picture' })).toBeInTheDocument()
    expect(screen.getByTestId('item-picture')).toHaveTextContent('JPEG, PNG or WebP, at most 5 MB.')

    vi.mocked(api.upload).mockResolvedValue({ ...item, ...PICTURED } as never)
    const file = new File([new Uint8Array([0x89, 0x50, 0x4e, 0x47])], 'photo.png', { type: 'image/png' })
    fireEvent.change(screen.getByTestId('item-picture-input'), { target: { files: [file] } })
    await waitFor(() => expect(api.upload).toHaveBeenCalledTimes(1))
    const [path, form] = vi.mocked(api.upload).mock.calls[0]
    expect(path).toBe('/catalog/items/i1/image')
    expect((form as FormData).get('file')).toBe(file)
    expect(await screen.findByTestId('item-picture-image')).toHaveAttribute(
      'src',
      expect.stringContaining('/files/object/items/c1/i1/abc.webp'),
    )
    // The header shows the new thumbnail too.
    expect(within(screen.getByTestId('item-header')).getByTestId('device-thumb')).toHaveAttribute(
      'src',
      expect.stringContaining('abc-thumb.webp'),
    )
  })

  it('a dropped file is uploaded like a chosen one', async () => {
    await openDetails(makeItem())
    vi.mocked(api.upload).mockResolvedValue(makeItem(PICTURED) as never)
    const file = new File(['x'], 'photo.jpg', { type: 'image/jpeg' })
    fireEvent.drop(screen.getByTestId('item-picture-drop'), { dataTransfer: { files: [file] } })
    await waitFor(() => expect(api.upload).toHaveBeenCalledTimes(1))
    expect(vi.mocked(api.upload).mock.calls[0][0]).toBe('/catalog/items/i1/image')
  })

  it('a refusal shows the API’s sentence and keeps the old picture', async () => {
    await openDetails(makeItem(PICTURED))
    vi.mocked(api.upload).mockRejectedValue(
      new ApiError(422, 'That file is not a JPEG, PNG or WebP picture. Choose a photo.'),
    )
    fireEvent.change(screen.getByTestId('item-picture-input'), {
      target: { files: [new File(['a shopping list'], 'camera.jpg', { type: 'image/jpeg' })] },
    })
    expect(await screen.findByTestId('item-picture-error')).toHaveTextContent(
      'That file is not a JPEG, PNG or WebP picture. Choose a photo.',
    )
    expect(screen.getByTestId('item-picture-image')).toBeInTheDocument()
  })

  it('replace and remove', async () => {
    await openDetails(makeItem(PICTURED))
    expect(screen.getByRole('button', { name: 'Replace picture' })).toBeInTheDocument()
    vi.mocked(api.post).mockResolvedValue(makeItem() as never)
    fireEvent.click(screen.getByTestId('item-picture-remove'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/catalog/items/i1/image/remove', {}))
    expect(await screen.findByTestId('item-picture-placeholder')).toBeInTheDocument()
  })

  it('staff see the picture and have no way to change it', async () => {
    seed(STAFF)
    await openDetails(makeItem(PICTURED))
    expect(screen.getByTestId('item-picture-image')).toBeInTheDocument()
    expect(screen.queryByTestId('item-picture-upload')).not.toBeInTheDocument()
    expect(screen.queryByTestId('item-picture-input')).not.toBeInTheDocument()
    expect(screen.queryByTestId('item-picture-remove')).not.toBeInTheDocument()
  })
})
