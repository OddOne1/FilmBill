import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/invoices',
  useParams: () => ({}),
  useRouter: () => ({ push: vi.fn() }),
}))

import { api } from '@/lib/api'
import { OverdueTab, offeredLevel } from '../overdue-tab'
import { BILLER, READER, seed } from './invoice-fixtures'

/**
 * Overdue invoices and reminders (D276). The server says what is late, how
 * late and what the interest is; these tests pin what the screen DRAWS from
 * that and what it SENDS.
 */

const SETTINGS: { level1_days: number; level2_days: number; level3_days: number; interest_rate: string | null } = { level1_days: 7, level2_days: 21, level3_days: 35, interest_rate: null }
const ROW = {
  id: 'i1', number: 'AR-2026-0003', customer_name: 'ORF Enterprise', project_name: null, currency: 'EUR',
  gross: '4788.00', open: '3788.00', due_date: '2026-11-20', days_overdue: 22, level: 0, last_sent_at: null,
  suggested_level: 2, interest: null,
}
const DRAFT = {
  to: ['einkauf@orf.example'],
  suggestions: [{ address: 'einkauf@orf.example', label: 'ORF Enterprise' }],
  subject: 'Second reminder: invoice AR-2026-0003',
  body: 'Dear Sir or Madam,\n\nplease pay.',
  attachment_name: 'AR-2026-0003.pdf',
  attachment_bytes: 61440,
  reply_to: 'owner@example.com',
  from_name: 'YON Studio OG',
  earlier: [],
  warnings: [],
}

function serve(rows = [ROW], settings = SETTINGS) {
  globalThis.URL.createObjectURL = vi.fn(() => 'blob:pdf')
  globalThis.URL.revokeObjectURL = vi.fn()
  vi.mocked(api.download).mockResolvedValue(new Blob(['%PDF']) as never)
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/dunning/overdue') return { invoices: rows, settings } as never
    if (path.startsWith('/invoices/i1/reminder-draft')) return DRAFT as never
    if (path.startsWith('/invoices/i1/reminder-letter'))
      return { pay_by: inDays(7), texts: [{ kind: 'intro', id: null, name: null, body: 'Still open.', is_main: true }] } as never
    throw new Error(`unexpected GET ${path}`)
  })
}

function inDays(offset: number): string {
  const day = new Date()
  day.setDate(day.getDate() + offset)
  const two = (n: number) => String(n).padStart(2, '0')
  return `${day.getFullYear()}-${two(day.getMonth() + 1)}-${two(day.getDate())}`
}

beforeEach(() => {
  vi.clearAllMocks()
  seed(BILLER)
})

describe('the Overdue tab', () => {
  it('lists what the server says is late, with the days, the open amount and the level whose time has come', async () => {
    serve()
    render(<OverdueTab />)
    const row = await screen.findByTestId('overdue-row')
    expect(row.textContent).toContain('AR-2026-0003')
    expect(row.textContent).toContain('ORF Enterprise')
    expect(within(row).getByText('22')).toBeTruthy()
    expect(row.textContent).toContain('3,788.00')
    expect(within(row).getByTestId('reminder-due').textContent).toBe('Reminder 2 is due')
    expect(within(row).getByTestId('send-reminder').textContent).toContain('Send reminder 2…')
  })

  it('offers the next level after the last one sent, never more than 3', () => {
    expect(offeredLevel({ level: 0, suggested_level: null })).toBe(1)
    expect(offeredLevel({ level: 1, suggested_level: null })).toBe(2)
    expect(offeredLevel({ level: 3, suggested_level: null })).toBe(3)
    expect(offeredLevel({ level: 1, suggested_level: 3 })).toBe(3)
  })

  it('says so when nothing is overdue', async () => {
    serve([])
    render(<OverdueTab />)
    expect((await screen.findByTestId('overdue-empty')).textContent).toContain('No invoice is overdue')
  })

  it('opens the review window with the reminder wording and sends to the reminder route with the level', async () => {
    serve()
    render(<OverdueTab />)
    fireEvent.click(await screen.findByTestId('send-reminder'))
    await screen.findByRole('heading', { name: 'Review and send reminder AR-2026-0003' })
    expect(api.get).toHaveBeenCalledWith('/invoices/i1/reminder-draft?level=2')
    // The window shows the invoice's stored PDF, fetched quietly.
    await waitFor(() => expect(api.download).toHaveBeenCalledWith('/invoices/i1/pdf?log_download=false'))
    await waitFor(() => expect((screen.getByRole('textbox', { name: 'Email subject' }) as HTMLInputElement).value).toBe(DRAFT.subject))
    vi.mocked(api.post).mockResolvedValue({ queued: true } as never)
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(1))
    expect(api.post).toHaveBeenCalledWith('/invoices/i1/send-reminder', {
      to: ['einkauf@orf.example'], cc: [], subject: DRAFT.subject, body: DRAFT.body.trim(), copy_to_me: false, send_again: false, confirm_large: false, level: 2,
      letter: { pay_by: inDays(7), intro_text: null, closing_text: null },
    })
    await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Email subject' })).toBeNull())
    expect(screen.getByTestId('overdue-notice').textContent).toContain('Reminder 2 for AR-2026-0003 is queued')
  })

  it('sends the changed letter text, keeping what was typed in the mail, and no letter when unticked', async () => {
    serve()
    vi.mocked(api.post).mockResolvedValue({ queued: true } as never)
    render(<OverdueTab />)
    fireEvent.click(await screen.findByTestId('send-reminder'))
    const subject = (await screen.findByRole('textbox', { name: 'Email subject' })) as HTMLInputElement
    await waitFor(() => expect(subject.value).toBe(DRAFT.subject))
    fireEvent.change(subject, { target: { value: 'My own subject' } })
    fireEvent.change(await screen.findByRole('textbox', { name: 'Letter intro text' }), { target: { value: 'Please pay now.' } })
    // Changing the letter must not read the mail draft again over what was typed.
    expect(subject.value).toBe('My own subject')
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(1))
    expect(vi.mocked(api.post).mock.calls[0][1]).toMatchObject({ subject: 'My own subject', letter: { intro_text: 'Please pay now.' } })
    expect(vi.mocked(api.get).mock.calls.filter(([p]) => String(p).includes('reminder-draft'))).toHaveLength(1)

    fireEvent.click(await screen.findByTestId('send-reminder'))
    await waitFor(() => expect((screen.getByRole('textbox', { name: 'Email subject' }) as HTMLInputElement).value).toBe(DRAFT.subject))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Also attach a reminder letter (PDF)' }))
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(2))
    expect(vi.mocked(api.post).mock.calls[1][1]).not.toHaveProperty('letter')
  })

  it('says why it cannot send when the letter asks for a day in the past', async () => {
    serve()
    render(<OverdueTab />)
    fireEvent.click(await screen.findByTestId('send-reminder'))
    await waitFor(() => expect((screen.getByRole('textbox', { name: 'Email subject' }) as HTMLInputElement).value).toBe(DRAFT.subject))
    fireEvent.change(screen.getByLabelText('Pay by'), { target: { value: inDays(-1) } })
    expect((screen.getByRole('button', { name: 'Send' }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByRole('dialog').textContent).toContain('today or later')
  })

  it('downloads the letter that went with the last reminder, only when there was one', async () => {
    serve([{ ...ROW, level: 1, last_letter_id: 'n1' } as never])
    render(<OverdueTab />)
    fireEvent.click(await screen.findByTestId('sent-letter'))
    await waitFor(() => expect(api.download).toHaveBeenCalledWith('/dunning/notices/n1/letter'))
  })

  it('closing the window sends nothing', async () => {
    serve()
    render(<OverdueTab />)
    fireEvent.click(await screen.findByTestId('send-reminder'))
    await screen.findByRole('heading', { name: 'Review and send reminder AR-2026-0003' })
    fireEvent.keyDown(document.activeElement ?? document.body, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Email subject' })).toBeNull())
    expect(api.post).not.toHaveBeenCalled()
  })

  it('a reader sees the list, and the button says why it is off', async () => {
    seed(READER)
    serve()
    render(<OverdueTab />)
    const button = (await screen.findByTestId('send-reminder')) as HTMLButtonElement
    expect(button.disabled).toBe(true)
    expect(screen.getByTestId('send-reminder-reason').textContent).toContain('invoice editing permission')
  })
})

describe('reminder times and interest', () => {
  it('saves the three times and the rate, the rate with a comma too', async () => {
    seed([...BILLER, 'company.settings.edit'])
    serve()
    vi.mocked(api.put).mockResolvedValue({ level1_days: 5, level2_days: 10, level3_days: 20, interest_rate: '9.200' } as never)
    render(<OverdueTab />)
    await screen.findByTestId('overdue-row')
    fireEvent.change(screen.getByLabelText('Reminder 1 after days'), { target: { value: '5' } })
    fireEvent.change(screen.getByLabelText('Reminder 2 after days'), { target: { value: '10' } })
    fireEvent.change(screen.getByLabelText('Reminder 3 after days'), { target: { value: '20' } })
    fireEvent.change(screen.getByLabelText('Yearly interest percent'), { target: { value: '9,2' } })
    fireEvent.click(screen.getByTestId('save-timing'))
    await waitFor(() => expect(api.put).toHaveBeenCalledTimes(1))
    expect(api.put).toHaveBeenCalledWith('/dunning/settings', { level1_days: 5, level2_days: 10, level3_days: 20, interest_rate: '9.2' })
  })

  it('an empty rate is sent as null, and without the settings permission the fields are off and say why', async () => {
    seed([...BILLER, 'company.settings.edit'])
    serve([ROW], { ...SETTINGS, interest_rate: '9.200' })
    vi.mocked(api.put).mockResolvedValue(SETTINGS as never)
    const { unmount } = render(<OverdueTab />)
    await screen.findByTestId('overdue-row')
    fireEvent.change(screen.getByLabelText('Yearly interest percent'), { target: { value: '' } })
    fireEvent.click(screen.getByTestId('save-timing'))
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/dunning/settings', { level1_days: 7, level2_days: 21, level3_days: 35, interest_rate: null }))
    unmount()

    seed(BILLER)
    serve()
    render(<OverdueTab />)
    await screen.findByTestId('overdue-row')
    expect((screen.getByTestId('save-timing') as HTMLButtonElement).disabled).toBe(true)
    expect((screen.getByLabelText('Reminder 1 after days') as HTMLInputElement).disabled).toBe(true)
    expect(screen.getByTestId('dunning-timing').textContent).toContain('company settings permission')
  })
})
