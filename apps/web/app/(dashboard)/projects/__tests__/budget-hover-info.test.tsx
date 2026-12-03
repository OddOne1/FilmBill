import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { render, screen, fireEvent, act } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
  ApiError: class ApiError extends Error {
    status: number
    detail: string
    constructor(status: number, detail: string) {
      super(detail)
      this.status = status
      this.detail = detail
    }
  },
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/projects/p1/budgets/b1',
  useParams: () => ({ id: 'p1', budgetId: 'b1' }),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}))

import { api } from '@/lib/api'
import BudgetPage from '../[id]/budgets/[budgetId]/page'
import { HOVER_DELAY_MS, INFO_LINE_DEFAULT } from '../[id]/budgets/[budgetId]/budget-glossary-ui'
import { ALL_PERMISSIONS, makeCalculated, makeLedger, makeSheet, makeTracking, seedCompany } from './fixtures'

/**
 * UI-3 part 3 (D200): hover information instead of ⓘ icons. A term opens
 * its explanation after `HOVER_DELAY_MS` of hover and at once on focus;
 * Escape and leaving close it; the info line beside "How to read this"
 * follows hover and focus with no delay. The explanation sentences are
 * asserted as literals, not read back out of the glossary.
 */

const FORECAST = 'expected to cost in the end'
const SPENT = 'supplier invoice or receipt'

function mockApi() {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/budgets/b1') return makeSheet() as never
    if (path === '/budgets/b1/calculated') return makeCalculated() as never
    if (path === '/budgets/b1/tracking') return makeTracking() as never
    if (path.startsWith('/budgets/b1/ledger')) return makeLedger() as never
    if (path.startsWith('/parties')) return { parties: [], total: 0, limit: 200, offset: 0 } as never
    return {} as never
  })
}

/** The wrapper that carries the hover handlers, around a phase button. */
function holderOf(testId: string): HTMLElement {
  return screen.getByTestId(testId).closest('[data-glossary]') as HTMLElement
}

async function renderSheet() {
  render(<BudgetPage />)
  await screen.findByTestId('budget-sheet')
}

beforeEach(() => {
  vi.clearAllMocks()
  seedCompany(ALL_PERMISSIONS)
  mockApi()
})

afterEach(() => {
  vi.useRealTimers()
})

describe('no info icons', () => {
  it('neither the summary strip nor any column header draws an ⓘ, on any phase', async () => {
    await renderSheet()
    for (const phase of ['estimate', 'committed', 'actual', 'efc', 'variance']) {
      fireEvent.click(screen.getByTestId(`phase-${phase}`))
      expect(document.querySelector('.lucide-info'), `an info icon on ${phase}`).toBeNull()
      expect(screen.queryAllByRole('button', { name: /^What “/ }), `an info button on ${phase}`).toEqual([])
      expect(document.body.textContent).not.toContain('ⓘ')
    }
  })
})

describe('the tooltip', () => {
  it('opens only after the delay of hover, and stays while the pointer is on it', async () => {
    await renderSheet()
    vi.useFakeTimers()
    fireEvent.mouseEnter(holderOf('phase-efc'))

    act(() => vi.advanceTimersByTime(HOVER_DELAY_MS - 1))
    expect(screen.queryByRole('tooltip'), 'open before the delay').toBeNull()

    act(() => vi.advanceTimersByTime(1))
    expect(screen.getByRole('tooltip').textContent).toContain(FORECAST)

    // Hoverable: moving onto the tooltip is still inside the term.
    fireEvent.mouseEnter(screen.getByRole('tooltip'))
    act(() => vi.advanceTimersByTime(5 * HOVER_DELAY_MS))
    expect(screen.getByRole('tooltip')).toBeInTheDocument()

    fireEvent.mouseLeave(holderOf('phase-efc'))
    expect(screen.queryByRole('tooltip')).toBeNull()
  })

  it('a pointer that leaves before the delay never opens it', async () => {
    await renderSheet()
    vi.useFakeTimers()
    fireEvent.mouseEnter(holderOf('phase-actual'))
    act(() => vi.advanceTimersByTime(HOVER_DELAY_MS / 2))
    fireEvent.mouseLeave(holderOf('phase-actual'))
    act(() => vi.advanceTimersByTime(2 * HOVER_DELAY_MS))
    expect(screen.queryByRole('tooltip')).toBeNull()
  })

  it('opens at once on keyboard focus, and Escape closes it without moving focus', async () => {
    await renderSheet()
    const button = screen.getByTestId('phase-efc')
    act(() => button.focus())
    expect(screen.getByRole('tooltip').textContent).toContain(FORECAST)

    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('tooltip')).toBeNull()
    expect(document.activeElement).toBe(button)
  })

  it('a column header term opens at once on focus too', async () => {
    await renderSheet()
    fireEvent.click(screen.getByTestId('phase-actual'))
    const head = await screen.findByTestId('phase-head-value')
    act(() => (head.querySelector('[tabindex="0"]') as HTMLElement).focus())
    expect(screen.getByRole('tooltip').textContent).toContain(SPENT)
  })
})

describe('the info line beside “How to read this”', () => {
  it('shows a default sentence, then follows hover at once and focus, and goes back when left', async () => {
    await renderSheet()
    vi.useFakeTimers()
    const line = screen.getByTestId('info-line')
    expect(line.textContent).toBe(INFO_LINE_DEFAULT)

    fireEvent.mouseEnter(holderOf('phase-efc'))
    // No delay for the info line: readable without waiting.
    expect(line.textContent).toContain(FORECAST)
    expect(screen.queryByRole('tooltip')).toBeNull()

    fireEvent.mouseLeave(holderOf('phase-efc'))
    expect(line.textContent).toBe(INFO_LINE_DEFAULT)

    act(() => screen.getByTestId('phase-actual').focus())
    expect(line.textContent).toContain(SPENT)
  })
})
