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
}))

vi.mock('@/lib/api', () => ({
  ApiError: class extends Error {},
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  api: {
    get: vi.fn(async (path: string) => {
      server.gets.push(path)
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
  useCompanyStore.setState({ activeCompanyId: 'c1' })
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
