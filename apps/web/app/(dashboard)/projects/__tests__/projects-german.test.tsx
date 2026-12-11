/**
 * The project list, the project page shell and the delete window in German,
 * through the real provider and the real German catalogue.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
const push = vi.fn()
vi.mock('next/navigation', () => ({
  usePathname: () => '/projects',
  useParams: () => ({}),
  useRouter: () => ({ push }),
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import type { Project, ProjectPage } from '@/types'
import ProjectsPage from '../page'
import { DeleteProject } from '../[id]/delete-project'
import { ProjectsReadOnlyNotice } from '../projects-chrome'
import { ALL_PERMISSIONS, makeProject, seedCompany } from './fixtures'

const german = (ui: React.ReactNode, formality: 'sie' | 'du' = 'sie') => (
  <I18nProvider locale="de" messages={de as Messages} formality={formality}>
    {ui}
  </I18nProvider>
)

beforeEach(() => {
  vi.clearAllMocks()
  seedCompany(ALL_PERMISSIONS)
})

function mockList(projects: Project[]) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path.startsWith('/projects'))
      return { projects, total: projects.length, limit: 100, offset: 0 } satisfies ProjectPage as never
    if (path.startsWith('/parties')) return { parties: [], total: 0, limit: 200, offset: 0 } as never
    return [] as never
  })
}

describe('the project list, in German', () => {
  it('names the columns, the status and the day counts in German', async () => {
    mockList([makeProject()])
    render(german(<ProjectsPage />))
    const row = await screen.findByTestId('project-row')
    expect(screen.getByRole('heading', { name: 'Projekte' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Neues Projekt/ })).toBeInTheDocument()
    expect(screen.getByText('Zeitraum')).toBeInTheDocument()
    expect(row.textContent).toContain('Aktiv')
    // "1 prep · 3 shoot" in English; German nouns keep their capital letter
    expect(row.textContent).toContain('1 Vorbereitung · 3 Dreh')
    expect(screen.getByLabelText('Nach Status filtern')).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Abgedreht' })).toBeInTheDocument()
  })

  it('says why creating a project waits, in German', async () => {
    mockList([])
    render(german(<ProjectsPage />))
    fireEvent.click(await screen.findByTestId('projects-new'))
    expect(screen.getByTestId('project-new-why')).toHaveTextContent('Ein Projekt braucht einen Namen.')
    expect(screen.getByRole('button', { name: 'Projekt anlegen' })).toBeDisabled()
  })

  it('shows the empty state in German', async () => {
    mockList([])
    render(german(<ProjectsPage />))
    expect(await screen.findByTestId('projects-empty')).toHaveTextContent('Noch keine Projekte.')
  })
})

describe('the read-only notice, in German', () => {
  it('uses Sie, and du when chosen', () => {
    const { rerender } = render(german(<ProjectsReadOnlyNotice />))
    expect(screen.getByTestId('projects-read-only')).toHaveTextContent('Sie können Projekte')
    rerender(german(<ProjectsReadOnlyNotice />, 'du'))
    expect(screen.getByTestId('projects-read-only')).toHaveTextContent('Du kannst Projekte')
  })
})

describe('delete project, in German', () => {
  const project = { id: 'p1', name: 'Spot Sommer', status: 'planning' } as unknown as Project

  it('asks in German and has German buttons', async () => {
    vi.mocked(api.get).mockResolvedValue({ can_delete: true, blockers: [], removes: [] } as never)
    render(german(<DeleteProject project={project} onArchive={async () => {}} />))
    fireEvent.click(screen.getByTestId('delete-project'))
    expect(await screen.findByText('„Spot Sommer“ löschen?')).toBeInTheDocument()
    expect(screen.getByTestId('confirm-delete')).toHaveTextContent('Löschen')
    expect(screen.getByRole('button', { name: 'Abbrechen' })).toBeInTheDocument()
  })

  it('offers German archive and close buttons when deleting is refused', async () => {
    vi.mocked(api.get).mockResolvedValue({ can_delete: false, blockers: ['x'], removes: [] } as never)
    render(german(<DeleteProject project={project} onArchive={async () => {}} />))
    fireEvent.click(screen.getByTestId('delete-project'))
    expect(await screen.findByText('„Spot Sommer“ kann nicht gelöscht werden')).toBeInTheDocument()
    expect(screen.getByTestId('delete-alternative')).toHaveTextContent('Stattdessen archivieren')
    expect(screen.getByRole('button', { name: 'Schließen' })).toBeInTheDocument()
  })
})
