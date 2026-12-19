import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/projects/p1',
  useParams: () => ({ id: 'p1' }),
  useRouter: () => ({ push: vi.fn() }),
}))

import { api } from '@/lib/api'
import ProjectDetailPage from '../[id]/page'
import { makeProject, seedCompany } from './fixtures'

/**
 * Project → Call sheets (C1): the tab is drawn for a role that holds
 * `callsheets.view` and absent for one that does not (staff, accountant,
 * tax advisor) — a call sheet is crew information. Gated on the fetched
 * project name, so "absent" is never "not loaded yet" (rule 17b).
 */

beforeEach(() => {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/projects/p1') return makeProject({ name: 'Fetched project 1000m' }) as never
    if (path === '/projects/p1/call-sheets') return { call_sheets: [] } as never
    return [] as never
  })
})

/** The project's Documents tab, then the sub tab named (only drawn when there is more than one). */
function openDocuments(sub: string) {
  fireEvent.click(screen.getByRole('tab', { name: 'Documents' }))
  const row = screen.queryByRole('tab', { name: sub })
  if (row) fireEvent.click(row)
}

describe('the Call sheets tab', () => {
  it('is absent for staff', async () => {
    seedCompany(['projects.view', 'locations.view'])
    render(<ProjectDetailPage />)
    await screen.findByText('Fetched project 1000m')
    expect(screen.getByRole('tab', { name: 'Calendar' })).toBeTruthy()
    expect(screen.queryByRole('tab', { name: 'Call sheets' })).toBeNull()
  })

  it('is there for a producer and lists the sheets', async () => {
    seedCompany(['projects.view', 'projects.edit', 'locations.view', 'callsheets.view', 'callsheets.edit'])
    render(<ProjectDetailPage />)
    await screen.findByText('Fetched project 1000m')
    openDocuments('Call sheets')
    expect(await screen.findByText(/No call sheets yet/)).toBeTruthy()
    expect(vi.mocked(api.get)).toHaveBeenCalledWith('/projects/p1/call-sheets')
  })
})
