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

/**
 * UI-2 — Settings → Company → "Also name items in German".
 *
 * The box reflects the fetched `item_name_languages` (gated on that value,
 * not on the static label — rule 17b), and saving sends the setting.
 */

function company(setting: 'en' | 'en+de') {
  return {
    id: 'c1',
    legal_name: 'YON Studio OG',
    address_country: 'AT',
    default_currency: 'EUR',
    default_language: 'de',
    timezone: 'Europe/Vienna',
    fiscal_year_start_month: 1,
    item_name_languages: setting,
  }
}

function serve(setting: 'en' | 'en+de') {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/company') return company(setting) as never
    if (path === '/company/production-fee') return { percent: null, kinds: [] } as never
    throw new Error(`unexpected GET ${path}`)
  })
  vi.mocked(api.patch).mockImplementation(async () => company(setting) as never)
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

describe('Also name items in German', () => {
  it('is ticked when the company names items in German too, and says what it does', async () => {
    serve('en+de')
    render(<CompanyGeneralPage />)
    await waitFor(() => expect(screen.getByTestId('company-also-german')).toBeChecked())
    expect(
      screen.getByText('Documents in German use the German name; without one they use the English name.'),
    ).toBeInTheDocument()
  })

  it('ticking it saves en+de', async () => {
    serve('en')
    render(<CompanyGeneralPage />)
    await waitFor(() => expect(screen.getByDisplayValue('YON Studio OG')).toBeInTheDocument())
    expect(screen.getByTestId('company-also-german')).not.toBeChecked()
    fireEvent.click(screen.getByTestId('company-also-german'))
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => expect(api.patch).toHaveBeenCalled())
    expect(vi.mocked(api.patch).mock.calls[0][0]).toBe('/company')
    expect(vi.mocked(api.patch).mock.calls[0][1]).toMatchObject({ item_name_languages: 'en+de' })
  })

  it('unticking it saves en', async () => {
    serve('en+de')
    render(<CompanyGeneralPage />)
    await waitFor(() => expect(screen.getByTestId('company-also-german')).toBeChecked())
    fireEvent.click(screen.getByTestId('company-also-german'))
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => expect(api.patch).toHaveBeenCalled())
    expect(vi.mocked(api.patch).mock.calls[0][1]).toMatchObject({ item_name_languages: 'en' })
  })
})
