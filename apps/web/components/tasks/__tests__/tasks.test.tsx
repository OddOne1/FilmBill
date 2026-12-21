/**
 * Tasks (N2): the project's Overview card, the dashboard's My tasks and the
 * reminder form, driven the way a person drives them. What is asserted is what
 * reached the API and what the screen says, never the markup.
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
    tasks: [] as Record<string, unknown>[],
    mine: { tasks: [], open_count: 0, overdue_count: 0 } as Record<string, unknown>,
    calls: [] as { method: string; path: string; body?: Record<string, unknown> }[],
    refuse: null as string | null,
    starter: { added: [{}, {}, {}], skipped: [] } as Record<string, unknown>,
    FakeApiError,
  }
})

vi.mock('@/lib/api', () => ({
  ApiError: server.FakeApiError,
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  api: {
    get: vi.fn(async (path: string) => {
      server.calls.push({ method: 'GET', path })
      if (path.endsWith('/tasks/people')) return { people: [{ id: 'u1', name: 'Anna Berger' }, { id: 'u2', name: 'Ben Staff' }] }
      if (path.endsWith('/stops')) return { stops: [{ id: 's1', name: 'Graz', is_active: true }] }
      if (path.startsWith('/tasks/mine')) return server.mine
      if (path === '/company/task-reminders') return { time: '07:00:00', timezone: 'Europe/Vienna', lead_days: 1 }
      if (path.endsWith('/task-reminders'))
        return { own: { time: null, timezone: null, lead_days: null }, effective: { time: '07:00:00', timezone: 'Europe/Vienna', lead_days: 1 } }
      const open = server.tasks.filter((t) => t.status === 'open')
      return { tasks: server.tasks, open_count: open.length, overdue_count: open.filter((t) => t.overdue).length, done_count: server.tasks.length - open.length }
    }),
    post: vi.fn(async (path: string, body?: Record<string, unknown>) => {
      server.calls.push({ method: 'POST', path, body })
      if (server.refuse) throw new server.FakeApiError(server.refuse)
      if (path.endsWith('/starter')) return server.starter
      return {}
    }),
    patch: vi.fn(async (path: string, body: Record<string, unknown>) => {
      server.calls.push({ method: 'PATCH', path, body })
      return {}
    }),
    put: vi.fn(async (path: string, body: Record<string, unknown>) => {
      server.calls.push({ method: 'PUT', path, body })
      return { time: '07:30:00', timezone: 'Europe/Vienna', lead_days: 2 }
    }),
    delete: vi.fn(async (path: string) => {
      server.calls.push({ method: 'DELETE', path })
      return undefined
    }),
  },
}))
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => '/projects/p1',
}))

import { useCompanyStore } from '@/stores/company-store'
import { dateChips } from '../task-api'
import { TasksCard } from '../tasks-card'
import { ReminderForm } from '../reminder-form'
import { MyTasksWidget } from '@/components/dashboard/widgets/my-tasks'

const PROJECT = { id: 'p1', name: 'Spot Sommer' } as never
const Frame = ({ title, action, children }: { title: string; action?: React.ReactNode; children: React.ReactNode }) => (
  <section>
    <h2>{title}</h2>
    {action}
    {children}
  </section>
)

function task(over: Record<string, unknown>) {
  return {
    id: 't1', project_id: 'p1', stop_id: null, stop_name: null, title: 'Book the permit', details: null,
    owner: { id: 'u1', name: 'Anna Berger', former: false }, created_by: { id: 'u1', name: 'Anna Berger', former: false },
    due_date: null, status: 'open', done_at: null, done_by: null, overdue: false, created_at: '2026-12-18T10:00:00Z',
    can_edit: true, can_remove: true, ...over,
  }
}

const PERMS = ['tasks.view', 'tasks.edit', 'projects.edit']
function as(permissions: string[]) {
  useCompanyStore.setState({ activeCompanyId: 'c1', companies: [{ id: 'c1', role: 'owner', permissions }], loaded: true } as never)
}
const swr = (ui: React.ReactElement) => render(<SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>{ui}</SWRConfig>)
const card = () => swr(<TasksCard project={PROJECT} Frame={Frame} />)
const posts = () => server.calls.filter((c) => c.method !== 'GET')

beforeEach(() => {
  server.tasks = []
  server.mine = { tasks: [], open_count: 0, overdue_count: 0 }
  server.calls = []
  server.refuse = null
  as(PERMS)
})

describe('the Tasks card', () => {
  it('lists open tasks with their due date and owner, counts the overdue in the header and hides done ones until asked', async () => {
    server.tasks = [
      task({ id: 'a', title: 'Late one', due_date: '2026-12-01', overdue: true }),
      task({ id: 'b', title: 'No date here' }),
      task({ id: 'c', title: 'Finished one', status: 'done', done_by: { id: 'u2', name: 'Ben Staff', former: false } }),
    ]
    card()
    expect(await screen.findByText('Late one')).toBeInTheDocument()
    expect(screen.getByTestId('tasks-overdue-count')).toHaveTextContent('1 overdue')
    expect(screen.getByTestId('task-overdue')).toHaveTextContent('Overdue since')
    expect(screen.getByText('No date here')).toBeInTheDocument()
    expect(screen.getAllByText('No due date').length).toBeGreaterThan(0)
    expect(screen.queryByText('Finished one')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /Done \(1\)/ }))
    expect(screen.getByText('Finished one')).toBeInTheDocument()
    expect(screen.getByText('ticked off by Ben Staff')).toBeInTheDocument()
  })

  it('adds a task from the quick box and clears it; an empty box says why nothing was added', async () => {
    card()
    await screen.findByText(/No tasks yet/)
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    expect(screen.getByRole('status')).toHaveTextContent('Write what has to be done')
    expect(posts()).toEqual([])
    await userEvent.type(screen.getByLabelText('New task'), 'Call the town hall')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(posts()).toEqual([{ method: 'POST', path: '/projects/p1/tasks', body: { title: 'Call the town hall' } }]))
    await waitFor(() => expect(screen.getByLabelText('New task')).toHaveValue(''))
  })

  it('says what the server refused in the server\'s own words', async () => {
    server.refuse = 'This person cannot be given a task here. Pick a name from the list.'
    card()
    await userEvent.type(await screen.findByLabelText('New task'), 'x')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))
    expect(await screen.findByRole('status')).toHaveTextContent('cannot be given a task here')
  })

  it('ticks a task off with one tap and reopens a done one', async () => {
    server.tasks = [task({ id: 'a', title: 'Open one' }), task({ id: 'b', title: 'Done one', status: 'done' })]
    card()
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Mark as done: Open one' }))
    await waitFor(() => expect(posts()).toContainEqual({ method: 'POST', path: '/projects/p1/tasks/a/done', body: {} }))
    await userEvent.click(screen.getByRole('button', { name: /Done \(1\)/ }))
    await userEvent.click(screen.getByRole('checkbox', { name: 'Reopen: Done one' }))
    await waitFor(() => expect(posts()).toContainEqual({ method: 'POST', path: '/projects/p1/tasks/b/reopen', body: {} }))
  })

  it('draws nothing without the right to read tasks, and cannot be changed without the right to write them (and says so)', async () => {
    as([])
    const first = card()
    expect(first.container).toBeEmptyDOMElement()
    first.unmount()
    as(['tasks.view'])
    server.tasks = [task({ title: 'Read only' })]
    card()
    const box = await screen.findByRole('checkbox', { name: 'Mark as done: Read only' })
    expect(box).toBeDisabled()
    expect(box).toHaveAttribute('title', 'You can read tasks but not change them.')
    expect(screen.queryByLabelText('New task')).not.toBeInTheDocument()
  })

  it('adds the starter tasks and says how many', async () => {
    card()
    await userEvent.click(await screen.findByRole('button', { name: 'Add the starter tasks' }))
    expect(await screen.findByRole('status')).toHaveTextContent('3 starter tasks added')
    expect(posts()).toContainEqual({ method: 'POST', path: '/projects/p1/tasks/starter', body: {} })
    server.starter = { added: [], skipped: ['a', 'b', 'c'] }
    await userEvent.click(screen.getByRole('button', { name: 'Add the starter tasks' }))
    expect(await screen.findByText('The starter tasks are already on the list.')).toBeInTheDocument()
  })

  it('sets a due date with a chip, clears it, and sends only what the editor holds', async () => {
    server.tasks = [task({ id: 'a', title: 'Book it', due_date: '2026-12-30' })]
    card()
    await userEvent.click(await screen.findByRole('button', { name: /Book it/ }))
    const editor = await screen.findByTestId('task-editor')
    await userEvent.click(within(editor).getByRole('button', { name: 'Tomorrow' }))
    await userEvent.click(within(editor).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(posts().length).toBe(1))
    const sent = posts()[0]
    expect(sent.method).toBe('PATCH')
    expect(sent.path).toBe('/projects/p1/tasks/a')
    expect(sent.body?.due_date).toBe(dateChips()[1].value)
    expect(sent.body?.title).toBe('Book it')
  })

  it('clears the due date with null', async () => {
    server.tasks = [task({ id: 'a', title: 'Book it', due_date: '2026-12-30' })]
    card()
    await userEvent.click(await screen.findByRole('button', { name: /Book it/ }))
    const editor = await screen.findByTestId('task-editor')
    await userEvent.click(within(editor).getByRole('button', { name: 'No due date' }))
    await userEvent.click(within(editor).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(posts()[0]?.body?.due_date).toBeNull())
  })

  it("opens somebody else's task read-only, with the reason, but it can still be ticked", async () => {
    server.tasks = [task({ id: 'a', title: 'Theirs', can_edit: false, can_remove: false, created_by: { id: 'u9', name: 'Zoe Producer', former: false } })]
    card()
    await userEvent.click(await screen.findByRole('button', { name: /Theirs/ }))
    const editor = await screen.findByTestId('task-editor')
    expect(within(editor).getByText(/Zoe Producer made this task/)).toBeInTheDocument()
    expect(within(editor).queryByRole('button', { name: 'Save' })).not.toBeInTheDocument()
    expect(within(editor).queryByRole('button', { name: 'Remove task' })).not.toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Mark as done: Theirs' })).toBeEnabled()
  })

  it('asks before removing a task', async () => {
    server.tasks = [task({ id: 'a', title: 'Remove me' })]
    card()
    await userEvent.click(await screen.findByRole('button', { name: /Remove me/ }))
    await userEvent.click(within(await screen.findByTestId('task-editor')).getByRole('button', { name: 'Remove task' }))
    expect(posts()).toEqual([])
    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Remove task' }))
    await waitFor(() => expect(posts()).toEqual([{ method: 'POST', path: '/projects/p1/tasks/a/remove', body: {} }]))
  })

  it('offers the project reminder only to somebody who may edit the project', async () => {
    const withRight = card()
    await userEvent.click(await screen.findByRole('button', { name: 'Reminders' }))
    expect(await screen.findByTestId('reminder-form-project')).toBeInTheDocument()
    withRight.unmount()
    as(['tasks.view', 'tasks.edit'])
    card()
    await screen.findByLabelText('New task')
    expect(screen.queryByRole('button', { name: 'Reminders' })).not.toBeInTheDocument()
  })
})

describe('date chips', () => {
  it('offers today, tomorrow and the next Friday, which is never today', () => {
    const monday = dateChips(new Date(2026, 11, 14))
    expect(monday.map((c) => c.value)).toEqual(['2026-12-14', '2026-12-15', '2026-12-18'])
    const friday = dateChips(new Date(2026, 11, 18))
    expect(friday[2].value).toBe('2026-12-25')
    const saturday = dateChips(new Date(2026, 11, 19))
    expect(saturday[2].value).toBe('2026-12-25')
    const yearEnd = dateChips(new Date(2026, 11, 31))
    expect(yearEnd[1].value).toBe('2027-01-01')
  })
})

describe('My tasks on the dashboard', () => {
  it('lists my open tasks with their project, overdue first, and ticks one in its own project', async () => {
    server.mine = {
      tasks: [
        { id: 'a', project_id: 'p9', project_name: 'Second film', title: 'Late', due_date: '2026-12-01', overdue: true, created_by: null },
        { id: 'b', project_id: 'p1', project_name: 'Spot Sommer', title: 'No date', due_date: null, overdue: false, created_by: null },
      ],
      open_count: 3,
      overdue_count: 1,
    }
    swr(<MyTasksWidget settings={{ rows: 5 }} />)
    expect(await screen.findByText('Late')).toBeInTheDocument()
    expect(screen.getByTestId('my-tasks-overdue')).toHaveTextContent('1 overdue')
    expect(screen.getByText(/Second film/)).toBeInTheDocument()
    expect(screen.getByText('1 more open')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('checkbox', { name: 'Mark as done: Late' }))
    await waitFor(() => expect(posts()).toEqual([{ method: 'POST', path: '/projects/p9/tasks/a/done', body: {} }]))
    expect(server.calls.some((c) => c.path === '/tasks/mine?limit=5')).toBe(true)
  })

  it('says so when there is nothing open', async () => {
    swr(<MyTasksWidget settings={{ rows: 5 }} />)
    expect(await screen.findByText('You have no open tasks.')).toBeInTheDocument()
  })
})

describe('the reminder form', () => {
  it('shows what applies and saves the company reminder with seconds the API expects', async () => {
    swr(<ReminderForm scope="company" />)
    expect(await screen.findByTestId('reminder-effective')).toHaveTextContent('Applies now: 07:00 (Europe/Vienna), looking 1 days ahead.')
    const time = screen.getByLabelText('Time of day')
    await userEvent.clear(time)
    await userEvent.type(time, '07:30')
    await userEvent.selectOptions(screen.getByLabelText('Days ahead'), '2')
    await userEvent.click(screen.getByRole('button', { name: 'Save reminder' }))
    await waitFor(() => expect(posts()).toEqual([{ method: 'PUT', path: '/company/task-reminders', body: { time: '07:30:00', lead_days: 2 } }]))
  })

  it('lets a project leave each part empty to follow the company', async () => {
    swr(<ReminderForm scope="project" projectId="p1" />)
    await screen.findByTestId('reminder-effective')
    await userEvent.click(screen.getByRole('button', { name: 'Save reminder' }))
    await waitFor(() =>
      expect(posts()).toEqual([{ method: 'PUT', path: '/projects/p1/task-reminders', body: { time: null, timezone: null, lead_days: null } }]),
    )
  })
})
