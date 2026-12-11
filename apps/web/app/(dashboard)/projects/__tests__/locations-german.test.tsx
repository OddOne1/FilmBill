/**
 * The project's Locations tab and the location form in German, through the
 * real provider and the real German catalogue.
 */
import * as React from 'react'
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, within, fireEvent } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), upload: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/projects/p1',
  useParams: () => ({ id: 'p1' }),
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { useCompanyStore } from '@/stores/company-store'
import { LocationsTab } from '../[id]/locations-tab'
import { LocationForm } from '@/components/locations/location-form'
import type { HospitalSuggestions, Location, Project, ProjectLocationEntry, ProjectLocations } from '@/types'

const german = (ui: React.ReactNode) => (
  <I18nProvider locale="de" messages={de as Messages} formality="sie">
    {ui}
  </I18nProvider>
)

const PROJECT = { id: 'p1', name: '1000m' } as Project

function location(overrides: Partial<Location> = {}): Location {
  return {
    id: 'l-hotel',
    name: 'Hotel Sacher',
    uses: ['shoot', 'hotel'],
    source_link: null,
    from_openstreetmap: false,
    street: 'Philharmonikerstraße 4',
    street2: null,
    zip: '1010',
    city: 'Wien',
    country: 'AT',
    latitude: '48.2038',
    longitude: '16.3694',
    coordinates_display: null,
    phone: null,
    email: null,
    website: null,
    emergency_phone: '+43 1 144',
    access_notes: null,
    notes: null,
    contact_party_id: null,
    contact_party_name: null,
    contact_text: null,
    verified: false,
    verified_on: null,
    verified_by_name: null,
    verification_note: null,
    is_active: true,
    map_link: null,
    embed_link: null,
    in_use: 1,
    created_at: '2026-11-28T10:00:00Z',
    updated_at: '2026-11-28T10:00:00Z',
    ...overrides,
  } as Location
}

const SACHER: ProjectLocationEntry = {
  location: location(),
  strip_names: ['Dreh'],
  day_dates: [],
  stays: [
    { id: 's1', location_id: 'l-hotel', party_id: 'anna', party_name: 'Anna Kern', check_in: '2026-07-07', check_out: '2026-07-10', nights: 3, notes: null, route_link: null, route_back_link: null, route_missing: null },
  ],
  attachments: [],
  bookings: [],
} as unknown as ProjectLocationEntry

const SUGGESTIONS: HospitalSuggestions = {
  source: 'OpenStreetMap',
  missing_coordinates: [],
  error: null,
  error_kind: null,
  groups: [
    {
      shooting_locations: ['Hotel Sacher'],
      offers: [
        { osm_ref: 'way/1', name: 'AKH Wien', emergency: true, distance_km: 2.4, nearest_to: 'Hotel Sacher', latitude: '48.2', longitude: '16.3', phone: null, street: null, zip: null, city: null, country: null, website: null, map_link: null, existing_location_id: null, in_project: false },
      ],
    },
  ],
} as unknown as HospitalSuggestions

const DATA: ProjectLocations = { project_id: 'p1', hotels_visible: true, locations: [SACHER], guest_suggestions: [] } as unknown as ProjectLocations

beforeEach(() => {
  vi.clearAllMocks()
  useCompanyStore.setState({
    companies: [
      { id: 'c1', legal_name: 'YON Studio OG', trading_name: null, display_name: 'YON Studio OG', default_currency: 'EUR', role: 'owner', permissions: ['projects.view', 'projects.edit', 'locations.view', 'locations.edit', 'parties.view'], expires_at: null },
    ],
    activeCompanyId: 'c1',
    loaded: true,
    error: null,
  } as never)
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/projects/p1/locations') return DATA as never
    if (path === '/projects/p1/hospital-suggestions') return SUGGESTIONS as never
    if (path.startsWith('/locations')) return { locations: [], hotels_visible: true } as never
    if (path.includes('/usage')) return { location_id: 'l-hotel', count: 0, uses: [] } as never
    throw new Error(`unexpected GET ${path}`)
  })
})

describe('Locations in German', () => {
  it('the tab shows sections, guests, nights and hospital suggestions in German', async () => {
    render(german(<LocationsTab project={PROJECT} canEdit />))
    const hotels = await screen.findByTestId('project-locations-hotel')
    expect(screen.getByRole('heading', { name: 'Drehorte' })).toBeInTheDocument()
    expect(within(hotels).getByRole('heading', { name: 'Hotels' })).toBeInTheDocument()
    expect(within(hotels).getByText('Gäste')).toBeInTheDocument()
    expect(within(hotels).getByTestId('hotel-guest-nights')).toHaveTextContent('3 Nächte')
    expect(within(hotels).getByText('Abschnitt Dreh', { exact: false })).toBeInTheDocument()
    expect(within(hotels).getByText(/Notruf \+43 1 144/)).toBeInTheDocument()
    expect(await screen.findByText('Nächstgelegene Krankenhäuser (OpenStreetMap)')).toBeInTheDocument()
    expect(await screen.findByText('In der Nähe von Hotel Sacher')).toBeInTheDocument()
    expect(screen.getByText(/2.4 km von Hotel Sacher/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Neuer Ort' })).toBeInTheDocument()
  })

  it('the location form speaks German and names why Save is off', () => {
    render(
      german(
        <LocationForm uses={['shoot', 'hotel', 'hospital']} canEdit canSeeContacts={false} onClose={() => undefined} onSaved={() => undefined} />,
      ),
    )
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getByText('Verwendet als')).toBeInTheDocument()
    const uses = within(dialog).getByRole('group', { name: 'Verwendet als' })
    expect(within(uses).getByText('Hotel')).toBeInTheDocument()
    expect(within(uses).getByText('Drehort')).toBeInTheDocument()
    expect(within(uses).getByText('Krankenhaus')).toBeInTheDocument()
    expect(within(dialog).getByLabelText('Postleitzahl')).toBeInTheDocument()
    expect(within(dialog).getByText('Geben Sie dem Ort einen Namen, um ihn zu speichern.')).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Ort anlegen' })).toBeDisabled()
    fireEvent.change(within(dialog).getByLabelText('Name des Ortes'), { target: { value: 'Studio' } })
    expect(within(dialog).getByRole('button', { name: 'Ort anlegen' })).toBeEnabled()
  })
})
