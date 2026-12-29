import * as React from 'react'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '@/lib/api'
import { useOvertimeAttachments } from '../overtime-attach'

vi.mock('@/lib/api', () => ({ api: { get: vi.fn() } }))

const sendEmail = vi.fn()
const docApi = { sendEmail, emailDraft: vi.fn(), pdf: vi.fn(), viewPdf: vi.fn() }
const BODY = { to: ['a@b.example'], cc: [], subject: 's', body: 'b', copy_to_me: false, send_again: false, confirm_large: false }

function Window({ invoiceId }: { invoiceId: string | null }) {
  const { emailApi, extra } = useOvertimeAttachments(docApi, invoiceId)
  return (
    <div>
      {extra}
      <button type="button" onClick={() => void emailApi.sendEmail('i1', BODY)}>
        send
      </button>
    </div>
  )
}

describe('overtime sheets in the invoice send window', () => {
  beforeEach(() => vi.clearAllMocks())

  it('sends the ticked sheets, and nothing extra once unticked', async () => {
    vi.mocked(api.get).mockResolvedValue([{ id: 'sh1', title: 'Overtime – Hamburg' }] as never)
    render(<Window invoiceId="i1" />)
    const box = await screen.findByRole('checkbox', { name: /Overtime – Hamburg/ })
    expect(api.get).toHaveBeenCalledWith('/invoices/i1/overtime-sheets')
    fireEvent.click(screen.getByText('send'))
    await waitFor(() => expect(sendEmail).toHaveBeenLastCalledWith('i1', { ...BODY, overtime_sheet_ids: ['sh1'] }))
    fireEvent.click(box)
    fireEvent.click(screen.getByText('send'))
    await waitFor(() => expect(sendEmail).toHaveBeenLastCalledWith('i1', BODY))
  })

  it('asks for nothing until the window of an invoice is open', () => {
    render(<Window invoiceId={null} />)
    expect(api.get).not.toHaveBeenCalled()
    expect(screen.queryByTestId('overtime-attach')).toBeNull()
  })
})
