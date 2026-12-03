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
      this.status = status
      this.detail = detail
    }
  },
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/projects/p1',
  useParams: () => ({ id: 'p1' }),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}))

import { api, ApiError } from '@/lib/api'
import { BudgetsTab } from '../[id]/budgets-tab'
import type { Budget } from '@/types'
import { ALL_PERMISSIONS, makeProject, seedCompany } from './fixtures'

/**
 * UI-3 part 1 (D198): Archive on the budget list, Show archived, Restore.
 * The refusals are the API's sentences; the dialog shows them as they are.
 */

function budget(overrides: Partial<Budget> = {}): Budget {
  return {
    id: 'b1',
    project_id: 'p1',
    name: 'Estimate v1',
    currency: 'EUR',
    notes: null,
    is_primary: false,
    is_active: true,
    locked_at: null,
    is_locked: false,
    closed_at: null,
    closed_by: null,
    close_note: null,
    is_closed: false,
    section_count: 2,
    line_count: 5,
    created_at: '2026-11-24T00:00:00Z',
    updated_at: '2026-11-24T00:00:00Z',
    ...overrides,
  }
}

const MAIN = budget({ id: 'b-main', name: 'Main', is_primary: true })
const SPARE = budget({ id: 'b-spare', name: 'Spare' })
const ARCHIVED = budget({ id: 'b-old', name: 'Old draft', is_active: false })

function mockList(active: Budget[], archived: Budget[] = []) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/projects/p1/budgets') return active as never
    if (path === '/projects/p1/budgets?include_archived=true') return [...active, ...archived] as never
    return [] as never
  })
}

async function openArchive(name: string) {
  render(<BudgetsTab project={makeProject()} />)
  fireEvent.click(await screen.findByRole('button', { name: `Archive ${name}` }))
  return screen.findByTestId('budget-archive-dialog')
}

beforeEach(() => {
  vi.clearAllMocks()
  seedCompany(ALL_PERMISSIONS)
  vi.mocked(api.post).mockResolvedValue({} as never)
})

describe('Archive from the budget list', () => {
  it('names the budget and what happens, then archives and reloads', async () => {
    mockList([MAIN, SPARE])
    const dialog = await openArchive('Spare')

    expect(within(dialog).getByRole('heading', { name: 'Archive “Spare”?' })).toBeInTheDocument()
    expect(within(dialog).getByTestId('budget-archive-sentence')).toHaveTextContent(
      'It disappears from this list and from the project’s totals. You can bring it back under Show archived.',
    )
    mockList([MAIN])
    fireEvent.click(within(dialog).getByTestId('budget-archive-confirm'))

    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/budgets/b-spare/archive', {
        new_primary_budget_id: null,
        confirm_locked: false,
      }),
    )
    await waitFor(() => expect(screen.queryByTestId('budget-archive-dialog')).not.toBeInTheDocument())
    expect(screen.getAllByTestId('budget-row')).toHaveLength(1)
  })

  it('names the lock and sends the confirmation for a locked budget', async () => {
    mockList([MAIN, budget({ id: 'b-ok', name: 'Approved', is_locked: true, locked_at: '2026-11-30T00:00:00Z' })])
    const dialog = await openArchive('Approved')

    expect(within(dialog).getByTestId('budget-archive-locked')).toHaveTextContent('“Approved” is locked')
    fireEvent.click(within(dialog).getByTestId('budget-archive-confirm'))
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/budgets/b-ok/archive', { new_primary_budget_id: null, confirm_locked: true }),
    )
  })

  it('asks which budget becomes primary when the primary goes, and sends it', async () => {
    mockList([MAIN, SPARE, budget({ id: 'b-alt', name: 'Alternative' })])
    const dialog = await openArchive('Main')

    fireEvent.change(within(dialog).getByTestId('budget-archive-successor'), { target: { value: 'b-alt' } })
    fireEvent.click(within(dialog).getByTestId('budget-archive-confirm'))
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/budgets/b-main/archive', {
        new_primary_budget_id: 'b-alt',
        confirm_locked: false,
      }),
    )
  })

  it('says why Archive is off when the primary is the only budget', async () => {
    mockList([MAIN])
    const dialog = await openArchive('Main')

    expect(within(dialog).getByTestId('budget-archive-confirm')).toBeDisabled()
    expect(within(dialog).getByTestId('budget-archive-blocked')).toHaveTextContent(
      '“Main” is this project\'s only budget, so the project would have none. Create another budget first, or keep this one.',
    )
  })

  it('shows the API’s refusal sentence in the dialog and keeps the budget', async () => {
    mockList([MAIN, SPARE])
    vi.mocked(api.post).mockRejectedValueOnce(
      new ApiError(409, 'The budget “Spare” has 1 cost entry that is not voided. Void or move its cost entries first, or keep the budget.'),
    )
    const dialog = await openArchive('Spare')
    fireEvent.click(within(dialog).getByTestId('budget-archive-confirm'))

    expect(await within(dialog).findByTestId('budget-archive-error')).toHaveTextContent(
      'Void or move its cost entries first, or keep the budget.',
    )
    expect(screen.getAllByTestId('budget-row')).toHaveLength(2)
  })
})

describe('Show archived and Restore', () => {
  it('lists archived budgets marked, and Restore brings one back', async () => {
    mockList([MAIN], [ARCHIVED])
    render(<BudgetsTab project={makeProject()} />)
    await screen.findAllByTestId('budget-row')
    expect(screen.queryByText('Old draft')).not.toBeInTheDocument()

    fireEvent.click(screen.getByTestId('budgets-show-archived'))
    const row = (await screen.findByText('Old draft')).closest('li') as HTMLElement
    expect(row).toHaveAttribute('data-archived', 'true')
    expect(within(row).getByTestId('budget-archived')).toHaveTextContent('Archived')
    expect(within(row).queryByTestId('budget-archive')).not.toBeInTheDocument()

    fireEvent.click(within(row).getByRole('button', { name: 'Restore Old draft' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/budgets/b-old/restore'))
  })

  it('offers neither Archive nor Restore without the budget edit permission', async () => {
    seedCompany(ALL_PERMISSIONS.filter((key) => key !== 'budgets.edit'))
    mockList([MAIN, SPARE], [ARCHIVED])
    render(<BudgetsTab project={makeProject()} />)
    await screen.findAllByTestId('budget-row')
    fireEvent.click(screen.getByTestId('budgets-show-archived'))
    await screen.findByText('Old draft')
    expect(screen.queryByTestId('budget-archive')).not.toBeInTheDocument()
    expect(screen.queryByTestId('budget-restore')).not.toBeInTheDocument()
  })
})
