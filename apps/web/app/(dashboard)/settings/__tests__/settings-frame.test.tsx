/**
 * Settings → Documents was drawn without the frame of its neighbours: no
 * padding, a larger headline. Asserted here: the page sits in the shared frame,
 * under one headline, and names the company.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, within } from '@testing-library/react'

vi.mock('@/components/vault/kinds-settings', () => ({ KindsSettings: () => <p>kinds</p> }))
vi.mock('@/components/vault/scanner-status', () => ({ ScannerStatus: () => null }))

import DocumentsSettingsPage from '@/app/(dashboard)/settings/documents/page'
import { useCompanyStore } from '@/stores/company-store'

function seedCompany(permissions: string[]) {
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

beforeEach(() => seedCompany(['vault.manage']))

describe('Settings → Documents frame', () => {
  it('draws headline, company and content inside the settings frame', () => {
    render(<DocumentsSettingsPage />)
    const frame = within(screen.getByTestId('settings-page'))
    expect(frame.getByRole('heading', { level: 1, name: 'Documents' })).toHaveClass('text-lg')
    expect(frame.getByText('YON Studio OG')).toBeInTheDocument()
    expect(frame.getByText('kinds')).toBeInTheDocument()
  })

  it('keeps the frame and says why for someone who may not change the kinds', () => {
    seedCompany(['company.view'])
    render(<DocumentsSettingsPage />)
    const frame = within(screen.getByTestId('settings-page'))
    expect(frame.getByRole('heading', { level: 1, name: 'Documents' })).toBeInTheDocument()
    expect(frame.getByText(/YON Studio OG/)).toBeInTheDocument()
    expect(screen.queryByText('kinds')).toBeNull()
  })
})
