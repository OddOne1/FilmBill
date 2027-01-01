import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() },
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

import { api } from '@/lib/api'
import CompanyGeneralPage from '../page'
import { useCompanyStore } from '@/stores/company-store'

/** D382 — Settings → Company → "Maps on call sheets". */

function serve(provider: 'both' | 'google' | 'osm') {
  const company = {
    id: 'c1',
    legal_name: 'YON Studio OG',
    address_country: 'AT',
    default_currency: 'EUR',
    default_language: 'de',
    timezone: 'Europe/Vienna',
    fiscal_year_start_month: 1,
    map_provider: provider,
  }
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/company') return company as never
    if (path === '/company/production-fee') return { percent: null, kinds: [] } as never
    throw new Error(`unexpected GET ${path}`)
  })
  vi.mocked(api.patch).mockImplementation(async () => company as never)
}

beforeEach(() => {
  vi.clearAllMocks()
  useCompanyStore.setState({
    companies: [
      {
        id: 'c1',
        legal_name: 'YON Studio OG',
        trading_name: null,
        display_name: 'YON Studio OG',
        default_currency: 'EUR',
        role: 'owner',
        permissions: ['company.view', 'company.settings.edit'],
        expires_at: null,
      },
    ],
    activeCompanyId: 'c1',
    loaded: true,
    error: null,
  })
})

describe('Maps on call sheets', () => {
  it('shows Both when the company has both', async () => {
    serve('both')
    render(<CompanyGeneralPage />)
    await waitFor(() => expect(screen.getByDisplayValue('YON Studio OG')).toBeInTheDocument())
    expect(screen.getByTestId('company-map-provider')).toHaveValue('both')
  })

  it('shows the fetched choice and saves the other one', async () => {
    serve('osm')
    render(<CompanyGeneralPage />)
    const select = screen.getByTestId('company-map-provider')
    await waitFor(() => expect(select).toHaveValue('osm'))
    fireEvent.change(select, { target: { value: 'google' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => expect(api.patch).toHaveBeenCalled())
    expect(vi.mocked(api.patch).mock.calls[0][1]).toMatchObject({ map_provider: 'google' })
  })
})
