import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), post: vi.fn() },
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
const push = vi.fn()
vi.mock('next/navigation', () => ({ useRouter: () => ({ push }) }))

import { api } from '@/lib/api'
import type { Project } from '@/types'
import { DeleteProject } from '../[id]/delete-project'

const project = { id: 'p1', name: 'Spot Sommer 2026', status: 'planning' } as unknown as Project

beforeEach(() => {
  vi.clearAllMocks()
})

describe('Delete project', () => {
  it('asks what would go, then deletes through the server and returns to the list', async () => {
    vi.mocked(api.get).mockResolvedValue({ can_delete: true, blockers: [], removes: ['2 draft documents', '1 budget'] } as never)
    vi.mocked(api.post).mockResolvedValue({ id: 'p1', name: 'Spot Sommer 2026' } as never)
    render(<DeleteProject project={project} onArchive={async () => {}} />)
    fireEvent.click(screen.getByTestId('delete-project'))
    expect((await screen.findByTestId('delete-details')).textContent).toContain('2 draft documents')
    expect(api.get).toHaveBeenCalledWith('/projects/p1/delete-check')
    expect(api.post).not.toHaveBeenCalled()
    fireEvent.click(screen.getByTestId('confirm-delete'))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/discard', {}))
    await waitFor(() => expect(push).toHaveBeenCalledWith('/projects'))
  })

  it('names what stands in the way and offers to archive, with no way to delete', async () => {
    vi.mocked(api.get).mockResolvedValue({
      can_delete: false,
      blockers: ['It has finalized documents (Quote AN-2026-0001). Those have to be kept.'],
      removes: ['1 budget'],
    } as never)
    const archive = vi.fn().mockResolvedValue(undefined)
    render(<DeleteProject project={project} onArchive={archive} />)
    fireEvent.click(screen.getByTestId('delete-project'))
    expect((await screen.findByTestId('delete-blockers')).textContent).toContain('AN-2026-0001')
    expect(screen.queryByTestId('confirm-delete')).toBeNull()
    expect(screen.queryByTestId('delete-details')).toBeNull()
    fireEvent.click(screen.getByTestId('delete-alternative'))
    await waitFor(() => expect(archive).toHaveBeenCalled())
    expect(api.post).not.toHaveBeenCalled()
  })

  it('offers no Archive when the project is archived already', async () => {
    vi.mocked(api.get).mockResolvedValue({ can_delete: false, blockers: ['A cost is booked on its budgets.'], removes: [] } as never)
    render(<DeleteProject project={{ ...project, status: 'archived' } as Project} onArchive={async () => {}} />)
    fireEvent.click(screen.getByTestId('delete-project'))
    await screen.findByTestId('delete-blockers')
    expect(screen.queryByTestId('delete-alternative')).toBeNull()
  })
})
