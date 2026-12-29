import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, waitFor, fireEvent } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { SWRConfig } from 'swr'

const get = vi.fn()
const post = vi.fn()
const upload = vi.fn()
vi.mock('@/lib/api', () => ({
  api: {
    get: (...a: unknown[]) => get(...a),
    post: (...a: unknown[]) => post(...a),
    upload: (...a: unknown[]) => upload(...a),
    patch: vi.fn(),
    delete: vi.fn(),
  },
  setActiveCompanyId: vi.fn(),
  ApiError: class extends Error {
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/receipts',
  useRouter: () => ({ push: vi.fn() }),
}))

import { ReceiptCapture } from '../receipt-capture'
import { ReceiptsList } from '../receipts-list'
import { BookingPanel } from '../booking-panel'
import { ReceiptDetail } from '../receipt-detail'
import { ToastProvider } from '@/components/shared/toast'
import { toWireAmount, type Receipt } from '../receipts-api'
import { useCompanyStore } from '@/stores/company-store'

const PROJECTS = { projects: [{ id: 'p1', name: 'Spot Sommer' }], total: 1 }

function answer(path: string) {
  if (path.startsWith('/projects?')) return Promise.resolve(PROJECTS)
  if (path === '/receipts?limit=1') return Promise.resolve({ items: [], total: 0, currency: 'EUR', can_book: true })
  if (path === '/projects/p1/budgets') return Promise.resolve([{ id: 'b1', name: 'Estimate', is_active: true, is_closed: false, is_primary: true }])
  if (path === '/budgets/b1') return Promise.resolve({ sections: [{ id: 's1', name: 'Travel', code: 'T', position: 1 }], lines: [] })
  if (path === '/budgets/b1/ledger') return Promise.resolve({ commitments: [], actuals: [] })
  if (path.startsWith('/parties')) return Promise.resolve({ parties: [] })
  if (path === '/receipts/r1/vat?total=24.90')
    return Promise.resolve({ options: [{ rate: '20.0000', net: '20.75', vat: '4.15' }, { rate: '0', net: '24.90', vat: '0.00' }] })
  return Promise.reject(new Error(`unexpected ${path}`))
}

const wrap = (ui: React.ReactElement) => render(<SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>{ui}</SWRConfig>)

beforeEach(() => {
  vi.clearAllMocks()
  get.mockImplementation(answer)
  useCompanyStore.setState({ activeCompanyId: 'c1', loaded: true })
})

describe('toWireAmount', () => {
  it('reads both ways of writing a decimal', () => {
    expect(toWireAmount('1.234,50')).toBe('1234.50')
    expect(toWireAmount(' 24,9 ')).toBe('24.9')
    expect(toWireAmount('24.90')).toBe('24.90')
  })
})

describe('capturing a receipt', () => {
  it('says what is missing, then sends the photo with the typed amount and the chosen project', async () => {
    upload.mockResolvedValue({})
    const user = userEvent.setup()
    wrap(<ReceiptCapture />)
    await screen.findByRole('option', { name: 'Spot Sommer' })

    await user.click(screen.getByRole('button', { name: 'Save receipt' }))
    expect(screen.getByRole('alert')).toHaveTextContent('has no photo yet')

    const photo = new File(['x'], 'receipt.jpg', { type: 'image/jpeg' })
    fireEvent.change(screen.getByTestId('camera-input'), { target: { files: [photo] } })
    await user.click(screen.getByRole('button', { name: 'Save receipt' }))
    expect(screen.getByRole('alert')).toHaveTextContent('has no project')

    await user.selectOptions(screen.getByLabelText('Project'), 'p1')
    await user.click(screen.getByRole('button', { name: 'Save receipt' }))
    expect(screen.getByRole('alert')).toHaveTextContent('has no amount')
    expect(upload).not.toHaveBeenCalled()

    await user.type(screen.getByLabelText('Amount on the receipt'), '24,90')
    await user.click(screen.getByRole('button', { name: 'Save receipt' }))
    expect(screen.getByRole('alert')).toHaveTextContent('does not say who paid')
    expect(upload).not.toHaveBeenCalled()
    await user.selectOptions(screen.getByLabelText('Who paid'), 'own_pocket')
    await user.click(screen.getByRole('button', { name: 'Save receipt' }))
    await screen.findByRole('status')

    const [path, body] = upload.mock.calls[0] as [string, FormData]
    expect(path).toBe('/receipts')
    expect(body.get('amount')).toBe('24.90')
    expect(body.get('project_id')).toBe('p1')
    expect(body.get('paid_by')).toBe('own_pocket')
    expect((body.get('file') as File).name).toBe('receipt.jpg')
  })

  it('sends no project for "No project"', async () => {
    upload.mockResolvedValue({})
    const user = userEvent.setup()
    wrap(<ReceiptCapture />)
    fireEvent.change(screen.getByTestId('file-input'), { target: { files: [new File(['%PDF-'], 'a.pdf', { type: 'application/pdf' })] } })
    await user.selectOptions(screen.getByLabelText('Project'), 'none')
    await user.type(screen.getByLabelText('Amount on the receipt'), '5')
    await user.selectOptions(screen.getByLabelText('Who paid'), 'cash')
    await user.click(screen.getByRole('button', { name: 'Save receipt' }))
    await screen.findByRole('status')
    expect((upload.mock.calls[0][1] as FormData).has('project_id')).toBe(false)
  })
})

const RECEIPT = {
  id: 'r1', project_id: 'p1', project_name: 'Spot Sommer', amount: '24.90', currency: 'EUR', note: 'Fuel', paid_by: null,
  status: 'open', uploaded_at: '2026-06-02T10:00:00Z', uploaded_by_name: 'Sam', is_own: false, original_name: 'a.jpg',
  content_type: 'image/jpeg', size_bytes: 1, same_file_count: 1, can_change: true, can_delete: true,
} as Receipt

describe('booking a receipt', () => {
  it('never takes the total for the net amount by itself, and books what was typed', async () => {
    post.mockResolvedValue(RECEIPT)
    const user = userEvent.setup()
    wrap(<BookingPanel receipt={RECEIPT} onDone={vi.fn()} />)
    const line = await screen.findByLabelText('Cost line')
    await screen.findByRole('option', { name: /Travel/ })
    await user.selectOptions(line, 's1|')
    expect(screen.getByLabelText('Net amount (without VAT)')).toHaveValue('')

    await user.click(screen.getByRole('button', { name: 'Book the cost' }))
    expect(screen.getByRole('alert')).toHaveTextContent('no net amount')
    expect(post).not.toHaveBeenCalled()

    await user.type(screen.getByLabelText('Net amount (without VAT)'), '20,75')
    await user.click(screen.getByRole('button', { name: 'Book the cost' }))
    await waitFor(() => expect(post).toHaveBeenCalled())
    expect(post.mock.calls[0]).toEqual([
      '/receipts/r1/book',
      expect.objectContaining({ budget_id: 'b1', section_id: 's1', line_id: null, amount: '20.75', description: 'Fuel', paid_on: null }),
    ])
  })

  it("fills the net from the server's split for the picked VAT rate, and typing over it wins", async () => {
    post.mockResolvedValue(RECEIPT)
    const user = userEvent.setup()
    wrap(<BookingPanel receipt={RECEIPT} onDone={vi.fn()} />)
    await screen.findByRole('option', { name: /Travel/ })
    await user.selectOptions(screen.getByLabelText('Cost line'), 's1|')
    const net = screen.getByLabelText('Net amount (without VAT)')

    await screen.findByRole('option', { name: /20 %/ })
    await user.selectOptions(screen.getByLabelText('VAT rate'), '20.0000')
    expect(net).toHaveValue('20.75')

    await user.clear(net)
    await user.type(net, '21,00')
    expect(screen.getByLabelText('VAT rate')).toHaveValue('')
    await user.click(screen.getByRole('button', { name: 'Book the cost' }))
    await waitFor(() => expect(post).toHaveBeenCalled())
    expect(post.mock.calls[0][1]).toEqual(expect.objectContaining({ amount: '21.00' }))
  })
})

describe('paying somebody back', () => {
  it('offers the tick only for own money, and sends it', async () => {
    const own = { ...RECEIPT, paid_by: 'own_pocket', paid_back: false, can_mark_paid_back: true } as Receipt
    get.mockImplementation((path: string) => {
      if (path === '/receipts/r1') return Promise.resolve(own)
      if (path === '/receipts/r1/link') return Promise.resolve({ url: '/files/object/x', inline: true })
      return answer(path)
    })
    post.mockImplementation((path: string) =>
      path === '/receipts/r1/paid-back'
        ? Promise.resolve({ ...own, paid_back: true, paid_back_at: '2026-06-03T10:00:00Z', can_change: false, can_delete: false })
        : Promise.reject(new Error(`unexpected ${path}`)),
    )
    const user = userEvent.setup()
    wrap(
      <ToastProvider>
        <ReceiptDetail receiptId="r1" />
      </ToastProvider>,
    )
    await user.click(await screen.findByRole('checkbox', { name: 'Paid back to the person' }))
    expect(post).toHaveBeenCalledWith('/receipts/r1/paid-back', { paid_back: true })
    await screen.findByText(/Paid back on/)
    expect(screen.getByLabelText('Who paid')).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Delete receipt' })).not.toBeInTheDocument()
  })
})

describe('the list', () => {
  it('asks for unpaid own money, whatever its status, on "Still to pay back"', async () => {
    const asked: string[] = []
    get.mockImplementation((path: string) => {
      if (path.startsWith('/receipts?')) {
        asked.push(path)
        return Promise.resolve({ items: [], total: 0, currency: 'EUR', sees_all: true, can_book: true })
      }
      return answer(path)
    })
    const user = userEvent.setup()
    wrap(<ReceiptsList />)
    await user.click(screen.getByRole('button', { name: 'Still to pay back' }))
    await waitFor(() => expect(asked.at(-1)).toContain('unpaid=true'))
    expect(asked.at(-1)).not.toContain('status=')
  })
})
