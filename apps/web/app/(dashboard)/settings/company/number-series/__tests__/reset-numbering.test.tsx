import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn() },
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))

import { api } from '@/lib/api'
import { ResetNumbering } from '../reset-numbering'
import type { NumberSeries } from '@/types'

const series = { id: 's1', document_type: 'invoice', name: 'Invoices', pattern: 'AR-{YYYY}-{SEQ}' } as NumberSeries
const plan = { released: ['AR-2026-0001', 'AR-2026-0002'], released_count: 2, kept_count: 0, next_value: 1, next_number: 'AR-2026-0001', lowest_next_value: 1, done: false }

beforeEach(() => vi.clearAllMocks())

describe('resetting the numbering', () => {
  it('shows what the server says would be released, and does nothing until the word is typed', async () => {
    vi.mocked(api.post).mockResolvedValue(plan as never)
    const done = vi.fn(async () => {})
    render(<ResetNumbering series={series} onDone={done} />)
    fireEvent.click(screen.getByTestId('reset-open'))
    expect((await screen.findByTestId('reset-plan')).textContent).toContain('AR-2026-0001, AR-2026-0002')
    expect(api.post).toHaveBeenCalledWith('/company/number-series/s1/reset', { dry_run: true })

    const confirm = screen.getByTestId('reset-confirm') as HTMLButtonElement
    expect(confirm.disabled).toBe(true)
    expect(confirm.title).toContain('RESET') // a disabled button says why

    fireEvent.change(screen.getByLabelText(/type RESET/i), { target: { value: 'reset' } })
    expect(confirm.disabled).toBe(false)
    vi.mocked(api.post).mockResolvedValue({ ...plan, done: true } as never)
    fireEvent.click(confirm)
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/company/number-series/s1/reset', { confirm: true }))
    await waitFor(() => expect(done).toHaveBeenCalled())
    expect((await screen.findByTestId('reset-done')).textContent).toContain('AR-2026-0001')
  })
})
