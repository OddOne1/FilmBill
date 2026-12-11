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

import { api } from '@/lib/api'
import { DeliverablesTab } from '../deliverables-tab'

/**
 * Deliverables and review rounds (D284) in the browser: what the screen SENDS
 * to the routes and what it DRAWS from the server's rows. The server owns the
 * rules (one round at a time, delivered is final); these tests pin the wiring
 * and that a dead control always says why.
 */

const ROUND_OPEN = { number: 1, sent_on: '2026-12-01', feedback_due: '2026-12-04', outcome: 'open', closed_on: null, note: 'v1 on Frame.io', feedback: null, waiting_late: true }
const FILM = {
  id: 'd1', project_id: 'p1', name: 'Main film 60 s', format: 'ProRes 422 HQ', due_date: '2026-12-20', status: 'planned',
  delivered_on: null, notes: null, is_active: true, late: false, rounds: [], created_at: '2026-11-01T08:00:00Z',
}

function serve(rows: unknown[] = [FILM]) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path.startsWith('/projects/p1/deliverables')) return { deliverables: rows } as never
    throw new Error(`unexpected GET ${path}`)
  })
  vi.mocked(api.post).mockResolvedValue({} as never)
  vi.mocked(api.patch).mockResolvedValue({} as never)
}

beforeEach(() => {
  vi.clearAllMocks()
})

describe('the Deliverables tab', () => {
  it('lists each deliverable with its status, due date and late mark', async () => {
    serve([{ ...FILM, late: true, due_date: '2026-11-30' }, { ...FILM, id: 'd2', name: 'Stills', status: 'approved', format: null, due_date: null }])
    render(<DeliverablesTab projectId="p1" canEdit />)
    const cards = await screen.findAllByTestId('deliverable')
    expect(within(cards[0]).getByTestId('deliverable-name').textContent).toBe('Main film 60 s')
    expect(within(cards[0]).getByTestId('deliverable-status').textContent).toBe('Planned')
    expect(within(cards[0]).getByTestId('deliverable-late')).toBeTruthy()
    expect(cards[0].textContent).toContain('Due 30.11.2026')
    expect(within(cards[1]).getByTestId('deliverable-status').textContent).toBe('Approved')
    expect(within(cards[1]).queryByTestId('deliverable-late')).toBeNull()
  })

  it('says when nothing is owed yet', async () => {
    serve([])
    render(<DeliverablesTab projectId="p1" canEdit />)
    expect((await screen.findByTestId('deliverables-empty')).textContent).toContain('No deliverables yet')
  })

  it('adds a deliverable: the name is required, and the request carries what was typed', async () => {
    serve([])
    render(<DeliverablesTab projectId="p1" canEdit />)
    fireEvent.click(await screen.findByTestId('add-deliverable'))
    const save = screen.getByRole('button', { name: 'Save' }) as HTMLButtonElement
    expect(save.disabled).toBe(true)
    expect(screen.getByText('Give the deliverable a name.')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: ' Teaser ' } })
    fireEvent.change(screen.getByLabelText('Format'), { target: { value: 'H.264' } })
    fireEvent.change(screen.getByLabelText('Due on'), { target: { value: '2026-12-24' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(api.post).toHaveBeenCalledWith('/projects/p1/deliverables', { name: 'Teaser', format: 'H.264', due_date: '2026-12-24', notes: null })
  })

  it('sends a round for review with the day and the date feedback is wanted by', async () => {
    serve()
    render(<DeliverablesTab projectId="p1" canEdit />)
    fireEvent.click(await screen.findByTestId('deliverable-send'))
    fireEvent.change(screen.getByLabelText('Sent on'), { target: { value: '2026-12-01' } })
    fireEvent.change(screen.getByLabelText('Feedback wanted by'), { target: { value: '2026-12-04' } })
    fireEvent.change(screen.getByLabelText('What was sent'), { target: { value: 'v1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save round' }))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(api.post).toHaveBeenCalledWith('/deliverables/d1/rounds', { sent_on: '2026-12-01', feedback_due: '2026-12-04', note: 'v1' })
  })

  it('shows an open round as overdue and writes down the answer against that round', async () => {
    serve([{ ...FILM, status: 'in_review', rounds: [ROUND_OPEN] }])
    render(<DeliverablesTab projectId="p1" canEdit />)
    const round = await screen.findByTestId('round')
    expect(round.textContent).toContain('Round 1')
    expect(round.textContent).toContain('Waiting for feedback')
    expect(within(round).getByTestId('round-late')).toBeTruthy()
    fireEvent.click(screen.getByTestId('deliverable-close'))
    fireEvent.change(screen.getByLabelText('Answer'), { target: { value: 'approved' } })
    fireEvent.change(screen.getByLabelText('Answered on'), { target: { value: '2026-12-05' } })
    fireEvent.change(screen.getByLabelText('Feedback'), { target: { value: 'Love it' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save answer' }))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(api.post).toHaveBeenCalledWith('/deliverables/d1/rounds/1/close', { outcome: 'approved', closed_on: '2026-12-05', feedback: 'Love it' })
  })

  it('will not send a second round or deliver while a round waits, and says why on screen', async () => {
    serve([{ ...FILM, status: 'in_review', rounds: [ROUND_OPEN] }])
    render(<DeliverablesTab projectId="p1" canEdit />)
    const send = (await screen.findByTestId('deliverable-send')) as HTMLButtonElement
    const deliver = screen.getByTestId('deliverable-deliver') as HTMLButtonElement
    expect(send.disabled).toBe(true)
    expect(deliver.disabled).toBe(true)
    expect(screen.getByTestId('deliverable-reason').textContent).toContain('A round is waiting')
    expect(send.title).toContain('A round is waiting')
  })

  it('marks a deliverable as delivered with the day', async () => {
    serve([{ ...FILM, status: 'approved' }])
    render(<DeliverablesTab projectId="p1" canEdit />)
    fireEvent.click(await screen.findByTestId('deliverable-deliver'))
    fireEvent.change(screen.getByLabelText('Delivered on'), { target: { value: '2026-12-18' } })
    fireEvent.click(screen.getByRole('button', { name: 'Mark as delivered' }))
    await waitFor(() => expect(api.post).toHaveBeenCalled())
    expect(api.post).toHaveBeenCalledWith('/deliverables/d1/delivered', { delivered_on: '2026-12-18' })
  })

  it('shows a delivered deliverable as final: nothing more can be sent, with the reason', async () => {
    serve([{ ...FILM, status: 'delivered', delivered_on: '2026-12-18' }])
    render(<DeliverablesTab projectId="p1" canEdit />)
    const send = (await screen.findByTestId('deliverable-send')) as HTMLButtonElement
    expect(send.disabled).toBe(true)
    expect(send.title).toContain('final')
  })

  it('archives through Edit and asks for archived ones only when ticked', async () => {
    serve()
    render(<DeliverablesTab projectId="p1" canEdit />)
    fireEvent.click(await screen.findByTestId('deliverable-edit'))
    fireEvent.click(screen.getByLabelText('Active'))
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(api.patch).toHaveBeenCalled())
    expect(api.patch).toHaveBeenCalledWith('/deliverables/d1', { name: 'Main film 60 s', format: 'ProRes 422 HQ', due_date: '2026-12-20', notes: null, is_active: false })
    expect(vi.mocked(api.get).mock.calls.every(([p]) => !String(p).includes('include_archived'))).toBe(true)
    fireEvent.click(screen.getByLabelText('Show archived'))
    await waitFor(() => expect(vi.mocked(api.get).mock.calls.some(([p]) => String(p).includes('include_archived=true'))).toBe(true))
  })

  it('shows a reader the list but every change control dead, with the reason', async () => {
    serve([{ ...FILM, status: 'approved' }])
    render(<DeliverablesTab projectId="p1" canEdit={false} />)
    expect(((await screen.findByTestId('add-deliverable')) as HTMLButtonElement).disabled).toBe(true)
    for (const id of ['deliverable-edit', 'deliverable-send', 'deliverable-deliver']) {
      expect((screen.getByTestId(id) as HTMLButtonElement).disabled).toBe(true)
    }
    expect(screen.getByTestId('deliverables-reason').textContent).toContain('Only people who edit projects')
  })
})
