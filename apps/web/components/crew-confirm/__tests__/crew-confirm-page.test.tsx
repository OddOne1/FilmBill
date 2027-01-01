/**
 * The crew confirm page, driven the way a phone user drives it.
 *
 * `fetch` is the only thing replaced: it stands for the API, whose side of the
 * contract is tested against the real database in apps/api/tests/test_crew_links.py.
 * Everything the person sees and presses on this page is real.
 */
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import { CrewConfirmPage, dayLabel, shortTime } from '../crew-confirm-page'

type Page = Record<string, unknown>

const ASK: Page = {
  state: 'ask',
  language: 'en',
  person_name: 'Anna Berger',
  company_name: 'Acme Film',
  company_phone: '+43 1 234 567',
  contact_name: 'Max Producer',
  project_name: 'Summer Spot',
  strip_name: 'Shoot week',
  role_name: 'Gaffer',
  location: 'Studio 3, Vienna',
  map_url: 'https://osm.org/search?query=Studio%203',
  google_map_url: 'https://maps.google.com/?q=Studio%203',
  days: [
    { date: '2026-12-21', call_time: '07:30:00', wrap_time: '18:00:00', location: 'Studio 3, Vienna', day_type: 'shoot' },
    { date: '2026-12-22', call_time: null, wrap_time: null, location: null, day_type: 'shoot' },
  ],
  terms_hash: 'hash-1',
  changed: false,
  answered_at: null,
  reason: null,
  change_requested: false,
  updates_on: false,
}

const calls: { url: string; method: string; body: unknown }[] = []
let responder: (url: string, method: string, body: unknown) => { status: number; json: unknown }

beforeEach(() => {
  calls.length = 0
  responder = () => ({ status: 200, json: ASK })
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const body = init.body ? JSON.parse(String(init.body)) : undefined
      calls.push({ url, method: init.method ?? 'GET', body })
      const { status, json } = responder(url, init.method ?? 'GET', body)
      return { ok: status < 400, status, statusText: 'x', json: async () => json } as Response
    }),
  )
})

afterEach(() => vi.unstubAllGlobals())

describe('asking', () => {
  it('shows the job and, above the Yes button, what yes does', async () => {
    render(<CrewConfirmPage token="tok" />)
    expect(await screen.findByText('Summer Spot')).toBeInTheDocument()
    expect(screen.getByText('Gaffer')).toBeInTheDocument()
    expect(screen.getByText(/it does not book you yet/i)).toBeInTheDocument()
    expect(screen.getByText('Call 07:30 · Wrap 18:00')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'OpenStreetMap' })).toHaveAttribute('href', ASK.map_url)
    expect(screen.getByRole('link', { name: 'Google Maps' })).toHaveAttribute('href', ASK.google_map_url)
  })

  it('never sends anything just by opening the page', async () => {
    render(<CrewConfirmPage token="tok" />)
    await screen.findByText('Summer Spot')
    expect(calls.map((c) => c.method)).toEqual(['GET'])
  })

  it('sends a yes bound to the terms they saw', async () => {
    const user = userEvent.setup()
    render(<CrewConfirmPage token="tok" />)
    await user.click(await screen.findByRole('button', { name: /yes, i am available/i }))
    const post = calls.find((c) => c.method === 'POST')
    expect(post?.url).toContain('/confirm/tok/answer')
    expect(post?.body).toEqual({ answer: 'yes', terms_hash: 'hash-1' })
  })

  it('takes a reason on no and sends it', async () => {
    const user = userEvent.setup()
    render(<CrewConfirmPage token="tok" />)
    await user.click(await screen.findByRole('button', { name: /no, i cannot/i }))
    await user.type(screen.getByLabelText(/why not/i), 'On another set')
    await user.click(screen.getByRole('button', { name: /send my answer/i }))
    const post = calls.find((c) => c.method === 'POST')
    expect(post?.body).toEqual({ answer: 'no', terms_hash: 'hash-1', reason: 'On another set' })
  })

  it('after a yes says they are NOT booked yet, and offers nothing that belongs to a booking', async () => {
    const user = userEvent.setup()
    render(<CrewConfirmPage token="tok" />)
    responder = (_u, method) =>
      method === 'POST'
        ? { status: 200, json: { ...ASK, state: 'available', answered_at: '2026-12-20T10:00:00Z', updates_on: true } }
        : { status: 200, json: ASK }
    await user.click(await screen.findByRole('button', { name: /yes, i am available/i }))
    expect(await screen.findByText('You said you are available')).toBeInTheDocument()
    expect(screen.getByText(/you are not booked yet\. acme film has been told/i)).toBeInTheDocument()
    expect(screen.queryByText('You are booked')).not.toBeInTheDocument()
    // The job stays readable, and they can still tell the producer something changed.
    expect(screen.getByText('Summer Spot')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /i need to change my answer/i })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /add to my calendar/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /emails about this job/i })).not.toBeInTheDocument()
    expect(screen.queryByText(/no call sheet yet/i)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /yes, i am available/i })).not.toBeInTheDocument()
  })

  it('once booked, says so, with the calendar file and the stop button', async () => {
    responder = () => ({ status: 200, json: { ...ASK, state: 'yes', answered_at: '2026-12-20T10:00:00Z', updates_on: true } })
    render(<CrewConfirmPage token="tok" />)
    expect(await screen.findByText('You are booked')).toBeInTheDocument()
    expect(screen.getByText('Acme Film has booked you for this job.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /add to my calendar/i })).toHaveAttribute(
      'href',
      expect.stringContaining('/confirm/tok/job.ics'),
    )
    expect(screen.getByRole('button', { name: /stop emails about this job/i })).toBeInTheDocument()
  })

  it('warns, reloads and asks again when the job changed under the person', async () => {
    const user = userEvent.setup()
    render(<CrewConfirmPage token="tok" />)
    await screen.findByText('Summer Spot')
    responder = (_u, method) =>
      method === 'POST'
        ? { status: 409, json: { detail: 'changed' } }
        : { status: 200, json: { ...ASK, terms_hash: 'hash-2' } }
    await user.click(screen.getByRole('button', { name: /yes, i am available/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/changed while you were looking/i)
    // The next press carries the new terms, not the stale ones.
    responder = () => ({ status: 200, json: { ...ASK, terms_hash: 'hash-2', state: 'available' } })
    await user.click(screen.getByRole('button', { name: /yes, i am available/i }))
    const posts = calls.filter((c) => c.method === 'POST')
    expect(posts[posts.length - 1].body).toEqual({ answer: 'yes', terms_hash: 'hash-2' })
  })

  it('shows the changed banner when the producer changed the job after asking', async () => {
    responder = () => ({ status: 200, json: { ...ASK, changed: true } })
    render(<CrewConfirmPage token="tok" />)
    expect(await screen.findByRole('alert')).toHaveTextContent(/changed since we first asked/i)
  })
})

describe('after the answer', () => {
  it('tells the producer a change is needed, instead of changing the answer', async () => {
    const user = userEvent.setup()
    responder = () => ({ status: 200, json: { ...ASK, state: 'yes', answered_at: '2026-12-20T10:00:00Z' } })
    render(<CrewConfirmPage token="tok" />)
    await user.click(await screen.findByRole('button', { name: /i need to change my answer/i }))
    await user.type(screen.getByLabelText(/what changed/i), 'I am ill')
    await user.click(screen.getByRole('button', { name: /tell my producer/i }))
    const post = calls.find((c) => c.method === 'POST')
    expect(post?.url).toContain('/change-request')
    expect(post?.body).toEqual({ note: 'I am ill' })
  })

  it('turns the emails off and back on', async () => {
    const user = userEvent.setup()
    responder = (_u, method) => ({
      status: 200,
      json: { ...ASK, state: 'yes', answered_at: '2026-12-20T10:00:00Z', updates_on: method === 'GET' },
    })
    render(<CrewConfirmPage token="tok" />)
    await user.click(await screen.findByRole('button', { name: /stop emails about this job/i }))
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ on: false })
    expect(await screen.findByRole('button', { name: /send me emails about this job again/i })).toBeInTheDocument()
  })
})

describe('the call sheet after a yes', () => {
  const SHEET = {
    sheet_id: 'sheet-1',
    name: 'Shoot call sheet',
    revision: 2,
    released_at: '2026-12-19T09:00:00Z',
    approved_at: '2026-12-19T10:00:00Z',
    acknowledged: false,
  }
  const yes = (extra: Page = {}) => ({ ...ASK, state: 'yes', answered_at: '2026-12-20T10:00:00Z', updates_on: true, ...extra })

  it('says there is none yet, and promises an email, before a sheet is approved', async () => {
    responder = () => ({ status: 200, json: yes({ call_sheets: [] }) })
    render(<CrewConfirmPage token="tok" />)
    expect(await screen.findByText(/no call sheet yet/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Got it' })).not.toBeInTheDocument()
  })

  it('offers the PDF of the approved revision, and Got it sends exactly that revision', async () => {
    const user = userEvent.setup()
    responder = (_u, method) => ({
      status: 200,
      json: yes({ call_sheets: [method === 'POST' ? { ...SHEET, acknowledged: true } : SHEET] }),
    })
    render(<CrewConfirmPage token="tok" />)
    expect(await screen.findByText('Shoot call sheet')).toBeInTheDocument()
    expect(screen.getByText(/Revision 2/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /open the pdf/i })).toHaveAttribute(
      'href',
      expect.stringContaining('/confirm/tok/call-sheets/sheet-1/2.pdf'),
    )
    await user.click(screen.getByRole('button', { name: 'Got it' }))
    const post = calls.find((c) => c.method === 'POST')
    expect(post?.url).toContain('/confirm/tok/call-sheets/sheet-1/2/got-it')
    expect(await screen.findByText(/you told us you have read it/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Got it' })).not.toBeInTheDocument()
  })

  it('shows no call sheet section to somebody who has not said yes', async () => {
    responder = () => ({ status: 200, json: { ...ASK, call_sheets: [SHEET] } })
    render(<CrewConfirmPage token="tok" />)
    await screen.findByText('Summer Spot')
    expect(screen.queryByText('Shoot call sheet')).not.toBeInTheDocument()
  })
})

describe('the other states', () => {
  it.each([
    ['cancelled', /you are not booked for this job/i],
    ['expired', /this link has expired/i],
  ])('says so plainly when the link is %s, and offers no buttons to answer', async (state, title) => {
    responder = () => ({ status: 200, json: { ...ASK, state, days: [], terms_hash: null } })
    render(<CrewConfirmPage token="tok" />)
    expect(await screen.findByText(title)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /yes, i am available/i })).not.toBeInTheDocument()
  })

  it('says the link does not work on a 404, with no retry button', async () => {
    responder = () => ({ status: 404, json: { detail: 'Not found' } })
    render(<CrewConfirmPage token="nope" />)
    expect(await screen.findByText(/this link does not work/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /try again/i })).not.toBeInTheDocument()
  })

  it('offers to try again when the page could not be loaded', async () => {
    const user = userEvent.setup()
    responder = () => ({ status: 500, json: {} })
    render(<CrewConfirmPage token="tok" />)
    await user.click(await screen.findByRole('button', { name: /try again/i }))
    expect(calls.length).toBe(2)
  })
})

describe('language', () => {
  it('follows the language the producer chose for the person, and the toggle switches it', async () => {
    const user = userEvent.setup()
    responder = (url) => ({ status: 200, json: { ...ASK, language: url.includes('lang=en') ? 'en' : 'de' } })
    render(<CrewConfirmPage token="tok" />)
    expect(await screen.findByText(/Ja, ich habe Zeit/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /english/i }))
    expect(await screen.findByText(/Yes, I am available/)).toBeInTheDocument()
    await waitFor(() => expect(calls[calls.length - 1].url).toContain('lang=en'))
  })
})

describe('dates and times', () => {
  it('reads a date as a calendar day, never shifted by the time zone', () => {
    expect(dayLabel('2026-12-21', 'en')).toMatch(/21/)
    expect(dayLabel('2026-12-21', 'en')).toMatch(/Mon/)
    expect(dayLabel('2026-12-21', 'de')).toMatch(/Mo/)
  })
  it('cuts seconds off times', () => {
    expect(shortTime('07:30:00')).toBe('07:30')
    expect(shortTime(null)).toBeNull()
  })
})
