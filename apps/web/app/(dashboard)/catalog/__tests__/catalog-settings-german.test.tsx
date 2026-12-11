/** The catalog's settings pages and the bookings tab in German. */
import * as React from 'react'
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'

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
  usePathname: () => '/catalog/settings/categories',
  useParams: () => ({}),
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { useCompanyStore } from '@/stores/company-store'
import CategoriesPage from '../settings/categories/page'
import UnitsPage from '../settings/units/page'
import RentalFactorsPage from '../settings/rental-factors/page'
import CalculatorPage from '../settings/calculator/page'
import ImportExportPage from '../settings/import/page'
import { BookingsTab } from '../[id]/gear/bookings-tab'
import { AlternativesTab } from '../[id]/gear/alternatives-tab'
import type { DeviceDetail } from '@/types'

const german = (ui: React.ReactNode, formality: 'sie' | 'du' = 'sie') => (
  <I18nProvider locale="de" messages={de as Messages} formality={formality}>
    {ui}
  </I18nProvider>
)

beforeEach(() => {
  vi.clearAllMocks()
  useCompanyStore.setState({
    companies: [
      {
        id: 'c1', legal_name: 'YON Studio OG', trading_name: null, display_name: 'YON Studio OG', default_currency: 'EUR', role: 'owner',
        permissions: ['catalog.view', 'catalog.edit', 'devices.view', 'devices.edit'],
        expires_at: null,
      },
    ],
    activeCompanyId: 'c1',
    loaded: true,
    error: null,
  })
})

describe('The catalog settings in German', () => {
  it('shows the category tree with German kinds, a counted plural and the add form', async () => {
    vi.mocked(api.get).mockResolvedValue([
      { id: 'e', name: 'Kamera', kind: 'equipment_rental', parent_id: null, position: 0, is_active: true, path: 'Kamera', depth: 1, item_count: 1 },
      { id: 'l', name: 'Licht', kind: 'equipment_rental', parent_id: null, position: 1, is_active: false, path: 'Licht', depth: 1, item_count: 4 },
    ] as never)
    render(german(<CategoriesPage />))
    expect(await screen.findByRole('heading', { name: 'Kategorien' })).toBeInTheDocument()
    const rows = await screen.findAllByTestId('category-row')
    expect(rows[0]).toHaveTextContent('1 Posten')
    expect(rows[1]).toHaveTextContent('4 Posten')
    expect(rows[0]).toHaveTextContent('Equipmentmiete')
    expect(rows[1]).toHaveTextContent('aus')
    expect(screen.getByText('Ausgeschaltete anzeigen')).toBeInTheDocument()
    fireEvent.click(screen.getByTestId('category-new'))
    expect(screen.getByText('Nichts – eine Kategorie auf oberster Ebene')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Hinzufügen' })).toBeDisabled()
  })

  it('shows the units table with the period in German and says why a unit cannot be added yet', async () => {
    vi.mocked(api.get).mockResolvedValue([
      { id: 'u1', key: 'day', label_en: 'Day', label_de: 'Tag', period_unit: 'day', is_system: true, is_active: true },
      { id: 'u2', key: 'half_day', label_en: 'Half day', label_de: null, period_unit: 'piece', is_system: false, is_active: false },
    ] as never)
    render(german(<UnitsPage />))
    expect(await screen.findByRole('heading', { name: 'Einheiten' })).toBeInTheDocument()
    expect(screen.getByText('Schlüssel')).toBeInTheDocument()
    const rows = await screen.findAllByTestId('unit-row')
    expect(rows[0]).toHaveTextContent('Tag')
    expect(rows[0]).toHaveTextContent('System')
    expect(rows[1]).toHaveTextContent('Stück')
    expect(rows[1]).toHaveTextContent('eigene · aus')
    fireEvent.click(screen.getByTestId('unit-new'))
    expect(screen.getByText(/Füllen Sie Schlüssel und englische Bezeichnung aus/)).toBeInTheDocument()
  })

  it('shows the factor tables, and the du wording on the question', async () => {
    vi.mocked(api.get).mockResolvedValue([
      { id: 'g1', name: 'Kamera', notes: null, is_active: true, factors: [{ days: 1, factor: '1.00' }, { days: 3, factor: '2.00' }] },
    ] as never)
    render(german(<RentalFactorsPage />))
    expect(await screen.findByRole('heading', { name: 'Mietfaktoren' })).toBeInTheDocument()
    expect(await screen.findByText('Tabelle speichern')).toBeInTheDocument()
    expect(screen.getByText('Zeile hinzufügen')).toBeInTheDocument()
    expect(screen.getByText(/Was berechnet diese Tabelle für/)).toBeInTheDocument()
    expect(screen.getByLabelText('Miettage')).toBeInTheDocument()
  })

  it('names the engine page, its result and its fields in German', async () => {
    vi.mocked(api.post).mockResolvedValue({
      id: 'document', title: 'Untitled', children: [], subtotal: '100.00',
      adjustments: [{ label: 'Rabatt', amount: '-10.00', base_amount: '100.00' }],
      net: '90.00', cost: '20.00', margin: '70.00', margin_percent: '77.78',
      net_by_tax_ref: { 'AT-20': '90.00' }, warnings: [],
      vat: { by_tax_ref: [{ tax_ref: 'AT-20', net: '90.00', rate: '20', vat: '18.00', gross: '108.00' }], net: '90.00', vat: '18.00', gross: '108.00' },
    } as never)
    render(german(<CalculatorPage />))
    expect(screen.getByRole('heading', { name: 'Berechnung ausprobieren' })).toBeInTheDocument()
    expect(screen.getByText('Beispiel S1 laden')).toBeInTheDocument()
    fireEvent.click(screen.getAllByTestId('add-adjustment')[1])
    expect(await screen.findByLabelText('Bezeichnung der Anpassung')).toBeInTheDocument()
    expect(await screen.findByText('Zwischensumme')).toBeInTheDocument()
    expect(screen.getByText('Brutto')).toBeInTheDocument()
    expect(screen.getByText('Position für Position')).toBeInTheDocument()
    expect(screen.getByText('Rabatt (auf 100.00)')).toBeInTheDocument()
  })

  it('previews an import with a German count line and sentence-level plurals', async () => {
    vi.mocked(api.upload).mockResolvedValue({
      digest: 'abc', delimiter: ';', created: 1, updated: 0, errors: 1, ignored_columns: ['foo'], notices: [],
      rows: [
        { line_number: 2, action: 'create', sku: 'A', name: 'Kamera', name_de: null, kind: 'equipment_rental', category: 'Kamera', bill_rate_day: '10.00', cost_rate_day: null, message: null },
        { line_number: 3, action: 'error', sku: null, name: null, name_de: null, kind: null, category: null, bill_rate_day: null, cost_rate_day: null, message: 'x' },
      ],
    } as never)
    render(german(<ImportExportPage />))
    expect(await screen.findByRole('heading', { name: 'Import / Export' })).toBeInTheDocument()
    expect(screen.getByText('Equipment im Besitz')).toBeInTheDocument()
    fireEvent.change(screen.getByTestId('import-file'), {
      target: { files: [new File(['sku;name'], 'preis.csv', { type: 'text/csv' })] },
    })
    await waitFor(() =>
      expect(screen.getByTestId('import-counts')).toHaveTextContent('1 Zeile würde importiert — 1 neu, 0 aktualisiert, 1 abgelehnt'),
    )
    expect(screen.getByText('ignorierte Spalten: foo')).toBeInTheDocument()
    expect(screen.getByText('Neuer Posten')).toBeInTheDocument()
    expect(screen.getByText('Abgelehnt', { selector: 'span.font-medium' })).toBeInTheDocument()
    expect(screen.getByText('Die 1 abgelehnte Zeile wird übersprungen; der Rest wird importiert.')).toBeInTheDocument()
    // The columns sentence renders its column names as code elements.
    expect(document.querySelectorAll('code').length).toBeGreaterThan(5)
  })

  it('lists where a device is booked, with the strip called Zeitraum and German dates', async () => {
    vi.mocked(api.get).mockResolvedValue({
      bookings: [
        {
          id: 'b1', project_id: 'p1', project_name: 'Sommerdreh', strip_name: 'Woche 1', added_via_device_name: 'Stativ',
          quantity: 1, status: 'booked', warning: { message: 'zu viel' }, dates: ['2026-07-01', '2026-07-03'],
        },
      ],
    } as never)
    render(german(<BookingsTab device={{ id: 'd1', name: 'Alexa 35' } as unknown as DeviceDetail} />))
    const row = await screen.findByTestId('device-booking-row')
    expect(screen.getByText('Zeitraum')).toBeInTheDocument()
    expect(row).toHaveTextContent('(2 Tage)')
    expect(row).toHaveTextContent('· mit Stativ')
    expect(screen.getByTestId('device-booking-status')).toHaveTextContent('gebucht')
    expect(row).toHaveTextContent('überbucht')
  })

  it('shows the alternatives tab: intro with the device name, row controls and the add dialog in German', async () => {
    const ref = (id: string, name: string) => ({ id, name, category: null, is_active: true, thumbnail_url: null })
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/devices/d1/alternatives') {
        return {
          alternatives: [
            { id: 'r1', device: ref('d1', 'Alexa 35'), alternative: ref('m1', 'Alexa Mini LF'), position: 0, note: null, price_hint: null, created_at: '', updated_at: '' },
          ],
          offered_by: [],
          reverse_added: null,
        } as never
      }
      return { devices: [], total: 0, categories: [] } as never
    })
    const device = { id: 'd1', name: 'Alexa 35', is_active: true } as unknown as DeviceDetail
    render(german(<AlternativesTab device={device} canEdit />))
    expect(await screen.findByText(/In dieser Reihenfolge angeboten, wenn Alexa 35 überbucht ist/)).toBeInTheDocument()
    expect(screen.getByLabelText('Notiz zu Alexa Mini LF')).toBeInTheDocument()
    expect(screen.getByLabelText('Preishinweis für Alexa Mini LF')).toBeInTheDocument()
    expect(screen.getByLabelText('Alexa Mini LF nach unten')).toBeInTheDocument()
    expect(screen.getByText('Kein anderes Gerät bietet Alexa 35 als Alternative an.')).toBeInTheDocument()
    fireEvent.click(screen.getByTestId('alternative-add-open'))
    expect(await screen.findByText('Alternative für Alexa 35 hinzufügen')).toBeInTheDocument()
    expect(screen.getByText('Wählen Sie das Gerät, das stattdessen angeboten wird.')).toBeInTheDocument()
  })
})
