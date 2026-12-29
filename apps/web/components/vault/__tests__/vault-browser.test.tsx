/**
 * Documents (the vault, V1). Driven the way a person drives it: open a
 * folder, add a file, share a folder. The API is a small fake that remembers
 * what it was asked, so each test reads what actually reached the server.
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
    list: { folders: [], needs_setup: false, can_set_up: true } as Record<string, unknown>,
    details: {} as Record<string, Record<string, unknown>>,
    fileDetails: {} as Record<string, Record<string, unknown>>,
    people: { people: [], roles: [] } as Record<string, unknown>,
    gets: [] as string[],
    posts: [] as { path: string; body: unknown }[],
    puts: [] as { path: string; body: unknown }[],
    deletes: [] as string[],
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
      server.gets.push(path)
      if (path === '/vault/people') return server.people
      if (path.startsWith('/vault/folders/')) return server.details[path.split('/').pop() as string]
      if (path.startsWith('/vault/files/') && path.includes('/link')) return { url: 'https://store.example/x', expires_in_seconds: 300, inline: true }
      if (path.startsWith('/vault/files/')) return server.fileDetails[path.split('/').pop() as string]
      return server.list
    }),
    post: vi.fn(async (path: string, body: unknown) => {
      server.posts.push({ path, body })
      if (path.endsWith('/vault/open')) {
        server.list = { ...server.list, needs_setup: false }
        return server.list
      }
      return {}
    }),
    put: vi.fn(async (path: string, body: unknown) => {
      server.puts.push({ path, body })
      return server.details[path.split('/')[3]]
    }),
    patch: vi.fn(async () => ({})),
    delete: vi.fn(async (path: string) => {
      server.deletes.push(path)
    }),
    upload: vi.fn(async (path: string, form: FormData) => {
      const file = form.get('file') as File
      server.uploads.push({ path, name: file.name, kind: form.get('kind') as string | null })
      return { file: { id: 'new' }, duplicates: [] }
    }),
  },
}))
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => '/projects/p1',
}))

import { useCompanyStore } from '@/stores/company-store'
import { ToastProvider } from '@/components/shared/toast'
import { VaultBrowser } from '../vault-browser'

const NOW = '2026-12-29T10:00:00Z'

function folder(over: Record<string, unknown>) {
  return {
    id: 'f', parent_id: null, kind: 'folder', name: 'x', template_key: null, project_id: 'p1', stop_id: null, restricted: false,
    level: 'edit', entry_point: false, file_count: 0, expired_count: 0, soon_count: 0, position: 0, ...over,
  }
}

function file(over: Record<string, unknown>) {
  return {
    id: 'file1', folder_id: 'permits', name: 'Drone permit.pdf', kind: 'permit', party_id: null, party_name: null, tags: [], notes: null,
    version_no: 1, size_bytes: 120_000, content_type: 'application/pdf', valid_from: null, expires_on: null, expiry_state: 'none',
    thumb_url: null, previewable: true, uploaded_by: 'Anna', created_at: NOW, updated_at: NOW, deleted_at: null, folder_name: null,
    project_id: 'p1', can_edit: true, ...over,
  }
}

const ROOT = folder({ id: 'root', kind: 'project_root', name: '2026-007 Spot Sommer', level: 'manage' })
const PERMITS = folder({ id: 'permits', parent_id: 'root', name: 'Permits', template_key: 'permits', restricted: true, level: 'manage', file_count: 1, expired_count: 1 })
const IMAGES = folder({ id: 'images', parent_id: 'root', name: 'Images', template_key: 'images', level: 'manage', position: 4 })

function detail(f: Record<string, unknown>, over: Record<string, unknown> = {}) {
  return {
    folder: f, path: [{ id: 'root', name: ROOT.name, kind: 'project_root', template_key: null, openable: true }, ...(f.id === 'root' ? [] : [{ id: f.id, name: f.name, kind: 'folder', template_key: f.template_key, openable: true }])],
    children: [], files: [], audience: 3, access: [], can_edit: f.level !== 'view', can_manage: f.level === 'manage', ...over,
  }
}

function view(role = 'owner', projectId: string | undefined = 'p1') {
  useCompanyStore.setState({ activeCompanyId: 'c1', companies: [{ id: 'c1', role }], loaded: true } as never)
  return render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      <ToastProvider>
        <VaultBrowser projectId={projectId} />
      </ToastProvider>
    </SWRConfig>,
  )
}

beforeEach(() => {
  server.list = { folders: [ROOT, PERMITS, IMAGES], needs_setup: false, can_set_up: true }
  server.details = {
    root: detail(ROOT, { children: [PERMITS, IMAGES] }),
    permits: detail(PERMITS, { files: [file({ expires_on: '2026-11-01', expiry_state: 'expired' })] }),
    images: detail(IMAGES),
  }
  server.fileDetails = { file1: { ...file({}), versions: [{ version_no: 1, size_bytes: 120_000, content_type: 'application/pdf', original_name: 'p.pdf', uploaded_at: NOW, uploaded_by: 'Anna' }], path: [] } }
  server.people = { people: [{ user_id: 'u1', name: 'Anna Berger', role: 'producer' }], roles: ['owner', 'admin', 'accountant', 'producer', 'staff', 'tax_advisor'] }
  server.gets = []
  server.posts = []
  server.puts = []
  server.deletes = []
  server.uploads = []
})

describe('a project\'s Files tab', () => {
  it('opens on the project folder, shows the template folders by their translated names, and marks a restricted one', async () => {
    view()
    expect(await screen.findByRole('button', { name: /Permits/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Images/ })).toBeInTheDocument()
    expect(screen.getByText('1 expired')).toBeInTheDocument()
    expect(server.gets).toContain('/projects/p1/vault')
    expect(server.gets).toContain('/vault/folders/root')
  })

  it('opens a folder and lists its files with the expiry', async () => {
    const user = userEvent.setup()
    view()
    await user.click(await screen.findByRole('button', { name: /Permits/ }))
    expect(await screen.findByText('Drone permit.pdf')).toBeInTheDocument()
    expect(screen.getByText(/Expired/)).toBeInTheDocument()
  })

  it('uploads into the folder on screen, kind taken from the folder, and reloads the folder afterwards', async () => {
    const user = userEvent.setup()
    view()
    await user.click(await screen.findByRole('button', { name: /Images/ }))
    const input = await screen.findByTestId('vault-photo-input')
    const before = server.gets.filter((p) => p === '/vault/folders/images').length
    await user.upload(input, new File(['x'], 'set.jpg', { type: 'image/jpeg' }))
    await waitFor(() => expect(server.uploads).toEqual([{ path: '/vault/folders/images/files', name: 'set.jpg', kind: 'photo' }]))
    await waitFor(() => expect(server.gets.filter((p) => p === '/vault/folders/images').length).toBeGreaterThan(before))
  })

  it('says why Add is dead in a folder the person may only view', async () => {
    const user = userEvent.setup()
    const viewOnly = folder({ id: 'permits', parent_id: 'root', name: 'Permits', template_key: 'permits', level: 'view' })
    server.list = { folders: [ROOT, viewOnly], needs_setup: false, can_set_up: false }
    server.details = { root: detail(ROOT, { children: [viewOnly] }), permits: detail(viewOnly) }
    view('staff')
    await user.click(await screen.findByRole('button', { name: /Permits/ }))
    const add = await screen.findByRole('button', { name: 'Add file' })
    expect(add).toBeDisabled()
    expect(screen.getByText(/look at this folder but not add to it/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Access' })).not.toBeInTheDocument()
  })

  it('offers to set up a project that has no folders, and posts to the project route', async () => {
    const user = userEvent.setup()
    server.list = { folders: [], needs_setup: true, can_set_up: true }
    view()
    await user.click(await screen.findByRole('button', { name: 'Set up documents' }))
    await waitFor(() => expect(server.posts).toEqual([{ path: '/projects/p1/vault/open', body: {} }]))
  })

  it('does not offer set-up to someone who may not, and says who can', async () => {
    server.list = { folders: [], needs_setup: true, can_set_up: false }
    view('staff')
    expect(await screen.findByText(/needs to set this up first/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Set up documents' })).not.toBeInTheDocument()
  })
})

describe('sharing a folder', () => {
  it('restricts it to a chosen role and saves exactly that', async () => {
    const user = userEvent.setup()
    view()
    await user.click(await screen.findByRole('button', { name: /Images/ }))
    await user.click(await screen.findByRole('button', { name: 'Access' }))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('radio', { name: /Restricted/ }))
    await user.selectOptions(within(dialog).getByLabelText('Add a person or role'), 'r:producer')
    await user.click(within(dialog).getByRole('button', { name: 'Save' }))
    await waitFor(() =>
      expect(server.puts).toEqual([{ path: '/vault/folders/images/access', body: { restricted: true, entries: [{ user_id: null, role: 'producer', level: 'view' }] } }]),
    )
  })

  it('never offers owner or admin on the list: they open everything anyway', async () => {
    const user = userEvent.setup()
    view()
    await user.click(await screen.findByRole('button', { name: /Images/ }))
    await user.click(await screen.findByRole('button', { name: 'Access' }))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('radio', { name: /Restricted/ }))
    const select = within(dialog).getByLabelText('Add a person or role')
    expect(within(select).queryByRole('option', { name: 'Owner' })).not.toBeInTheDocument()
    expect(within(select).queryByRole('option', { name: 'Admin' })).not.toBeInTheDocument()
    expect(within(select).getByRole('option', { name: 'Producer' })).toBeInTheDocument()
  })
})

describe('a document', () => {
  it('shows its versions and moves it to the trash only after asking', async () => {
    const user = userEvent.setup()
    view()
    await user.click(await screen.findByRole('button', { name: /Permits/ }))
    await user.click(await screen.findByText('Drone permit.pdf'))
    const sheet = await screen.findByRole('dialog')
    expect(await within(sheet).findByText('Versions')).toBeInTheDocument()
    await user.click(within(sheet).getByRole('button', { name: 'Delete' }))
    expect(server.deletes).toEqual([])
    const confirm = (await screen.findAllByRole('dialog')).find((d) => within(d).queryByText('Delete this document?'))!
    await user.click(within(confirm).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(server.deletes).toEqual(['/vault/files/file1']))
  })

  it('shows a read-only document with its controls off and the reason on screen', async () => {
    const user = userEvent.setup()
    server.fileDetails.file1 = { ...(server.fileDetails.file1 as object), can_edit: false } as never
    view()
    await user.click(await screen.findByRole('button', { name: /Permits/ }))
    await user.click(await screen.findByText('Drone permit.pdf'))
    const sheet = await screen.findByRole('dialog')
    expect(await within(sheet).findByText(/look at this document but not change it/)).toBeInTheDocument()
    expect(within(sheet).getByRole('button', { name: 'Delete' })).toBeDisabled()
    expect(within(sheet).getByRole('button', { name: 'Upload new version' })).toBeDisabled()
  })
})
