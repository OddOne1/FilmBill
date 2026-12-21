/**
 * The Overview's "Project in numbers" card. The real component and the real
 * catalogues; the API is the one thing stood in. Asserted: the numbers as sent
 * (nothing is added up on the screen), tiles for zero left out, a part the
 * person may not see (null) not drawn, the person's own days, an empty project
 * saying so, and the German words.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, within } from '@testing-library/react'

vi.mock('next/navigation', () => ({
  usePathname: () => '/projects/p1',
  useRouter: () => ({ refresh: vi.fn(), push: vi.fn() }),
}))
vi.mock('@/lib/api', () => ({
  api: { get: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  ApiError: class ApiError extends Error {},
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { NumbersCard } from '../numbers-card'
import { makeProject } from '@/app/(dashboard)/projects/__tests__/fixtures'
import type { ProjectNumbers } from '@/types'

const DAYS = {
  shoot: 12, travel: 3, prep: 2, wrap: 1, post: 0, office: 0, off: 0, total: 18,
  first_date: '2026-07-01', last_date: '2026-07-28', span_days: 28,
}

const FULL: ProjectNumbers = {
  days: DAYS,
  stops: { active: 4, done: 1, cancelled: 0 },
  team: { people: 14, booked: 9, scheduled: 5, declined: 1, person_days: 96 },
  gear: { items: 22, booked: 20, scheduled: 2, item_days: 140 },
  places: { locations: 5, hotel_stays: 6, hotel_nights: 18 },
  call_sheets: 3,
  you: { days: 7, booked_days: 5, first_date: '2026-07-06', last_date: '2026-07-14' },
}

function serve(body: ProjectNumbers) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/projects/p1/numbers') return body as never
    throw new Error(`unexpected ${path}`)
  })
}

const value = (id: string) => within(screen.getByTestId(`num-${id}`)).getByTestId('num-value')

beforeEach(() => vi.clearAllMocks())

describe('The Overview "Project in numbers" card', () => {
  it('shows every number the API sent, as sent', async () => {
    serve(FULL)
    render(<NumbersCard project={makeProject()} />)
    await screen.findByTestId('numbers-grid')
    expect(value('shoot')).toHaveTextContent('12')
    expect(value('travel')).toHaveTextContent('3')
    expect(value('other')).toHaveTextContent('3')
    expect(screen.getByTestId('num-other')).toHaveTextContent('2 prep')
    expect(value('span')).toHaveTextContent('28')
    expect(value('stops')).toHaveTextContent('4')
    expect(screen.getByTestId('num-stops')).toHaveTextContent('1 done')
    expect(value('team')).toHaveTextContent('14')
    expect(screen.getByTestId('num-team')).toHaveTextContent('9 booked')
    expect(value('person-days')).toHaveTextContent('96')
    expect(value('gear')).toHaveTextContent('22')
    expect(value('locations')).toHaveTextContent('5')
    expect(value('hotel')).toHaveTextContent('18')
    expect(value('call-sheets')).toHaveTextContent('3')
  })

  it('leaves out a tile that would read 0, except the shoot days', async () => {
    serve({ ...FULL, days: { ...DAYS, shoot: 0, travel: 0, prep: 0, wrap: 0, total: 3 }, stops: { active: 0, done: 0, cancelled: 0 }, call_sheets: 0 })
    render(<NumbersCard project={makeProject()} />)
    await screen.findByTestId('numbers-grid')
    expect(value('shoot')).toHaveTextContent('0')
    expect(screen.queryByTestId('num-travel')).toBeNull()
    expect(screen.queryByTestId('num-other')).toBeNull()
    expect(screen.queryByTestId('num-stops')).toBeNull()
    expect(screen.queryByTestId('num-call-sheets')).toBeNull()
  })

  it('draws no tile for a part the person may not see', async () => {
    serve({ ...FULL, team: null, gear: null, places: null, call_sheets: null })
    render(<NumbersCard project={makeProject()} />)
    await screen.findByTestId('numbers-grid')
    expect(screen.getByTestId('num-shoot')).toBeInTheDocument()
    for (const id of ['team', 'person-days', 'gear', 'locations', 'hotel', 'call-sheets']) {
      expect(screen.queryByTestId(`num-${id}`)).toBeNull()
    }
  })

  it("says the person's own days, and nothing when they are not on this project", async () => {
    serve(FULL)
    const { unmount } = render(<NumbersCard project={makeProject()} />)
    expect(await screen.findByTestId('numbers-you')).toHaveTextContent('7 days')
    expect(screen.getByTestId('numbers-you')).toHaveTextContent('5 booked')
    unmount()
    serve({ ...FULL, you: null })
    render(<NumbersCard project={makeProject()} />)
    await screen.findByTestId('numbers-grid')
    expect(screen.queryByTestId('numbers-you')).toBeNull()
  })

  it('says so in a sentence when the project has no days yet', async () => {
    serve({ days: { ...DAYS, shoot: 0, travel: 0, prep: 0, wrap: 0, total: 0, first_date: null, last_date: null, span_days: null } })
    render(<NumbersCard project={makeProject()} />)
    expect(await screen.findByTestId('numbers-empty')).toHaveTextContent('No production days yet')
    expect(screen.queryByTestId('numbers-grid')).toBeNull()
  })

  it('says so when the numbers cannot be loaded', async () => {
    vi.mocked(api.get).mockRejectedValue(new Error('boom'))
    render(<NumbersCard project={makeProject()} />)
    expect(await screen.findByTestId('numbers-failed')).toBeInTheDocument()
  })

  it('is in German', async () => {
    serve(FULL)
    render(
      <I18nProvider locale="de" messages={de as Messages}>
        <NumbersCard project={makeProject()} />
      </I18nProvider>,
    )
    await screen.findByTestId('numbers-grid')
    const card = screen.getByTestId('numbers-card')
    for (const word of ['Projekt in Zahlen', 'Drehtage', 'Reisetage', 'Stationen', 'Personen im Team', 'Hotelnächte', 'Tagesdispos']) {
      expect(card).toHaveTextContent(word)
    }
    expect(screen.getByTestId('numbers-you')).toHaveTextContent('Sie sind an 7 Tagen')
  })
})
