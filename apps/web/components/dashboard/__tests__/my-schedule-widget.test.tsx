/**
 * My schedule widget: every entry is a bubble that opens that project's
 * calendar (when the person may open the project); the link below still goes
 * to the whole schedule. Real provider and catalogues, only the API is replaced.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import { SWRConfig } from 'swr'

const server = vi.hoisted(() => ({ upcoming: [] as unknown[] }))

vi.mock('next/navigation', () => ({ usePathname: () => '/', useRouter: () => ({ refresh: vi.fn() }) }))
vi.mock('@/lib/api', () => ({
  ApiError: class extends Error {},
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  api: { get: vi.fn(async () => ({ available: true, upcoming: server.upcoming, past: [] })) },
}))

import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { useCompanyStore } from '@/stores/company-store'
import { MyScheduleWidget } from '../widgets/my-schedule'

const entry = (over: Record<string, unknown>) => ({
  assignment_id: 'a1',
  project_id: 'p1',
  project_name: 'Spot Sommer',
  block_id: 'b1',
  can_open_project: true,
  strip_name: 'Shoot',
  role_name: 'Camera',
  status: 'booked',
  first_date: '2026-06-15',
  last_date: '2026-06-17',
  ...over,
})

function view(language: 'en' | 'de' = 'en') {
  const widget = <MyScheduleWidget settings={{ rows: 5 }} />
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
  useCompanyStore.setState({ companies: [], activeCompanyId: 'c1', loaded: true } as never)
})

describe('My schedule widget', () => {
  it('an entry is a bubble that opens that project\'s calendar, and the link below goes to the schedule', async () => {
    server.upcoming = [entry({}), entry({ assignment_id: 'a2', project_id: 'p2', project_name: 'Zweites', block_id: 'b2' })]
    view()
    const first = await screen.findByRole('link', { name: 'Open the calendar of Spot Sommer' })
    expect(first).toHaveAttribute('href', '/projects/p1?tab=calendar&strip=b1')
    expect(within(first).getByText('Spot Sommer')).toBeInTheDocument()
    expect(within(first).getByText(/Camera/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open the calendar of Zweites' })).toHaveAttribute('href', '/projects/p2?tab=calendar&strip=b2')
    expect(screen.getByRole('link', { name: 'Open my schedule' })).toHaveAttribute('href', '/my/schedule')
  })

  it('an entry of a project the person may not open is shown but is not a link', async () => {
    server.upcoming = [entry({ can_open_project: false })]
    view()
    expect(await screen.findByText('Spot Sommer')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Open the calendar of/ })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open my schedule' })).toBeInTheDocument()
  })

  it('says the same in German', async () => {
    server.upcoming = [entry({})]
    view('de')
    expect(await screen.findByRole('link', { name: 'Kalender von Spot Sommer öffnen' })).toHaveAttribute('href', '/projects/p1?tab=calendar&strip=b1')
  })
})
