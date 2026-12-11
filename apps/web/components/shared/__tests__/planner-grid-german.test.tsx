import { describe, expect, it, vi } from 'vitest'
import { render } from '@testing-library/react'

vi.mock('@/lib/api', () => ({ api: { patch: vi.fn() }, setActiveLanguage: vi.fn(), setActiveCompanyId: vi.fn() }))
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn(), refresh: vi.fn() }),
  usePathname: () => '/',
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}))

import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { PlannerGrid } from '../planner-grid'

describe('the planner grid on a German screen', () => {
  it('heads the days with German weekday letters', () => {
    // Monday 2026-12-07 to Sunday 2026-12-13.
    const dates = ['2026-12-07', '2026-12-08', '2026-12-09', '2026-12-10', '2026-12-11', '2026-12-12', '2026-12-13']
    const { container } = render(
      <I18nProvider locale="de" messages={de as Messages}>
        <PlannerGrid
          dates={dates}
          rows={[]}
          rowKey={(r: string) => r}
          rowLabel="Person"
          rowHeader={(r: string) => r}
          cell={() => null}
        />
      </I18nProvider>,
    )
    const letters = Array.from(container.querySelectorAll('thead th')).slice(1).map((th) => th.firstElementChild?.textContent)
    expect(letters).toEqual(['M', 'D', 'M', 'D', 'F', 'S', 'S'])
    // English would say T for Tuesday and Thursday: the second one is the proof.
    expect(letters[1]).toBe('D')
  })
})
