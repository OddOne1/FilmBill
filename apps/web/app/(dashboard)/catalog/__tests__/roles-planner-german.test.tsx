/** The roles planner and the people list in German. */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, within } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/catalog/crew',
  useParams: () => ({}),
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { RolesPlanner } from '../crew/roles-planner'

const day = (date: string, extra: object = {}) => ({ date, booked: 0, scheduled: 0, available: 1, day_type: null, ...extra })

beforeEach(() => vi.clearAllMocks())

describe('the roles planner in German', () => {
  it('says Rolle, Person/Personen, Keine Rolle and how many are booked out of how many', async () => {
    vi.mocked(api.get).mockResolvedValue({
      range_start: '2026-12-15', range_end: '2026-12-16', days_in_range: 2,
      roles: [
        { item_id: 'r1', name: 'Kamera', capacity: 1, days: [day('2026-12-15', { booked: 1, available: 0, day_type: 'shoot' }), day('2026-12-16')] },
        { item_id: 'r2', name: 'Ton', capacity: 3, days: [day('2026-12-15'), day('2026-12-16')] },
        { item_id: null, name: '', capacity: 0, days: [day('2026-12-15', { scheduled: 2, available: 0 }), day('2026-12-16', { available: 0 })] },
      ],
    } as never)
    render(
      <I18nProvider locale="de" messages={de as Messages} formality="sie">
        <RolesPlanner search="" />
      </I18nProvider>,
    )
    const rows = await screen.findAllByTestId('roles-planner-row')
    expect(rows[0]).toHaveTextContent('Kamera')
    expect(rows[0]).toHaveTextContent('1 Person')
    expect(rows[1]).toHaveTextContent('3 Personen')
    expect(rows[2]).toHaveTextContent('Keine Rolle')
    expect(within(rows[0]).getAllByTestId('roles-planner-cell')[0].getAttribute('title')).toContain('1 von 1 gebucht oder eingeplant, 0 frei')
    expect(screen.getByText('Rolle')).toBeInTheDocument()
  })
})
