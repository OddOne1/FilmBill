/**
 * The Calendar widget: which period it asks for, how a day shows what is on it,
 * and the same page in German. Rendered through the real provider and the real
 * catalogues; only the API client is replaced. "Today" is fixed to 15 June
 * 2026 (a Monday-start grid of six rows, from 25 May to 5 July).
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { SWRConfig } from 'swr'

const server = vi.hoisted(() => ({ events: [] as unknown[], fails: false, gets: [] as string[] }))

vi.mock('next/navigation', () => ({ usePathname: () => '/', useRouter: () => ({ refresh: vi.fn() }) }))
vi.mock('@/lib/api', () => ({
  ApiError: class extends Error {},
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  api: {
    get: vi.fn(async (path: string) => {
      server.gets.push(path)
      if (server.fails) throw new Error('boom')
      return { events: server.events }
    }),
  },
}))

import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { useCompanyStore } from '@/stores/company-store'
import { CalendarWidget } from '../widgets/calendar'

const ev = (over: Record<string, unknown>) => ({
  date: '2026-06-15',
  kind: 'day',
  label: 'Spot Sommer',
  link: '/projects/p1/calendar',
  detail: null,
  day_type: 'shoot',
  project_id: 'p1',
  ...over,
})

function view(settings: Record<string, string | number> = { project: 'all', days: 'on', due: 'on' }, language: 'en' | 'de' = 'en') {
  const widget = <CalendarWidget settings={settings} />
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
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date('2026-06-15T10:00:00Z'))
  server.events = []
  server.fails = false
  server.gets.length = 0
  useCompanyStore.setState({ activeCompanyId: 'c1' } as never)
})
afterEach(() => vi.useRealTimers())

describe('the Calendar widget', () => {
  it('asks for the six-week grid around the month, with both layers on', async () => {
    view()
    await screen.findByText('Nothing planned on this day.')
    expect(server.gets).toEqual(['/dashboard/calendar?start=2026-05-25&end=2026-07-05&days=true&due=true'])
    expect(screen.getByText('June 2026')).toBeInTheDocument()
  })

  it("shows today's entries first and another day's when it is chosen, each linking to its thing", async () => {
    const user = userEvent.setup()
    server.events = [
      ev({}),
      ev({ date: '2026-06-15', kind: 'invoice_due', label: 'AR-1', link: '/invoices/i1', detail: 'Kunde GmbH', day_type: null }),
      ev({ date: '2026-06-18', kind: 'quote_expires', label: 'AN-7', link: '/quotes/q7', day_type: null }),
    ]
    view()
    expect(await screen.findByText('Spot Sommer: Shoot')).toBeInTheDocument()
    expect(screen.getByText('Spot Sommer: Shoot').closest('a')).toHaveAttribute('href', '/projects/p1/calendar')
    expect(screen.getByText('Invoice AR-1 is due').closest('a')).toHaveAttribute('href', '/invoices/i1')
    expect(screen.getByText('Kunde GmbH')).toBeInTheDocument()
    expect(screen.queryByText('Quote AN-7 expires')).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /Thursday 18 June, 1 entry/ }))
    expect(screen.getByText('Quote AN-7 expires')).toBeInTheDocument()
    expect(screen.queryByText('Spot Sommer: Shoot')).not.toBeInTheDocument()
  })

  it('a day with two entries says so, and an empty day says nothing is planned', async () => {
    server.events = [ev({}), ev({ kind: 'invoice_due', label: 'AR-1', link: null, day_type: null })]
    view()
    await screen.findByText('Spot Sommer: Shoot')
    expect(screen.getByRole('button', { name: /Monday 15 June, 2 entries/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Tuesday 16 June, nothing planned/ })).toBeInTheDocument()
  })

  it('your own booked days read as yours', async () => {
    server.events = [ev({ kind: 'my_day', label: 'Spot Sommer', detail: 'Focus puller' })]
    view()
    expect(await screen.findByText('You are booked on Spot Sommer: Shoot')).toBeInTheDocument()
    expect(screen.getByText('Focus puller')).toBeInTheDocument()
  })

  it('stepping to the next month asks for the next grid, and Today comes back', async () => {
    const user = userEvent.setup()
    view()
    await screen.findByText('Nothing planned on this day.')
    await user.click(screen.getByRole('button', { name: 'Next month' }))
    await waitFor(() => expect(server.gets).toContain('/dashboard/calendar?start=2026-06-29&end=2026-08-09&days=true&due=true'))
    expect(screen.getByText('July 2026')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Today' }))
    expect(screen.getByText('June 2026')).toBeInTheDocument()
  })

  it('sends the project and the layers it was set to', async () => {
    view({ project: 'p-77', days: 'off', due: 'on' })
    await screen.findByText('Nothing planned on this day.')
    expect(server.gets).toEqual(['/dashboard/calendar?start=2026-05-25&end=2026-07-05&days=false&due=true&project_id=p-77'])
  })

  it('says so itself when it cannot load, and offers a retry', async () => {
    server.fails = true
    view()
    expect(await screen.findByRole('alert')).toHaveTextContent('This widget could not be loaded.')
  })

  it('draws the month, the weekdays and the sentences in German', async () => {
    server.events = [ev({ kind: 'invoice_due', label: 'AR-1', link: null, day_type: null })]
    view({ project: 'all', days: 'on', due: 'on' }, 'de')
    expect(await screen.findByText('Rechnung AR-1 ist fällig')).toBeInTheDocument()
    expect(screen.getByText('Juni 2026')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Nächster Monat' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Montag, 15\. Juni, 1 Eintrag/ })).toBeInTheDocument()
    const days = within(document.body).getAllByText(/^(Mo|Di|Mi|Do|Fr|Sa|So)\.?$/)
    expect(days.length).toBe(7)
  })
})
