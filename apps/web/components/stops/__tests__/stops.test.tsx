import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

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

import { api, ApiError } from '@/lib/api'
import { AddStopDialog, StopsPanel } from '../stops-panel'
import { MoveToStopDialog } from '../move-to-stop-dialog'
import { StopCell } from '../stop-picker'
import { matchesStop, stopWords, STOP_NONE } from '@/lib/stops'
import type { ProjectStop, ProjectStopList, StopMoveResponse } from '@/types'
import { makeProject } from '@/app/(dashboard)/projects/__tests__/fixtures'

/**
 * Multi-stop projects, the screens. What is asserted is what a person sees
 * and what is sent: the first-stop choices and their defaults, the move
 * window asking the API first and moving only on the second request, the
 * reason beside a dead button, and the word the project chose for a stop.
 */

const WORDS = { word: 'Stop', words: 'Stops' }

function stop(overrides: Partial<ProjectStop> = {}): ProjectStop {
  return {
    id: 's1',
    project_id: 'p1',
    name: 'Stop 1 – Hamburg',
    position: 1,
    status: 'planning',
    client_party_id: null,
    client_name: null,
    notes: null,
    is_active: true,
    start_date: '2026-07-06',
    end_date: '2026-07-10',
    counts: { strips: 1, budgets: 2, quotes: 1, invoices: 0, call_sheets: 1 },
    created_at: '2026-12-10T00:00:00Z',
    updated_at: '2026-12-10T00:00:00Z',
    ...overrides,
  }
}

function list(stops: ProjectStop[], level = { strips: 0, budgets: 0, quotes: 0, invoices: 0, call_sheets: 0 }): ProjectStopList {
  return { stops, stop_label: null, stop_label_plural: null, project_level: level }
}

function plan(overrides: Partial<StopMoveResponse> = {}): StopMoveResponse {
  return {
    moved: false,
    to_stop_id: 's2',
    to_stop_name: 'Stop 2 – Köln',
    items: [
      { kind: 'document', id: 'd1', label: 'Quote AN-2026-0001', from_stop_id: null, to_stop_id: 's2', finalized: true, follows: false, unchanged: false },
    ],
    notes: ['Finalized documents keep their content, number and PDF. Only the place they are listed under changes, and it is recorded in the audit log.'],
    changed: 1,
    ...overrides,
  }
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.post).mockResolvedValue({} as never)
  // The panel also asks for the figures; these tests are not about them.
  vi.mocked(api.get).mockResolvedValue({ currency: 'EUR', stops: [] } as never)
})

describe('Add stop', () => {
  it('offers the project-level things with the defaults: strips and budgets move, quotes stay', async () => {
    render(
      <AddStopDialog
        project={makeProject()}
        words={WORDS}
        projectLevel={{ strips: 2, budgets: 1, quotes: 1, invoices: 3, call_sheets: 0 }}
        onClose={() => {}}
        onAdded={async () => {}}
      />,
    )
    expect(screen.getByTestId('stop-move-strips')).toBeChecked()
    expect(screen.getByTestId('stop-move-budgets')).toBeChecked()
    expect(screen.getByTestId('stop-move-quotes')).not.toBeChecked()
    expect(screen.getByTestId('stop-move-invoices')).not.toBeChecked()
    expect(screen.getByText('2 calendar strips, with their crew, equipment and call sheets')).toBeInTheDocument()
    expect(screen.getByText('3 invoices and credit notes')).toBeInTheDocument()

    fireEvent.change(screen.getByTestId('stop-name-input'), { target: { value: 'Stop 1 – Hamburg' } })
    fireEvent.click(screen.getByTestId('stop-move-quotes'))
    fireEvent.click(screen.getByTestId('stop-add-confirm'))
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/projects/p1/stops', {
        name: 'Stop 1 – Hamburg',
        move: { strips: true, budgets: true, quotes: true, invoices: false },
      }),
    )
  })

  it('says why Add is dead until there is a name, and offers no choices for an empty project', () => {
    render(
      <AddStopDialog project={makeProject()} words={WORDS} projectLevel={{ strips: 0, budgets: 0, quotes: 0, invoices: 0, call_sheets: 0 }} onClose={() => {}} onAdded={async () => {}} />,
    )
    const confirm = screen.getByTestId('stop-add-confirm')
    expect(confirm).toBeDisabled()
    expect(screen.getByTestId('stop-add-blocked')).toHaveTextContent('Type a name first')
    expect(confirm).toHaveAttribute('title', expect.stringContaining('Type a name first'))
    expect(screen.queryByTestId('stop-move-strips')).toBeNull()
    fireEvent.change(screen.getByTestId('stop-name-input'), { target: { value: 'Week 1' } })
    expect(confirm).toBeEnabled()
  })

  it("shows the API's refusal in the window", async () => {
    vi.mocked(api.post).mockRejectedValue(new ApiError(409, 'A stop with that name exists.'))
    render(<AddStopDialog project={makeProject()} words={WORDS} projectLevel={{ strips: 0, budgets: 0, quotes: 0, invoices: 0, call_sheets: 0 }} onClose={() => {}} onAdded={async () => {}} />)
    fireEvent.change(screen.getByTestId('stop-name-input'), { target: { value: 'X' } })
    fireEvent.click(screen.getByTestId('stop-add-confirm'))
    expect(await screen.findByTestId('stop-add-error')).toHaveTextContent('A stop with that name exists.')
  })
})

describe('The move window', () => {
  const others = [stop(), stop({ id: 's2', name: 'Stop 2 – Köln' })]

  function open(extra: Partial<React.ComponentProps<typeof MoveToStopDialog>> = {}) {
    const onMoved = vi.fn()
    const onClose = vi.fn()
    render(
      <MoveToStopDialog
        projectId="p1"
        kind="document"
        ids={['d1']}
        title="Quote AN-2026-0001"
        currentStopId={null}
        stops={others}
        words={WORDS}
        onClose={onClose}
        onMoved={onMoved}
        {...extra}
      />,
    )
    return { onMoved, onClose }
  }

  it('asks the API what would move first, lists it, and moves only on the second request', async () => {
    vi.mocked(api.post).mockResolvedValueOnce(plan() as never).mockResolvedValueOnce(plan({ moved: true }) as never)
    const { onMoved, onClose } = open()
    const confirm = screen.getByTestId('stop-move-confirm')
    expect(confirm).toBeDisabled()
    expect(confirm).toHaveAttribute('title', 'Choose where to move it first.')

    fireEvent.change(screen.getByTestId('stop-move-target'), { target: { value: 's2' } })
    const shown = await screen.findByTestId('stop-move-plan')
    expect(within(shown).getByText('Quote AN-2026-0001')).toBeInTheDocument()
    expect(within(shown).getByText('finalized')).toBeInTheDocument()
    expect(within(shown).getByTestId('stop-move-note')).toHaveTextContent('keep their content, number and PDF')
    expect(api.post).toHaveBeenCalledTimes(1)
    expect(api.post).toHaveBeenLastCalledWith('/projects/p1/stops/move', { kind: 'document', ids: ['d1'], to_stop_id: 's2', confirm: false })

    await waitFor(() => expect(confirm).toBeEnabled())
    fireEvent.click(confirm)
    await waitFor(() => expect(onMoved).toHaveBeenCalled())
    expect(api.post).toHaveBeenLastCalledWith('/projects/p1/stops/move', { kind: 'document', ids: ['d1'], to_stop_id: 's2', confirm: true })
    expect(onClose).toHaveBeenCalled()
  })

  it('names what moves along with the thing chosen', async () => {
    vi.mocked(api.post).mockResolvedValueOnce(
      plan({
        items: [
          { kind: 'document', id: 'i1', label: 'Invoice AR-2026-0001', from_stop_id: null, to_stop_id: 's2', finalized: true, follows: false, unchanged: false },
          { kind: 'document', id: 'c1', label: 'Credit note KR-2026-0001', from_stop_id: null, to_stop_id: 's2', finalized: true, follows: true, unchanged: false },
        ],
        changed: 2,
      }) as never,
    )
    open({ ids: ['i1'] })
    fireEvent.change(screen.getByTestId('stop-move-target'), { target: { value: 's2' } })
    const items = await screen.findAllByTestId('stop-move-item')
    expect(items).toHaveLength(2)
    expect(within(items[1]).getByText('moves along')).toBeInTheDocument()
    expect(within(items[0]).queryByText('moves along')).toBeNull()
  })

  it('moves back to the project level from a stop, and offers that only from a stop', async () => {
    vi.mocked(api.post).mockResolvedValueOnce(plan({ to_stop_id: null, to_stop_name: null }) as never)
    open({ currentStopId: 's1' })
    const target = screen.getByTestId('stop-move-target') as HTMLSelectElement
    expect(Array.from(target.options).map((o) => o.textContent)).toEqual(['', 'Project level', 'Stop 2 – Köln'])
    fireEvent.change(target, { target: { value: '__project__' } })
    await screen.findByTestId('stop-move-plan')
    expect(api.post).toHaveBeenCalledWith('/projects/p1/stops/move', { kind: 'document', ids: ['d1'], to_stop_id: null, confirm: false })
  })

  it('says so, and leaves Move dead, when everything is already there', async () => {
    vi.mocked(api.post).mockResolvedValueOnce(plan({ changed: 0 }) as never)
    open()
    fireEvent.change(screen.getByTestId('stop-move-target'), { target: { value: 's2' } })
    expect(await screen.findByTestId('stop-move-blocked')).toHaveTextContent('Everything chosen is already there.')
    expect(screen.getByTestId('stop-move-confirm')).toBeDisabled()
  })

  it("shows the API's refusal and does not move", async () => {
    vi.mocked(api.post).mockRejectedValueOnce(new ApiError(409, 'Stop 2 is retired. Restore it first, or choose another place.'))
    const { onMoved } = open()
    fireEvent.change(screen.getByTestId('stop-move-target'), { target: { value: 's2' } })
    expect(await screen.findByTestId('stop-move-error')).toHaveTextContent('is retired')
    expect(screen.getByTestId('stop-move-confirm')).toBeDisabled()
    expect(onMoved).not.toHaveBeenCalled()
  })
})

describe('Where a row is listed', () => {
  it('shows the stop, or Project level, and the Move button only to those who may move', () => {
    const common = { projectId: 'p1', kind: 'budget' as const, ids: ['b1'], title: 'Estimate', stops: [stop()], words: WORDS, onMoved: () => {} }
    const { rerender } = render(<StopCell {...common} stopId="s1" canMove />)
    expect(screen.getByTestId('stop-name')).toHaveTextContent('Stop 1 – Hamburg')
    expect(screen.getByTestId('stop-move-open')).toBeInTheDocument()
    rerender(<StopCell {...common} stopId={null} canMove={false} />)
    expect(screen.getByTestId('stop-name')).toHaveTextContent('Project level')
    expect(screen.queryByTestId('stop-move-open')).toBeNull()
  })
})

describe('The stops panel', () => {
  function panel(stops: ProjectStop[], extra: Partial<React.ComponentProps<typeof StopsPanel>> = {}) {
    render(
      <StopsPanel
        project={makeProject()}
        words={WORDS}
        list={list(stops)}
        failed={false}
        canEdit
        canViewParties
        showRetired={false}
        onShowRetired={() => {}}
        reload={async () => {}}
        {...extra}
      />,
    )
  }

  it('lists each stop with its dates and what it holds', () => {
    panel([stop()])
    const row = screen.getByTestId('stop-row')
    expect(row).toHaveTextContent('Stop 1 – Hamburg')
    expect(row).toHaveTextContent('2026-07-06 – 2026-07-10')
    expect(row).toHaveTextContent('2 budgets · 1 quote · 1 call sheet')
    expect(row).not.toHaveTextContent('invoice')
  })

  it('says a stop has no dates yet rather than inventing any, and shows an own customer', () => {
    panel([stop({ start_date: null, end_date: null, client_name: 'Hamburg Media GmbH', counts: { strips: 0, budgets: 0, quotes: 0, invoices: 0, call_sheets: 0 } })])
    const row = screen.getByTestId('stop-row')
    expect(row).toHaveTextContent('No dates yet')
    expect(row).toHaveTextContent('Own customer: Hamburg Media GmbH')
  })

  it("uses the project's own word, in the heading and on the button", () => {
    panel([], { words: { word: 'Drehblock', words: 'Drehblöcke' } })
    expect(screen.getByRole('heading', { name: 'Drehblöcke' })).toBeInTheDocument()
    expect(screen.getByTestId('stop-add')).toHaveTextContent('Add Drehblock')
    expect(screen.getByTestId('stops-empty')).toHaveTextContent('No Drehblöcke yet')
  })

  it('shows no Add, Edit or Retire to a reader', () => {
    panel([stop()], { canEdit: false })
    expect(screen.queryByTestId('stop-add')).toBeNull()
    expect(screen.queryByTestId('stop-edit')).toBeNull()
    expect(screen.queryByTestId('stop-retire')).toBeNull()
  })

  it('retires a stop and shows the API sentence when it refuses', async () => {
    vi.mocked(api.post).mockRejectedValueOnce(new ApiError(409, 'Stop 1 – Hamburg still has 1 open document(s): AR-2026-0001.'))
    panel([stop()])
    fireEvent.click(screen.getByTestId('stop-retire'))
    expect(await screen.findByTestId('stop-error')).toHaveTextContent('still has 1 open document')
    expect(api.post).toHaveBeenCalledWith('/projects/p1/stops/s1/retire', {})
  })

  it('offers Restore on a retired stop only', () => {
    panel([stop({ is_active: false })], { showRetired: true })
    expect(screen.getByTestId('stop-restore')).toBeInTheDocument()
    expect(screen.queryByTestId('stop-retire')).toBeNull()
    expect(screen.getByTestId('stop-row')).toHaveTextContent('Retired')
  })
})

describe('The word for a stop', () => {
  const t = ((key: string) => (key === 'stops.default.word' ? 'Stop' : 'Stops')) as never

  it('is the app word until the project picks one', () => {
    expect(stopWords({ stop_label: null, stop_label_plural: null }, t)).toEqual({ word: 'Stop', words: 'Stops' })
  })
  it('takes the plural of a known word and the typed plural otherwise', () => {
    expect(stopWords({ stop_label: 'Drehblock', stop_label_plural: null }, t)).toEqual({ word: 'Drehblock', words: 'Drehblöcke' })
    expect(stopWords({ stop_label: 'Spieltag', stop_label_plural: 'Spieltage' }, t)).toEqual({ word: 'Spieltag', words: 'Spieltage' })
    expect(stopWords({ stop_label: 'Spieltag', stop_label_plural: null }, t)).toEqual({ word: 'Spieltag', words: 'Spieltag' })
  })
})

describe('The stop filter', () => {
  it('shows everything, only the project level, or one stop', () => {
    expect(matchesStop('', 's1')).toBe(true)
    expect(matchesStop('', null)).toBe(true)
    expect(matchesStop(STOP_NONE, null)).toBe(true)
    expect(matchesStop(STOP_NONE, undefined)).toBe(true)
    expect(matchesStop(STOP_NONE, 's1')).toBe(false)
    expect(matchesStop('s1', 's1')).toBe(true)
    expect(matchesStop('s1', 's2')).toBe(false)
    expect(matchesStop('s1', null)).toBe(false)
  })
})

describe('Duplicate stop', () => {
  function open(stopOverrides: Partial<ProjectStop> = {}, reload = async () => {}) {
    render(
      <StopsPanel
        project={makeProject()}
        words={WORDS}
        list={list([stop(stopOverrides)])}
        failed={false}
        canEdit
        canViewParties
        showRetired={false}
        onShowRetired={() => {}}
        reload={reload}
      />,
    )
    fireEvent.click(screen.getByTestId('stop-duplicate'))
  }

  it('says why it cannot start yet, and needs a date only because the stop has strips', async () => {
    open()
    const go = await screen.findByTestId('stop-duplicate-go')
    expect(go).toBeDisabled()
    expect(go).toHaveAttribute('title', expect.stringContaining('name'))
    fireEvent.change(screen.getByLabelText('Name of the new Stop'), { target: { value: 'Stop 2 – Köln' } })
    expect(go).toBeDisabled()
    expect(go).toHaveAttribute('title', expect.stringContaining('first strip should start'))
    fireEvent.change(screen.getByTestId('stop-duplicate-start'), { target: { value: '2026-08-03' } })
    expect(go).toBeEnabled()
  })

  it('needs no date for a stop without strips', async () => {
    open({ counts: { strips: 0, budgets: 0, quotes: 0, invoices: 0, call_sheets: 0 } })
    fireEvent.change(await screen.findByLabelText('Name of the new Stop'), { target: { value: 'Stop 2' } })
    expect(screen.getByTestId('stop-duplicate-go')).toBeEnabled()
  })

  it('sends the name and date, and then says what was copied and what was not', async () => {
    vi.mocked(api.post).mockResolvedValueOnce({
      stop: stop({ id: 's9', name: 'Stop 2 – Köln' }),
      strips: 2,
      budgets: 1,
      notes: ['Crew, gear, hotel stays and call sheets were not copied. Book them for the new dates.'],
    } as never)
    const reload = vi.fn(async () => {})
    open({}, reload)
    fireEvent.change(await screen.findByLabelText('Name of the new Stop'), { target: { value: 'Stop 2 – Köln' } })
    fireEvent.change(screen.getByTestId('stop-duplicate-start'), { target: { value: '2026-08-03' } })
    fireEvent.click(screen.getByTestId('stop-duplicate-go'))
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/projects/p1/stops/s1/duplicate', { name: 'Stop 2 – Köln', start_date: '2026-08-03' }),
    )
    const info = await screen.findByTestId('stop-info')
    expect(info).toHaveTextContent('Strips copied: 2, budgets copied: 1')
    expect(info).toHaveTextContent('were not copied')
    expect(reload).toHaveBeenCalled()
  })

  it("shows the API's sentence when it refuses and keeps the window open", async () => {
    vi.mocked(api.post).mockRejectedValueOnce(new ApiError(409, 'Stop 1 has strips, so the copy needs a start date.'))
    open()
    fireEvent.change(await screen.findByLabelText('Name of the new Stop'), { target: { value: 'Stop 2' } })
    fireEvent.change(screen.getByTestId('stop-duplicate-start'), { target: { value: '2026-08-03' } })
    fireEvent.click(screen.getByTestId('stop-duplicate-go'))
    expect(await screen.findByTestId('stop-duplicate-error')).toHaveTextContent('needs a start date')
    expect(screen.getByTestId('stop-duplicate-dialog')).toBeInTheDocument()
  })

  it('is not offered to a reader', () => {
    render(
      <StopsPanel
        project={makeProject()}
        words={WORDS}
        list={list([stop()])}
        failed={false}
        canEdit={false}
        canViewParties
        showRetired={false}
        onShowRetired={() => {}}
        reload={async () => {}}
      />,
    )
    expect(screen.queryByTestId('stop-duplicate')).toBeNull()
  })
})
