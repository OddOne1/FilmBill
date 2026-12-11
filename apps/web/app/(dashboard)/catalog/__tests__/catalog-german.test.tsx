/** The catalog's tabs, list and new-item form in German. */
import * as React from 'react'
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, within } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/catalog/equipment',
  useParams: () => ({}),
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { useCompanyStore } from '@/stores/company-store'
import { CatalogItemsList } from '../items-list'
import { CatalogReadOnlyNotice, CatalogSettingsNav } from '../catalog-chrome'
import type { ItemPage } from '@/types'

const german = (ui: React.ReactNode, formality: 'sie' | 'du' = 'sie') => (
  <I18nProvider locale="de" messages={de as Messages} formality={formality}>
    {ui}
  </I18nProvider>
)

const COUNTS = {
  owned: 3, recorded: 1, active: 1, needs_check: 0, in_repair: 0, in_hand: 1,
  lost: 0, retired: 0, sold: 0, removed: 0, not_yet_recorded: 2, beyond_quantity: 0,
}

function item(overrides: Record<string, unknown> = {}) {
  return {
    id: 'i1', ownership_visible: true, owned_summary: null, ownership: null, people_count: null, sku: null,
    name_de: 'Alexa 35', name_en: 'Alexa 35', display_name: 'Alexa 35', kind: 'equipment_rental', category_id: 'c1',
    category_path: 'Equipment › Kamera', unit_key: 'day', is_active: true,
    rates: [{ rate_type: 'bill', period_unit: 'day', amount: '1357.00', currency: 'EUR' }],
    created_at: '2026-11-29T00:00:00Z', updated_at: '2026-11-29T00:00:00Z', ...overrides,
  }
}

function serve(items: unknown[]) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path.startsWith('/catalog/items')) return { items, total: items.length, limit: 50, offset: 0 } as ItemPage as never
    if (path.startsWith('/catalog/categories')) return [] as never
    return [] as never
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  useCompanyStore.setState({
    companies: [
      {
        id: 'c1', legal_name: 'YON Studio OG', trading_name: null, display_name: 'YON Studio OG', default_currency: 'EUR', role: 'owner',
        permissions: ['catalog.view', 'catalog.edit', 'devices.view', 'devices.edit', 'budgets.view', 'projects.view', 'parties.view'],
        expires_at: null,
      },
    ],
    activeCompanyId: 'c1',
    loaded: true,
    error: null,
  })
  window.history.replaceState(null, '', '/')
})

describe('The catalog in German', () => {
  it('names the tabs, the filters, the columns and the owned counts in German', async () => {
    serve([
      item({
        owned_summary: { device_id: 'd1', is_active: true, quantity_owned: 3, available_today: 1, thumbnail_url: null, counts: COUNTS },
      }),
      item({ id: 'i2', name_en: 'Hired crane', name_de: 'Hired crane', display_name: 'Hired crane', rates: [] }),
    ])
    render(german(<CatalogItemsList tab="equipment" />))
    const rows = await screen.findAllByTestId('catalog-row')
    expect(screen.getByRole('heading', { name: 'Katalog' })).toBeInTheDocument()
    const nav = screen.getByRole('navigation', { name: 'Katalog' })
    expect(within(nav).getByText('Crew & Arbeitskraft')).toBeInTheDocument()
    expect(within(nav).getByText('Räume')).toBeInTheDocument()
    expect(within(nav).getByText('Einstellungen')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Neues Equipment/ })).toBeInTheDocument()
    expect(screen.getByLabelText('Nach Kategorie filtern')).toBeInTheDocument()
    expect(screen.getByLabelText('Im Besitz oder nicht')).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'Heute verfügbar' })).toBeInTheDocument()
    expect(within(rows[0]).getByTestId('catalog-row-counts')).toHaveTextContent(
      '3 im Besitz · 1 Seriennummer erfasst · 2 noch nicht erfasst',
    )
    expect(within(rows[1]).getByTestId('catalog-row-owned')).toHaveTextContent('zugemietet')
    expect(screen.getByTestId('catalog-total')).toHaveTextContent('2 Einträge')
  })

  it('says in German what the empty crew tab is for, with the du wording on request', async () => {
    serve([])
    const { unmount } = render(german(<CatalogItemsList tab="crew" />))
    expect(await screen.findByText(/Noch keine Crew-Rollen\. Legen Sie eine an/)).toBeInTheDocument()
    unmount()
    render(german(<CatalogItemsList tab="crew" />, 'du'))
    expect(await screen.findByText(/Noch keine Crew-Rollen\. Lege eine an/)).toBeInTheDocument()
  })

  it('opens the new-item form in German and says why Save is off', async () => {
    serve([])
    render(german(<CatalogItemsList tab="equipment" />))
    fireEvent.click(await screen.findByTestId('catalog-new-item'))
    const form = await screen.findByTestId('catalog-new-item-form')
    expect(within(form).getByText('Neuer Artikel')).toBeInTheDocument()
    expect(within(form).getByText('Name (Englisch)')).toBeInTheDocument()
    expect(within(form).getByLabelText('Gehört mir')).toBeChecked()
    expect(within(form).getByRole('button', { name: 'Artikel speichern' })).toBeDisabled()
    expect(screen.getByTestId('catalog-new-item-why').textContent).toContain('Geben Sie dem Artikel einen englischen Namen')
  })

  it('names the settings pages and the read-only reason in German', () => {
    render(german(<><CatalogSettingsNav /><CatalogReadOnlyNotice /></>))
    expect(screen.getByRole('link', { name: 'Mietfaktoren' })).toHaveAttribute('href', '/catalog/settings/rental-factors')
    expect(screen.getByRole('link', { name: 'Kalkulation ausprobieren' })).toBeInTheDocument()
    expect(screen.getByTestId('catalog-read-only').textContent).toContain('Sie können den Katalog lesen')
  })
})
