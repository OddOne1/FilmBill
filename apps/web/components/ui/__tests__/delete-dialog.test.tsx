import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))

import { ApiError } from '@/lib/api'
import { DeleteDialog } from '../delete-dialog'

const base = { open: true, onOpenChange: () => {}, title: 'Delete this draft?', description: 'It is deleted for good.' }

describe('the delete window', () => {
  it('does nothing until Delete is pressed, then runs the delete and closes', async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined)
    const onOpenChange = vi.fn()
    render(<DeleteDialog {...base} onOpenChange={onOpenChange} onConfirm={onConfirm} details={['2 budgets']} />)
    expect(screen.getByTestId('delete-details').textContent).toContain('2 budgets')
    expect(onConfirm).not.toHaveBeenCalled()
    fireEvent.click(screen.getByTestId('confirm-delete'))
    await waitFor(() => expect(onConfirm).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false))
  })

  it('shows the server\'s refusal in the window and stays open', async () => {
    const refusal = Object.assign(new ApiError(409, ''), { detail: 'Invoice AR-2026-0001 is finalized and cannot be deleted.' })
    const onOpenChange = vi.fn()
    render(<DeleteDialog {...base} onOpenChange={onOpenChange} onConfirm={() => Promise.reject(refusal)} />)
    fireEvent.click(screen.getByTestId('confirm-delete'))
    expect((await screen.findByRole('alert')).textContent).toBe('Invoice AR-2026-0001 is finalized and cannot be deleted.')
    expect(onOpenChange).not.toHaveBeenCalledWith(false)
  })

  it('says why it cannot be deleted, has no Delete button, and offers the alternative', async () => {
    const archive = vi.fn().mockResolvedValue(undefined)
    render(
      <DeleteDialog
        {...base}
        blocked={['It has finalized documents (Quote AN-2026-0001).']}
        alternative={{ label: 'Archive instead', onClick: archive }}
        onConfirm={() => Promise.resolve()}
      />,
    )
    expect(screen.getByTestId('delete-blockers').textContent).toContain('finalized documents')
    expect(screen.queryByTestId('confirm-delete')).toBeNull()
    fireEvent.click(screen.getByTestId('delete-alternative'))
    await waitFor(() => expect(archive).toHaveBeenCalledTimes(1))
  })
})
