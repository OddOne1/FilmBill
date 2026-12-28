import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '@/lib/api'
import { OrderConfirmationPanel } from '../order-confirmation'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn(), download: vi.fn(), postForBlob: vi.fn() },
  ApiError: class extends Error {
    detail = ''
  },
}))

const texts = [
  { kind: 'intro', id: null, name: null, body: 'Vielen Dank für Ihren Auftrag.', is_main: true },
  { kind: 'closing', id: null, name: null, body: 'Wir freuen uns.', is_main: true },
]
const issued = {
  id: 'oc1', number: 'AB-2026-0001', status: 'issued', document_date: '2026-07-06', cancel_reason: null,
  created_at: '2026-07-06T10:00:00Z',
}

function answer(list: unknown) {
  vi.mocked(api.get).mockResolvedValue(list as never)
}

describe('order confirmation panel', () => {
  beforeEach(() => vi.clearAllMocks())

  it('makes a confirmation, sending only the date and the changed text', async () => {
    answer({ order_confirmations: [], can_create: true, texts })
    vi.mocked(api.post).mockResolvedValue(issued as never)
    render(<OrderConfirmationPanel quoteId="q1" canEdit />)
    fireEvent.click(await screen.findByTestId('oc-new'))
    fireEvent.change(screen.getByLabelText('Date'), { target: { value: '2026-07-06' } })
    fireEvent.change(screen.getByLabelText('Intro text'), { target: { value: 'Danke!' } })
    fireEvent.click(screen.getByTestId('oc-make'))
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Make order confirmation' }))
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/quotes/q1/order-confirmations', {
        document_date: '2026-07-06', intro_text: 'Danke!', closing_text: null,
      }),
    )
  })

  it('offers no second one while one stands, and cancels it with a reason', async () => {
    answer({ order_confirmations: [issued], can_create: false, texts: [] })
    vi.mocked(api.post).mockResolvedValue(issued as never)
    render(<OrderConfirmationPanel quoteId="q1" canEdit />)
    expect((await screen.findByTestId('oc-row')).textContent).toContain('AB-2026-0001')
    expect(screen.queryByTestId('oc-new')).toBeNull()
    fireEvent.click(screen.getByTestId('oc-cancel'))
    const form = screen.getByTestId('oc-cancel-form')
    const confirm = within(form).getByRole('button', { name: 'Cancel this order confirmation' })
    expect(confirm).toHaveProperty('disabled', true)
    expect(form.textContent).toContain('Type a short reason.')
    fireEvent.change(within(form).getByLabelText('Why is it cancelled?'), { target: { value: 'Wrong date' } })
    fireEvent.click(confirm)
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/order-confirmations/oc1/cancel', { reason: 'Wrong date' }))
  })

  it('tells a reader why there is no button', async () => {
    answer({ order_confirmations: [], can_create: true, texts })
    render(<OrderConfirmationPanel quoteId="q1" canEdit={false} />)
    expect(await screen.findByText(/can read order confirmations but not make them/)).toBeTruthy()
    expect(screen.queryByTestId('oc-new')).toBeNull()
  })
})
