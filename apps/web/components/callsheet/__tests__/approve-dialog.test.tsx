/**
 * The Approve window (CL1 slice 4), driven the way a person drives it and
 * judged by what it SENDS and what it tells the producer before they press
 * Approve. The API's answers are shaped like the real ones; the real
 * `callSheetApi` and `ActionDialog` run (rule 17b).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'

const holder = vi.hoisted(() => ({ api: null as unknown as Record<string, (...args: unknown[]) => unknown> }))
vi.mock('@/lib/api', () => ({
  api: new Proxy({}, { get: (_t, key: string) => (...args: unknown[]) => holder.api[key](...args) }),
  setActiveCompanyId: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))

import { ApproveDialog, localToIso } from '../approve-dialog'
import { chipParts } from '@/components/crew-links/crew-link-chip'
import type { CrewLinkChip } from '@/types'

const person = (id: string, name: string, extra: Record<string, unknown> = {}) => ({
  assignment_id: id,
  party_id: `p-${id}`,
  name,
  role_name: 'Gaffer',
  address: `${name.toLowerCase()}@example.org`,
  reason: null,
  ...extra,
})

const PREVIEW = {
  to: [person('a1', 'Anna')],
  no_email: [person('a2', 'Bruno', { address: null })],
  no_updates: [person('a3', 'Clara', { reason: 'updates_off' })],
  changes: ['Call time moved to 07:30'],
  grace_minutes: 10,
  language: 'en',
  subject: 'Call sheet revision 2: Spring shoot',
  body: 'Hi {first}, the call sheet changed.',
  attachment_name: 'call-sheet-r2.pdf',
  attachment_bytes: 1234,
  approval: null,
}

let posts: { path: string; body: unknown }[]
const onApproved = vi.fn()
const onOpenChange = vi.fn()

beforeEach(() => {
  posts = []
  onApproved.mockReset()
  onOpenChange.mockReset()
  holder.api = {
    get: vi.fn(async (..._args: unknown[]) => structuredClone(PREVIEW)),
    post: vi.fn(async (...args: unknown[]) => {
      const [path, body] = args as [string, unknown]
      posts.push({ path, body })
      return {}
    }),
  }
})
afterEach(() => vi.restoreAllMocks())

async function open() {
  render(<ApproveDialog open onOpenChange={onOpenChange} sheetId="s1" number={2} onApproved={onApproved} />)
  // Ready = the fetched person on screen, not the dialog chrome.
  await waitFor(() => expect(screen.getByTestId('approve-to').textContent).toContain('Anna'))
}

const confirm = () => screen.getByRole('button', { name: /^Approve/ }) as HTMLButtonElement

describe('Approve window', () => {
  it('says who gets it, who has no address and who has emails switched off — before anything is sent', async () => {
    await open()
    expect(screen.getByTestId('approve-no-email').textContent).toContain('Bruno')
    expect(screen.getByTestId('approve-no-updates').textContent).toContain('Clara')
    expect(screen.getByTestId('approve-no-updates').textContent).toMatch(/switched off|off/i)
    expect(screen.getByText('Call time moved to 07:30')).toBeTruthy()
    expect(posts).toEqual([])
  })

  it('sends now with the wording as edited and asks for nothing else', async () => {
    await open()
    fireEvent.change(screen.getByLabelText('Subject'), { target: { value: 'New call time' } })
    fireEvent.click(confirm())
    await waitFor(() => expect(posts).toHaveLength(1))
    expect(posts[0].path).toBe('/call-sheets/s1/revisions/2/approve')
    expect(posts[0].body).toMatchObject({ send: 'now', subject: 'New call time', body: PREVIEW.body })
    await waitFor(() => expect(onApproved).toHaveBeenCalled())
  })

  it('Approve only sends no wording, so nobody can be mailed by mistake', async () => {
    await open()
    fireEvent.click(screen.getByLabelText(/approve only|without sending|no email/i))
    expect(screen.queryByLabelText('Subject')).toBeNull()
    fireEvent.click(confirm())
    await waitFor(() => expect(posts).toHaveLength(1))
    expect(posts[0].body).toMatchObject({ send: 'none', subject: '', body: '' })
  })

  it('a chosen time is sent as a moment with its zone, and no time disables Approve and says why', async () => {
    await open()
    const at = screen.getAllByRole('radio')[1]
    fireEvent.click(at)
    expect(confirm().disabled).toBe(true)
    expect(screen.getByRole('dialog').textContent).toMatch(/time/i) // rule 17c: the reason is on screen
    fireEvent.change(screen.getByLabelText('Date to send it'), { target: { value: '2026-07-13' } })
    expect(confirm().disabled).toBe(true) // a day alone is not a moment
    const time = screen.getByLabelText('Time to send it')
    fireEvent.change(time, { target: { value: '1800' } })
    expect(time).toHaveValue('18:00')
    expect(confirm().disabled).toBe(false)
    fireEvent.click(confirm())
    await waitFor(() => expect(posts).toHaveLength(1))
    const body = posts[0].body as { send: string; send_at: string }
    expect(body.send).toBe('at')
    expect(body.send_at).toBe(new Date('2026-07-13T18:00').toISOString())
    expect(body.send_at.endsWith('Z')).toBe(true)
  })

  it('an empty subject disables Approve and the reason is shown', async () => {
    await open()
    fireEvent.change(screen.getByLabelText('Subject'), { target: { value: '  ' } })
    expect(confirm().disabled).toBe(true)
    expect(within(screen.getByRole('dialog')).getByText('Write a subject.')).toBeTruthy()
  })

  it('a failed approval stays open and shows the error', async () => {
    holder.api.post = vi.fn(async () => {
      throw new Error('boom')
    })
    await open()
    fireEvent.click(confirm())
    await waitFor(() => expect(screen.getByRole('dialog').textContent).toMatch(/boom|could not/i))
    expect(onApproved).not.toHaveBeenCalled()
  })

  it('localToIso refuses an empty or broken value', () => {
    expect(localToIso('')).toBeNull()
    expect(localToIso('not a date')).toBeNull()
  })
})

const chip = (extra: Partial<CrewLinkChip>): CrewLinkChip =>
  ({
    assignment_id: 'a1', status: 'booked', has_link: true, answer: 'yes', answered_at: '2026-07-01T10:00:00Z', asked_at: '2026-07-01T09:00:00Z',
    asked_via: 'email', changed: false, change_requested: false, expired: false, updates_on: true, reason: null,
    call_sheet_revision: null, call_sheet_acknowledged: false, ...extra,
  }) as CrewLinkChip

describe('the producer chip knows who pressed Got it', () => {
  const t = ((key: string, p?: Record<string, unknown>) => `${key}:${JSON.stringify(p ?? {})}`) as never
  it('shows Got it for a revision that was acknowledged', () => {
    const parts = chipParts(chip({ call_sheet_revision: 2, call_sheet_acknowledged: true }), t, 'en')
    expect(parts.some((p) => p.text.startsWith('cl.chip.gotIt:') && p.text.includes('"n":2') && p.tone === 'good')).toBe(true)
  })
  it('shows who has not pressed it yet', () => {
    const parts = chipParts(chip({ call_sheet_revision: 2, call_sheet_acknowledged: false }), t, 'en')
    expect(parts.some((p) => p.text.startsWith('cl.chip.notGotIt:'))).toBe(true)
  })
  it('does not hold a person who said no to a Got it they could never press', () => {
    const parts = chipParts(chip({ status: 'declined', answer: 'no', call_sheet_revision: 2 }), t, 'en')
    expect(parts.some((p) => p.text.includes('otIt'))).toBe(false)
  })
  it('says nothing about call sheets before any was mailed', () => {
    expect(chipParts(chip({}), t, 'en').some((p) => p.text.includes('otIt'))).toBe(false)
  })
})
