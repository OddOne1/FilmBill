import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '@/lib/api'
import { PageEmail } from '../page-email'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), post: vi.fn(), download: vi.fn() },
  ApiError: class extends Error {
    detail = ''
  },
}))

const draft = {
  to: ['kunde@example.com'], suggestions: [], subject: 'Delivery note LS-1', body: 'Hello', attachment_name: 'LS-1.pdf',
  attachment_bytes: 1200, reply_to: 'me@example.com', from_name: 'Films', earlier: [], warnings: [],
}
const props = {
  id: 'n1', number: 'LS-1', noun: 'delivery note' as const, base: '/delivery-notes/n1', pdfPath: '/delivery-notes/n1/pdf',
  description: 'The stored PDF goes with the message.',
}

describe('emailing a numbered page', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(api.get).mockResolvedValue(draft as never)
    vi.mocked(api.post).mockResolvedValue({} as never)
    vi.mocked(api.download).mockResolvedValue(new Blob(['%PDF']) as never)
  })

  it('opens the review window and sends what it shows to that page', async () => {
    const onChanged = vi.fn()
    render(<PageEmail {...props} emails={[]} canSend onChanged={onChanged} />)
    expect(api.get).not.toHaveBeenCalled()
    fireEvent.click(screen.getByTestId('pm-email'))
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'Email subject' })).toHaveValue('Delivery note LS-1'))
    fireEvent.click(screen.getByRole('button', { name: /^Send$/ }))
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/delivery-notes/n1/send-email', expect.objectContaining({ to: ['kunde@example.com'] })),
    )
    await waitFor(() => expect(onChanged).toHaveBeenCalled())
  })

  it('a large stored file waits for a tick, says why, and then sends with the approval', async () => {
    vi.mocked(api.get).mockResolvedValue({ ...draft, attachment_bytes: 17 * 1024 * 1024, needs_approval: true } as never)
    render(<PageEmail {...props} emails={[]} canSend onChanged={() => {}} />)
    fireEvent.click(screen.getByTestId('pm-email'))
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'Email subject' })).toHaveValue('Delivery note LS-1'))
    const send = screen.getByRole('button', { name: /^Send$/ })
    expect(send).toBeDisabled()
    expect(screen.getAllByText(/17(\.0)? MB/).length).toBeGreaterThan(0)
    expect(screen.getByText(/Tick “I want to send this large file”/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('checkbox', { name: 'I want to send this large file' }))
    expect(send).toBeEnabled()
    fireEvent.click(send)
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/delivery-notes/n1/send-email', expect.objectContaining({ confirm_large: true })))
  })

  it('an ordinary file shows no approval box and sends without one', async () => {
    render(<PageEmail {...props} emails={[]} canSend onChanged={() => {}} />)
    fireEvent.click(screen.getByTestId('pm-email'))
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'Email subject' })).toHaveValue('Delivery note LS-1'))
    expect(screen.queryByTestId('email-large')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /^Send$/ }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/delivery-notes/n1/send-email', expect.objectContaining({ confirm_large: false })))
  })

  it('says what became of the last send, and offers no button without the right', () => {
    const sent = { id: 'e1', at: '2026-07-06T10:00:00Z', version: 1, status: 'failed' as const, to: 'a@b.example', detail: 'Mailbox unavailable', attempts: 4 }
    render(<PageEmail {...props} emails={[sent]} canSend={false} onChanged={() => {}} />)
    expect(screen.getByTestId('pm-status').textContent).toBe('The email was not sent: Mailbox unavailable')
    expect(screen.queryByTestId('pm-email')).toBeNull()
  })
})
