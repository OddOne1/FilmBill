/**
 * The Planner (PL1), driven the way a person drives it. The API is a small
 * fake that remembers what it was asked, so each test reads what actually
 * reached the server.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { act, render, screen, waitFor, within } from '@testing-library/react'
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
  canEditEntries: true,
  warnings: [] as string[],
  drop: null as null | ((event: unknown) => void),
}))

// jsdom has no layout, so a pointer drag cannot find a day. The real context
// is kept and only its `onDragEnd` is remembered, to be called as it would be.
vi.mock('@dnd-kit/core', async (original) => {
  const real = await original<typeof import('@dnd-kit/core')>()
  const React = await import('react')
  return {
    ...real,
    DndContext: (props: React.ComponentProps<typeof real.DndContext>) => {
      server.drop = props.onDragEnd as never
      return React.createElement(real.DndContext, props)
    },
  }
})

vi.mock('@/lib/api', () => ({
  ApiError: class extends Error {},
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  api: {
    get: vi.fn(async (path: string) => {
      server.gets.push(path)
      if (path === '/tasks') return { tasks: server.tasks, more_done: false }
      if (path === '/tasks/people') return { people: [] }
      if (path === '/planner/entries/options') {
        return { people: [{ id: 'ana', name: 'Ana' }], equipment: [{ id: 'cam', name: 'Camera A', owned: 2 }] }
      }
      if (path === '/planner/entries/e1') {
        return {
          id: 'e1', title: 'Office closed', start_date: '2027-01-04', end_date: '2027-01-05', note: null,
          people: [{ id: 'ana', name: 'Ana' }], equipment: [],
        }
      }
      if (path === '/planner') {
        return {
          projects: [
            { id: 'p1', name: 'Season', project_number: 'PRJ-1', status: 'active' },
            { id: 'p2', name: 'Spot', project_number: 'PRJ-2', status: 'active' },
          ],
          layers: ['days', 'crew', 'tasks', 'entries'],
          can_edit_entries: server.canEditEntries,
        }
      }
      return { events: server.events, truncated: server.truncated }
    }),
    post: vi.fn(async (path: string, body: Record<string, any>) => {
      server.posts.push({ path, body })
      return { entry: {}, warnings: server.warnings }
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
  date: today, kind: 'day', label: 'Season', link: '/projects/p1?tab=calendar&month=2026-06&strip=b1', detail: null, day_type: 'shoot',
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
  server.canEditEntries = true
  server.warnings = []
  window.history.replaceState(null, '', '/planner')
})

afterEach(() => vi.unstubAllGlobals())

describe('the planner', () => {
  it('asks for everything until something is switched off', async () => {
    draw()
    await waitFor(() => expect(server.gets.some((g) => g.startsWith('/planner/events'))).toBe(true))
    expect(lastEvents().getAll('layer')).toEqual(['days', 'crew', 'tasks', 'entries'])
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
    expect(lastEvents().getAll('layer')).toEqual(['days', 'tasks', 'entries'])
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

describe('company entries', () => {
  it('saves a new entry with its people and equipment, and says what clashes', async () => {
    const user = userEvent.setup()
    server.warnings = ['Ana is already on Season on 4 January. Check with them.']
    draw()
    await user.click(await screen.findByRole('button', { name: 'Add entry' }))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByRole('button', { name: 'Save' })).toBeDisabled()
    expect(within(dialog).getByText('Give the entry a title to save it.')).toBeInTheDocument()

    await user.type(within(dialog).getByLabelText('Title'), 'Maintenance')
    await within(dialog).findByRole('option', { name: 'Ana' })
    await user.selectOptions(within(dialog).getByRole('combobox', { name: 'Add a person' }), 'ana')
    await user.selectOptions(within(dialog).getByRole('combobox', { name: 'Add equipment' }), 'cam')
    await user.click(within(dialog).getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(server.posts).toHaveLength(1))
    expect(server.posts[0]).toEqual({
      path: '/planner/entries',
      body: {
        title: 'Maintenance', start_date: today, end_date: today, note: null,
        people: ['ana'], equipment: [{ device_id: 'cam', quantity: 1 }],
      },
    })
    expect(await within(dialog).findByText(server.warnings[0])).toBeInTheDocument()
  })

  it('opens an entry from its day and changes it', async () => {
    const user = userEvent.setup()
    server.events = [entry({ kind: 'entry', label: 'Office closed', link: '/planner?entry=e1', project_id: null, day_type: null })]
    window.history.replaceState(null, '', '/planner?view=list')
    draw()
    await user.click(await screen.findByRole('button', { name: 'Office closed' }))
    const dialog = await screen.findByRole('dialog')
    const title = await within(dialog).findByDisplayValue('Office closed')
    await user.clear(title)
    await user.type(title, 'Closed for stocktaking')
    await user.click(within(dialog).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(server.patches).toHaveLength(1))
    expect(server.patches[0]).toMatchObject({ path: '/planner/entries/e1', body: { title: 'Closed for stocktaking', people: ['ana'] } })
  })

  it('lets somebody who does not book read an entry and says why it cannot be changed', async () => {
    server.canEditEntries = false
    window.history.replaceState(null, '', '/planner?entry=e1')
    draw()
    const dialog = await screen.findByRole('dialog')
    expect(await within(dialog).findByDisplayValue('Office closed')).toBeDisabled()
    expect(within(dialog).getByText('Only the people who book crew and equipment can change company entries.')).toBeInTheDocument()
    expect(within(dialog).queryByRole('button', { name: 'Save' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add entry' })).not.toBeInTheDocument()
    expect(server.gets).not.toContain('/planner/entries/options')
  })
})

describe('dragging in the month', () => {
  const drag = (data: Record<string, unknown>, to: string) =>
    act(async () => {
      server.drop!({ active: { data: { current: data } }, over: { id: to } })
    })
  const task = (over: Record<string, unknown>) => ({
    id: 't1', title: 'Renew insurance', status: 'open', due_date: null, can_edit: true, project_id: null, ...over,
  })

  beforeEach(() => window.history.replaceState(null, '', '/planner?view=month&month=2027-01'))

  it('gives a task from the tray the day it is dropped on', async () => {
    server.tasks = [task({}), task({ id: 't2', title: 'Not mine to change', can_edit: false })]
    server.events = []
    draw()
    const tray = await screen.findByRole('region', { name: 'Tasks without a date' })
    expect(within(tray).getByText(/Renew insurance/)).toBeInTheDocument()
    expect(within(tray).queryByText(/Not mine/)).not.toBeInTheDocument()
    await drag({ type: 'task', id: 't1', from: null }, '2027-01-12')
    await waitFor(() => expect(server.patches).toEqual([{ path: '/tasks/t1', body: { due_date: '2027-01-12' } }]))
  })

  it('moves a whole entry by the days it was dragged, and says what clashes', async () => {
    server.warnings = ['Ana is already on Season on 12 January. Check with them.']
    server.events = [entry({ date: '2027-01-05', kind: 'entry', label: 'Office closed', link: '/planner?entry=e1', project_id: null })]
    draw()
    await screen.findByText('Office closed')
    await drag({ type: 'entry', id: 'e1', from: '2027-01-05' }, '2027-01-12')
    await waitFor(() => expect(server.posts).toEqual([{ path: '/planner/entries/e1/move', body: { days: 7 } }]))
    expect(await screen.findByText(server.warnings[0])).toBeInTheDocument()
  })

  it('changes nothing when something is dropped where it was', async () => {
    draw()
    await screen.findByTestId('day-2027-01-05')
    await drag({ type: 'entry', id: 'e1', from: '2027-01-05' }, '2027-01-05')
    expect(server.posts).toEqual([])
    expect(server.patches).toEqual([])
  })
})
