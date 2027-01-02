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
    patches: [] as { path: string; body: Record<string, unknown> }[],
    kinds: { kinds: [] } as Record<string, unknown>,
    deletes: [] as string[],
    found: [] as Record<string, unknown>[],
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
      if (path.startsWith('/vault/kinds')) return server.kinds
      if (path.startsWith('/vault/search')) return { files: server.found }
      if (path.startsWith('/vault/folders/')) return server.details[path.split('/').pop() as string]
      if (path.startsWith('/vault/files/') && path.includes('/link')) return { url: '/files/object/file.pdf?token=t', expires_in_seconds: 300, inline: true }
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
    patch: vi.fn(async (path: string, body: Record<string, unknown>) => {
      server.patches.push({ path, body })
      if (path.startsWith('/vault/files/')) {
        const id = path.split('/')[3]
        server.fileDetails[id] = { ...server.fileDetails[id], ...body }
        return server.fileDetails[id]
      }
      return {}
    }),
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
    project_id: 'p1', can_edit: true, can_download: true, ...over,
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
  useCompanyStore.setState({ activeCompanyId: 'c1', companies: [{ id: 'c1', role, permissions: ['vault.view', 'vault.edit', 'parties.view'] }], loaded: true } as never)
  return render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      <ToastProvider>
        <VaultBrowser projectId={projectId} />
      </ToastProvider>
    </SWRConfig>,
  )
}

const STANDARD_KINDS = ['permit', 'contract', 'insurance', 'location_agreement', 'release', 'risk_assessment', 'quote_received', 'photo', 'reference', 'other'].map((key, i) => ({
  id: `std${i}`, key, name: null, is_system: true, has_expiry: false, reminder_days: [60, 30, 14, 7], remind_after: true, notify_admins: false,
  is_active: true, in_use: 0, in_use_dated: 0,
}))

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
  server.patches = []
  server.kinds = { kinds: STANDARD_KINDS, default_reminder_days: [60, 30, 14, 7] }
  server.found = []
  window.history.replaceState(null, '', '/')
})

describe('documents without a kind', () => {
  it('can be found with the "No kind" filter, and are named "No kind", not by their raw key', async () => {
    const user = userEvent.setup()
    server.found = [file({ id: 'orphan', name: 'visa-scan.pdf', kind: 'untagged' })]
    view()
    await user.selectOptions(await screen.findByLabelText('Kind'), 'untagged')
    await waitFor(() => expect(server.gets.some((g) => g.startsWith('/vault/search') && g.includes('kind=untagged'))).toBe(true))
    expect(await screen.findByText('visa-scan.pdf')).toBeInTheDocument()
    expect(screen.getByText(/No kind · /)).toBeInTheDocument()
    expect(screen.queryByText(/untagged/)).toBeNull()
  })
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

  it('files an upload without a kind when the kind the folder would suggest was deleted', async () => {
    const user = userEvent.setup()
    server.kinds = { kinds: STANDARD_KINDS.filter((k) => k.key !== 'photo'), default_reminder_days: [60, 30, 14, 7] }
    view()
    await user.click(await screen.findByRole('button', { name: /Images/ }))
    await waitFor(() => expect(server.gets.some((g) => g.startsWith('/vault/kinds'))).toBe(true))
    await user.upload(await screen.findByTestId('vault-photo-input'), new File(['x'], 'set.jpg', { type: 'image/jpeg' }))
    await waitFor(() => expect(server.uploads).toEqual([{ path: '/vault/folders/images/files', name: 'set.jpg', kind: 'untagged' }]))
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
    server.fileDetails.file1 = { ...(server.fileDetails.file1 as object), can_edit: false, can_download: false } as never
    view()
    await user.click(await screen.findByRole('button', { name: /Permits/ }))
    await user.click(await screen.findByText('Drone permit.pdf'))
    const sheet = await screen.findByRole('dialog')
    expect(await within(sheet).findByText(/look at this document here, but not change, download or email it/)).toBeInTheDocument()
    expect(within(sheet).getByRole('button', { name: 'Delete' })).toBeDisabled()
    expect(within(sheet).getByRole('button', { name: 'Upload new version' })).toBeDisabled()
  })

  it('offers a view-only person no download and no email, only Open for what the app can show', async () => {
    const user = userEvent.setup()
    server.fileDetails.file1 = {
      ...(server.fileDetails.file1 as object), can_edit: false, can_download: false,
      versions: [
        { version_no: 2, size_bytes: 5, content_type: 'text/csv', original_name: 'a.csv', uploaded_at: NOW, uploaded_by: 'Anna', previewable: false },
        { version_no: 1, size_bytes: 120_000, content_type: 'application/pdf', original_name: 'p.pdf', uploaded_at: NOW, uploaded_by: 'Anna', previewable: true },
      ],
    } as never
    view()
    await user.click(await screen.findByRole('button', { name: /Permits/ }))
    await user.click(await screen.findByText('Drone permit.pdf'))
    const sheet = await screen.findByRole('dialog')
    await within(sheet).findByText(/look at this document here/)
    expect(within(sheet).getByRole('button', { name: 'Open' })).toBeInTheDocument()
    expect(within(sheet).queryByRole('button', { name: 'Download' })).toBeNull()
    expect(within(sheet).queryByRole('button', { name: /Download version/ })).toBeNull()
    expect(within(sheet).queryByRole('button', { name: /^Email/ })).toBeNull()
    expect(within(sheet).getByRole('button', { name: 'Open version 1' })).toBeInTheDocument()
    expect(within(sheet).queryByRole('button', { name: 'Open version 2' })).toBeNull()
    expect(within(sheet).getByText('Cannot be shown here')).toBeInTheDocument()
  })

  it('a person who may download still gets Download and a download for every version', async () => {
    const user = userEvent.setup()
    view()
    await user.click(await screen.findByRole('button', { name: /Permits/ }))
    await user.click(await screen.findByText('Drone permit.pdf'))
    const sheet = await screen.findByRole('dialog')
    expect(await within(sheet).findByRole('button', { name: 'Download' })).toBeInTheDocument()
    expect(within(sheet).getByRole('button', { name: 'Download version 1' })).toBeInTheDocument()
  })

})


describe('kinds, reminders and who is told', () => {
  const kind = (over: Record<string, unknown>) => ({
    id: 'k1', key: 'permit', name: null, is_system: true, has_expiry: true, reminder_days: [60, 30, 7, 0], remind_after: true,
    notify_admins: false, is_active: true, in_use: 0, ...over,
  })
  const twoVersions = () => ({
    ...file({ version_no: 2, expires_on: '2027-02-01', can_edit: true, owner_user_id: 'u1', owner_name: 'Anna Berger' }),
    versions: [
      { version_no: 2, size_bytes: 2000, content_type: 'application/pdf', original_name: 'v2.pdf', uploaded_at: NOW, uploaded_by: 'Anna', note: 'Renewed' },
      { version_no: 1, size_bytes: 1000, content_type: 'application/pdf', original_name: 'v1.pdf', uploaded_at: NOW, uploaded_by: 'Anna', note: null },
    ],
    path: [],
  })

  async function openFile(user: ReturnType<typeof userEvent.setup>) {
    await user.click(await screen.findByRole('button', { name: /Permits/ }))
    await user.click(await screen.findByText('Drone permit.pdf'))
    return screen.findByRole('dialog')
  }

  it('edits the CURRENT version (the newest, which the API lists first), not the oldest', async () => {
    const user = userEvent.setup()
    server.fileDetails.file1 = twoVersions()
    view()
    const sheet = await openFile(user)
    const dates = await within(sheet).findByLabelText('Valid until')
    await user.clear(dates)
    await user.type(dates, '2027-06-01')
    await user.click(within(sheet).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(server.patches.some((p) => p.path === '/vault/files/file1/versions/2')).toBe(true))
    expect(server.patches.some((p) => p.path === '/vault/files/file1/versions/1')).toBe(false)
    const rows = within(sheet).getAllByRole('listitem')
    expect(within(rows[0]).getByText(/Version 2/)).toBeInTheDocument()
  })

  it('marks a document no longer needed with one tick, and names a company\'s own kind', async () => {
    const user = userEvent.setup()
    server.kinds = { kinds: [kind({ id: 'k9', key: 'custom_ab12cd34', name: 'Crew visa', is_system: false })] }
    server.fileDetails.file1 = { ...twoVersions(), kind: 'custom_ab12cd34' }
    view()
    const sheet = await openFile(user)
    expect(await within(sheet).findByText('Crew visa', { selector: 'span' })).toBeInTheDocument()
    await user.click(within(sheet).getByRole('checkbox', { name: /No longer needed/ }))
    await waitFor(() => expect(server.patches).toContainEqual({ path: '/vault/files/file1', body: { no_longer_needed: true } }))
  })

  it('warns, in amber, that a document runs out before the last shoot day, and asks for a date when the kind needs one', async () => {
    const user = userEvent.setup()
    server.kinds = { kinds: [kind({})] }
    server.details.permits = detail(PERMITS, { files: [file({ ends_before_shoot: '2027-05-10' })] })
    server.fileDetails.file1 = { ...twoVersions(), expires_on: null, valid_from: null, ends_before_shoot: null }
    view()
    await user.click(await screen.findByRole('button', { name: /Permits/ }))
    expect(await screen.findByText(/Runs out before the last shoot day/)).toBeInTheDocument()
    await user.click(screen.getByText('Drone permit.pdf'))
    expect(await screen.findByText(/usually has a valid-until date/)).toBeInTheDocument()
  })

  it('lets only an owner or admin choose who is told, and shows everybody else who it is', async () => {
    const user = userEvent.setup()
    server.fileDetails.file1 = twoVersions()
    view('producer')
    const sheet = await openFile(user)
    expect(await within(sheet).findByText('Anna Berger')).toBeInTheDocument()
    expect(within(sheet).queryByLabelText('Told when it runs out')).not.toBeInTheDocument()
  })

  it('opens the document named in the address, as a notification link does', async () => {
    window.history.replaceState(null, '', '/?folder=permits&file=file1')
    server.fileDetails.file1 = twoVersions()
    view()
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
    expect(await screen.findByText('Versions')).toBeInTheDocument()
  })
})


describe('addresses the API hands out', () => {
  it('draws a thumbnail and opens a download on the API\'s own origin, not on the web page\'s', async () => {
    const user = userEvent.setup()
    server.details.images = detail(IMAGES, { files: [file({ id: 'pic', folder_id: 'images', name: 'set.jpg', content_type: 'image/jpeg', thumb_url: '/files/object/thumb.webp?token=t' })] })
    server.fileDetails.pic = { ...file({ id: 'pic', name: 'set.jpg', content_type: 'application/pdf' }), versions: [{ version_no: 1, size_bytes: 1, content_type: 'image/jpeg', original_name: 'set.jpg', uploaded_at: NOW, uploaded_by: null, note: null }], path: [] }
    const popup = { location: { href: '' }, close: vi.fn() }
    vi.spyOn(window, 'open').mockReturnValue(popup as never)
    view()
    await user.click(await screen.findByRole('button', { name: /Images/ }))
    const row = await screen.findByText('set.jpg')
    const thumb = row.closest('button')!.querySelector('img')!
    const origin = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'
    expect(thumb.getAttribute('src')).toBe(`${origin}/files/object/thumb.webp?token=t`)
    await user.click(row)
    const sheet = await screen.findByRole('dialog')
    await user.click(await within(sheet).findByRole('button', { name: 'Download' }))
    await waitFor(() => expect(popup.location.href).toBe(`${origin}/files/object/file.pdf?token=t`))
  })
})
