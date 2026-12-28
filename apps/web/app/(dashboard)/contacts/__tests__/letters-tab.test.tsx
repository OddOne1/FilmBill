import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '@/lib/api'
import { LettersTab } from '../[id]/letters-tab'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), post: vi.fn(), delete: vi.fn(), download: vi.fn(), postForBlob: vi.fn() },
  ApiError: class extends Error {
    detail = ''
  },
}))

const texts = [
  { kind: 'intro', id: null, name: null, body: 'Dear Ms Muster,', is_main: true },
  { kind: 'closing', id: null, name: null, body: 'Kind regards', is_main: true },
]
const made = { id: 'l1', subject: 'Your request', language: 'en', document_date: '2026-07-06', created_at: '2026-07-06T10:00:00Z' }

describe('letters of a contact', () => {
  beforeEach(() => vi.clearAllMocks())

  it('says what is missing, then makes the letter with the greeting and the closing', async () => {
    vi.mocked(api.get).mockResolvedValue({ letters: [], language: 'en', texts } as never)
    vi.mocked(api.post).mockResolvedValue(made as never)
    render(<LettersTab partyId="p1" canEdit />)
    fireEvent.click(await screen.findByTestId('lt-new'))
    const make = screen.getByTestId('lt-make') as HTMLButtonElement
    expect(make.disabled).toBe(true)
    expect(screen.getByTestId('lt-missing').textContent).toContain('a subject, the letter text')
    const body = screen.getByRole('textbox', { name: 'Letter text' }) as HTMLTextAreaElement
    expect(body.value).toBe('Dear Ms Muster,\n\n')
    fireEvent.change(screen.getByRole('textbox', { name: 'Subject' }), { target: { value: 'Your request' } })
    fireEvent.change(body, { target: { value: 'Dear Ms Muster,\n\nhere it is.' } })
    fireEvent.change(screen.getByLabelText('Date'), { target: { value: '2026-07-06' } })
    fireEvent.click(make)
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/parties/p1/letters', {
        language: 'en', document_date: '2026-07-06', subject: 'Your request',
        body: 'Dear Ms Muster,\n\nhere it is.', closing: 'Kind regards',
      }),
    )
  })

  it('deletes only after asking, and a reader is told why there is no button', async () => {
    vi.mocked(api.get).mockResolvedValue({ letters: [made], language: 'en', texts } as never)
    vi.mocked(api.delete).mockResolvedValue(undefined as never)
    const { unmount } = render(<LettersTab partyId="p1" canEdit />)
    fireEvent.click(await screen.findByTestId('lt-delete'))
    expect(api.delete).not.toHaveBeenCalled()
    const buttons = await screen.findAllByRole('button', { name: 'Delete' })
    fireEvent.click(buttons[buttons.length - 1])
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('/letters/l1'))
    unmount()
    render(<LettersTab partyId="p1" canEdit={false} />)
    expect(await screen.findByText(/can read letters but not write them/)).toBeTruthy()
    expect(screen.queryByTestId('lt-new')).toBeNull()
  })
})
