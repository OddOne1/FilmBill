/**
 * The call sheet screens (C1 part 3), driven the way a person drives them and
 * judged by what they SEND and which of the API's answers they draw. Every
 * answer is the API's own (`callsheet-stub.ts`, recorded from the live routes).
 *
 * Readiness is gated on fetched values — the server's page in the preview
 * frame, a person's name from the resolved data — never on static chrome
 * (rule 17b).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { useCompanyStore } from '@/stores/company-store'
import { fixtures, makeStub, PROJECT_ID, SHEET_ID } from './callsheet-stub'

const holder = vi.hoisted(() => ({ api: null as unknown as Record<string, (...args: unknown[]) => unknown>, push: vi.fn() }))
vi.mock('@/lib/api', () => ({
  api: new Proxy({}, { get: (_target, key: string) => (...args: unknown[]) => holder.api[key](...args) }),
  setActiveCompanyId: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: holder.push }),
  useParams: () => ({ id: PROJECT_ID }),
  usePathname: () => `/projects/${PROJECT_ID}`,
}))

import { CallSheetsList } from '../call-sheets-list'
import { CallSheetEditor } from '../call-sheet-editor'
import { parseTsv, scheduleRowsFromTsv, timeOrNull } from '../tsv'

type Stub = ReturnType<typeof makeStub>
let stub: Stub
const WAIT = { timeout: 4000 }
const EDIT = ['projects.view', 'callsheets.view', 'callsheets.edit', 'design.view']

function seed(permissions: string[]) {
  useCompanyStore.setState({
    companies: [
      { id: 'c1', legal_name: 'YON Studio OG', trading_name: null, display_name: 'YON Studio OG', default_currency: 'EUR', role: 'producer', permissions, expires_at: null },
    ],
    activeCompanyId: 'c1',
    loaded: true,
    error: null,
    can: (key: string) => permissions.includes(key),
  } as never)
}

function use(options: Parameters<typeof makeStub>[0] = {}) {
  stub = makeStub(options)
  holder.api = stub.api as never
}

beforeEach(() => {
  seed(EDIT)
  use()
  holder.push.mockReset()
})
afterEach(() => {
  vi.restoreAllMocks()
})

const frame = () => screen.getByTitle('Sheet preview') as HTMLIFrameElement

/** Ready: the server's page in the frame and the resolved crew on screen. */
async function openEditor() {
  render(<CallSheetEditor sheetId={SHEET_ID} />)
  await waitFor(() => expect(frame().getAttribute('srcdoc')).toContain('data-marker="from-the-server"'), WAIT)
  await waitFor(() => expect(screen.getByTestId('warnings-panel')).toBeTruthy(), WAIT)
}

function selectBlock(id: string) {
  const header = document.querySelector(`[data-testid="open-${id}"]`) as HTMLElement
  expect(header).toBeTruthy()
  if (header.getAttribute('aria-expanded') !== 'true') fireEvent.click(header)
}

const lastPost = (path: string) => [...stub.calls.posts].reverse().find((p) => p.path === path)

describe('the list and a new call sheet', () => {
  it('says which revision is approved in the list, and nothing when none is', async () => {
    const get = holder.api.get
    const withApproved = (n: number | null) => {
      holder.api = {
        ...holder.api,
        get: (path: unknown, ...rest: unknown[]) => {
          const answer = get(path, ...rest) as Promise<{ call_sheets?: Record<string, unknown>[] }>
          if (path !== `/projects/${PROJECT_ID}/call-sheets`) return answer
          return answer.then((r) => ({ ...r, call_sheets: r.call_sheets!.map((c) => ({ ...c, approved_revision: n })) }))
        },
      } as never
    }
    withApproved(1)
    const first = render(<CallSheetsList projectId={PROJECT_ID} canEdit />)
    expect((await screen.findByTestId('approved-chip', {}, WAIT)).textContent).toBe('Approved: revision 1')
    first.unmount()
    withApproved(null)
    render(<CallSheetsList projectId={PROJECT_ID} canEdit />)
    await screen.findByTestId('call-sheet-row', {}, WAIT)
    expect(screen.queryByTestId('approved-chip')).toBeNull()
  })

  it('lists the sheets with their latest release and makes a new one that opens the editor', async () => {
    render(<CallSheetsList projectId={PROJECT_ID} canEdit />)
    const row = await screen.findByTestId('call-sheet-row', {}, WAIT)
    expect(within(row).getByText(fixtures.list.call_sheets[0].name)).toBeTruthy()
    expect(row.textContent).toContain('Revision 1')

    fireEvent.click(screen.getByRole('button', { name: /new call sheet/i }))
    const make = await screen.findByRole('button', { name: 'Make the call sheet' }, WAIT)
    await waitFor(() => expect((make as HTMLButtonElement).disabled).toBe(false), WAIT)
    fireEvent.change(screen.getByLabelText(/^Language/), { target: { value: 'de' } })
    fireEvent.click(make)
    await waitFor(() => expect(holder.push).toHaveBeenCalledWith(`/projects/${PROJECT_ID}/call-sheets/${SHEET_ID}`), WAIT)
    const shoot = fixtures.calendar.strips.find((s: any) => s.kind === 'strip')
    expect(lastPost(`/projects/${PROJECT_ID}/call-sheets`)!.body).toEqual({
      block_id: shoot.id,
      days: null,
      layout_id: null,
      language: 'de',
      include_scheduled: false,
    })
  })

  it('a new call sheet starts in the project’s main language', async () => {
    const get = holder.api.get
    holder.api = {
      ...holder.api,
      get: (path: unknown, ...rest: unknown[]) =>
        path === `/projects/${PROJECT_ID}` ? Promise.resolve({ id: PROJECT_ID, language: 'de' }) : get(path, ...rest),
    } as never
    render(<CallSheetsList projectId={PROJECT_ID} canEdit />)
    fireEvent.click(await screen.findByRole('button', { name: /new call sheet/i }, WAIT))
    const make = await screen.findByRole('button', { name: 'Make the call sheet' }, WAIT)
    await waitFor(() => expect((screen.getByLabelText(/^Language/) as HTMLSelectElement).value).toBe('de'), WAIT)
    await waitFor(() => expect((make as HTMLButtonElement).disabled).toBe(false), WAIT)
    fireEvent.click(make)
    await waitFor(() => expect(lastPost(`/projects/${PROJECT_ID}/call-sheets`)).toBeTruthy(), WAIT)
    expect(lastPost(`/projects/${PROJECT_ID}/call-sheets`)!.body.language).toBe('de')
  })

  it('sends only the ticked days', async () => {
    render(<CallSheetsList projectId={PROJECT_ID} canEdit />)
    fireEvent.click(await screen.findByRole('button', { name: /new call sheet/i }, WAIT))
    await screen.findByRole('button', { name: 'Make the call sheet' }, WAIT)
    fireEvent.click(screen.getByLabelText(/Only these days/))
    const ticks = await screen.findByTestId('day-ticks', {}, WAIT)
    const boxes = within(ticks).getAllByRole('checkbox') as HTMLInputElement[]
    expect(boxes.length).toBeGreaterThan(1)
    fireEvent.click(boxes[1]) // untick the second day
    fireEvent.click(screen.getByRole('button', { name: 'Make the call sheet' }))
    await waitFor(() => expect(lastPost(`/projects/${PROJECT_ID}/call-sheets`)).toBeTruthy(), WAIT)
    const days = lastPost(`/projects/${PROJECT_ID}/call-sheets`)!.body.days
    expect(days).toHaveLength(boxes.length - 1)
  })

  it('without the edit permission the button is disabled and says why', async () => {
    render(<CallSheetsList projectId={PROJECT_ID} canEdit={false} />)
    const button = (await screen.findByRole('button', { name: /new call sheet/i }, WAIT)) as HTMLButtonElement
    expect(button.disabled).toBe(true)
    expect(screen.getByText(/needs the call sheet editing permission/)).toBeTruthy()
  })
})

describe('the editor', () => {
  it('shows the server page with the real data, never one of its own', async () => {
    await openEditor()
    expect(frame().getAttribute('srcdoc')).toBe('<!doctype html><html><body><p data-marker="from-the-server">server page 1</p></body></html>')
    // The preview request is the sheet's own route, without a sample size.
    expect(stub.calls.previews[0]).toEqual({ page: expect.any(Object), rows: expect.any(Array) })
    expect(screen.queryByLabelText('Sample rows')).toBeNull()
  })

  it('lists the warnings and jumps to the block a warning is about', async () => {
    await openEditor()
    const panel = screen.getByTestId('warnings-panel')
    for (const warning of fixtures.resolved.warnings) expect(panel.textContent).toContain(warning.message)
    const jumps = within(panel).getAllByRole('button', { name: 'Show the section' })
    fireEvent.click(jumps[jumps.length - 1]) // the hospital: the emergency block
    await waitFor(() => expect(screen.getByTestId('emergency-data')).toBeTruthy(), WAIT)
    expect(screen.getByTestId('emergency-data').textContent).toContain('not verified')
  })

  it('types over a call time, shows it Edited, and Reset brings the system value back', async () => {
    await openEditor()
    selectBlock('crew-2026-07-14')
    const call = (await screen.findByLabelText('Anna Berger call', {}, WAIT)) as HTMLInputElement
    expect(call.value).toBe('08:00')
    fireEvent.change(call, { target: { value: '6:45' } })
    fireEvent.blur(call)
    await waitFor(() => expect(lastPost(`/call-sheets/${SHEET_ID}/overrides`)).toBeTruthy(), WAIT)
    const anna = fixtures.created && Object.keys(fixtures.sheet.overrides['crew-2026-07-14'])[0]
    expect(lastPost(`/call-sheets/${SHEET_ID}/overrides`)!.body).toEqual({ block_id: 'crew-2026-07-14', key: anna, field: 'call', value: '06:45' })
    await waitFor(() => expect((screen.getByLabelText('Anna Berger call') as HTMLInputElement).value).toBe('06:45'), WAIT)
    expect(screen.getByText('Edited')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Reset Anna Berger call' }))
    await waitFor(() => expect(lastPost(`/call-sheets/${SHEET_ID}/overrides/reset`)).toBeTruthy(), WAIT)
    expect(lastPost(`/call-sheets/${SHEET_ID}/overrides/reset`)!.body).toEqual({ block_id: 'crew-2026-07-14', key: anna, field: 'call' })
    await waitFor(() => expect((screen.getByLabelText('Anna Berger call') as HTMLInputElement).value).toBe('08:00'), WAIT)
    expect(screen.queryByText('Edited')).toBeNull()
  })

  it('TBD is a toggle on a time', async () => {
    await openEditor()
    selectBlock('crew-2026-07-14')
    fireEvent.click(await screen.findByLabelText('Ben Huber call: TBD', {}, WAIT))
    await waitFor(() => expect(lastPost(`/call-sheets/${SHEET_ID}/overrides`)).toBeTruthy(), WAIT)
    expect(lastPost(`/call-sheets/${SHEET_ID}/overrides`)!.body).toMatchObject({ field: 'call', value: 'TBD' })
  })

  it('hiding a phone asks the server and the preview is rendered again by the server', async () => {
    use({ previewExtra: (n) => (n === 1 ? '<p>+43 660 2222222</p>' : '') })
    await openEditor()
    expect(frame().getAttribute('srcdoc')).toContain('+43 660 2222222')
    selectBlock('crew-2026-07-14')
    fireEvent.click(await screen.findByRole('button', { name: "Hide Ben Huber's phone" }, WAIT))
    await waitFor(() => expect(lastPost(`/call-sheets/${SHEET_ID}/hide`)).toBeTruthy(), WAIT)
    expect(lastPost(`/call-sheets/${SHEET_ID}/hide`)!.body).toMatchObject({ block_id: 'crew-2026-07-14', what: 'phone', hidden: true })
    await waitFor(() => expect(frame().getAttribute('srcdoc')).toContain('server page 2'), WAIT)
    expect(frame().getAttribute('srcdoc')).not.toContain('+43 660 2222222')
  })

  it('the scheduled-people checkbox changes the sheet', async () => {
    await openEditor()
    fireEvent.click(screen.getByLabelText('Include scheduled (tentative)'))
    await waitFor(() => expect(stub.calls.patches.length).toBe(1), WAIT)
    expect(stub.calls.patches[0]).toEqual({
      path: `/call-sheets/${SHEET_ID}`,
      body: { include_scheduled: true, expected_version: fixtures.created.draft_version },
    })
  })

  it('release shows what changed first, then releases', async () => {
    use({ released: true })
    await openEditor()
    expect(screen.getByTestId('draft-status').textContent).toBe('Draft after revision 1')
    expect(screen.getByTestId('changes-panel').textContent).toContain(fixtures.changes.sentences[0])
    expect(document.querySelector('[data-testid="block-mark"]')?.textContent).toBe('Changed')

    fireEvent.click(screen.getByRole('button', { name: 'Release revision 2' }))
    const changes = await screen.findByTestId('release-changes', {}, WAIT)
    await waitFor(() => expect(changes.textContent).toContain('What changed since revision 1'), WAIT)
    for (const sentence of fixtures.changes.sentences) expect(changes.textContent).toContain(sentence)
    expect(lastPost(`/call-sheets/${SHEET_ID}/release`)).toBeUndefined()
    const dialog = screen.getByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText(/Note/), { target: { value: 'Call times moved' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Release revision 2' }))
    await waitFor(() => expect(lastPost(`/call-sheets/${SHEET_ID}/release`)).toBeTruthy(), WAIT)
    expect(lastPost(`/call-sheets/${SHEET_ID}/release`)!.body).toEqual({ note: 'Call times moved' })
  })

  it('shows the revisions and the events, downloads a PDF and marks it sent', async () => {
    use({ released: true })
    vi.stubEnv('NEXT_PUBLIC_API_URL', '/api')
    const popup = { location: { href: '' }, close: vi.fn() }
    const open = vi.spyOn(window, 'open').mockReturnValue(popup as never)
    await openEditor()
    const revision = within(screen.getByTestId('revisions')).getByTestId('revision')
    expect(revision.textContent).toContain('Revision 1')
    expect(revision.textContent).toContain('First version')
    const events = screen.getByTestId('events').textContent
    expect(events).toContain('Marked as sent (revision 1)')
    expect(events).toContain('via WhatsApp to Crew group')
    expect(events).toContain('Released (revision 1)')

    fireEvent.click(within(revision).getByRole('button', { name: /Download PDF/ }))
    await waitFor(() => expect(stub.calls.gets).toContain(`/call-sheets/${SHEET_ID}/revisions/1/pdf`), WAIT)
    expect(open).toHaveBeenCalled()
    // The link is a path on the API, resolved against it: the same on the LAN and through the tunnel.
    await waitFor(() => expect(popup.location.href).toBe('/api/files/object/r1-abc.pdf?token=t'), WAIT)
    vi.unstubAllEnvs()

    fireEvent.click(within(revision).getByRole('button', { name: /Mark as sent/ }))
    const dialog = await screen.findByRole('dialog', {}, WAIT)
    fireEvent.change(within(dialog).getByLabelText('Sent via'), { target: { value: 'print' } })
    fireEvent.change(within(dialog).getByLabelText('To'), { target: { value: 'Ben, Clara' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Mark as sent' }))
    await waitFor(() => expect(lastPost(`/call-sheets/${SHEET_ID}/revisions/1/mark-sent`)).toBeTruthy(), WAIT)
    expect(lastPost(`/call-sheets/${SHEET_ID}/revisions/1/mark-sent`)!.body).toEqual({ via: 'print', recipients: 'Ben, Clara', note: null })
  })

  /** The revisions answer with an approval on revision 1, the way the API draws it. */
  function withApproval(approval: Record<string, unknown> | null) {
    const get = holder.api.get
    holder.api = {
      ...holder.api,
      get: (path: unknown, ...rest: unknown[]) => {
        const answer = get(path, ...rest) as Promise<{ revisions?: Record<string, unknown>[] }>
        if (path !== `/call-sheets/${SHEET_ID}/revisions`) return answer
        return answer.then((r) => ({ ...r, revisions: r.revisions!.map((rev) => ({ ...rev, approval })) }))
      },
    } as never
  }
  const approval = (extra: Record<string, unknown> = {}) => ({
    approved_at: '2026-07-01T10:05:00Z', approved_by_name: 'Test cs-producer', due_at: '2026-07-01T10:15:00Z',
    send_mode: 'now', state: 'pending', mails_sent: 0, mails_failed: 0, mails_queued: 0, stopped_at: null, queued_at: null, ...extra,
  })

  it('offers Approve on the newest revision to someone who may, and opens the window', async () => {
    seed([...EDIT, 'callsheets.approve'])
    use({ released: true })
    await openEditor()
    const revision = within(screen.getByTestId('revisions')).getByTestId('revision')
    fireEvent.click(within(revision).getByTestId('approve'))
    await waitFor(() => expect(stub.calls.gets).toContain(`/call-sheets/${SHEET_ID}/revisions/1/approve/preview`), WAIT)
  })

  it('tells someone who may not approve why there is no Approve button', async () => {
    use({ released: true })
    await openEditor()
    const revision = within(screen.getByTestId('revisions')).getByTestId('revision')
    expect(within(revision).queryByTestId('approve')).toBeNull()
    expect(within(revision).getByTestId('approve-why').textContent).toMatch(/approve/i)
  })

  it('shows a pending approval with its time and lets a producer stop it', async () => {
    seed([...EDIT, 'callsheets.approve'])
    use({ released: true })
    withApproval(approval())
    await openEditor()
    const revision = within(screen.getByTestId('revisions')).getByTestId('revision')
    expect(within(revision).getByTestId('approval-badge').textContent).toMatch(/Approved, goes out/)
    expect(within(revision).getByTestId('approval-banner').textContent).toContain('Revision 1')
    expect(within(revision).queryByTestId('approve')).toBeNull()
    fireEvent.click(within(revision).getByTestId('approval-stop'))
    await waitFor(() => expect(lastPost(`/call-sheets/${SHEET_ID}/revisions/1/approve/stop`)).toBeTruthy(), WAIT)
  })

  it('shows an approval that is live without a Stop button', async () => {
    seed([...EDIT, 'callsheets.approve'])
    use({ released: true })
    withApproval(approval({ state: 'live', due_at: null, queued_at: '2026-07-01T10:15:00Z', mails_sent: 2 }))
    await openEditor()
    const revision = within(screen.getByTestId('revisions')).getByTestId('revision')
    expect(within(revision).getByTestId('approval-badge').textContent).toContain('2 sent')
    expect(within(revision).queryByTestId('approval-stop')).toBeNull()
    expect(within(revision).queryByTestId('approval-banner')).toBeNull()
  })

  it('opens the review-and-send window right after a release; closing it sends nothing', async () => {
    use({ released: true })
    vi.stubGlobal('fetch', vi.fn(async () => new Response('%PDF-1.7')))
    await openEditor()
    fireEvent.click(screen.getByRole('button', { name: 'Release revision 2' }))
    const release = await screen.findByRole('dialog', {}, WAIT)
    fireEvent.click(within(release).getByRole('button', { name: 'Release revision 2' }))
    const window_ = await screen.findByRole('dialog', { name: /Review and send call sheet revision 1/ }, WAIT)
    await waitFor(() => expect(stub.calls.gets).toContain(`/call-sheets/${SHEET_ID}/revisions/1/email-draft`), WAIT)
    // Looking at the PDF is not a download.
    await waitFor(() => expect(stub.calls.gets).toContain(`/call-sheets/${SHEET_ID}/revisions/1/pdf?log_download=false`), WAIT)
    expect(stub.calls.gets).not.toContain(`/call-sheets/${SHEET_ID}/revisions/1/pdf`)
    fireEvent.click(within(window_).getByRole('button', { name: /Close|Cancel/ }))
    expect(stub.calls.posts.filter((p) => p.path.endsWith('/send-email'))).toHaveLength(0)
    vi.unstubAllGlobals()
  })

  it('reviews a released revision: nobody is preselected, no Cc, Add all, one send request', async () => {
    use({ released: true })
    vi.stubGlobal('fetch', vi.fn(async () => new Response('%PDF-1.7')))
    await openEditor()
    const revision = within(screen.getByTestId('revisions')).getByTestId('revision')
    fireEvent.click(within(revision).getByTestId('review-and-send'))
    const dialog = await screen.findByRole('dialog', { name: /Review and send call sheet revision 1/ }, WAIT)
    await waitFor(() => expect(within(dialog).getByRole('button', { name: /Add all 2/ })).toBeTruthy(), WAIT)
    expect(within(dialog).queryByLabelText('Cc addresses')).toBeNull()
    expect(within(dialog).queryByLabelText('Remove anna@example.com')).toBeNull()
    fireEvent.click(within(dialog).getByRole('button', { name: /Add all 2/ }))
    expect(within(dialog).getByLabelText('Remove anna@example.com')).toBeTruthy()
    expect(within(dialog).getByLabelText('Remove ben@example.com')).toBeTruthy()
    fireEvent.click(within(dialog).getByRole('button', { name: /^Send/ }))
    await waitFor(() => expect(lastPost(`/call-sheets/${SHEET_ID}/revisions/1/send-email`)).toBeTruthy(), WAIT)
    const body = lastPost(`/call-sheets/${SHEET_ID}/revisions/1/send-email`)!.body as Record<string, unknown>
    expect(body.to).toEqual(['anna@example.com', 'ben@example.com'])
    expect(body.cc).toEqual([])
    vi.unstubAllGlobals()
  })

  it('a release waits for unsaved entries and says why; Save sends them and frees it', async () => {
    await openEditor()
    selectBlock('sched-2026-07-14')
    fireEvent.click(screen.getByRole('button', { name: 'Add a row' }))
    fireEvent.change(screen.getByLabelText('Schedule row 1 activity'), { target: { value: 'Set up lights' } })
    expect(screen.getByText('Save your entries first: a release prints the saved call sheet.')).toBeTruthy()
    expect((screen.getByRole('button', { name: 'Release revision 1' }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(stub.calls.puts.length).toBe(1), WAIT)
    expect(stub.calls.puts[0].path).toBe(`/call-sheets/${SHEET_ID}/rows`)
    expect(JSON.stringify(stub.calls.puts[0].body)).toContain('Set up lights')
    await waitFor(() => expect((screen.getByRole('button', { name: 'Release revision 1' }) as HTMLButtonElement).disabled).toBe(false), WAIT)
    expect(screen.getByTestId('dirty-mark').textContent).toBe('Everything is saved')
  })

  it('is read-only without the edit permission, and says why', async () => {
    seed(['projects.view', 'callsheets.view', 'design.view'])
    await openEditor()
    expect(screen.getAllByText(/needs the call sheet editing permission/).length).toBeGreaterThan(0)
    const release = screen.getByRole('button', { name: 'Release revision 1' }) as HTMLButtonElement
    expect(release.disabled).toBe(true)
    selectBlock('crew-2026-07-14')
    expect(((await screen.findByLabelText('Anna Berger call', {}, WAIT)) as HTMLInputElement).disabled).toBe(true)
    expect((screen.getByRole('button', { name: "Hide Ben Huber's phone" }) as HTMLButtonElement).disabled).toBe(true)
  })
})

describe('pasting rows from a spreadsheet', () => {
  it('reads tab-separated lines, times and TBD', () => {
    expect(parseTsv('a\tb\r\n\nc\t d \n')).toEqual([['a', 'b'], ['c', 'd']])
    expect(timeOrNull('7:30')).toBe('07:30')
    expect(timeOrNull('07.05')).toBe('07:05')
    expect(timeOrNull('TBD')).toBeNull()
    let n = 0
    const rows = scheduleRowsFromTsv('08:00\tSetup\tStudio\tCamera team\nTBD\tDrone shots\tRoof\nLunch break', () => `s${++n}`)
    expect(rows).toEqual([
      { id: 's1', time: '08:00', activity: 'Setup', place: 'Studio', notes: 'Camera team' },
      { id: 's2', time: null, activity: 'Drone shots', place: 'Roof', notes: '' },
      { id: 's3', time: null, activity: 'Lunch break', place: '', notes: '' },
    ])
  })
})

describe('deleting and archiving a call sheet', () => {
  it('an unreleased sheet is deleted after the question, then the person lands on the project\'s call sheets', async () => {
    await openEditor()
    expect(screen.queryByTestId('archive-call-sheet')).toBeNull()
    fireEvent.click(screen.getByTestId('delete-call-sheet'))
    expect(stub.calls.posts.some((c) => c.path.endsWith('/discard'))).toBe(false)
    fireEvent.click(await screen.findByTestId('confirm-delete'))
    await waitFor(() => expect(stub.calls.posts.some((c) => c.path === `/call-sheets/${SHEET_ID}/discard`)).toBe(true), WAIT)
    await waitFor(() => expect(holder.push).toHaveBeenCalledWith(`/projects/${PROJECT_ID}?tab=documents&sub=callsheets`), WAIT)
  })

  it('a released sheet cannot be deleted, only archived, and archiving can be undone', async () => {
    use({ released: true })
    await openEditor()
    expect(screen.queryByTestId('delete-call-sheet')).toBeNull()
    fireEvent.click(screen.getByTestId('archive-call-sheet'))
    await waitFor(() => expect(stub.calls.posts.some((c) => c.path === `/call-sheets/${SHEET_ID}/archive`)).toBe(true), WAIT)
    fireEvent.click(await screen.findByTestId('restore-call-sheet'))
    await waitFor(() => expect(stub.calls.posts.some((c) => c.path === `/call-sheets/${SHEET_ID}/restore`)).toBe(true), WAIT)
  })

  it('says why Delete is off for a person who may not edit call sheets', async () => {
    seed(['projects.view', 'callsheets.view', 'design.view'])
    await openEditor()
    const button = screen.getByTestId('delete-call-sheet') as HTMLButtonElement
    expect(button.disabled).toBe(true)
    expect(button.title).toContain('call sheet editing permission')
  })
})

describe('weather (C2)', () => {
  const REFRESH = `/call-sheets/${SHEET_ID}/weather/refresh`
  const asked = () => stub.calls.posts.filter((p) => p.path === REFRESH).length
  const resolvedReads = () => stub.calls.gets.filter((p) => p === `/call-sheets/${SHEET_ID}/resolved`).length

  it('asks for a newer forecast when the editor opens, and redraws when there is one', async () => {
    use({ weather: { configured: true, updated: true, failed: false } })
    await openEditor()
    await waitFor(() => expect(asked()).toBe(1), WAIT)
    await waitFor(() => expect(resolvedReads()).toBe(2), WAIT)
  })

  it('asks again while open, and stops when the editor is closed', async () => {
    const timers: { run: () => void; every: number; id: number }[] = []
    const cleared: number[] = []
    const real = { set: window.setInterval.bind(window), clear: window.clearInterval.bind(window) }
    vi.spyOn(window, 'setInterval').mockImplementation(((run: () => void, every: number) => {
      if (every !== 5 * 60 * 1000) return real.set(run, every)
      timers.push({ run, every, id: 9000 + timers.length })
      return 9000 + timers.length - 1
    }) as never)
    vi.spyOn(window, 'clearInterval').mockImplementation(((id: number) => {
      cleared.push(id)
      real.clear(id)
    }) as never)
    const view = render(<CallSheetEditor sheetId={SHEET_ID} />)
    await waitFor(() => expect(asked()).toBe(1), WAIT)
    await act(async () => timers.at(-1)!.run())
    expect(asked()).toBe(2)
    view.unmount()
    expect(cleared).toContain(timers.at(-1)!.id)
  })

  it('does not ask for someone who may not edit', async () => {
    seed(['projects.view', 'callsheets.view', 'design.view'])
    await openEditor()
    expect(asked()).toBe(0)
  })

  it('says when the weather server did not answer', async () => {
    use({ weather: { configured: true, updated: false, failed: true } })
    await openEditor()
    await waitFor(() => expect(screen.getByTestId('weather-note').textContent).toContain('did not answer'), WAIT)
  })

  it('a sheet follows the project until its own settings are chosen, and can give them to the project', async () => {
    await openEditor()
    const panel = screen.getByTestId('sheet-weather')
    const detail = () => within(panel).getByLabelText('Forecast detail') as HTMLSelectElement
    expect(detail().disabled).toBe(true)
    fireEvent.click(within(panel).getByLabelText('Same as the project'))
    await waitFor(() => expect(detail().disabled).toBe(false), WAIT)
    fireEvent.change(detail(), { target: { value: '1h' } })
    await waitFor(() => expect(stub.calls.patches.at(-1)!.body.weather_settings.detail).toBe('1h'), WAIT)
    await waitFor(() => expect(detail().value).toBe('1h'), WAIT)
    fireEvent.click(within(panel).getByRole('button', { name: 'Use these for the whole project' }))
    await waitFor(() => expect(stub.calls.puts.at(-1)!.path).toBe(`/projects/${PROJECT_ID}/weather-settings`), WAIT)
    expect(stub.calls.puts.at(-1)!.body.settings.detail).toBe('1h')
    await waitFor(() => expect(stub.calls.patches.at(-1)!.body.weather_settings).toBeNull(), WAIT)
  })

  it('a value typed over the forecast goes to the weather block', async () => {
    await openEditor()
    selectBlock('weather-2026-07-14')
    const data = await screen.findByTestId('weather-data', {}, WAIT)
    const sky = within(data).getByLabelText(/^Sky on /) as HTMLInputElement
    fireEvent.change(sky, { target: { value: 'Hail expected' } })
    fireEvent.blur(sky)
    await waitFor(() => expect(lastPost(`/call-sheets/${SHEET_ID}/overrides`)).toBeTruthy(), WAIT)
    expect(lastPost(`/call-sheets/${SHEET_ID}/overrides`)!.body).toEqual({
      block_id: 'weather-2026-07-14', key: '2026-07-14', field: 'sky', value: 'Hail expected',
    })
  })

  it('the project default is chosen on the call sheets list', async () => {
    render(<CallSheetsList projectId={PROJECT_ID} canEdit />)
    const panel = await screen.findByTestId('project-weather', {}, WAIT)
    ;(panel as HTMLDetailsElement).open = true
    fireEvent(panel, new Event('toggle'))
    const outlook = (await within(panel).findByLabelText('Days ahead', {}, WAIT)) as HTMLSelectElement
    fireEvent.change(outlook, { target: { value: '2' } })
    await waitFor(() => expect(stub.calls.puts.at(-1)!.body.settings.outlook_days).toBe(2), WAIT)
    await waitFor(() => expect(outlook.value).toBe('2'), WAIT)
  })
})

describe('the call sheet as a form (no layout editing in a project)', () => {
  const sectionIds = () => Array.from(document.querySelectorAll('[data-testid^="section-"]')).map((e) => e.getAttribute('data-testid')!.slice('section-'.length))
  const savedRows = async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(stub.calls.puts.length).toBeGreaterThan(0), WAIT)
    return stub.calls.puts[stub.calls.puts.length - 1].body
  }
  const idsOf = (rows: any[]): string[] => rows.flatMap((r) => r.blocks.flatMap((b: any) => [b.id, ...idsOf(b.rows ?? [])]))

  it('lists the sections in the order they print, with no palette, canvas or page settings', async () => {
    await openEditor()
    const printed = idsOf(fixtures.created.rows).filter((id) => !id.startsWith('day-'))
    expect(sectionIds()).toEqual(printed)
    expect(screen.getByTestId('group-day-2026-07-14').querySelector('h3')!.textContent).toContain('14 Jul')
    expect(screen.queryByTestId('canvas')).toBeNull()
    expect(screen.queryByTestId('palette-free_text')).toBeNull()
    expect(screen.queryByTestId('page-settings')).toBeNull()
    selectBlock('crew-2026-07-14')
    expect(screen.queryByRole('button', { name: /move up|narrower/i })).toBeNull()
    expect(screen.queryByText('Text style')).toBeNull()
    expect(screen.queryByText('Columns')).toBeNull()
  })

  it('adds a text section at the end, says it is empty, and takes it off again', async () => {
    await openEditor()
    fireEvent.click(screen.getByRole('button', { name: 'Add a text section' }))
    const ids = sectionIds()
    const added = ids[ids.length - 1]
    expect(added).toMatch(/^extra/)
    expect(screen.getByTestId(`section-${added}`).textContent).toContain('Empty')
    const body = await savedRows()
    expect(body.rows[body.rows.length - 1].blocks[0]).toMatchObject({ id: added, type: 'free_text' })
    await waitFor(() => expect(screen.getByTestId('dirty-mark').textContent).toBe('Everything is saved'), WAIT)
    fireEvent.click(within(screen.getByTestId(`section-${added}`)).getByRole('button', { name: 'Remove from this call sheet' }))
    expect(sectionIds()).not.toContain(added)
  })

  it('adds weather to every day of a sheet that has none', async () => {
    const strip = (rows: any[]): any[] =>
      rows
        .map((r) => ({ ...r, blocks: r.blocks.filter((b: any) => b.type !== 'weather').map((b: any) => (b.rows ? { ...b, rows: strip(b.rows) } : b)) }))
        .filter((r) => r.blocks.length > 0)
    stub.state.sheet = { ...stub.state.sheet, rows: strip(stub.state.sheet.rows) }
    await openEditor()
    expect(sectionIds().some((id) => id.startsWith('weather'))).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: 'Add weather' }))
    const body = await savedRows()
    const day = body.rows.flatMap((r: any) => r.blocks).find((b: any) => b.id === 'day-2026-07-14')
    expect(day.rows.map((r: any) => r.blocks[0].type)).toEqual(['key_times', 'weather', 'crew_table', 'schedule'])
    expect(day.rows[1].blocks[0].settings.day).toBe('2026-07-14')
    expect(screen.queryByRole('button', { name: 'Add weather' })).toBeNull()
  })

  it('saves what was typed before it changes the days', async () => {
    await openEditor()
    selectBlock('sched-2026-07-14')
    fireEvent.click(screen.getByRole('button', { name: 'Add a row' }))
    fireEvent.click(screen.getByLabelText('Day Wed 15 Jul'))
    fireEvent.click(screen.getByRole('button', { name: 'Use these days' }))
    await waitFor(() => expect(stub.calls.patches.length).toBe(1), WAIT)
    const put = stub.api.put.mock.invocationCallOrder[0]
    expect(put).toBeLessThan(stub.api.patch.mock.invocationCallOrder[0])
    expect(stub.calls.patches[0].body.days).toContain('2026-07-14')
  })

  it('offers to remove the section of a day that left the sheet', async () => {
    const day = stub.state.sheet.days[stub.state.sheet.days.length - 1]
    stub.state.sheet = { ...stub.state.sheet, days: stub.state.sheet.days.slice(0, -1) }
    await openEditor()
    const group = screen.getByTestId(`group-day-${day}`)
    expect(group.textContent).toContain('This day is no longer on the call sheet.')
    fireEvent.click(within(group).getByRole('button', { name: 'Remove this day’s section' }))
    expect(screen.queryByTestId(`group-day-${day}`)).toBeNull()
  })
})
