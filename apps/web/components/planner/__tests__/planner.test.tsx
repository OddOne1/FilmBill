/**
 * The Planner (PL1), driven the way a person drives it. The API is a small
 * fake that remembers what it was asked, so each test reads what actually
 * reached the server.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { SWRConfig } from 'swr'

const server = vi.hoisted(() => ({
  gets: [] as string[],
  patches: [] as { path: string; body: Record<string, any> }[],
  events: [] as Record<string, unknown>[],
  truncated: false,
  failSave: false,
  tasks: [] as Record<string, unknown>[],
  posts: [] as { path: string; body: Record<string, any> }[],
}))

vi.mock('@/lib/api', () => ({
  ApiError: class extends Error {},
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  api: {
    get: vi.fn(async (path: string) => {
      server.gets.push(path)
      if (path === '/tasks') return { tasks: server.tasks, more_done: false }
      if (path === '/tasks/people') return { people: [] }
      if (path === '/planner') {
        return {
          projects: [
            { id: 'p1', name: 'Season', project_number: 'PRJ-1', status: 'active' },
            { id: 'p2', name: 'Spot', project_number: 'PRJ-2', status: 'active' },
          ],
          layers: ['days', 'crew', 'tasks'],
        }
      }
      return { events: server.events, truncated: server.truncated }
    }),
    post: vi.fn(async (path: string, body: Record<string, any>) => {
      server.posts.push({ path, body })
      return {}
    }),
    patch: vi.fn(async (path: string, body: Record<string, any>) => {
      server.patches.push({ path, body })
      if (server.failSave) throw new Error('no')
      return { preferences: body }
    }),
  },
}))

import { PlannerView } from '../planner-view'
import { useAuthStore } from '@/stores/auth-store'
import { useCompanyStore } from '@/stores/company-store'
import { todayIso } from '@/lib/calendar-dates'

const today = todayIso()
const entry = (over: Record<string, unknown>) => ({
  date: today, kind: 'day', label: 'Season', link: '/projects/p1/calendar', detail: null, day_type: 'shoot',
  project_id: 'p1', status: null, person: null, quantity: null, ...over,
})

function draw(preferences: Record<string, unknown> = {}) {
  useAuthStore.setState({ user: { id: 'u', preferences } as never })
  useCompanyStore.setState({
    activeCompanyId: 'c1',
    loaded: true,
    companies: [{ id: 'c1', role: 'owner', permissions: ['projects.view', 'tasks.view', 'tasks.edit'] } as never],
  })
  return render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      <PlannerView />
    </SWRConfig>,
  )
}

const lastEvents = () => new URL(server.gets.filter((g) => g.startsWith('/planner/events')).at(-1)!, 'http://x').searchParams

beforeEach(() => {
  server.gets.length = 0
  server.patches.length = 0
  server.events = [entry({})]
  server.truncated = false
  server.failSave = false
  server.tasks = []
  server.posts.length = 0
  window.history.replaceState(null, '', '/planner')
})

afterEach(() => vi.unstubAllGlobals())

describe('the planner', () => {
  it('asks for everything until something is switched off', async () => {
    draw()
    await waitFor(() => expect(server.gets.some((g) => g.startsWith('/planner/events'))).toBe(true))
    expect(lastEvents().getAll('layer')).toEqual(['days', 'crew', 'tasks'])
    expect(lastEvents().getAll('hide')).toEqual([])
  })

  it('switching a project off asks without it and remembers it for this company', async () => {
    const user = userEvent.setup()
    draw({ planner: { other: { hidden: ['x'], off: [] } } })
    await user.click(await screen.findByRole('checkbox', { name: 'Spot' }))
    await waitFor(() => expect(lastEvents().getAll('hide')).toEqual(['p2']))
    expect(server.patches.at(-1)).toEqual({
      path: '/auth/me/preferences',
      body: { planner: { other: { hidden: ['x'], off: [] }, c1: { hidden: ['p2'], off: [] } } },
    })
  })

  it('starts from what was switched off last time', async () => {
    draw({ planner: { c1: { hidden: ['p1', 'gone'], off: ['crew'] } } })
    await waitFor(() => expect(server.gets.some((g) => g.startsWith('/planner/events'))).toBe(true))
    expect(lastEvents().getAll('hide')).toEqual(['p1'])
    expect(lastEvents().getAll('layer')).toEqual(['days', 'tasks'])
    expect(screen.getByRole('checkbox', { name: 'Season' })).not.toBeChecked()
  })

  it('"only" leaves one project on', async () => {
    const user = userEvent.setup()
    draw()
    await user.click(await screen.findByRole('button', { name: 'Show only Spot' }))
    await waitFor(() => expect(lastEvents().getAll('hide')).toEqual(['p1']))
  })

  it('draws one bar per project and day, and lists every entry of the chosen day', async () => {
    server.events = [
      entry({}),
      entry({ kind: 'crew_day', person: 'Ana', status: 'booked' }),
      entry({ kind: 'task_due', label: 'Permit', detail: 'Season', person: 'Ben', status: 'overdue', link: '/projects/p1' }),
    ]
    draw()
    const cell = await screen.findByTestId(`day-${today}`)
    await waitFor(() => expect(within(cell).getAllByText('Season')).toHaveLength(1))
    expect(within(cell).getByText(/Permit/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Task: Permit' })).toHaveAttribute('href', '/projects/p1')
    expect(screen.getByText('Season · Ben · Overdue')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Ana/ })).toBeInTheDocument()
  })

  it('opens as a list on a phone', async () => {
    vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener: () => {}, removeEventListener: () => {} }))
    draw()
    expect(await screen.findByRole('link', { name: /Season/ })).toBeInTheDocument()
    expect(screen.queryByTestId(`day-${today}`)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'List' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('says when not everything fits and when the choice was not saved', async () => {
    server.truncated = true
    server.failSave = true
    const user = userEvent.setup()
    draw()
    expect(await screen.findByText(/Not everything is shown/)).toBeInTheDocument()
    await user.click(screen.getByRole('checkbox', { name: 'People' }))
    expect(await screen.findByText(/could not be saved/)).toBeInTheDocument()
  })
})

const task = (over: Record<string, unknown>) => ({
  id: 't', title: 'Permit', details: null, project_id: 'p1', project_name: 'Season', stop_id: null, stop_name: null,
  owner: { id: 'u', name: 'Me' }, created_by: null, due_date: null, status: 'open', done_at: null, done_by: null,
  overdue: false, created_at: '2026-01-01T00:00:00Z', can_edit: true, can_remove: true, ...over,
})

describe('the task list', () => {
  beforeEach(() => {
    window.history.replaceState(null, '', '/planner?tab=tasks')
    server.tasks = [
      task({ id: 'late', title: 'Insurance', due_date: '2020-01-01', overdue: true }),
      task({ id: 'gen', title: 'Renew licence', project_id: null, project_name: null }),
      task({ id: 'theirs', title: 'Van', owner: { id: 'x', name: 'Ben' }, due_date: today }),
    ]
  })

  it('opens on my own tasks, grouped by when they are due', async () => {
    draw()
    expect(within(await screen.findByTestId('group-overdue')).getByText('Insurance')).toBeInTheDocument()
    expect(within(screen.getByTestId('group-nodate')).getByText('Renew licence')).toBeInTheDocument()
    expect(screen.queryByText('Van')).not.toBeInTheDocument()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Everybody' }))
    expect(within(screen.getByTestId('group-today')).getByText('Van')).toBeInTheDocument()
  })

  it('shows only the tasks without a project when asked', async () => {
    const user = userEvent.setup()
    draw()
    await screen.findByText('Insurance')
    await user.selectOptions(screen.getByRole('combobox', { name: 'Show project' }), 'none')
    expect(screen.queryByText('Insurance')).not.toBeInTheDocument()
    expect(screen.getByText('Renew licence')).toBeInTheDocument()
  })

  it('adds a task without a project, or for the chosen one', async () => {
    const user = userEvent.setup()
    draw()
    await user.type(await screen.findByRole('textbox', { name: 'New task' }), 'Call the bank')
    await user.click(screen.getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(server.posts.at(-1)).toEqual({ path: '/tasks', body: { title: 'Call the bank', project_id: null } }))
    await screen.findAllByRole('option', { name: 'Spot' })
    await user.selectOptions(screen.getByRole('combobox', { name: 'Project of the new task' }), 'p2')
    await user.type(screen.getByRole('textbox', { name: 'New task' }), 'Book van')
    await user.click(screen.getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(server.posts.at(-1)).toEqual({ path: '/tasks', body: { title: 'Book van', project_id: 'p2' } }))
  })

  it('ticks a task by its own id', async () => {
    const user = userEvent.setup()
    draw()
    await user.click(await screen.findByRole('checkbox', { name: /Renew licence/ }))
    await waitFor(() => expect(server.posts.at(-1)).toEqual({ path: '/tasks/gen/done', body: {} }))
  })

  it('a general task in the calendar leads to the list', async () => {
    window.history.replaceState(null, '', '/planner')
    server.events = [entry({ kind: 'task_due', label: 'Renew licence', project_id: null, link: '/planner?tab=tasks' })]
    const user = userEvent.setup()
    draw()
    await user.click(await screen.findByRole('button', { name: 'Task: Renew licence' }))
    expect(await screen.findByRole('textbox', { name: 'New task' })).toBeInTheDocument()
  })
})

describe('the timeline', () => {
  const two = () => [
    entry({ kind: 'crew_day', person: 'Ana', subject_id: 'ana', status: 'booked' }),
    entry({ kind: 'crew_day', person: 'Ana', subject_id: 'ana', label: 'Spot', project_id: 'p2', status: 'scheduled' }),
    entry({ kind: 'gear_day', label: 'Camera A', subject_id: 'cam', detail: 'Season', quantity: 1, day_type: null }),
  ]

  beforeEach(() => {
    window.history.replaceState(null, '', '/planner?view=timeline')
    server.events = two()
  })

  it('has one row per project', async () => {
    draw()
    await waitFor(() => expect(screen.getAllByTestId('timeline-row')).toHaveLength(2))
    expect(screen.getByTitle('Season')).toBeInTheDocument()
    expect(screen.getByTitle('Spot')).toBeInTheDocument()
  })

  it('puts a person booked twice on one day into one cell with both projects, and writes them out', async () => {
    const user = userEvent.setup()
    draw()
    await user.click(await screen.findByRole('button', { name: 'People', pressed: false }))
    const row = await screen.findByTestId('timeline-row')
    expect(within(row).getAllByTestId('timeline-block')).toHaveLength(2)
    await user.click(within(row).getByRole('button', { name: `Ana, day ${Number(today.slice(8, 10))}` }))
    expect(screen.getByRole('link', { name: 'Ana is on Season' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ana is on Spot' })).toBeInTheDocument()
  })

  it('offers no equipment rows when this person may not see equipment', async () => {
    draw()
    await screen.findAllByTestId('timeline-row')
    const rows = screen.getByRole('group', { name: 'Rows' })
    expect(within(rows).queryByRole('button', { name: 'Equipment' })).not.toBeInTheDocument()
  })
})
