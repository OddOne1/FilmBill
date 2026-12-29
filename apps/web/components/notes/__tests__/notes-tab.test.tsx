/**
 * Project → Documents → Notes (N1). The screen is driven the way a person
 * drives it: pick a colleague from the @ list, send, and read what reached
 * the API; the stored text is `@[id]`, never the typed name.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { SWRConfig } from 'swr'

const server = vi.hoisted(() => {
  class FakeApiError extends Error {
    detail: string
    constructor(detail: string) {
      super(detail)
      this.detail = detail
    }
  }
  return {
    notes: [] as unknown[],
    people: [] as { id: string; name: string }[],
    posts: [] as { path: string; body: Record<string, unknown> }[],
    gets: [] as string[],
    refuse: null as string | null,
    FakeApiError,
  }
})

vi.mock('@/lib/api', () => ({
  ApiError: server.FakeApiError,
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  api: {
    get: vi.fn(async (path: string) => {
      server.gets.push(path)
      if (path.includes('/notes/people')) return { people: server.people }
      return { notes: server.notes }
    }),
    post: vi.fn(async (path: string, body: Record<string, unknown>) => {
      server.posts.push({ path, body })
      if (server.refuse) throw new server.FakeApiError(server.refuse)
      return {}
    }),
    patch: vi.fn(async () => ({})),
    delete: vi.fn(async () => undefined),
  },
}))
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => '/projects/p1',
}))

import { useCompanyStore } from '@/stores/company-store'
import { fromParts, toStoredBody } from '../note-api'
import { NotesTab } from '../notes-tab'

const PROJECT = { id: 'p1', name: 'Spot Sommer' } as never
const STOPS = [{ id: 's1', name: 'Graz', is_active: true }] as never
const WORDS = { word: 'Stop', words: 'Stops' }

function note(over: Record<string, unknown>) {
  return {
    id: 'n1', project_id: 'p1', stop_id: null, day_stop_id: null, day_id: null, day_date: null, day_removed: false,
    parent_id: null, author: { id: 'u1', name: 'Anna Berger', former: false }, body: 'Hello',
    parts: [{ kind: 'text', text: 'Hello', user_id: null, former: false }], management_only: false,
    created_at: '2026-12-18T10:00:00Z', edited_at: null, removed: false, can_edit: false, can_remove: false, ...over,
  }
}

function view(role = 'owner') {
  useCompanyStore.setState({ activeCompanyId: 'c1', companies: [{ id: 'c1', role }], loaded: true } as never)
  return render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      <NotesTab project={PROJECT} stops={STOPS} words={WORDS} stopFilter="" />
    </SWRConfig>,
  )
}

beforeEach(() => {
  server.notes = []
  server.people = [
    { id: 'u-prod', name: 'Producer Tester' },
    { id: 'u-pro2', name: 'Producer Tester Two' },
    { id: 'u-adm', name: 'Admin Tester' },
  ]
  server.posts = []
  server.gets = []
  server.refuse = null
})

describe('the stored text', () => {
  it('turns each picked @Name into @[id], longest name first, and back again for editing', () => {
    const mentions = [
      { id: 'u-prod', name: 'Producer Tester' },
      { id: 'u-pro2', name: 'Producer Tester Two' },
    ]
    expect(toStoredBody('Hi @Producer Tester Two and @Producer Tester!', mentions)).toBe('Hi @[u-pro2] and @[u-prod]!')
    const back = fromParts([
      { kind: 'text', text: 'Hi ', user_id: null, former: false },
      { kind: 'mention', text: 'Producer Tester', user_id: 'u-prod', former: false },
    ])
    expect(back).toEqual({ text: 'Hi @Producer Tester', mentions: [{ id: 'u-prod', name: 'Producer Tester' }] })
  })
})

describe('Notes tab', () => {
  it('shows a conversation with a mention, a reply, a removed note and a management-only badge', async () => {
    server.notes = [
      note({
        id: 'n1', body: 'x', parts: [
          { kind: 'text', text: 'Please call ', user_id: null, former: false },
          { kind: 'mention', text: 'Producer Tester', user_id: 'u-prod', former: false },
        ],
      }),
      note({ id: 'n2', parent_id: 'n1', author: { id: 'u2', name: 'Producer Tester', former: false }, body: 'Done', parts: [{ kind: 'text', text: 'Done', user_id: null, former: false }] }),
      note({ id: 'n3', removed: true, body: '', parts: [] }),
      note({ id: 'n4', management_only: true, body: 'Fee', parts: [{ kind: 'text', text: 'Fee is agreed', user_id: null, former: false }] }),
    ]
    view()
    const cards = await screen.findAllByTestId('note')
    expect(cards).toHaveLength(4)
    expect(within(cards[0]).getByText('@Producer Tester')).toBeInTheDocument()
    expect(within(cards[1]).getByText('Done')).toBeInTheDocument()
    expect(within(cards[2]).getByText('This note was removed.')).toBeInTheDocument()
    expect(within(cards[3]).getByText('Management only')).toBeInTheDocument()
  })

  it('removes a note with a POST to its remove route after asking (nothing under a project is DELETEd)', async () => {
    const user = userEvent.setup()
    server.notes = [note({ id: 'n7', can_remove: true })]
    view()
    const card = await screen.findByTestId('note')
    await user.click(within(card).getByRole('button', { name: /Remove/ }))
    expect(server.posts).toEqual([])
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(server.posts).toEqual([{ path: '/projects/p1/notes/n7/remove', body: {} }]))
  })

  it('picking a colleague after @ and sending posts @[id] to the right place', async () => {
    const user = userEvent.setup()
    view()
    await screen.findByTestId('note-composer')
    const box = screen.getByRole('textbox')
    await user.type(box, 'Hi @Prod')
    const option = await screen.findByRole('option', { name: 'Producer Tester' })
    await user.click(option)
    expect((box as HTMLTextAreaElement).value).toBe('Hi @Producer Tester ')
    await user.type(box, 'please check')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(server.posts).toHaveLength(1))
    expect(server.posts[0].path).toBe('/projects/p1/notes')
    expect(server.posts[0].body).toEqual({
      body: 'Hi @[u-prod] please check', stop_id: null, day_id: null, parent_id: null, management_only: false, attachment_ids: [],
    })
  })

  it('an empty note is not sent and the box says why', async () => {
    const user = userEvent.setup()
    view()
    await screen.findByTestId('note-composer')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('This note is empty.')
    expect(server.posts).toHaveLength(0)
  })

  it("the server's refusal is shown in its own words and the text stays in the box", async () => {
    const user = userEvent.setup()
    server.refuse = 'Staff Tester cannot read a management-only note, so they cannot be mentioned.'
    view()
    await screen.findByTestId('note-composer')
    const box = screen.getByRole('textbox')
    await user.type(box, 'secret')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('cannot be mentioned')
    expect((box as HTMLTextAreaElement).value).toBe('secret')
  })

  it('only people who may write a management-only note are offered the switch, and it asks for the shorter people list', async () => {
    const user = userEvent.setup()
    const owner = view('owner')
    await screen.findByTestId('note-composer')
    await user.click(screen.getByLabelText('Management only'))
    await waitFor(() => expect(server.gets.some((g) => g.includes('management_only=true'))).toBe(true))
    owner.unmount()
    view('staff')
    await screen.findByTestId('note-composer')
    expect(screen.queryByLabelText('Management only')).toBeNull()
  })

  it('a reply is posted with its parent and without a scope of its own', async () => {
    const user = userEvent.setup()
    server.notes = [note({ id: 'n1' })]
    view()
    await user.click(await screen.findByRole('button', { name: /Reply/ }))
    expect(screen.getByText('Replying to Anna Berger')).toBeInTheDocument()
    await user.type(screen.getByRole('textbox'), 'Thanks')
    await user.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(server.posts).toHaveLength(1))
    expect(server.posts[0].body).toMatchObject({ body: 'Thanks', parent_id: 'n1', stop_id: null, day_id: null })
  })

  it('the stop chip narrows the list to that stop and its days', async () => {
    const user = userEvent.setup()
    server.notes = [
      note({ id: 'n1', body: 'Whole project', parts: [{ kind: 'text', text: 'Whole project', user_id: null, former: false }] }),
      note({ id: 'n2', stop_id: 's1', body: 'Graz note', parts: [{ kind: 'text', text: 'Graz note', user_id: null, former: false }] }),
      note({ id: 'n3', day_id: 'd1', day_date: '2026-07-06', day_stop_id: 's1', body: 'Graz day', parts: [{ kind: 'text', text: 'Graz day', user_id: null, former: false }] }),
    ]
    view()
    expect(await screen.findAllByTestId('note')).toHaveLength(3)
    await user.click(screen.getByRole('button', { name: 'Graz' }))
    const cards = await screen.findAllByTestId('note')
    expect(cards.map((c) => c.textContent)).toEqual([expect.stringContaining('Graz note'), expect.stringContaining('Graz day')])
  })
})
