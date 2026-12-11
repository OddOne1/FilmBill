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
import { RecurringTab, RepeatPanel, everyLabel } from '../recurring'
import { translate, type Messages } from '@/lib/i18n'
import en from '@/lib/i18n/messages/en.json'
import de from '@/lib/i18n/messages/de.json'
import { BILLER, READER, seed } from './invoice-fixtures'

/**
 * Recurring invoices (D277) in the browser: what the screens SEND to the
 * schedule routes and what they DRAW from the server's schedule. The server
 * owns every rule (dates, refusals); these tests pin the wiring.
 */

const ROW = {
  id: 's1', source_id: 'i1', source_number: 'AR-2026-0003', customer_name: 'ORF Enterprise', project_name: null,
  currency: 'EUR', gross: '4788.00', every_months: 3, next_run: '2027-01-01', end_date: null, is_active: true, runs: 2,
  last_run_on: '2026-10-01', last_document_id: 'd9', last_error: null, created_at: '2026-07-01T08:00:00Z',
}

function serve(rows: unknown[] = [ROW]) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path.startsWith('/recurring-invoices')) return { schedules: rows } as never
    throw new Error(`unexpected GET ${path}`)
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  seed(BILLER)
})

describe('the Repeating tab', () => {
  it('lists the schedules with what repeats, when, and how many drafts were made', async () => {
    serve()
    render(<RecurringTab canEdit />)
    const row = await screen.findByTestId('recurring-row')
    expect(row.textContent).toContain('AR-2026-0003')
    expect(row.textContent).toContain('ORF Enterprise')
    expect(row.textContent).toContain('Every 3 months (quarterly)')
    expect(row.textContent).toContain('4,788.00')
    expect(within(row).getByTitle('The latest draft').getAttribute('href')).toBe('/invoices/d9')
  })

  it('says when nothing repeats, and shows why a run failed', async () => {
    serve([])
    const { unmount } = render(<RecurringTab canEdit />)
    expect((await screen.findByTestId('recurring-empty')).textContent).toContain('No invoice repeats yet')
    unmount()
    serve([{ ...ROW, last_error: 'The person who set up this schedule is no longer in the company, so no draft was made.' }])
    render(<RecurringTab canEdit />)
    expect((await screen.findByTestId('recurring-error')).textContent).toContain('no longer in the company')
  })

  it('Pause sends the schedule back with is_active false, Resume with true', async () => {
    serve()
    vi.mocked(api.patch).mockResolvedValue({ ...ROW, is_active: false } as never)
    const { unmount } = render(<RecurringTab canEdit />)
    fireEvent.click(await screen.findByTestId('recurring-toggle'))
    await waitFor(() => expect(api.patch).toHaveBeenCalledTimes(1))
    expect(api.patch).toHaveBeenCalledWith('/recurring-invoices/s1', { every_months: 3, next_run: '2027-01-01', end_date: null, is_active: false })
    unmount()
    serve([{ ...ROW, is_active: false }])
    render(<RecurringTab canEdit />)
    expect((await screen.findByTestId('paused')).textContent).toBe('Paused')
    fireEvent.click(screen.getByTestId('recurring-toggle'))
    await waitFor(() => expect(api.patch).toHaveBeenCalledTimes(2))
    expect(vi.mocked(api.patch).mock.calls[1][1]).toMatchObject({ is_active: true })
  })

  it('Change… sends the new interval, next date and end date', async () => {
    serve()
    vi.mocked(api.patch).mockResolvedValue(ROW as never)
    render(<RecurringTab canEdit />)
    fireEvent.click(await screen.findByTestId('recurring-change'))
    const dialog = await screen.findByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('How often'), { target: { value: '6' } })
    fireEvent.change(within(dialog).getByLabelText('Next draft on'), { target: { value: '2027-02-01' } })
    fireEvent.change(within(dialog).getByLabelText('Until'), { target: { value: '2028-01-01' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(api.patch).toHaveBeenCalledTimes(1))
    expect(api.patch).toHaveBeenCalledWith('/recurring-invoices/s1', { every_months: 6, next_run: '2027-02-01', end_date: '2028-01-01', is_active: true })
  })

  it('a reader sees the list and the buttons say why they are off', async () => {
    seed(READER)
    serve()
    render(<RecurringTab canEdit={false} />)
    const toggle = (await screen.findByTestId('recurring-toggle')) as HTMLButtonElement
    expect(toggle.disabled).toBe(true)
    expect(toggle.title).toContain('invoice editing permission')
  })
})

describe('Repeat… on an invoice', () => {
  it('makes a schedule with the chosen interval, first date and end date, and then shows it', async () => {
    serve([])
    vi.mocked(api.post).mockResolvedValue(ROW as never)
    render(<RepeatPanel invoiceId="i1" canEdit />)
    fireEvent.click(await screen.findByTestId('repeat'))
    const dialog = await screen.findByRole('dialog')
    // Nothing can be saved without a first date, and the dialog says why.
    expect((within(dialog).getByRole('button', { name: 'Save' }) as HTMLButtonElement).disabled).toBe(true)
    expect(within(dialog).getByTestId('dialog-why').textContent).toBe('Choose the date of the first draft.')
    fireEvent.change(within(dialog).getByLabelText('How often'), { target: { value: '3' } })
    fireEvent.change(within(dialog).getByLabelText('First draft on'), { target: { value: '2027-01-01' } })
    fireEvent.change(within(dialog).getByLabelText('Until'), { target: { value: '2028-12-31' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledTimes(1))
    expect(api.post).toHaveBeenCalledWith('/invoices/i1/recurring', { every_months: 3, first_run: '2027-01-01', end_date: '2028-12-31' })
    expect((await screen.findByTestId('repeat-summary')).textContent).toContain('Every 3 months (quarterly), next draft on')
  })

  it("an invoice that already repeats shows its schedule instead of the button", async () => {
    serve()
    render(<RepeatPanel invoiceId="i1" canEdit />)
    expect((await screen.findByTestId('repeat-summary')).textContent).toContain('Every 3 months (quarterly)')
    expect(screen.queryByTestId('repeat')).toBeNull()
    expect(api.get).toHaveBeenCalledWith('/recurring-invoices?source_id=i1')
  })

  it('a reader sees the button off, with the reason', async () => {
    serve([])
    render(<RepeatPanel invoiceId="i1" canEdit={false} />)
    const button = (await screen.findByTestId('repeat')) as HTMLButtonElement
    expect(button.disabled).toBe(true)
    expect(screen.getByTestId('repeat-reason').textContent).toContain('invoice editing permission')
  })

  it('names the interval in words', () => {
    const say = (locale: 'en' | 'de', messages: Messages) => (key: Parameters<typeof translate>[2], params?: Parameters<typeof translate>[3]) =>
      translate(locale, messages, key, params)
    const english = say('en', en as Messages)
    expect(everyLabel(1, english)).toBe('Every month')
    expect(everyLabel(12, english)).toBe('Every 12 months (yearly)')
    expect(everyLabel(5, english)).toBe('Every 5 months')
    const german = say('de', de as Messages)
    expect(everyLabel(3, german)).toBe('Alle 3 Monate (vierteljährlich)')
    expect(everyLabel(5, german)).toBe('Alle 5 Monate')
  })
})
