/** The project's budget list and its archive window in German. */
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
  usePathname: () => '/projects/p1',
  useParams: () => ({ id: 'p1' }),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { BudgetsTab } from '../[id]/budgets-tab'
import type { Budget } from '@/types'
import { ALL_PERMISSIONS, makeProject, seedCompany } from './fixtures'

const german = (ui: React.ReactNode) => (
  <I18nProvider locale="de" messages={de as Messages} formality="sie">
    {ui}
  </I18nProvider>
)

function budget(overrides: Partial<Budget> = {}): Budget {
  return {
    id: 'b1', project_id: 'p1', name: 'Kalkulation', currency: 'EUR', notes: null, is_primary: false, is_active: true,
    locked_at: null, is_locked: false, closed_at: null, closed_by: null, close_note: null, is_closed: false,
    section_count: 2, line_count: 5, created_at: '2026-11-24T00:00:00Z', updated_at: '2026-11-24T00:00:00Z',
    ...overrides,
  }
}

const MAIN = budget({ id: 'b-main', name: 'Main', is_primary: true })

beforeEach(() => {
  vi.clearAllMocks()
  seedCompany(ALL_PERMISSIONS)
  vi.mocked(api.get).mockImplementation(async (path: string) => (path.startsWith('/projects/p1/budgets') ? ([MAIN] as never) : ([] as never)))
})

describe('Budgets in German', () => {
  it('the list names its parts in German', async () => {
    render(german(<BudgetsTab project={makeProject()} />))
    const row = await screen.findByTestId('budget-row')
    expect(row.textContent).toContain('Hauptbudget')
    expect(row.textContent).toContain('2 Abschnitte · 5 Positionen')
    expect(screen.getByLabelText('Name des neuen Budgets')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Anlegen' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Beispiel anlegen (S1)' })).toBeInTheDocument()
  })

  it('the only budget cannot be archived, and the window says why', async () => {
    render(german(<BudgetsTab project={makeProject()} />))
    fireEvent.click(await screen.findByRole('button', { name: 'Main archivieren' }))
    const dialog = await screen.findByTestId('budget-archive-dialog')
    expect(within(dialog).getByRole('heading', { name: '„Main“ archivieren?' })).toBeInTheDocument()
    expect(within(dialog).getByTestId('budget-archive-confirm')).toBeDisabled()
    expect(within(dialog).getByTestId('budget-archive-blocked').textContent).toContain('ist das einzige Budget dieses Projekts')
  })
})
