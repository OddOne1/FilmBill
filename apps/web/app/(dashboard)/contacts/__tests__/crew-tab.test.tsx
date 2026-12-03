import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: {
    get: vi.fn(),
    post: vi.fn(),
    patch: vi.fn(),
    upload: vi.fn(),
    download: vi.fn(),
  },
  setActiveCompanyId: vi.fn(),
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

vi.mock('next/navigation', () => ({
  usePathname: () => '/contacts',
  useParams: () => ({}),
}))

import { api } from '@/lib/api'
import ContactsPage from '../page'
import { findPartyWords } from '@/test/user-words'
import { useCompanyStore } from '@/stores/company-store'

/**
 * Contacts → Crew (UI-1 part 3: the Crew page and its menu item went away,
 * and everything on it moved into this tab's toolbar).
 *
 * The REAL Contacts page is rendered, opened the way an old `/crew` bookmark
 * opens it: `/contacts?tab=crew`. What is under test is what the tab SENDS
 * and what it shows of what came back: the list is the crew endpoint's
 * (search, role and sort are query parameters), quick add posts exactly the
 * form, and the import sends the preview's digest and the ticked duplicate
 * lines — read off the FormData that actually went out.
 */

function seed(permissions = ['parties.view', 'parties.edit']) {
  useCompanyStore.setState({
    companies: [
      {
        id: 'c1',
        legal_name: 'YON Studio OG',
        trading_name: null,
        display_name: 'YON Studio OG',
        default_currency: 'EUR',
        role: 'owner',
        permissions,
        expires_at: null,
      },
    ],
    activeCompanyId: 'c1',
    loaded: true,
    error: null,
  })
}

function member(overrides: Record<string, unknown> = {}) {
  return {
    id: 'p1',
    name: 'Anna Huber',
    roles: ['DoP'],
    email: 'anna@example.com',
    phone: '+43 660 1',
    notes: null,
    is_active: true,
    is_customer: false,
    is_supplier: false,
    party_number: null,
    created_at: '2026-11-26T10:00:00Z',
    ...overrides,
  }
}

function routeGets(members = [member()]) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/crew/roles') return { used: ['DoP', 'Sound'], catalog: ['Gaffer'] }
    if (path.startsWith('/crew')) return { members, total: members.length }
    if (path.startsWith('/parties')) return { parties: [], total: 0 }
    throw new Error(`unexpected GET ${path}`)
  })
}

function CrewListPage() {
  return <ContactsPage />
}

describe('Contacts → Crew', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    seed()
    routeGets()
    window.history.replaceState(null, '', '/contacts?tab=crew')
  })

  it('opens on the Crew tab from ?tab=crew, with the three actions in its toolbar', async () => {
    render(<CrewListPage />)
    await screen.findAllByTestId('crew-row')
    expect(screen.getByRole('tab', { name: 'Crew' })).toHaveAttribute('aria-selected', 'true')
    const toolbar = screen.getByRole('toolbar', { name: 'Crew' })
    expect(within(toolbar).getByRole('button', { name: /Quick add crew/ })).toBeInTheDocument()
    expect(within(toolbar).getByRole('button', { name: /Import CSV/ })).toBeInTheDocument()
    expect(within(toolbar).getByRole('button', { name: /Export CSV/ })).toBeInTheDocument()
    // The crew list came from the crew endpoint, not the general list.
    expect(vi.mocked(api.get).mock.calls.some(([path]) => String(path).startsWith('/parties'))).toBe(false)
  })

  it('reaches the same toolbar by clicking the Crew tab from All', async () => {
    window.history.replaceState(null, '', '/contacts')
    render(<CrewListPage />)
    await waitFor(() => expect(vi.mocked(api.get)).toHaveBeenCalledWith('/parties?'))
    expect(screen.queryByRole('toolbar', { name: 'Crew' })).toBeNull()
    fireEvent.click(screen.getByRole('tab', { name: 'Crew' }))
    await screen.findAllByTestId('crew-row')
    expect(screen.getByRole('toolbar', { name: 'Crew' })).toBeInTheDocument()
  })

  it('exports the CSV from the toolbar', async () => {
    vi.mocked(api.download).mockResolvedValue(new Blob(['name\n'], { type: 'text/csv' }) as never)
    render(<CrewListPage />)
    await screen.findAllByTestId('crew-row')
    fireEvent.click(screen.getByTestId('crew-export'))
    await waitFor(() => expect(vi.mocked(api.download)).toHaveBeenCalledWith('/crew/export.csv'))
  })

  it.each([
    ['an editor', ['parties.view', 'parties.edit']],
    ['a reader', ['parties.view']],
    ['somebody with no access', []],
  ])('never shows “party” or “parties” to %s (P1b-4)', async (_who, permissions) => {
    seed(permissions)
    routeGets([member()])
    const { container } = render(<CrewListPage />)
    if (permissions.length) {
      await screen.findAllByTestId('crew-row')
      if (permissions.includes('parties.edit')) {
        fireEvent.click(screen.getByTestId('crew-add-open'))
        expect(findPartyWords(container)).toEqual([])
        fireEvent.click(screen.getByTestId('crew-import-open'))
      }
    } else {
      await screen.findByText(/do not have access to this company/)
    }
    expect(findPartyWords(container)).toEqual([])
  })

  it('marks a team member with the Team chip, and only them (R2)', async () => {
    routeGets([member({ id: 'p1', name: 'Max Crew', is_team_member: true }), member({ id: 'p2', name: 'Fred Lance', is_team_member: false })])
    render(<CrewListPage />)
    const rows = await screen.findAllByTestId('crew-row')
    expect(within(rows[0]).getByTestId('team-chip')).toHaveTextContent('Team')
    expect(within(rows[1]).queryByTestId('team-chip')).toBeNull()
  })

  it('sends the Team / Freelance filter to the API (R2)', async () => {
    render(<CrewListPage />)
    await screen.findAllByTestId('crew-row')
    fireEvent.change(screen.getByTestId('crew-kind-filter'), { target: { value: 'team' } })
    await waitFor(() => expect(vi.mocked(api.get)).toHaveBeenCalledWith('/crew?kind=team'))
    fireEvent.change(screen.getByTestId('crew-kind-filter'), { target: { value: 'freelance' } })
    await waitFor(() => expect(vi.mocked(api.get)).toHaveBeenCalledWith('/crew?kind=freelance'))
  })

  it('lists what the API returned, each name linking to the full party record', async () => {
    routeGets([member(), member({ id: 'p2', name: 'Ben Ohr', roles: ['Sound'], is_supplier: true })])
    render(<CrewListPage />)
    const rows = await screen.findAllByTestId('crew-row')
    expect(rows).toHaveLength(2)
    expect(within(rows[0]).getByRole('link', { name: 'Anna Huber' })).toHaveAttribute('href', '/contacts/p1')
    expect(within(rows[1]).getByText('also a supplier')).toBeInTheDocument()
    expect(screen.getByTestId('crew-total')).toHaveTextContent('2 people')
  })

  it('sends the search, the role filter, the sort and the archived toggle to the API', async () => {
    render(<CrewListPage />)
    await screen.findAllByTestId('crew-row')
    // The role filter offers the roles in use.
    await waitFor(() =>
      expect(within(screen.getByTestId('crew-role-filter')).getByText('Sound')).toBeInTheDocument(),
    )
    fireEvent.change(screen.getByLabelText('Search contacts'), { target: { value: 'hub' } })
    fireEvent.change(screen.getByTestId('crew-role-filter'), { target: { value: 'Sound' } })
    fireEvent.change(screen.getByTestId('crew-sort'), { target: { value: '-name' } })
    fireEvent.click(screen.getByLabelText('Show archived'))
    await waitFor(() =>
      expect(vi.mocked(api.get)).toHaveBeenCalledWith(
        '/crew?search=hub&role=Sound&sort=-name&include_inactive=true',
      ),
    )
  })

  it('quick add says why it cannot save without a name, then posts exactly the form', async () => {
    vi.mocked(api.post).mockResolvedValue({
      member: member({ id: 'new', name: 'Lea Ton', roles: ['Sound'] }),
      duplicates: [{ party_id: 'old', name: 'Lea Ton', reason: 'name', detail: 'There is already a contact called Lea Ton.' }],
    })
    render(<CrewListPage />)
    fireEvent.click(await screen.findByTestId('crew-add-open'))
    expect(screen.getByTestId('crew-add-save')).toBeDisabled()
    expect(screen.getByTestId('crew-add-why')).toHaveTextContent(
      'Type a first or last name to add this person.',
    )

    // P1b-4: a middle name alone is not a name — still disabled, still says why.
    fireEvent.change(screen.getByTestId('crew-add-middle'), { target: { value: 'M.' } })
    expect(screen.getByTestId('crew-add-save')).toBeDisabled()
    fireEvent.change(screen.getByTestId('crew-add-middle'), { target: { value: '' } })
    fireEvent.change(screen.getByTestId('crew-add-first'), { target: { value: 'Lea' } })
    fireEvent.change(screen.getByTestId('crew-add-last'), { target: { value: 'Ton' } })
    // A suggested role, clicked.
    fireEvent.click(screen.getAllByTestId('role-suggestion').find((b) => b.textContent?.includes('Sound'))!)
    fireEvent.change(screen.getByTestId('crew-add-email'), { target: { value: 'lea@ton.at' } })
    expect(screen.queryByTestId('crew-add-why')).not.toBeInTheDocument()
    fireEvent.click(screen.getByTestId('crew-add-save'))

    await waitFor(() =>
      expect(vi.mocked(api.post)).toHaveBeenCalledWith('/crew', {
        first_name: 'Lea',
        middle_name: null,
        last_name: 'Ton',
        roles: ['Sound'],
        phone: null,
        email: 'lea@ton.at',
        notes: null,
      }),
    )
    expect(await screen.findByTestId('crew-add-done')).toHaveTextContent('Lea Ton was added.')
    expect(screen.getByTestId('crew-add-duplicates')).toHaveTextContent(
      'There is already a contact called Lea Ton.',
    )
    // Emptied for the next person.
    expect(screen.getByTestId('crew-add-first')).toHaveValue('')
    expect(screen.getByTestId('crew-add-last')).toHaveValue('')
  })

  it('the import sends the preview digest and only the ticked duplicate lines', async () => {
    vi.mocked(api.upload).mockImplementation(async (path: string) => {
      if (path === '/crew/import/preview') {
        return {
          rows: [
            { line_number: 2, action: 'create', name: 'Anna Huber', roles: ['DoP'] },
            {
              line_number: 3,
              action: 'duplicate',
              name: 'Ben Ohr',
              roles: [],
              message: 'There is already a contact called Ben Ohr.',
            },
            { line_number: 4, action: 'duplicate', name: 'Cleo', roles: [], message: 'Line 2 …' },
            { line_number: 5, action: 'error', name: null, roles: [], message: 'This line has no name.' },
          ],
          created: 1,
          duplicates: 2,
          errors: 1,
          digest: 'abc123',
          delimiter: ';',
          ignored_columns: [],
        }
      }
      return { rows: [], created: 2, skipped: 1, errors: 1, digest: 'abc123' }
    })
    render(<CrewListPage />)
    fireEvent.click(await screen.findByTestId('crew-import-open'))
    const file = new File(['name\nAnna'], 'crew.csv', { type: 'text/csv' })
    fireEvent.change(screen.getByTestId('crew-import-file'), { target: { files: [file] } })

    expect(await screen.findByTestId('crew-import-counts')).toHaveTextContent(
      '1 new, 2 held back as possible duplicates, 1 cannot be read.',
    )
    const ticks = screen.getAllByTestId('crew-import-tick')
    expect(ticks).toHaveLength(2)
    expect(screen.getByTestId('crew-import-apply')).toHaveTextContent('Add 1 person')
    fireEvent.click(ticks[0])
    expect(screen.getByTestId('crew-import-apply')).toHaveTextContent('Add 2 people')
    fireEvent.click(screen.getByTestId('crew-import-apply'))

    await waitFor(() => expect(vi.mocked(api.upload)).toHaveBeenCalledTimes(2))
    const [path, form] = vi.mocked(api.upload).mock.calls[1]
    expect(path).toBe('/crew/import')
    expect((form as FormData).get('digest')).toBe('abc123')
    expect((form as FormData).get('include_lines')).toBe('3')
    expect(await screen.findByTestId('crew-import-counts')).toHaveTextContent(
      '2 added, 1 skipped, 1 could not be read.',
    )
  })

  it('says why nothing can be imported when every readable line is held back', async () => {
    vi.mocked(api.upload).mockResolvedValue({
      rows: [{ line_number: 2, action: 'duplicate', name: 'Ben Ohr', roles: [] }],
      created: 0,
      duplicates: 1,
      errors: 0,
      digest: 'd',
      delimiter: ';',
      ignored_columns: [],
    })
    render(<CrewListPage />)
    fireEvent.click(await screen.findByTestId('crew-import-open'))
    fireEvent.change(screen.getByTestId('crew-import-file'), {
      target: { files: [new File(['x'], 'crew.csv')] },
    })
    expect(await screen.findByTestId('crew-import-why')).toHaveTextContent(
      'Tick the ones you want added anyway.',
    )
    expect(screen.getByTestId('crew-import-apply')).toBeDisabled()
  })

  it('reads without editing for a role that may view parties but not edit them', async () => {
    seed(['parties.view'])
    render(<CrewListPage />)
    await screen.findAllByTestId('crew-row')
    expect(screen.getByText(/needs permission to edit contacts/)).toBeInTheDocument()
    // Export is reading, so it stays; the two that write are not offered.
    expect(screen.getByTestId('crew-export')).toBeInTheDocument()
    expect(screen.queryByTestId('crew-add-open')).not.toBeInTheDocument()
    expect(screen.queryByTestId('crew-import-open')).not.toBeInTheDocument()
  })

  it('tells somebody without the parties permission why the page is closed, and asks nothing', async () => {
    seed(['projects.view', 'devices.view'])
    render(<CrewListPage />)
    expect(screen.getByText(/do not have access to this company/)).toBeInTheDocument()
    expect(screen.queryByTestId('crew-tab')).toBeNull()
    await new Promise((resolve) => setTimeout(resolve, 300))
    expect(vi.mocked(api.get)).not.toHaveBeenCalled()
  })
})

describe('the address holds the place (UI-3 part 5)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    seed(['parties.view', 'parties.edit', 'projects.view'])
    routeGets()
  })

  it('a reload of ?tab=customers&q=Licht&inactive=true asks for exactly that and shows it', async () => {
    window.history.replaceState(null, '', '/contacts?tab=customers&q=Licht&inactive=true')
    render(<ContactsPage />)
    await waitFor(() =>
      expect(vi.mocked(api.get)).toHaveBeenCalledWith('/parties?search=Licht&role=customer&include_inactive=true'),
    )
    expect(screen.getByRole('tab', { name: 'Customers' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByDisplayValue('Licht')).toBeInTheDocument()
  })

  it('typing in the search replaces the history entry; a tab click pushes one', async () => {
    window.history.replaceState(null, '', '/contacts')
    render(<ContactsPage />)
    await waitFor(() => expect(vi.mocked(api.get)).toHaveBeenCalledWith('/parties?'))
    const start = window.history.length
    const search = screen.getByPlaceholderText('Name, number, VAT ID or email')
    fireEvent.change(search, { target: { value: 'L' } })
    fireEvent.change(search, { target: { value: 'Li' } })
    expect(new URLSearchParams(window.location.search).get('q')).toBe('Li')
    expect(window.history.length).toBe(start)

    fireEvent.click(screen.getByRole('tab', { name: 'Suppliers' }))
    expect(new URLSearchParams(window.location.search).get('tab')).toBe('suppliers')
    expect(window.history.length).toBe(start + 1)
  })

  it('?tab=crew&view=availability&role=… reopens the Availability view', async () => {
    window.history.replaceState(null, '', '/contacts?tab=crew&view=availability')
    render(<ContactsPage />)
    expect(await screen.findByTestId('crew-availability')).toBeInTheDocument()
  })
})
