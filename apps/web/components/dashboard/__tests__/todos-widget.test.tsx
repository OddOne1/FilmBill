/**
 * The To-dos widget: the sentence written from a kind and its facts, in both
 * languages; hiding for a week; the project option reaching the request.
 * Rendered through the real provider and the real catalogues; only the API
 * client is replaced.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { SWRConfig } from 'swr'

const server = vi.hoisted(() => ({
  list: { items: [] as unknown[], hidden: 0 },
  getFails: false,
  postFails: false,
  gets: [] as string[],
  posts: [] as { path: string; body: unknown }[],
}))

vi.mock('next/navigation', () => ({ usePathname: () => '/', useRouter: () => ({ refresh: vi.fn() }) }))
vi.mock('@/lib/api', () => ({
  ApiError: class extends Error {},
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  api: {
    get: vi.fn(async (path: string) => {
      server.gets.push(path)
      if (server.getFails) throw new Error('boom')
      return server.list
    }),
    post: vi.fn(async (path: string, body?: unknown) => {
      server.posts.push({ path, body })
      if (server.postFails) throw new Error('boom')
      if (path === '/dashboard/todos/hide') {
        const key = (body as { key: string }).key
        server.list = { items: server.list.items.filter((i) => (i as { key: string }).key !== key), hidden: server.list.hidden + 1 }
      } else {
        server.list = { ...server.list, hidden: 0 }
      }
    }),
  },
}))

import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { useCompanyStore } from '@/stores/company-store'
import { TodosWidget } from '../widgets/todos'

type Item = Record<string, unknown>
const item = (over: Item): Item => ({
  key: `${over.kind}:1`,
  link: '/invoices/1',
  subject: 'AR-1',
  detail: 'Kunde GmbH',
  days: 5,
  project_id: 'p1',
  project_name: 'Spot Sommer',
  doc_type: null,
  ...over,
})

function view(settings: Record<string, string | number> = { rows: 5, project: 'all' }, language: 'en' | 'de' = 'en') {
  const widget = <TodosWidget settings={settings} />
  return render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      {language === 'de' ? (
        <I18nProvider locale="de" messages={de as Messages}>
          {widget}
        </I18nProvider>
      ) : (
        widget
      )}
    </SWRConfig>,
  )
}

beforeEach(() => {
  server.list = { items: [], hidden: 0 }
  server.getFails = false
  server.postFails = false
  server.gets.length = 0
  server.posts.length = 0
  useCompanyStore.setState({ activeCompanyId: 'c1' } as never)
})

describe('the To-dos widget', () => {
  it('writes a sentence for every kind from its facts', async () => {
    server.list = {
      hidden: 0,
      items: [
        item({ kind: 'invoice_overdue', days: 5 }),
        item({ kind: 'invoice_overdue', subject: 'AR-2', key: 'invoice_overdue:2', days: 1 }),
        item({ kind: 'invoice_due_soon', subject: 'AR-3', key: 'a', days: 0 }),
        item({ kind: 'invoice_due_soon', subject: 'AR-4', key: 'b', days: 3 }),
        item({ kind: 'quote_expiring', subject: 'AN-1', key: 'c', days: 2 }),
        item({ kind: 'quote_unanswered', subject: 'AN-2', key: 'd', days: 9 }),
        item({ kind: 'draft_stale', subject: 'Rohangebot', key: 'e', days: 10, doc_type: 'quote' }),
        item({ kind: 'crew_unconfirmed', subject: 'Mia Berger', key: 'f', days: 4, detail: 'Spot Sommer' }),
        item({ kind: 'crew_declined', subject: 'Dana', key: 'g', days: 0, detail: 'Spot Sommer' }),
      ],
    }
    view({ rows: 20, project: 'all' })
    expect(await screen.findByText('Invoice AR-1 is 5 days overdue.')).toBeInTheDocument()
    for (const text of [
      'Invoice AR-2 is 1 day overdue.',
      'Invoice AR-3 is due today.',
      'Invoice AR-4 is due in 3 days.',
      'Quote AN-1 expires in 2 days.',
      'Quote AN-2 has had no answer for 9 days.',
      'Draft quote Rohangebot has not been touched for 10 days.',
      'Mia Berger is not confirmed yet, and the shoot starts in 4 days.',
      'Dana declined, and the shoot starts today.',
    ]) {
      expect(screen.getByText(text)).toBeInTheDocument()
    }
    // The customer and the project sit under the sentence; each is a link to the thing.
    expect(screen.getAllByText('Kunde GmbH · Spot Sommer').length).toBeGreaterThan(0)
    expect(screen.getByText('Invoice AR-1 is 5 days overdue.').closest('a')).toHaveAttribute('href', '/invoices/1')
  })

  it('writes the same sentences in German', async () => {
    server.list = {
      hidden: 0,
      items: [item({ kind: 'invoice_overdue', days: 5 }), item({ kind: 'quote_expiring', subject: 'AN-1', key: 'c', days: 1 })],
    }
    view({ rows: 5, project: 'all' }, 'de')
    expect(await screen.findByText('Rechnung AR-1 ist seit 5 Tagen überfällig.')).toBeInTheDocument()
    expect(screen.getByText('Angebot AN-1 läuft in 1 Tag ab.')).toBeInTheDocument()
  })

  it('says so when nothing needs attention', async () => {
    view()
    expect(await screen.findByText('Nothing needs attention.')).toBeInTheDocument()
  })

  it('shows as many rows as the widget is set to and says how many are left', async () => {
    server.list = {
      hidden: 0,
      items: [1, 2, 3, 4].map((n) => item({ kind: 'invoice_overdue', subject: `AR-${n}`, key: `k${n}`, days: n })),
    }
    view({ rows: 3, project: 'all' })
    expect(await screen.findByText('Invoice AR-1 is 1 day overdue.')).toBeInTheDocument()
    expect(screen.queryByText(/AR-4/)).not.toBeInTheDocument()
    expect(screen.getByText(/1 more not shown/)).toBeInTheDocument()
  })

  it('hides an item for a week, sends its key, and shows how many are hidden', async () => {
    const user = userEvent.setup()
    server.list = { hidden: 0, items: [item({ kind: 'invoice_overdue' }), item({ kind: 'invoice_overdue', subject: 'AR-2', key: 'invoice_overdue:2' })] }
    view()
    await screen.findByText('Invoice AR-1 is 5 days overdue.')
    await user.click(screen.getByRole('button', { name: 'Hide AR-1 for a week' }))
    await waitFor(() => expect(screen.queryByText('Invoice AR-1 is 5 days overdue.')).not.toBeInTheDocument())
    expect(server.posts).toEqual([{ path: '/dashboard/todos/hide', body: { key: 'invoice_overdue:1' } }])
    expect(screen.getByText(/1 item hidden for a week/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Show again' }))
    await waitFor(() => expect(screen.queryByText(/hidden for a week/)).not.toBeInTheDocument())
    expect(server.posts[1].path).toBe('/dashboard/todos/show-hidden')
  })

  it('asks for one project when the widget is set to one, and for all otherwise', async () => {
    view({ rows: 5, project: 'p-77' })
    await screen.findByText('Nothing needs attention.')
    expect(server.gets).toEqual(['/dashboard/todos?project_id=p-77'])
  })

  it('does not repeat the project name under each item when it is limited to one project', async () => {
    server.list = { hidden: 0, items: [item({ kind: 'invoice_overdue' })] }
    view({ rows: 5, project: 'p1' })
    expect(await screen.findByText('Kunde GmbH')).toBeInTheDocument()
    expect(screen.queryByText(/Spot Sommer/)).not.toBeInTheDocument()
  })

  it('says so itself when it cannot load, and offers a retry', async () => {
    server.getFails = true
    view()
    expect(await screen.findByRole('alert')).toHaveTextContent('This widget could not be loaded.')
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('says so when hiding did not work and keeps the item', async () => {
    const user = userEvent.setup()
    server.list = { hidden: 0, items: [item({ kind: 'invoice_overdue' })] }
    server.postFails = true
    view()
    await screen.findByText('Invoice AR-1 is 5 days overdue.')
    await user.click(screen.getByRole('button', { name: 'Hide AR-1 for a week' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('That did not work.')
    expect(screen.getByText('Invoice AR-1 is 5 days overdue.')).toBeInTheDocument()
  })
})
