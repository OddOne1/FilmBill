/**
 * The dashboard page as a person uses it: the widgets the server sends are
 * drawn, Customize works on a draft, Done sends the whole layout once, Cancel
 * sends nothing. Rendered through the real i18n provider with the real
 * catalogues (English and German), and the real widgets; only the API client
 * is replaced.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { SWRConfig } from 'swr'

const calls = vi.hoisted(() => ({ get: [] as string[], put: [] as unknown[], del: 0 }))
const server = vi.hoisted(() => ({
  layout: null as unknown,
  putError: null as string | null,
  notificationsFail: false,
  notifications: [] as unknown[],
  schedule: { available: false, upcoming: [], past: [] } as unknown,
}))

vi.mock('next/navigation', () => ({
  usePathname: () => '/',
  useRouter: () => ({ refresh: vi.fn() }),
}))
vi.mock('@/lib/api', () => {
  class ApiError extends Error {
    status: number
    detail: string
    constructor(status: number, detail: string) {
      super(detail)
      this.status = status
      this.detail = detail
    }
  }
  return {
    ApiError,
    setActiveCompanyId: vi.fn(),
    setActiveLanguage: vi.fn(),
    api: {
      get: vi.fn(async (path: string) => {
        calls.get.push(path)
        if (path === '/dashboard') return server.layout
        if (path === '/me/notifications') {
          if (server.notificationsFail) throw new Error('boom')
          return server.notifications
        }
        if (path === '/me/schedule') return server.schedule
        if (path === '/projects?limit=200') return { projects: [{ id: 'p1', name: 'Spot Sommer' }, { id: 'p2', name: 'Zweites' }], total: 2 }
        if (path.startsWith('/dashboard/todos')) return { items: [], hidden: 0 }
        if (path.startsWith('/dashboard/calendar')) return { events: [] }
        throw new Error(`unexpected GET ${path}`)
      }),
      put: vi.fn(async (_path: string, body: unknown) => {
        calls.put.push(body)
        if (server.putError) throw new ApiError(422, server.putError)
        const widgets = (body as { widgets: unknown[] }).widgets
        return { ...(server.layout as object), widgets, is_default: false }
      }),
      delete: vi.fn(async () => {
        calls.del += 1
        return { ...(server.layout as object), is_default: true }
      }),
    },
  }
})

import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { useCompanyStore } from '@/stores/company-store'
import { Dashboard } from '../dashboard'

const CATALOGUE = [
  { type: 'notifications', sizes: ['S', 'M', 'L'], default_size: 'S', settings: [{ key: 'rows', kind: 'choice', choices: [3, 5, 10], default: 5 }] },
  { type: 'todos', sizes: ['S', 'M', 'L'], default_size: 'S', settings: [{ key: 'rows', kind: 'choice', choices: [3, 5, 10, 20], default: 5 }, { key: 'project', kind: 'project', choices: [], default: 'all' }] },
  { type: 'my_schedule', sizes: ['S', 'M', 'L'], default_size: 'S', settings: [{ key: 'rows', kind: 'choice', choices: [3, 5, 10], default: 5 }] },
]

const CALENDAR_ENTRY = {
    type: 'calendar',
    sizes: ['S', 'M', 'L'],
    default_size: 'S',
    settings: [
      { key: 'calendar', kind: 'choice', choices: ['company', 'projects', 'people', 'equipment', 'mine'], default: 'projects' },
      { key: 'project', kind: 'project', choices: [], default: 'all' },
      { key: 'names', kind: 'choice', choices: ['names', 'titles'], default: 'names' },
    ],
  }

function layout(types: string[], is_default = true) {
  return {
    widgets: types.map((type, i) => ({ id: `w${i + 1}`, type, size: 'M', settings: type === 'todos' ? { rows: 5, project: 'all' } : { rows: 5 } })),
    is_default,
    catalogue: CATALOGUE,
  }
}

function view(ui: React.ReactNode, language: 'en' | 'de' = 'en') {
  return render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      {language === 'de' ? (
        <I18nProvider locale="de" messages={de as Messages}>
          {ui}
        </I18nProvider>
      ) : (
        ui
      )}
    </SWRConfig>,
  )
}

/** The titles of the widgets on the page, in page order. */
const order = () => screen.getAllByRole('region').map((el) => el.getAttribute('aria-label'))

beforeEach(() => {
  calls.get.length = 0
  calls.put.length = 0
  calls.del = 0
  server.putError = null
  server.notificationsFail = false
  server.layout = layout(['notifications', 'my_schedule', 'todos'])
  server.notifications = [
    { id: 'n1', type: 'account', title: 'Welcome aboard', body: null, link: null, read: false, created_at: '2026-12-01T10:00:00Z' },
  ]
  server.schedule = { available: false, upcoming: [], past: [] }
  useCompanyStore.setState({
    companies: [
      { id: 'c1', legal_name: 'YON', trading_name: null, display_name: 'YON', default_currency: 'EUR', role: 'owner', permissions: ['company.view', 'projects.view', 'quotes.view'], expires_at: null },
    ],
    activeCompanyId: 'c1',
    loaded: true,
    error: null,
  } as never)
})

describe('the dashboard', () => {
  it('draws the widgets the server sent, in that order, each with its own content', async () => {
    view(<Dashboard />)
    await screen.findByText('Welcome aboard')
    expect(order()).toEqual(['Notifications', 'My schedule', 'To-dos'])
    // My schedule's own sentence, from its own endpoint
    expect(await screen.findByText(/not linked to a crew contact/)).toBeInTheDocument()
    // No shortcuts widget: the sidebar covers navigation
    expect(screen.queryByRole('region', { name: 'Shortcuts' })).not.toBeInTheDocument()
    // Nothing of customizing is on screen until asked for
    expect(screen.queryByRole('button', { name: /Move .* later/ })).not.toBeInTheDocument()
  })

  it('a widget that fails says so itself and the others still show', async () => {
    server.notificationsFail = true
    view(<Dashboard />)
    expect(await screen.findByRole('alert')).toHaveTextContent('This widget could not be loaded.')
    expect(screen.getByRole('region', { name: 'My schedule' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'To-dos' })).toBeInTheDocument()
  })

  it('Customize then Move later changes the order, and Done sends the whole layout once', async () => {
    const user = userEvent.setup()
    view(<Dashboard />)
    await screen.findByText('Welcome aboard')
    await user.click(screen.getByRole('button', { name: 'Customize' }))
    await user.click(screen.getByRole('button', { name: 'Move Notifications later' }))
    expect(order()).toEqual(['My schedule', 'Notifications', 'To-dos'])
    expect(calls.put).toHaveLength(0) // nothing is sent while editing

    await user.click(screen.getByRole('button', { name: 'Done' }))
    await waitFor(() => expect(calls.put).toHaveLength(1))
    expect((calls.put[0] as { widgets: { type: string }[] }).widgets.map((w) => w.type)).toEqual([
      'my_schedule',
      'notifications',
      'todos',
    ])
    // back to the normal page, in the new order
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Done' })).not.toBeInTheDocument())
    expect(order()).toEqual(['My schedule', 'Notifications', 'To-dos'])
  })

  it('Cancel throws the changes away and sends nothing', async () => {
    const user = userEvent.setup()
    view(<Dashboard />)
    await screen.findByText('Welcome aboard')
    await user.click(screen.getByRole('button', { name: 'Customize' }))
    await user.click(screen.getByRole('button', { name: 'Remove My schedule' }))
    expect(order()).toEqual(['Notifications', 'To-dos'])
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(order()).toEqual(['Notifications', 'My schedule', 'To-dos'])
    expect(calls.put).toHaveLength(0)
  })

  it('the first widget cannot move earlier, and the control says why', async () => {
    const user = userEvent.setup()
    view(<Dashboard />)
    await screen.findByText('Welcome aboard')
    await user.click(screen.getByRole('button', { name: 'Customize' }))
    const first = screen.getByRole('button', { name: 'Move Notifications earlier' })
    expect(first).toBeDisabled()
    expect(first).toHaveAttribute('title', 'Already the first widget')
    expect(screen.getByRole('button', { name: 'Move To-dos later' })).toBeDisabled()
  })

  it('resizes and changes a widget option, and both are sent', async () => {
    const user = userEvent.setup()
    view(<Dashboard />)
    await screen.findByText('Welcome aboard')
    await user.click(screen.getByRole('button', { name: 'Customize' }))
    await user.selectOptions(screen.getByLabelText('Size of Notifications'), 'L')
    await user.selectOptions(screen.getByLabelText('Rows: Notifications'), '10')
    await user.click(screen.getByRole('button', { name: 'Done' }))
    await waitFor(() => expect(calls.put).toHaveLength(1))
    const sent = (calls.put[0] as { widgets: { type: string; size: string; settings: Record<string, number> }[] }).widgets
    expect(sent[0]).toMatchObject({ type: 'notifications', size: 'L', settings: { rows: 10 } })
  })

  it('adds a widget from the list of what this person may use, and the same one twice', async () => {
    const user = userEvent.setup()
    view(<Dashboard />)
    await screen.findByText('Welcome aboard')
    await user.click(screen.getByRole('button', { name: 'Customize' }))
    await user.click(screen.getByRole('button', { name: 'Add widget' }))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getAllByRole('listitem')).toHaveLength(3)
    await user.click(within(dialog).getByRole('button', { name: 'Add Notifications' }))
    expect(order()).toEqual(['Notifications', 'My schedule', 'To-dos', 'Notifications'])
    await user.click(screen.getByRole('button', { name: 'Done' }))
    await waitFor(() => expect(calls.put).toHaveLength(1))
    const ids = (calls.put[0] as { widgets: { id: string }[] }).widgets.map((w) => w.id)
    expect(new Set(ids).size).toBe(4)
  })

  it('shows the server\'s sentence when saving is refused and stays in Customize', async () => {
    const user = userEvent.setup()
    server.putError = 'One widget is not available to you. Remove it and save again.'
    view(<Dashboard />)
    await screen.findByText('Welcome aboard')
    await user.click(screen.getByRole('button', { name: 'Customize' }))
    await user.click(screen.getByRole('button', { name: 'Done' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The dashboard was not saved. One widget is not available to you. Remove it and save again.',
    )
    expect(screen.getByRole('button', { name: 'Done' })).toBeInTheDocument()
  })

  it('Reset to default is offered only once something is saved, asks first, then deletes', async () => {
    const user = userEvent.setup()
    server.layout = layout(['notifications'], false)
    view(<Dashboard />)
    await screen.findByRole('region', { name: 'Notifications' })
    await user.click(screen.getByRole('button', { name: 'Customize' }))
    await user.click(screen.getByRole('button', { name: 'Reset to default' }))
    expect(calls.del).toBe(0)
    const dialog = await screen.findByRole('alertdialog').catch(() => screen.findByRole('dialog'))
    await user.click(within(dialog).getByRole('button', { name: 'Reset to default' }))
    await waitFor(() => expect(calls.del).toBe(1))
  })

  it('a default layout has no Reset button', async () => {
    const user = userEvent.setup()
    view(<Dashboard />)
    await screen.findByText('Welcome aboard')
    await user.click(screen.getByRole('button', { name: 'Customize' }))
    expect(screen.queryByRole('button', { name: 'Reset to default' })).not.toBeInTheDocument()
  })

  it('an empty dashboard says how to fill it', async () => {
    server.layout = layout([], false)
    view(<Dashboard />)
    expect(await screen.findByText(/The dashboard is empty/)).toBeInTheDocument()
  })

  it('asks again when the person switches to another company', async () => {
    view(<Dashboard />)
    await screen.findByText('Welcome aboard')
    expect(calls.get.filter((p) => p === '/dashboard')).toHaveLength(1)
    await act(async () => {
      useCompanyStore.setState({ activeCompanyId: 'c2' } as never)
    })
    await waitFor(() => expect(calls.get.filter((p) => p === '/dashboard')).toHaveLength(2))
  })

  it('a widget type the page does not know is skipped, but is still sent back on Done', async () => {
    const user = userEvent.setup()
    server.layout = layout(['notifications', 'future_widget'], false)
    view(<Dashboard />)
    await screen.findByText('Welcome aboard')
    expect(order()).toEqual(['Notifications'])
    await user.click(screen.getByRole('button', { name: 'Customize' }))
    await user.click(screen.getByRole('button', { name: 'Done' }))
    await waitFor(() => expect(calls.put).toHaveLength(1))
    expect((calls.put[0] as { widgets: { type: string }[] }).widgets.map((w) => w.type)).toEqual([
      'notifications',
      'future_widget',
    ])
  })
})

describe('the project option', () => {
  it('lists the projects, defaults to all of them, and is sent as chosen', async () => {
    const user = userEvent.setup()
    server.layout = layout(['todos'], false)
    view(<Dashboard />)
    await screen.findByRole('region', { name: 'To-dos' })
    await user.click(screen.getByRole('button', { name: 'Customize' }))
    const select = await screen.findByLabelText('Project: To-dos')
    expect(select).toHaveValue('all')
    await waitFor(() => expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual(['All projects', 'Spot Sommer', 'Zweites']))
    await user.selectOptions(select, 'p2')
    await user.click(screen.getByRole('button', { name: 'Done' }))
    await waitFor(() => expect(calls.put).toHaveLength(1))
    expect((calls.put[0] as { widgets: { settings: Record<string, unknown> }[] }).widgets[0].settings).toEqual({ rows: 5, project: 'p2' })
  })

  it('keeps a project that is no longer in the list as an option instead of silently switching to all', async () => {
    const user = userEvent.setup()
    server.layout = {
      ...layout(['todos'], false),
      widgets: [{ id: 'w1', type: 'todos', size: 'M', settings: { rows: 5, project: 'gone' } }],
    }
    view(<Dashboard />)
    await screen.findByRole('region', { name: 'To-dos' })
    await user.click(screen.getByRole('button', { name: 'Customize' }))
    const select = await screen.findByLabelText('Project: To-dos')
    await waitFor(() => expect(within(select).getAllByRole('option')).toHaveLength(4))
    expect(select).toHaveValue('gone')
    expect(within(select).getByRole('option', { name: 'A project that is no longer available' })).toBeInTheDocument()
  })
})

describe('widths', () => {
  const widthOf = (name: string) => screen.getByRole('region', { name }).className

  it('a widget is as wide as its size says, and changing the size while editing changes it at once', async () => {
    const user = userEvent.setup()
    server.layout = layout(['notifications', 'todos'])
    server.layout = {
      ...(server.layout as object),
      widgets: [
        { id: 'w1', type: 'notifications', size: 'S', settings: { rows: 5 } },
        { id: 'w2', type: 'todos', size: 'M', settings: { rows: 5, project: 'all' } },
      ],
    }
    view(<Dashboard />)
    await screen.findByText('Welcome aboard')
    expect(widthOf('Notifications')).toContain('md:col-span-1')
    expect(widthOf('To-dos')).toContain('md:col-span-2')
    await user.click(screen.getByRole('button', { name: 'Customize' }))
    await user.selectOptions(screen.getByLabelText('Size of Notifications'), 'L')
    expect(widthOf('Notifications')).toContain('md:col-span-3')
    expect(widthOf('Notifications')).not.toContain('md:col-span-1')
  })
})

describe('the title of a widget that shows one project', () => {
  it('says which project, and plainly "To-dos" while it shows all of them', async () => {
    server.layout = {
      ...layout(['todos', 'todos'], false),
      widgets: [
        { id: 'w1', type: 'todos', size: 'S', settings: { rows: 5, project: 'p1' } },
        { id: 'w2', type: 'todos', size: 'S', settings: { rows: 5, project: 'all' } },
      ],
    }
    view(<Dashboard />)
    expect(await screen.findByRole('region', { name: 'To-dos – Spot Sommer' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'To-dos' })).toBeInTheDocument()
  })

  it('names each calendar by its choice, and asks about names only where crew are drawn', async () => {
    const user = userEvent.setup()
    server.layout = {
      ...layout(['calendar'], false),
      catalogue: [...CATALOGUE, CALENDAR_ENTRY],
      widgets: [
        { id: 'w1', type: 'calendar', size: 'S', settings: { calendar: 'equipment', project: 'all', names: 'names' } },
        { id: 'w2', type: 'calendar', size: 'S', settings: { calendar: 'people', project: 'all', names: 'names' } },
        { id: 'w3', type: 'calendar', size: 'S', settings: { calendar: 'projects', project: 'all', names: 'names' } },
      ],
    }
    view(<Dashboard />)
    expect(await screen.findByRole('region', { name: 'Equipment calendar' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'People calendar' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Calendar' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Customize' }))
    expect(screen.queryByRole('combobox', { name: 'Crew shown as: Equipment calendar' })).not.toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Crew shown as: People calendar' })).toBeInTheDocument()
    expect(screen.queryByRole('combobox', { name: 'Crew shown as: Calendar' })).not.toBeInTheDocument()
  })

  it('follows the choice while editing, before anything is saved', async () => {
    const user = userEvent.setup()
    server.layout = layout(['todos'], false)
    view(<Dashboard />)
    await screen.findByRole('region', { name: 'To-dos' })
    await user.click(screen.getByRole('button', { name: 'Customize' }))
    await waitFor(() => expect(within(screen.getByLabelText('Project: To-dos')).getAllByRole('option')).toHaveLength(3))
    await user.selectOptions(screen.getByLabelText('Project: To-dos'), 'p2')
    expect(await screen.findByRole('region', { name: 'To-dos – Zweites' })).toBeInTheDocument()
  })

  it('keeps the plain title for a project that is no longer in the list', async () => {
    server.layout = {
      ...layout(['todos'], false),
      widgets: [{ id: 'w1', type: 'todos', size: 'S', settings: { rows: 5, project: 'gone' } }],
    }
    view(<Dashboard />)
    await screen.findByRole('region', { name: 'To-dos' })
    await waitFor(() => expect(calls.get).toContain('/projects?limit=200'))
    expect(screen.getByRole('region', { name: 'To-dos' })).toBeInTheDocument()
  })

  it('is the same in German', async () => {
    server.layout = {
      ...layout(['todos'], false),
      widgets: [{ id: 'w1', type: 'todos', size: 'S', settings: { rows: 5, project: 'p1' } }],
    }
    view(<Dashboard />, 'de')
    expect(await screen.findByRole('region', { name: 'To-dos – Spot Sommer' })).toBeInTheDocument()
  })
})

describe('dragging by the top bar', () => {
  it('the whole top bar is the drag handle while customizing, and there is none otherwise', async () => {
    const user = userEvent.setup()
    view(<Dashboard />)
    await screen.findByText('Welcome aboard')
    expect(screen.queryByRole('button', { name: /^Drag / })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Customize' }))
    const bar = screen.getByRole('button', { name: 'Drag Notifications to move it' })
    // the bar is the widget's header, with its title in it, not a small icon inside it
    expect(bar.tagName).toBe('HEADER')
    expect(within(bar).getByRole('heading', { name: 'Notifications' })).toBeInTheDocument()
    expect(bar).toHaveAttribute('tabindex', '0')
    expect(bar.className).toContain('cursor-grab')
    // the size and move controls stay outside the bar, so using them never starts a drag
    expect(bar).not.toContainElement(screen.getByLabelText('Size of Notifications'))
    expect(bar).not.toContainElement(screen.getByRole('button', { name: 'Move Notifications later' }))
  })

  it('starts a keyboard drag from the top bar', async () => {
    const user = userEvent.setup()
    view(<Dashboard />)
    await screen.findByText('Welcome aboard')
    await user.click(screen.getByRole('button', { name: 'Customize' }))
    const bar = screen.getByRole('button', { name: 'Drag Notifications to move it' })
    bar.focus()
    await user.keyboard(' ')
    expect(bar).toHaveAttribute('aria-pressed', 'true')
  })
})

describe('the dashboard in German', () => {
  it('draws titles, controls and widget sentences in German', async () => {
    const user = userEvent.setup()
    view(<Dashboard />, 'de')
    expect(await screen.findByRole('region', { name: 'Benachrichtigungen' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Mein Terminplan' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'To-dos' })).toBeInTheDocument()
    expect(await screen.findByText(/mit keinem Crew-Kontakt verknüpft/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Anpassen' }))
    expect(screen.getByRole('button', { name: 'Baustein hinzufügen' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Fertig' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Benachrichtigungen nach hinten' })).toBeInTheDocument()
    expect(screen.getByLabelText('Größe von Benachrichtigungen')).toBeInTheDocument()
  })
})
