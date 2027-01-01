/**
 * A contact's Documents tab and Send on a document (vault V3). Driven the way
 * a person drives it. The API is a small fake that remembers what it was
 * asked, so each test reads what actually reached the server.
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
    files: [] as Record<string, unknown>[],
    folders: [] as Record<string, unknown>[],
    detail: {} as Record<string, unknown>,
    gets: [] as string[],
    posts: [] as { path: string; body: Record<string, unknown> }[],
    patches: [] as { path: string; body: Record<string, unknown> }[],
    deletes: [] as string[],
    uploads: [] as { path: string; name: string; kind: string | null; party: string | null }[],
    kinds: [] as Record<string, unknown>[],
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
      if (path.startsWith('/vault/search')) return { files: server.files }
      if (path.startsWith('/parties?search=')) return { parties: [{ id: 'orf', name: 'ORF' }, { id: 'zdf', name: 'ZDF' }] }
      if (path.startsWith('/vault/kinds')) return { kinds: server.kinds, default_reminder_days: [60, 30, 14, 7] }
      if (path === '/vault/folders') return { folders: server.folders, needs_setup: false, can_set_up: false }
      if (path.includes('/email-draft')) {
        return {
          to: ['anna@orf.example'], suggestions: [], subject: 'offer.pdf', body: 'Hello Anna', attachment_name: 'offer.pdf',
          attachment_bytes: 1200, reply_to: 'me@example.com', from_name: 'Films', earlier: [], warnings: [],
        }
      }
      if (path.includes('/link')) return { url: '/files/object/offer.pdf?token=t', expires_in_seconds: 300, inline: true }
      if (path.startsWith('/vault/files/')) return server.detail
      return {}
    }),
    post: vi.fn(async (path: string, body: Record<string, unknown>) => {
      server.posts.push({ path, body })
      return {}
    }),
    patch: vi.fn(async (path: string, body: Record<string, unknown>) => {
      server.patches.push({ path, body })
      server.detail = { ...server.detail, ...body, party_name: body.party_id ? 'ZDF' : null }
      return server.detail
    }),
    upload: vi.fn(async (path: string, form: FormData) => {
      const file = form.get('file') as File
      server.uploads.push({ path, name: file.name, kind: form.get('kind') as string | null, party: form.get('party_id') as string | null })
      return { file: { id: 'new' }, duplicates: [] }
    }),
    delete: vi.fn(async (path: string) => {
      server.deletes.push(path)
    }),
    download: vi.fn(),
  },
}))
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => '/contacts/orf',
}))

import { useCompanyStore } from '@/stores/company-store'
import { ToastProvider } from '@/components/shared/toast'
import { DocumentsTab } from '@/app/(dashboard)/contacts/[id]/documents-tab'

const NOW = '2026-12-29T10:00:00Z'

function file(over: Record<string, unknown> = {}) {
  return {
    id: 'file1', folder_id: 'quotes', name: 'offer.pdf', kind: 'quote_received', party_id: 'orf', party_name: 'ORF', tags: [], notes: null,
    version_no: 1, size_bytes: 120_000, content_type: 'application/pdf', valid_from: null, expires_on: null, expiry_state: 'none',
    thumb_url: null, previewable: true, uploaded_by: 'Anna', created_at: NOW, updated_at: NOW, deleted_at: null, folder_name: 'Quotes received',
    project_id: 'p1', can_edit: true, can_download: true, no_longer_needed: false, ...over,
  }
}

function folder(over: Record<string, unknown>) {
  return {
    id: 'f', parent_id: null, kind: 'folder', name: 'x', template_key: null, project_id: 'p1', stop_id: null, restricted: false,
    level: 'edit', entry_point: false, file_count: 0, expired_count: 0, soon_count: 0, position: 0, ...over,
  }
}

const ROOT = folder({ id: 'root', kind: 'project_root', name: '2026-007 Spot Sommer', level: 'manage' })
const QUOTES = folder({ id: 'quotes', parent_id: 'root', name: 'Quotes received', template_key: 'quotes_received', level: 'manage' })
const LOOK = folder({ id: 'look', parent_id: 'root', name: 'Contracts', template_key: 'contracts', level: 'view' })

function view(role = 'owner', permissions = ['vault.view', 'vault.edit', 'parties.view']) {
  useCompanyStore.setState({ activeCompanyId: 'c1', companies: [{ id: 'c1', role, permissions }], loaded: true } as never)
  return render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      <ToastProvider>
        <DocumentsTab partyId="orf" />
      </ToastProvider>
    </SWRConfig>,
  )
}

const STANDARD_KINDS = ['permit', 'contract', 'insurance', 'location_agreement', 'release', 'risk_assessment', 'quote_received', 'photo', 'reference', 'other'].map((key, i) => ({
  id: `std${i}`, key, name: null, is_system: true, has_expiry: false, reminder_days: [60, 30, 14, 7], remind_after: true, notify_admins: false,
  is_active: true, in_use: 0, in_use_dated: 0,
}))

beforeEach(() => {
  server.kinds = STANDARD_KINDS
  server.files = [file()]
  server.folders = [ROOT, QUOTES, LOOK]
  server.detail = {
    ...file(), versions: [{ version_no: 1, size_bytes: 120_000, content_type: 'application/pdf', original_name: 'offer.pdf', uploaded_at: NOW, uploaded_by: 'Anna' }],
    path: [], emails: [],
  }
  server.gets = []
  server.posts = []
  server.patches = []
  server.deletes = []
  server.uploads = []
  window.history.replaceState(null, '', '/')
  vi.stubGlobal('fetch', vi.fn(async () => new Response(new Blob(['%PDF']), { status: 200 })))
})

describe("a contact's Documents tab", () => {
  it("asks for this contact's documents and lists them with their folder", async () => {
    view()
    expect(await screen.findByText('offer.pdf')).toBeInTheDocument()
    expect(screen.getByText(/Quotes received/)).toBeInTheDocument()
    expect(server.gets).toContain('/vault/search?party_id=orf')
  })

  it('says so when there is nothing, instead of a blank tab', async () => {
    server.files = []
    view()
    expect(await screen.findByText(/No documents for this contact yet/)).toBeInTheDocument()
  })

  it("adds a document to a folder the person may write to, named by where it is, for this contact", async () => {
    const user = userEvent.setup()
    view()
    await user.click(await screen.findByRole('button', { name: 'Add a document' }))
    const folderSelect = await screen.findByLabelText('Save in folder')
    // The folder that may only be looked at is not offered; the others are named by their path.
    expect(within(folderSelect).getAllByRole('option').map((o) => o.textContent)).toEqual([
      '2026-007 Spot Sommer',
      '2026-007 Spot Sommer › Quotes received',
    ])
    await user.selectOptions(folderSelect, 'quotes')
    await user.upload(screen.getByLabelText('File'), new File(['x'], 'new-offer.pdf', { type: 'application/pdf' }))
    await user.click(screen.getByRole('button', { name: 'Save document' }))
    await waitFor(() =>
      expect(server.uploads).toEqual([{ path: '/vault/folders/quotes/files', name: 'new-offer.pdf', kind: 'quote_received', party: 'orf' }]),
    )
  })

  it('says what is missing when Save is pressed without a file, and offers no Add without a folder to write to', async () => {
    const user = userEvent.setup()
    view()
    await user.click(await screen.findByRole('button', { name: 'Add a document' }))
    await user.click(screen.getByRole('button', { name: 'Save document' }))
    expect(await screen.findByText('Choose a file first.')).toBeInTheDocument()
    expect(server.uploads).toEqual([])
  })

  it('has no Add button when the person may only look at every folder', async () => {
    server.folders = [{ ...LOOK }]
    view('tax_advisor')
    await screen.findByText('offer.pdf')
    expect(screen.queryByRole('button', { name: 'Add a document' })).toBeNull()
  })
})

describe('sending a stored document', () => {
  it('opens the review window with the document prefilled and sends exactly what it shows', async () => {
    const user = userEvent.setup()
    view()
    await user.click(await screen.findByText('offer.pdf'))
    const sheet = await screen.findByRole('dialog')
    await user.click(await within(sheet).findByTestId('pm-email'))
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'Email subject' })).toHaveValue('offer.pdf'))
    expect(server.gets).toContain('/vault/files/file1/email-draft')
    await user.click(screen.getByRole('button', { name: /^Send$/ }))
    await waitFor(() =>
      expect(server.posts).toEqual([
        { path: '/vault/files/file1/send-email', body: expect.objectContaining({ to: ['anna@orf.example'], subject: 'offer.pdf', body: 'Hello Anna' }) },
      ]),
    )
  })

  it('offers no Send on a document the person may only look at', async () => {
    const user = userEvent.setup()
    server.detail = { ...server.detail, can_edit: false, can_download: false }
    view('tax_advisor')
    await user.click(await screen.findByText('offer.pdf'))
    const sheet = await screen.findByRole('dialog')
    expect(await within(sheet).findByText(/look at this document here, but not change, download or email it/)).toBeInTheDocument()
    expect(within(sheet).queryByTestId('pm-email')).toBeNull()
    expect(within(sheet).queryByRole('button', { name: 'Download' })).toBeNull()
  })

  it('says what became of the last send', async () => {
    const user = userEvent.setup()
    server.detail = {
      ...server.detail,
      emails: [{ id: 'e1', at: '2026-12-29T09:00:00Z', version: 1, status: 'sent', to: 'anna@orf.example', user_name: 'Mathias', detail: null, attempts: 1 }],
    }
    view()
    await user.click(await screen.findByText('offer.pdf'))
    const sheet = await screen.findByRole('dialog')
    expect((await within(sheet).findByTestId('pm-status')).textContent).toMatch(/anna@orf\.example/)
  })
})

describe('linking a document to a contact', () => {
  it('finds the contact by name, saves it on the document, and can take it off again', async () => {
    const user = userEvent.setup()
    server.detail = { ...server.detail, party_id: null, party_name: null }
    view()
    await user.click(await screen.findByText('offer.pdf'))
    const sheet = await screen.findByRole('dialog')
    await user.type(await within(sheet).findByRole('textbox', { name: 'Find a contact' }), 'zd')
    await user.click(await within(sheet).findByRole('button', { name: 'ZDF' }))
    await waitFor(() => expect(server.patches).toEqual([{ path: '/vault/files/file1', body: { party_id: 'zdf' } }]))
    expect(await within(sheet).findByTestId('vault-contact')).toHaveTextContent('ZDF')
    await user.click(within(sheet).getByRole('button', { name: 'Remove contact' }))
    await waitFor(() => expect(server.patches[1]).toEqual({ path: '/vault/files/file1', body: { party_id: null } }))
  })

  it('shows the contact as plain text to a person who may not see contacts, with no lookup that would be refused', async () => {
    const user = userEvent.setup()
    view('staff', ['vault.view', 'vault.edit'])
    await user.click(await screen.findByText('offer.pdf'))
    const sheet = await screen.findByRole('dialog')
    expect(await within(sheet).findByText('ORF')).toBeInTheDocument()
    expect(within(sheet).queryByRole('textbox', { name: 'Find a contact' })).toBeNull()
  })
})

describe('a document that notes carry', () => {
  it('says how many notes use it, and deleting asks with that count and then confirms to the server', async () => {
    const user = userEvent.setup()
    server.detail = { ...server.detail, attached_notes: 2 }
    view()
    await user.click(await screen.findByText('offer.pdf'))
    const sheet = await screen.findByRole('dialog')
    expect(await within(sheet).findByText('Used in notes: 2')).toBeInTheDocument()
    await user.click(within(sheet).getByRole('button', { name: /Delete/ }))
    const ask = await screen.findAllByRole('dialog')
    expect(ask.at(-1)).toHaveTextContent('used in notes: 2')
    await user.click(within(ask.at(-1) as HTMLElement).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(server.deletes).toEqual(['/vault/files/file1?confirm_attached=true']))
  })

  it('deletes a document no note carries without the confirmation parameter', async () => {
    const user = userEvent.setup()
    view()
    await user.click(await screen.findByText('offer.pdf'))
    const sheet = await screen.findByRole('dialog')
    await user.click(await within(sheet).findByRole('button', { name: /Delete/ }))
    const ask = await screen.findAllByRole('dialog')
    await user.click(within(ask.at(-1) as HTMLElement).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(server.deletes).toEqual(['/vault/files/file1']))
  })
})
