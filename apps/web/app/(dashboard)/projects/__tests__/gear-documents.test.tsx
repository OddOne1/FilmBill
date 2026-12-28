import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), post: vi.fn(), download: vi.fn(), postForBlob: vi.fn() },
  setActiveCompanyId: vi.fn(),
  ApiError: class ApiError extends Error {
    status: number
    detail: string
    constructor(status: number, detail: string) {
      super(detail)
      this.status = status
      this.detail = detail
    }
  },
}))
vi.mock('@/lib/save-file', () => ({ saveBlob: vi.fn() }))

import { api } from '@/lib/api'
import { GearDocuments } from '../[id]/gear-documents'

/**
 * DD6 — the equipment list and delivery notes on the Gear tab. The list comes
 * from the API; the person may change it before the note is made, and a
 * button that cannot be pressed says why.
 */

const strips = [{ block_id: 'b1', strip_name: 'Shoot', start_date: '2026-07-06', end_date: '2026-07-08' }]

const draft = {
  language: 'de',
  party_id: 'orf',
  party_name: 'ORF Enterprise',
  lines: [{ name: 'Alexa 35', quantity: '2', unit: 'Stk.', category: 'Camera' }],
  texts: [
    { kind: 'intro', id: null, name: null, body: 'Guten Tag', is_main: true },
    { kind: 'closing', id: null, name: null, body: 'Bitte unterschreiben', is_main: true },
  ],
}

let notes: unknown[] = []

beforeEach(() => {
  vi.clearAllMocks()
  notes = []
  vi.mocked(api.get).mockImplementation((async (path: string) => {
    if (path.includes('delivery-note-draft')) return draft
    if (path.startsWith('/parties')) return { parties: [{ id: 'orf', name: 'ORF Enterprise' }] }
    return { delivery_notes: notes }
  }) as never)
  vi.mocked(api.post).mockResolvedValue({} as never)
  vi.mocked(api.download).mockResolvedValue(new Blob() as never)
  vi.mocked(api.postForBlob).mockResolvedValue(new Blob() as never)
})

const show = (canEdit = true) => render(<GearDocuments projectId="p1" strips={strips} canEdit={canEdit} canPickParty />)

describe('gear documents', () => {
  it('asks for the equipment list of the chosen strip', async () => {
    show()
    fireEvent.change(screen.getByRole('combobox', { name: 'Which gear' }), { target: { value: 'b1' } })
    fireEvent.click(screen.getByTestId('dn-equipment-list'))
    await waitFor(() => expect(api.download).toHaveBeenCalledWith('/projects/p1/equipment-list?block_id=b1'))
  })

  it('says why nothing can be made while a date range lacks a day', async () => {
    show()
    fireEvent.change(screen.getByRole('combobox', { name: 'Which gear' }), { target: { value: 'range' } })
    expect(screen.getByTestId('dn-equipment-list')).toBeDisabled()
    expect(screen.getByTestId('dn-new')).toBeDisabled()
    expect(screen.getByText('Choose the first and the last day.')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('From'), { target: { value: '2026-07-06' } })
    fireEvent.change(screen.getByLabelText('To'), { target: { value: '2026-07-07' } })
    expect(screen.getByTestId('dn-equipment-list')).not.toBeDisabled()
  })

  it('makes a delivery note from the changed list, after asking', async () => {
    show()
    fireEvent.click(screen.getByTestId('dn-new'))
    const form = await screen.findByTestId('dn-form')
    const line = within(form).getByTestId('dn-form-line')
    fireEvent.change(within(line).getByLabelText('Quantity'), { target: { value: '1,5' } })
    fireEvent.change(within(line).getByLabelText('Note'), { target: { value: 'with PL mount' } })
    fireEvent.click(within(form).getByTestId('dn-make'))
    expect(api.post).not.toHaveBeenCalled()
    const dialog = await screen.findByRole('dialog')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Make delivery note' }))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    const [path, body] = vi.mocked(api.post).mock.calls[0] as [string, Record<string, unknown>]
    expect(path).toBe('/projects/p1/delivery-notes')
    expect(body).toMatchObject({
      party_id: 'orf',
      language: 'de',
      intro_text: null,
      closing_text: null,
      lines: [{ name: 'Alexa 35', quantity: '1.5', unit: 'Stk.', note: 'with PL mount', category: 'Camera' }],
    })
  })

  it('names what is missing instead of only greying the button', async () => {
    show()
    fireEvent.click(screen.getByTestId('dn-new'))
    const form = await screen.findByTestId('dn-form')
    fireEvent.click(within(form).getByRole('button', { name: 'Remove line 1' }))
    expect(within(form).getByTestId('dn-make')).toBeDisabled()
    expect(within(form).getByTestId('dn-missing').textContent).toContain('at least one line')
  })

  it('cancels a note only with a reason, and offers no changes to someone who cannot edit', async () => {
    notes = [{ id: 'n1', number: 'LS-2026-0001', status: 'issued', document_date: '2026-07-06', party_id: 'orf', party_name: 'ORF Enterprise', lines: 2, cancel_reason: null }]
    const view = show()
    const row = await screen.findByTestId('dn-row')
    fireEvent.click(within(row).getByTestId('dn-cancel'))
    const form = screen.getByTestId('dn-cancel-form')
    expect(within(form).getByRole('button', { name: 'Cancel this delivery note' })).toBeDisabled()
    fireEvent.change(within(form).getByLabelText('Why is it cancelled?'), { target: { value: 'Wrong camera' } })
    fireEvent.click(within(form).getByRole('button', { name: 'Cancel this delivery note' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/delivery-notes/n1/cancel', { reason: 'Wrong camera' }))
    view.unmount()

    show(false)
    await screen.findByTestId('dn-row')
    expect(screen.queryByTestId('dn-new')).toBeNull()
    expect(screen.queryByTestId('dn-cancel')).toBeNull()
  })
})
