/**
 * Settings → Documents (V2): how each kind of document is watched.
 * Driven as a person drives it; the fake API remembers what reached it.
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
    kinds: [] as Record<string, unknown>[],
    patches: [] as { path: string; body: Record<string, unknown> }[],
    posts: [] as { path: string; body: Record<string, unknown> }[],
    deletes: [] as string[],
    refuse: null as string | null,
    FakeApiError,
  }
})

vi.mock('@/lib/api', () => ({
  ApiError: server.FakeApiError,
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  api: {
    get: vi.fn(async () => ({ kinds: server.kinds, default_reminder_days: [60, 30, 14, 7] })),
    delete: vi.fn(async (path: string) => {
      server.deletes.push(path)
      if (server.refuse) throw new server.FakeApiError(server.refuse)
      const id = path.split('?')[0].split('/').pop()
      server.kinds = server.kinds.filter((k) => k.id !== id)
      return undefined
    }),
    patch: vi.fn(async (path: string, body: Record<string, unknown>) => {
      server.patches.push({ path, body })
      if (server.refuse) throw new server.FakeApiError(server.refuse)
      const id = path.split('/').pop()
      server.kinds = server.kinds.map((k) => (k.id === id ? { ...k, ...body } : k))
      return server.kinds.find((k) => k.id === id)
    }),
    post: vi.fn(async (path: string, body: Record<string, unknown>) => {
      server.posts.push({ path, body })
      if (server.refuse) throw new server.FakeApiError(server.refuse)
      return {}
    }),
  },
}))

import { useCompanyStore } from '@/stores/company-store'
import { KindsSettings, parseDays } from '../kinds-settings'

const kind = (over: Record<string, unknown>) => ({
  id: 'k1', key: 'permit', name: null, is_system: true, has_expiry: true, reminder_days: [60, 30, 14, 7], remind_after: true,
  notify_admins: false, is_active: true, in_use: 2, ...over,
})

function view() {
  useCompanyStore.setState({ activeCompanyId: 'c1', companies: [{ id: 'c1', role: 'owner' }], loaded: true } as never)
  return render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      <KindsSettings />
    </SWRConfig>,
  )
}

beforeEach(() => {
  server.kinds = [kind({}), kind({ id: 'k2', key: 'custom_ab12cd34', name: 'Crew visa', is_system: false, in_use: 0 })]
  server.patches = []
  server.posts = []
  server.deletes = []
  server.refuse = null
})

describe('parseDays', () => {
  it('reads whole numbers split by commas or spaces, and refuses anything else', () => {
    expect(parseDays('60, 30 7;0')).toEqual([60, 30, 7, 0])
    expect(parseDays('')).toEqual([])
    expect(parseDays('7, soon')).toBeNull()
    expect(parseDays('-3')).toBeNull()
    expect(parseDays('1.5')).toBeNull()
  })
})

describe('Settings → Documents', () => {
  it('says it is loading while the kinds have not arrived, and not before the list is drawn', async () => {
    view()
    expect(screen.getByRole('status')).toHaveTextContent('Loading…')
    await screen.findAllByTestId('kind-card')
    expect(screen.queryByText('Loading…')).toBeNull()
  })

  it('shows the standard kinds by their translated names and a company\'s own kind by its own', async () => {
    view()
    const cards = await screen.findAllByTestId('kind-card')
    expect(within(cards[0]).getByRole('heading', { name: 'Permit' })).toBeInTheDocument()
    expect(within(cards[0]).getByText('Standard')).toBeInTheDocument()
    expect(within(cards[0]).getByText('2 documents')).toBeInTheDocument()
    expect(within(cards[1]).getByRole('heading', { name: 'Crew visa' })).toBeInTheDocument()
  })

  it('saves a switch the moment it is flipped, to that kind only', async () => {
    const user = userEvent.setup()
    view()
    const cards = await screen.findAllByTestId('kind-card')
    await user.click(within(cards[0]).getByRole('checkbox', { name: /Asks for a valid-until date/ }))
    await waitFor(() => expect(server.patches).toEqual([{ path: '/vault/kinds/k1', body: { has_expiry: false } }]))
  })

  it('saves the reminder days when the field is left, and says what is wrong with a bad entry without sending it', async () => {
    const user = userEvent.setup()
    view()
    const cards = await screen.findAllByTestId('kind-card')
    const days = within(cards[0]).getByLabelText(/Remind this many days before/)
    await user.clear(days)
    await user.type(days, '14, 3, 0')
    await user.tab()
    await waitFor(() => expect(server.patches).toEqual([{ path: '/vault/kinds/k1', body: { reminder_days: [14, 3, 0] } }]))
    await user.clear(days)
    await user.type(days, '14, soon')
    await user.tab()
    expect(await within(cards[0]).findByRole('alert')).toHaveTextContent(/whole numbers of days/)
    expect(server.patches).toHaveLength(1)
  })

  it('only a company\'s own kind can be put away, and the standard ones have no such button', async () => {
    const user = userEvent.setup()
    view()
    const cards = await screen.findAllByTestId('kind-card')
    expect(within(cards[0]).queryByRole('button', { name: /Put this kind away/ })).not.toBeInTheDocument()
    await user.click(within(cards[1]).getByRole('button', { name: /Put this kind away/ }))
    await waitFor(() => expect(server.patches).toEqual([{ path: '/vault/kinds/k2', body: { is_active: false } }]))
  })

  it('shows the server\'s sentence when it refuses', async () => {
    const user = userEvent.setup()
    server.refuse = 'There is already a kind of document with this name. Choose another name.'
    view()
    await user.type(await screen.findByLabelText('Name', { selector: 'form input' }), 'Permit')
    await user.click(screen.getByRole('button', { name: 'Create' }))
    expect(await screen.findByText(/already a kind of document with this name/)).toBeInTheDocument()
  })

  it('keeps Create off until there is a name, and says so', async () => {
    const user = userEvent.setup()
    view()
    const create = await screen.findByRole('button', { name: 'Create' })
    expect(create).toBeDisabled()
    expect(screen.getByText('Type a name to create the kind.')).toBeInTheDocument()
    await user.type(screen.getByLabelText('Name', { selector: 'form input' }), 'Drone licence')
    expect(create).toBeEnabled()
    await user.click(create)
    await waitFor(() => expect(server.posts).toEqual([{ path: '/vault/kinds', body: { name: 'Drone licence', has_expiry: true, reminder_days: [60, 30, 14, 7], remind_after: true, notify_admins: false } }]))
  })
})


describe('deleting a kind of document', () => {
  it('offers Delete on a built-in kind too, and says what the app does once it is gone', async () => {
    const user = userEvent.setup()
    view()
    const cards = await screen.findAllByTestId('kind-card')
    await user.click(within(cards[0]).getByTestId('kind-delete'))
    const text = (await screen.findByRole('dialog')).textContent ?? ''
    expect(text).toContain('Delete the kind “Permit”?')
    expect(text).toContain('2 documents use this kind')
    expect(text).toContain('This is a built-in kind')
    expect(text).toContain('Photo button')
    expect(text).toContain('does not come back')
  })

  it('deletes a kind nobody uses after one plain question, without asking the server for a confirmation flag', async () => {
    const user = userEvent.setup()
    view()
    const cards = await screen.findAllByTestId('kind-card')
    await user.click(within(cards[1]).getByTestId('kind-delete'))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('Delete the kind “Crew visa”?')).toBeInTheDocument()
    expect(within(dialog).getByText('No document uses this kind, so nothing else changes.')).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Delete kind' }))
    await waitFor(() => expect(server.deletes).toEqual(['/vault/kinds/k2']))
    await waitFor(() => expect(screen.queryByText('Crew visa')).toBeNull())
  })

  it('says how many documents lose the kind, that none is deleted, and what becomes of the reminders', async () => {
    const user = userEvent.setup()
    server.kinds = [
      kind({}),
      kind({ id: 'k2', key: 'custom_ab12cd34', name: 'Crew visa', is_system: false, in_use: 3, in_use_dated: 2, notify_admins: true }),
    ]
    view()
    const cards = await screen.findAllByTestId('kind-card')
    await user.click(within(cards[1]).getByTestId('kind-delete'))
    const dialog = await screen.findByRole('dialog')
    const text = dialog.textContent ?? ''
    expect(text).toContain('3 documents use this kind. No document is deleted')
    expect(text).toContain('“No kind” in the kind filter')
    expect(text).toContain('2 of them have a valid-until date')
    expect(text).toContain('60, 30, 14, 7 before, and once after')
    expect(text).toContain('Owners and admins are no longer told as well')
    expect(server.deletes).toEqual([])  // nothing was sent by reading the warning
    await user.click(within(dialog).getByRole('button', { name: 'Delete kind' }))
    await waitFor(() => expect(server.deletes).toEqual(['/vault/kinds/k2?confirm_in_use=true']))
  })

  it('says nothing about reminders or admins when no document of the kind carries a date', async () => {
    const user = userEvent.setup()
    server.kinds = [kind({}), kind({ id: 'k2', key: 'custom_ab12cd34', name: 'Crew visa', is_system: false, in_use: 1, in_use_dated: 0, notify_admins: true })]
    view()
    const cards = await screen.findAllByTestId('kind-card')
    await user.click(within(cards[1]).getByTestId('kind-delete'))
    const text = (await screen.findByRole('dialog')).textContent ?? ''
    expect(text).toContain('1 document uses this kind')
    expect(text).not.toContain('valid-until')
    expect(text).not.toContain('Owners and admins')
  })

  it('keeps the dialog open and says why when the server refuses', async () => {
    const user = userEvent.setup()
    view()
    const cards = await screen.findAllByTestId('kind-card')
    await user.click(within(cards[1]).getByTestId('kind-delete'))
    server.refuse = '2 documents use this kind. Confirm to delete the kind.'
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Delete kind' }))
    expect(await screen.findByText('2 documents use this kind. Confirm to delete the kind.')).toBeInTheDocument()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })
})
