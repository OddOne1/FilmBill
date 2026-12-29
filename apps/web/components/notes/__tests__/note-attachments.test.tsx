/**
 * Documents on a note (vault V3b). Driven the way a person drives it: pick a
 * stored document or a photo, send, and read what reached the API. A note
 * shows a document only as far as its reader may open it.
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
    files: [] as Record<string, unknown>[],
    folders: [] as Record<string, unknown>[],
    posts: [] as { path: string; body: Record<string, unknown> }[],
    patches: [] as { path: string; body: Record<string, unknown> }[],
    uploads: [] as { path: string; name: string; kind: string | null }[],
    FakeApiError,
  }
})

vi.mock('@/lib/api', () => ({
  ApiError: server.FakeApiError,
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  api: {
    get: vi.fn(async (path: string) => {
      if (path.includes('/notes/people')) return { people: [] }
      if (path.startsWith('/vault/search')) return { files: server.files }
      if (path === '/projects/p1/vault') return { folders: server.folders, needs_setup: false, can_set_up: true }
      return { notes: server.notes }
    }),
    post: vi.fn(async (path: string, body: Record<string, unknown>) => {
      server.posts.push({ path, body })
      return {}
    }),
    patch: vi.fn(async (path: string, body: Record<string, unknown>) => {
      server.patches.push({ path, body })
      return {}
    }),
    upload: vi.fn(async (path: string, form: FormData) => {
      const file = form.get('file') as File
      server.uploads.push({ path, name: file.name, kind: form.get('kind') as string | null })
      return { file: { id: 'new1', name: file.name, thumb_url: '/files/object/t.webp?token=x', content_type: 'image/jpeg' }, duplicates: [] }
    }),
    delete: vi.fn(async () => undefined),
  },
}))
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => '/projects/p1',
}))

import { useCompanyStore } from '@/stores/company-store'
import { NotesTab } from '../notes-tab'

const PROJECT = { id: 'p1', name: 'Spot Sommer' } as never
const STOPS = [] as never
const WORDS = { word: 'Stop', words: 'Stops' }

function note(over: Record<string, unknown>) {
  return {
    id: 'n1', project_id: 'p1', stop_id: null, day_stop_id: null, day_id: null, day_date: null, day_removed: false,
    parent_id: null, author: { id: 'u1', name: 'Anna Berger', former: false }, body: 'Hello',
    parts: [{ kind: 'text', text: 'Hello', user_id: null, former: false }], management_only: false,
    created_at: '2026-12-18T10:00:00Z', edited_at: null, removed: false, can_edit: false, can_remove: false, attachments: [], ...over,
  }
}

const PHOTO = { id: 'a1', status: 'ok', file_id: 'f1', folder_id: 'images', name: 'recce.jpg', content_type: 'image/jpeg', size_bytes: 10, thumb_url: '/files/object/recce.webp?token=t' }
const IMAGES = { id: 'images', template_key: 'images', level: 'manage', name: 'Images' }

function view(role = 'owner') {
  useCompanyStore.setState({ activeCompanyId: 'c1', companies: [{ id: 'c1', role, permissions: [] }], loaded: true } as never)
  return render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      <NotesTab project={PROJECT} stops={STOPS} words={WORDS} stopFilter="" />
    </SWRConfig>,
  )
}

beforeEach(() => {
  server.notes = []
  server.files = [{ id: 'f9', name: 'Drone permit.pdf', content_type: 'application/pdf', folder_name: 'Permits', thumb_url: null }]
  server.folders = [IMAGES]
  server.posts = []
  server.patches = []
  server.uploads = []
})

describe('what a note carries', () => {
  it('shows a document with its thumbnail and a link to it, and says what it cannot show without naming it', async () => {
    server.notes = [
      note({
        attachments: [
          PHOTO,
          { id: 'a2', status: 'hidden', file_id: null, folder_id: null, name: null, content_type: null, size_bytes: null, thumb_url: null },
          { id: 'a3', status: 'removed', file_id: null, folder_id: null, name: null, content_type: null, size_bytes: null, thumb_url: null },
        ],
      }),
    ]
    view()
    const list = await screen.findByTestId('note-attachments')
    const link = within(list).getByRole('link', { name: /recce\.jpg/ })
    expect(link).toHaveAttribute('href', '/projects/p1?tab=documents&sub=files&folder=images&file=f1')
    const origin = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'
    expect(link.querySelector('img')?.getAttribute('src')).toBe(`${origin}/files/object/recce.webp?token=t`)
    expect(within(list).getByText('A file you cannot open')).toBeInTheDocument()
    expect(within(list).getByText('File removed')).toBeInTheDocument()
  })
})

describe('writing a note with documents', () => {
  it('attaches a stored document that was searched for, and sends its id', async () => {
    const user = userEvent.setup()
    view()
    await user.click(await screen.findByRole('button', { name: 'Document' }))
    await user.type(await screen.findByRole('textbox', { name: 'Search your documents' }), 'drone')
    await user.click(await screen.findByRole('button', { name: /Drone permit\.pdf/ }))
    expect(screen.getByRole('list', { name: 'Documents for this note' })).toHaveTextContent('Drone permit.pdf')
    await user.type(screen.getByRole('textbox', { name: /Write a note/i }), 'Permit is in.')
    await user.click(screen.getByRole('button', { name: /^Send$/ }))
    await waitFor(() => expect(server.posts[0]?.body).toMatchObject({ body: 'Permit is in.', attachment_ids: ['f9'] }))
  })

  it('takes a document off again before sending', async () => {
    const user = userEvent.setup()
    view()
    await user.click(await screen.findByRole('button', { name: 'Document' }))
    await user.click(await screen.findByRole('button', { name: /Drone permit\.pdf/ }))
    await user.click(screen.getByRole('button', { name: 'Take Drone permit.pdf off this note' }))
    await user.type(screen.getByRole('textbox', { name: /Write a note/i }), 'Never mind.')
    await user.click(screen.getByRole('button', { name: /^Send$/ }))
    await waitFor(() => expect(server.posts[0]?.body).toMatchObject({ attachment_ids: [] }))
  })

  it('stores a photo in the Images folder and attaches it in one step; a note of only a photo is allowed', async () => {
    const user = userEvent.setup()
    view()
    await screen.findByRole('button', { name: 'Photo' })
    await user.upload(screen.getByTestId('note-photo-input'), new File(['x'], 'set.jpg', { type: 'image/jpeg' }))
    await waitFor(() => expect(server.uploads).toEqual([{ path: '/vault/folders/images/files', name: 'set.jpg', kind: 'photo' }]))
    await user.click(screen.getByRole('button', { name: /^Send$/ }))
    await waitFor(() => expect(server.posts[0]?.body).toMatchObject({ body: '', attachment_ids: ['new1'] }))
  })

  it('says why a photo cannot be added when the person may not write to the Images folder', async () => {
    const user = userEvent.setup()
    server.folders = [{ ...IMAGES, level: 'view' }]
    view('staff')
    await screen.findByRole('button', { name: 'Photo' })
    await user.upload(screen.getByTestId('note-photo-input'), new File(['x'], 'set.jpg', { type: 'image/jpeg' }))
    expect(await screen.findByRole('alert')).toHaveTextContent("You may not add pictures to this project's Images folder")
    expect(server.uploads).toEqual([])
  })

  it('still refuses a note with neither text nor a document, in words', async () => {
    const user = userEvent.setup()
    view()
    await user.click(await screen.findByRole('button', { name: /^Send$/ }))
    expect(await screen.findByRole('alert')).toHaveTextContent('This note is empty')
    expect(server.posts).toEqual([])
  })
})

describe('editing a note with documents', () => {
  it('keeps the documents it shows and sends their ids with the new text', async () => {
    const user = userEvent.setup()
    server.notes = [note({ can_edit: true, attachments: [PHOTO] })]
    view()
    const card = await screen.findByTestId('note')
    await user.click(within(card).getByRole('button', { name: /Edit/ }))
    expect(within(await screen.findByRole('list', { name: 'Documents for this note' })).getByText('recce.jpg')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /^Save$/ }))
    await waitFor(() => expect(server.patches).toEqual([{ path: '/projects/p1/notes/n1', body: { body: 'Hello', attachment_ids: ['f1'] } }]))
  })
})
