/**
 * The producer's side of crew confirm links (CL1): chips, the Ask window,
 * Copy link, a new link, and "Ask everyone who is scheduled".
 *
 * `@/lib/api` stands for the API, whose side (the link rules, the mail, the
 * company walls) is tested against the real database in
 * apps/api/tests/test_crew_links.py. What is real here is what the producer
 * sees and presses, and what the page SENDS: the recipients, the text with the
 * link in it, and which people were ticked.
 */
import * as React from 'react'
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn() },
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

import { api, ApiError } from '@/lib/api'
import { CrewLinkBar } from '../crew-link-controls'
import { AskEveryone } from '../ask-everyone'
import { chipParts } from '../crew-link-chip'
import { copyText } from '../copy-text'
import { outcomeFor } from '../outcome'
import type { AskCompose, CrewAssignment, CrewLinkChip } from '@/types'

const t = ((key: string, params?: Record<string, string | number>) =>
  params ? `${key}|${Object.entries(params).map(([k, v]) => `${k}=${v}`).join(',')}` : key) as never

const URL_ = 'https://filmbill.example/c/secret-token'

function assignment(overrides: Partial<CrewAssignment> = {}): CrewAssignment {
  return {
    id: 'a1', project_id: 'p1', block_id: 'b1', party_id: 'anna', party_name: 'Anna Huber', is_team_member: false,
    role_item_id: null, role_name: 'DoP', status: 'scheduled', rates_visible: false, day_rate: null, status_note: null,
    booked_on: null, booked_by_name: null, days: [], clashes: [], hotel_visible: false, hotel_stays: [], created_at: '2026-12-01T10:00:00Z',
    ...overrides,
  } as CrewAssignment
}

function chip(overrides: Partial<CrewLinkChip> = {}): CrewLinkChip {
  return {
    assignment_id: 'a1', party_id: 'anna', status: 'scheduled', has_link: false, asked_at: null, asked_via: null, answer: null,
    answered_at: null, reason: null, change_requested: false, updates_on: false, expired: false, changed: false,
    call_sheet_revision: null, call_sheet_acknowledged: false, told: null, told_at: null,
    ...overrides,
  }
}

function compose(overrides: Partial<AskCompose> = {}): AskCompose {
  return {
    to: ['anna@example.com'],
    suggestions: [{ address: 'anna@example.com', label: 'Anna Huber' }],
    subject: 'Can you work on Summer Spot?',
    body: `Hello Anna,\n\nPlease answer here: ${URL_}\n\nThanks`,
    link: URL_,
    language: 'en',
    warnings: [],
    ...overrides,
  }
}

const posts = () => vi.mocked(api.post).mock.calls

beforeEach(() => {
  vi.mocked(api.post).mockReset()
  vi.mocked(api.post).mockImplementation(async (path: string) => {
    if (path.includes('/ask/compose')) return compose()
    if (path.endsWith('/link')) return { url: URL_, expires_at: '2027-01-01T00:00:00Z', message: `Hi Anna, answer here: ${URL_}` }
    return undefined
  })
})
afterEach(() => vi.unstubAllGlobals())

describe('chips', () => {
  it('says not asked for a person with no link', () => {
    expect(chipParts(null, t, 'en').map((p) => p.text)).toEqual(['cl.chip.notAsked'])
    expect(chipParts(chip(), t, 'en')[0].text).toBe('cl.chip.notAsked')
  })

  it('shows how they were asked, by mail or by a copied link', () => {
    const mailed = chipParts(chip({ has_link: true, asked_at: '2026-12-19T10:00:00Z', asked_via: 'email' }), t, 'en')[0]
    const copied = chipParts(chip({ has_link: true, asked_at: '2026-12-19T10:00:00Z', asked_via: 'copied' }), t, 'en')[0]
    expect(mailed.text).toContain('cl.chip.askedEmail')
    expect(copied.text).toContain('cl.chip.askedCopied')
  })

  it('puts a yes in green and says Not booked yet until the person is booked', () => {
    const said = chip({ has_link: true, answer: 'yes', answered_at: '2026-12-19T10:00:00Z', updates_on: true })
    const open = chipParts(said, t, 'en')
    expect(open[0]).toMatchObject({ tone: 'good' })
    expect(open.map((p) => p.text)).toContain('cl.chip.notBooked')
    // Nobody unbooked gets call sheets, so the chip must not claim they do.
    expect(open.map((p) => p.text)).not.toContain('cl.chip.updatesOn')

    const booked = chipParts({ ...said, status: 'booked' }, t, 'en').map((p) => p.text)
    expect(booked).toContain('cl.chip.updatesOn')
    expect(booked).not.toContain('cl.chip.notBooked')
  })

  it('warns when the job changed after a yes, and shows a no with its reason', () => {
    const stale = chipParts(chip({ has_link: true, answer: 'yes', changed: true }), t, 'en')
    expect(stale.map((p) => p.text)).toContain('cl.chip.changedSinceYes')
    const no = chipParts(chip({ has_link: true, status: 'declined', answer: 'no', answered_at: '2026-12-19T10:00:00Z', reason: 'On another set' }), t, 'en')
    expect(no.map((p) => p.text).join(' ')).toContain('On another set')
    expect(no.map((p) => p.text)).not.toContain('cl.chip.notBooked')
  })

  it('offers the call sheet email switch to a booked person with a link, answered or not', () => {
    const show = (c: CrewLinkChip) => render(<CrewLinkBar projectId="p1" assignment={assignment()} chip={c} canEdit onChanged={vi.fn()} />)
    const saidYes = show(chip({ has_link: true, answer: 'yes' }))
    expect(screen.queryByTestId('crew-link-updates')).not.toBeInTheDocument()
    saidYes.unmount()
    // Booked by phone: no answer by link, and still the producer can switch them on.
    show(chip({ has_link: true, status: 'booked' }))
    expect(screen.getByTestId('crew-link-updates')).toBeInTheDocument()
  })

  it('a wish to change the answer outranks the answer, and a changed job warns beside "asked"', () => {
    const wants = chipParts(chip({ has_link: true, answer: 'yes', change_requested: true }), t, 'en')
    expect(wants[0].text).toBe('cl.chip.changeRequested')
    const changed = chipParts(chip({ has_link: true, asked_at: '2026-12-19T10:00:00Z', asked_via: 'email', changed: true }), t, 'en')
    expect(changed.map((p) => p.text)).toContain('cl.chip.changed')
  })

  it('shows an expired link only when nothing was answered', () => {
    expect(chipParts(chip({ has_link: true, asked_at: '2026-12-01T10:00:00Z', expired: true }), t, 'en')[0].text).toBe('cl.chip.expired')
    expect(chipParts(chip({ has_link: true, answer: 'yes', expired: true }), t, 'en')[0].tone).toBe('good')
  })
})

describe('the Ask window', () => {
  it('shows the prepared email, and sends exactly what is on screen, one email per address', async () => {
    const user = userEvent.setup()
    const onChanged = vi.fn()
    render(<CrewLinkBar projectId="p1" assignment={assignment()} chip={chip()} canEdit onChanged={onChanged} />)
    await user.click(screen.getByRole('button', { name: 'Ask by email…' }))
    expect(await screen.findByDisplayValue('Can you work on Summer Spot?')).toBeInTheDocument()
    expect(screen.getByText('anna@example.com')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Send email' }))
    await waitFor(() => expect(posts().some(([path]) => String(path).endsWith('/crew/a1/ask'))).toBe(true))
    const [, body] = posts().find(([path]) => String(path).endsWith('/crew/a1/ask'))!
    expect(body).toEqual({
      to: ['anna@example.com'],
      subject: 'Can you work on Summer Spot?',
      body: `Hello Anna,\n\nPlease answer here: ${URL_}\n\nThanks`,
      kind: 'ask',
    })
    await waitFor(() => expect(onChanged).toHaveBeenCalled())
  })

  it('will not send once the link is deleted from the text, and says why', async () => {
    const user = userEvent.setup()
    render(<CrewLinkBar projectId="p1" assignment={assignment()} chip={chip()} canEdit onChanged={vi.fn()} />)
    await user.click(screen.getByRole('button', { name: 'Ask by email…' }))
    const message = await screen.findByLabelText('Message')
    await user.clear(message)
    await user.type(message, 'Hello Anna, can you work on it?')
    const send = screen.getByRole('button', { name: 'Send email' })
    expect(send).toBeDisabled()
    expect(screen.getByText(/must contain the link/i)).toBeInTheDocument()
    expect(posts().some(([path]) => String(path).endsWith('/crew/a1/ask'))).toBe(false)
  })

  it('says why Send is off when there is no address, and the way out', async () => {
    const user = userEvent.setup()
    vi.mocked(api.post).mockImplementation(async (path: string) =>
      path.includes('/ask/compose') ? compose({ to: [], suggestions: [] }) : undefined,
    )
    render(<CrewLinkBar projectId="p1" assignment={assignment()} chip={chip()} canEdit onChanged={vi.fn()} />)
    await user.click(screen.getByRole('button', { name: 'Ask by email…' }))
    await screen.findByDisplayValue('Can you work on Summer Spot?')
    expect(screen.getByRole('button', { name: 'Send email' })).toBeDisabled()
    expect(screen.getAllByText(/no email address/i).length).toBeGreaterThan(0)
  })

  it("shows the server's sentence when sending is refused", async () => {
    const user = userEvent.setup()
    vi.mocked(api.post).mockImplementation(async (path: string) => {
      if (path.includes('/ask/compose')) return compose()
      throw new ApiError(422, 'Anna Huber has been cancelled on this job.')
    })
    render(<CrewLinkBar projectId="p1" assignment={assignment()} chip={chip()} canEdit onChanged={vi.fn()} />)
    await user.click(screen.getByRole('button', { name: 'Ask by email…' }))
    await screen.findByDisplayValue('Can you work on Summer Spot?')
    await user.click(screen.getByRole('button', { name: 'Send email' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('has been cancelled')
  })

  it('offers Remind only after asking and before an answer', () => {
    const { rerender } = render(<CrewLinkBar projectId="p1" assignment={assignment()} chip={chip()} canEdit onChanged={vi.fn()} />)
    expect(screen.queryByTestId('crew-link-remind')).not.toBeInTheDocument()
    rerender(
      <CrewLinkBar projectId="p1" assignment={assignment()} chip={chip({ has_link: true, asked_at: '2026-12-19T10:00:00Z', asked_via: 'email' })} canEdit onChanged={vi.fn()} />,
    )
    expect(screen.getByTestId('crew-link-remind')).toBeInTheDocument()
    rerender(
      <CrewLinkBar projectId="p1" assignment={assignment()} chip={chip({ has_link: true, asked_at: '2026-12-19T10:00:00Z', answer: 'yes' })} canEdit onChanged={vi.fn()} />,
    )
    expect(screen.queryByTestId('crew-link-remind')).not.toBeInTheDocument()
  })

  it('offers no buttons without projects.edit, only the state', () => {
    render(<CrewLinkBar projectId="p1" assignment={assignment()} chip={chip({ has_link: true, answer: 'yes', answered_at: '2026-12-19T10:00:00Z' })} canEdit={false} onChanged={vi.fn()} />)
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
    expect(screen.getAllByTestId('crew-link-chip').length).toBeGreaterThan(0)
  })
})

describe('Copy link and Copy message', () => {
  it('copies the real address and writes it into the history', async () => {
    const user = userEvent.setup()
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } })
    render(<CrewLinkBar projectId="p1" assignment={assignment()} chip={chip()} canEdit onChanged={vi.fn()} />)
    await user.click(screen.getByTestId('crew-link-copy'))
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(URL_))
    await waitFor(() => expect(posts().some(([path, body]) => String(path).endsWith('/link/copied') && (body as { what: string }).what === 'link')).toBe(true))
    expect(await screen.findByText(/Nothing is sent until you send it yourself/)).toBeInTheDocument()
  })

  it('copies the ready message when asked for it', async () => {
    const user = userEvent.setup()
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } })
    render(<CrewLinkBar projectId="p1" assignment={assignment()} chip={chip()} canEdit onChanged={vi.fn()} />)
    await user.click(screen.getByTestId('crew-link-copy-message'))
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(`Hi Anna, answer here: ${URL_}`))
  })

  it('when the browser will not copy (plain http), shows the text instead of staying silent', async () => {
    const user = userEvent.setup()
    vi.stubGlobal('navigator', { ...navigator, clipboard: undefined })
    document.execCommand = vi.fn().mockReturnValue(false)
    render(<CrewLinkBar projectId="p1" assignment={assignment()} chip={chip()} canEdit onChanged={vi.fn()} />)
    await user.click(screen.getByTestId('crew-link-copy'))
    expect(await screen.findByDisplayValue(URL_)).toBeInTheDocument()
    expect(screen.getByText(/would not copy/i)).toBeInTheDocument()
    // Nothing was written to the history: nothing was copied.
    expect(posts().some(([path]) => String(path).endsWith('/link/copied'))).toBe(false)
  })

  it('copyText falls back to the selection trick when there is no clipboard API', async () => {
    vi.stubGlobal('navigator', { ...navigator, clipboard: undefined })
    document.execCommand = vi.fn().mockReturnValue(true)
    expect(await copyText('x')).toBe(true)
    expect(document.execCommand).toHaveBeenCalledWith('copy')
  })
})

describe('a new link', () => {
  it('asks first, naming the person and what stops working, then replaces it', async () => {
    const user = userEvent.setup()
    render(<CrewLinkBar projectId="p1" assignment={assignment()} chip={chip({ has_link: true, asked_at: '2026-12-19T10:00:00Z', asked_via: 'email' })} canEdit onChanged={vi.fn()} />)
    await user.click(screen.getByTestId('crew-link-new'))
    expect(screen.getByRole('alertdialog')).toHaveTextContent(/old link will stop working/i)
    expect(posts().some(([path]) => String(path).endsWith('/link/rotate'))).toBe(false)
    await user.click(screen.getByTestId('crew-link-new-yes'))
    await waitFor(() => expect(posts().some(([path]) => String(path).endsWith('/link/rotate'))).toBe(true))
  })
})

describe('Ask everyone who is scheduled', () => {
  const people = [
    assignment({ id: 'a1', party_name: 'Anna Huber' }),
    assignment({ id: 'a2', party_name: 'Ben Wolf' }),
    assignment({ id: 'a3', party_name: 'Cleo Lang' }),
    assignment({ id: 'a4', party_name: 'Dora Berg', status: 'booked' }),
  ]

  beforeEach(() => {
    vi.mocked(api.post).mockImplementation(async (path: string) => {
      if (path.includes('/a1/ask/compose')) return compose({ to: ['anna@example.com'] })
      if (path.includes('/a2/ask/compose')) return compose({ to: ['ben@example.com'], link: 'https://x/c/b', body: 'Hi Ben https://x/c/b' })
      if (path.includes('/a3/ask/compose')) return compose({ to: [], suggestions: [] })
      return undefined
    })
  })

  it('selects nobody, lists a person with no address with the reason, and sends only the ticked', async () => {
    const user = userEvent.setup()
    const onDone = vi.fn()
    render(<AskEveryone projectId="p1" assignments={people} chipFor={() => null} onDone={onDone} />)
    await user.click(screen.getByTestId('crew-link-ask-all'))
    const list = await screen.findByTestId('crew-link-all-list')
    await within(list).findByText('anna@example.com')

    const boxes = within(list).getAllByRole('checkbox')
    expect(boxes.every((box) => !(box as HTMLInputElement).checked)).toBe(true)
    // Booked people are not asked again here; the one without an address cannot be ticked, and says why.
    expect(within(list).queryByText('Dora Berg')).not.toBeInTheDocument()
    expect(within(list).getByLabelText('Ask Cleo Lang')).toBeDisabled()
    expect(within(list).getByText(/no email address/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Ask 0 people' })).toBeDisabled()
    expect(screen.getByText('Tick at least one person.')).toBeInTheDocument()

    await user.click(within(list).getByLabelText('Ask Ben Wolf'))
    await user.click(screen.getByRole('button', { name: 'Ask 1 person' }))
    await waitFor(() => expect(onDone).toHaveBeenCalled())
    const sent = posts().filter(([path]) => /\/ask$/.test(String(path)))
    expect(sent).toHaveLength(1)
    expect(String(sent[0][0])).toContain('/a2/ask')
    expect(sent[0][1]).toMatchObject({ to: ['ben@example.com'], kind: 'ask' })
  })

  it('leaves out people who were already asked', async () => {
    const user = userEvent.setup()
    const asked = (id: string) => (id === 'a1' ? chip({ has_link: true, asked_at: '2026-12-19T10:00:00Z', asked_via: 'email' }) : null)
    render(<AskEveryone projectId="p1" assignments={people} chipFor={asked} onDone={vi.fn()} />)
    await user.click(screen.getByTestId('crew-link-ask-all'))
    const list = await screen.findByTestId('crew-link-all-list')
    expect(within(list).queryByText('Anna Huber')).not.toBeInTheDocument()
    expect(within(list).getByText('Ben Wolf')).toBeInTheDocument()
  })

  it('names who could not be asked when one fails, and does not call that a success', async () => {
    const user = userEvent.setup()
    vi.mocked(api.post).mockImplementation(async (path: string) => {
      if (path.includes('/a1/ask/compose')) return compose({ to: ['anna@example.com'] })
      if (path.includes('/a2/ask/compose')) return compose({ to: ['ben@example.com'] })
      if (path.endsWith('/a2/ask')) throw new ApiError(422, 'nope')
      return undefined
    })
    render(<AskEveryone projectId="p1" assignments={people.slice(0, 2)} chipFor={() => null} onDone={vi.fn()} />)
    await user.click(screen.getByTestId('crew-link-ask-all'))
    const list = await screen.findByTestId('crew-link-all-list')
    await within(list).findByText('ben@example.com')
    await user.click(within(list).getByLabelText('Ask Anna Huber'))
    await user.click(within(list).getByLabelText('Ask Ben Wolf'))
    await user.click(screen.getByRole('button', { name: 'Ask 2 people' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('1 of 2 emails are on their way. Ben Wolf could not be asked')
  })
})

describe('after choosing: telling people whether they got the job', () => {
  const booked = assignment({ id: 'a1', party_name: 'Anna Huber', status: 'booked' })
  const open = assignment({ id: 'a2', party_id: 'ben', party_name: 'Ben Wolf' })
  const fresh = assignment({ id: 'a3', party_id: 'cleo', party_name: 'Cleo Lang' })
  const said = (extra: Partial<CrewLinkChip> = {}) => chip({ has_link: true, answer: 'yes', answered_at: '2026-12-19T10:00:00Z', ...extra })

  it('offers "booked" to a booked person, "not this time" to one who answered, and nothing to one never asked', () => {
    expect(outcomeFor(booked, said())).toBe('booked')
    expect(outcomeFor(booked, chip({ told: 'booked' }))).toBeNull()
    expect(outcomeFor(open, said())).toBe('filled')
    expect(outcomeFor(open, said({ told: 'filled' }))).toBeNull()
    expect(outcomeFor(open, chip({ has_link: true, answer: 'no', asked_at: '2026-12-18T10:00:00Z' }))).toBeNull()
    expect(outcomeFor(fresh, chip())).toBeNull()
  })

  it('shows what was emailed on the chip, instead of "Not booked yet"', () => {
    const texts = chipParts(said({ told: 'filled', told_at: '2026-12-20T10:00:00Z' }), t, 'en').map((p) => p.text).join(' ')
    expect(texts).toContain('cl.chip.toldFilled')
    expect(texts).not.toContain('cl.chip.notBooked')
  })

  it('opens the window from the row, needs no link in "not this time", and sends it as that', async () => {
    const user = userEvent.setup()
    vi.mocked(api.post).mockImplementation(async (path: string) => {
      if (path.includes('/ask/compose?kind=filled')) {
        return compose({ to: ['ben@example.com'], subject: 'Not this time', body: 'Hi Ben, not this time.' })
      }
      return undefined
    })
    render(<CrewLinkBar projectId="p1" assignment={open} chip={said({ assignment_id: 'a2' })} canEdit onChanged={vi.fn()} />)
    expect(screen.queryByTestId('crew-link-tell-booked')).not.toBeInTheDocument()
    await user.click(screen.getByTestId('crew-link-tell-filled'))
    const dialog = await screen.findByRole('dialog')
    await within(dialog).findByDisplayValue('Not this time')
    // The link buttons belong to asking, not to this message.
    expect(within(dialog).queryByTestId('crew-link-copy')).not.toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Send email' }))
    await waitFor(() => expect(posts().some(([path]) => String(path).endsWith('/crew/a2/ask'))).toBe(true))
    expect(posts().find(([path]) => String(path).endsWith('/crew/a2/ask'))![1]).toMatchObject({ kind: 'filled', body: 'Hi Ben, not this time.' })
  })

  it('tells several at once: each row says which message, its text can be read, only the ticked are sent', async () => {
    const user = userEvent.setup()
    vi.mocked(api.post).mockImplementation(async (path: string) => {
      if (path.includes('/a1/ask/compose?kind=booked')) return compose({ to: ['anna@example.com'], subject: 'You are booked', body: 'Anna, booked.' })
      if (path.includes('/a2/ask/compose?kind=filled')) return compose({ to: ['ben@example.com'], subject: 'Not this time', body: 'Ben, not this time.' })
      return undefined
    })
    const chips = (id: string) => (id === 'a3' ? chip() : said({ assignment_id: id, status: id === 'a1' ? 'booked' : 'scheduled' }))
    render(<AskEveryone mode="outcome" projectId="p1" assignments={[booked, open, fresh]} chipFor={chips} onDone={vi.fn()} />)
    await user.click(screen.getByTestId('crew-link-tell-all'))
    const list = await screen.findByTestId('crew-link-all-list')
    await within(list).findByText('ben@example.com')
    expect(within(list).queryByText('Cleo Lang')).not.toBeInTheDocument()
    expect(within(list).getByText('Anna, booked.')).toBeInTheDocument()
    expect(within(list).getByText('Ben, not this time.')).toBeInTheDocument()
    expect(within(list).getAllByRole('checkbox').every((b) => !(b as HTMLInputElement).checked)).toBe(true)

    await user.click(within(list).getByLabelText('Email Ben Wolf'))
    await user.click(screen.getByRole('button', { name: 'Email 1 person' }))
    await waitFor(() => expect(posts().some(([path]) => String(path).endsWith('/crew/a2/ask'))).toBe(true))
    const sent = posts().filter(([path]) => /\/ask$/.test(String(path)))
    expect(sent).toHaveLength(1)
    expect(sent[0][1]).toMatchObject({ kind: 'filled' })
  })
})
