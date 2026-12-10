import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within, act } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
const push = vi.fn()
vi.mock('next/navigation', () => ({
  usePathname: () => '/quotes/q1',
  useParams: () => ({ quoteId: 'q1' }),
  useRouter: () => ({ push }),
}))

import { api } from '@/lib/api'
import { QuoteDetailScreen, previewScale, ScaledPreview, A4_WIDTH_PX } from '../quote-detail'
import { NewQuoteDialog, QuotesTable } from '../quotes-list'
import type { QuoteDetail } from '../quote-api'
import { EDITOR, finalizedQuote, makeQuote, seed, serve } from './quote-fixtures'

// jsdom has no PointerEvent; a MouseEvent carries clientY, which is all the
// drag reads.
if (typeof window.PointerEvent === 'undefined') {
  class PointerEventPolyfill extends MouseEvent {
    pointerId: number
    constructor(type: string, init: PointerEventInit = {}) {
      super(type, init)
      this.pointerId = init.pointerId ?? 1
    }
  }
  ;(window as unknown as { PointerEvent: unknown }).PointerEvent = PointerEventPolyfill
}

/**
 * Q2 in the browser. Every sum is the server's; these tests check what the
 * screen shows and what it sends, never a number it worked out.
 */

beforeEach(() => {
  vi.clearAllMocks()
  seed(EDITOR)
})

const ALEXA = {
  ...makeQuote().lines[0],
  id: 'l9',
  name: 'Alexa 35',
  kind: 'equipment_rental',
  quantity: '10.0000',
  period_value: '3.0000',
  factor: '10.0000',
  unit_price: '1200.0000',
  net: '360000.00',
}

describe('Part 0: there is no Factor column; a line that still has a multiplier says so', () => {
  it('shows amount, days and price with no Factor field, and the old multiplier as a note', async () => {
    serve(makeQuote({ lines: [ALEXA] }))
    render(<QuoteDetailScreen quoteId="q1" />)
    expect(((await screen.findByRole('textbox', { name: 'Amount of Alexa 35' })) as HTMLInputElement).value).toBe('10')
    expect((screen.getByRole('textbox', { name: 'Days of Alexa 35' }) as HTMLInputElement).value).toBe('3')
    expect(screen.queryByRole('textbox', { name: 'Factor of Alexa 35' })).toBeNull()
    expect(screen.getByTestId('line-net').textContent).toContain('360,000.00')
    // The factor of 10 is still in the sum, so the line says so instead of hiding it.
    expect(screen.getByTestId('legacy-factor').textContent).toContain('×10 multiplier')
  })

  it('"Remove the multiplier" sets the factor to 1 and nothing else', async () => {
    const quote = makeQuote({ lines: [ALEXA] })
    serve(quote)
    render(<QuoteDetailScreen quoteId="q1" />)
    vi.mocked(api.patch).mockResolvedValue(quote as never)
    fireEvent.click(await screen.findByRole('button', { name: 'Remove the multiplier' }))
    await waitFor(() => expect(vi.mocked(api.patch).mock.calls).toEqual([['/quotes/q1/lines/l9', { factor: '1' }]]))
  })

  it('a line with a factor of 1 has no note', async () => {
    serve(makeQuote())
    render(<QuoteDetailScreen quoteId="q1" />)
    await screen.findAllByTestId('quote-line')
    expect(screen.queryByTestId('legacy-factor')).toBeNull()
  })
})

// ── Fixtures for Parts 1–7 ─────────────────────────────────────────────────

const line = (id: string, name: string, group_id: string | null, position: number, net = '100.00') => ({
  ...makeQuote().lines[0],
  id,
  name,
  group_id,
  position,
  net,
})

/** Crew [DoP, Gaffer], Camera [Alexa], and an empty Extras group. */
function crewAndCamera(overrides: Partial<QuoteDetail> = {}): QuoteDetail {
  return makeQuote({
    groups: [
      { id: 'g1', parent_id: null, position: 10, title: 'Crew', description: null, subtotal: '4200.00', uniform_period: true },
      { id: 'g2', parent_id: null, position: 20, title: 'Camera', description: null, subtotal: '3600.00', uniform_period: true },
      { id: 'g3', parent_id: null, position: 30, title: 'Extras', description: null, subtotal: '0.00', uniform_period: true },
    ],
    lines: [line('l1', 'DoP', 'g1', 10), line('l2', 'Gaffer', 'g1', 20), line('l3', 'Alexa', 'g2', 10)],
    ...overrides,
  })
}

const posted = (path: string) => vi.mocked(api.post).mock.calls.filter(([p]) => p === path).map(([, body]) => body)

async function screenWith(quote: QuoteDetail) {
  serve(quote)
  render(<QuoteDetailScreen quoteId={quote.id} />)
  await screen.findByTestId('quote-lines')
}

describe('Part 1: delete', () => {
  it('a line is deleted with one request', async () => {
    const quote = crewAndCamera()
    await screenWith(quote)
    vi.mocked(api.post).mockResolvedValue(quote as never)
    fireEvent.click(screen.getByRole('button', { name: 'Delete Gaffer' }))
    await waitFor(() => expect(posted('/quotes/q1/lines/l2/remove')).toHaveLength(1))
  })

  it('a group with lines asks one question with the two answers, and "keep" keeps them', async () => {
    const quote = crewAndCamera()
    await screenWith(quote)
    vi.mocked(api.post).mockResolvedValue(quote as never)
    fireEvent.click(screen.getByRole('button', { name: 'Delete Crew' }))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByRole('button', { name: 'Delete group and its 2 lines' })).toBeTruthy()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Delete group only, keep the lines' }))
    await waitFor(() => expect(posted('/quotes/q1/groups/g1/remove')).toEqual([{ lines: 'keep_lines' }]))
  })

  it('"Delete group and its N lines" sends with_lines', async () => {
    const quote = crewAndCamera()
    await screenWith(quote)
    vi.mocked(api.post).mockResolvedValue(quote as never)
    fireEvent.click(screen.getByRole('button', { name: 'Delete Camera' }))
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Delete group and its 1 line' }))
    await waitFor(() => expect(posted('/quotes/q1/groups/g2/remove')).toEqual([{ lines: 'with_lines' }]))
  })

  it('an empty group is deleted without a question', async () => {
    const quote = crewAndCamera()
    await screenWith(quote)
    vi.mocked(api.post).mockResolvedValue(quote as never)
    fireEvent.click(screen.getByRole('button', { name: 'Delete Extras' }))
    await waitFor(() => expect(posted('/quotes/q1/groups/g3/remove')).toEqual([{}]))
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('on a finalized quote delete is off, and the screen says why', async () => {
    await screenWith(finalizedQuote({ groups: crewAndCamera().groups, lines: crewAndCamera().lines, tree: crewAndCamera().tree }))
    const remove = screen.getByRole('button', { name: 'Delete DoP' }) as HTMLButtonElement
    expect(remove.disabled).toBe(true)
    expect(remove.title).toBe('This quote is finalized. Revise it to change it, or make a new version.')
    expect(screen.getByTestId('lines-locked').textContent).toBe('This quote is finalized. Revise it to change it, or make a new version.')
  })
})

describe('Part 2: one order, from the server', () => {
  it('shows the rows in the order of quote.tree, not by the groups’ own positions', async () => {
    // Camera has the lower position, but the server's walk puts Crew first
    // (Crew's sub-group sits inside it). The screen follows the walk.
    const base = crewAndCamera()
    const quote = makeQuote({
      groups: [
        { ...base.groups[0], id: 'g1', title: 'Crew', position: 20 },
        { ...base.groups[1], id: 'g2', title: 'Camera', position: 10 },
        { ...base.groups[2], id: 'gs', title: 'Lighting', parent_id: 'g1', position: 5 },
      ],
      lines: [line('l1', 'DoP', 'g1', 10), line('l9', 'Taxi', null, 99)],
      tree: [
        { kind: 'group', id: 'g1', depth: 0, group_id: null },
        { kind: 'group', id: 'gs', depth: 1, group_id: 'g1' },
        { kind: 'line', id: 'l1', depth: 1, group_id: 'g1' },
        { kind: 'group', id: 'g2', depth: 0, group_id: null },
        { kind: 'line', id: 'l9', depth: 0, group_id: null },
      ],
    })
    await screenWith(quote)
    const names = screen
      .getAllByRole('textbox')
      .map((el) => el.getAttribute('aria-label') ?? '')
      .filter((label) => label.startsWith('Group ') || label.startsWith('Name of '))
    expect(names).toEqual(['Group Crew', 'Group Lighting', 'Name of DoP', 'Group Camera', 'Name of Taxi'])
  })

  it('Add line in a group sends that group; Add line at the bottom sends none', async () => {
    const quote = crewAndCamera()
    await screenWith(quote)
    vi.mocked(api.post).mockResolvedValue(quote as never)
    fireEvent.click(screen.getByRole('button', { name: 'Add line to Camera' }))
    await waitFor(() => expect(posted('/quotes/q1/lines')).toHaveLength(1))
    fireEvent.click(screen.getByTestId('add-line-end'))
    await waitFor(() => expect(posted('/quotes/q1/lines')).toHaveLength(2))
    const [inGroup, atEnd] = posted('/quotes/q1/lines') as { group_id: string | null }[]
    expect(inGroup.group_id).toBe('g2')
    expect(atEnd.group_id).toBeNull()
  })

  it('"Move up" sends one move and shows the order the server sends back', async () => {
    const quote = crewAndCamera()
    const moved = crewAndCamera({
      lines: [line('l2', 'Gaffer', 'g1', 10), line('l1', 'DoP', 'g1', 20), line('l3', 'Alexa', 'g2', 10)],
    })
    await screenWith(quote)
    vi.mocked(api.post).mockResolvedValue(moved as never)
    fireEvent.click(screen.getByRole('button', { name: 'Move Gaffer up' }))
    await waitFor(() => expect(posted('/quotes/q1/move')).toEqual([{ kind: 'line', id: 'l2', group_id: 'g1', index: 0 }]))
    await waitFor(() =>
      expect(screen.getAllByRole('textbox', { name: /^Name of / }).map((el) => el.getAttribute('aria-label'))).toEqual([
        'Name of Gaffer',
        'Name of DoP',
        'Name of Alexa',
      ]),
    )
  })

  it('"Move up" at the very top sends nothing and says why', async () => {
    await screenWith(crewAndCamera())
    fireEvent.click(screen.getByRole('button', { name: 'Move Crew up' }))
    expect(screen.getByTestId('move-reason').textContent).toBe('“Crew” is already at the top of the quote.')
    expect(posted('/quotes/q1/move')).toHaveLength(0)
  })

  it('"Move to…" sends the item to the end of the chosen group', async () => {
    const quote = crewAndCamera()
    await screenWith(quote)
    vi.mocked(api.post).mockResolvedValue(quote as never)
    fireEvent.change(screen.getByRole('combobox', { name: 'Move DoP to' }), { target: { value: 'g2' } })
    await waitFor(() => expect(posted('/quotes/q1/move')).toEqual([{ kind: 'line', id: 'l1', group_id: 'g2', index: 1 }]))
  })

  it('the arrow keys on the handle move one place', async () => {
    const quote = crewAndCamera()
    await screenWith(quote)
    vi.mocked(api.post).mockResolvedValue(quote as never)
    fireEvent.keyDown(screen.getByRole('button', { name: 'Drag DoP' }), { key: 'ArrowDown' })
    await waitFor(() => expect(posted('/quotes/q1/move')).toEqual([{ kind: 'line', id: 'l1', group_id: 'g1', index: 1 }]))
  })
})

/** Give every rendered row a 40 px box, in order, so the drag can measure. */
function layOut() {
  const list = screen.getByTestId('quote-lines')
  list.getBoundingClientRect = () => ({ top: 0, bottom: 1000, left: 0, right: 800, width: 800, height: 1000, x: 0, y: 0, toJSON: () => ({}) })
  const rows = Array.from(list.children).filter((el) => el.querySelector('[data-testid="quote-line"], [data-testid="group-subtotal"]') || el.matches('[data-testid="quote-group"]'))
  rows.forEach((el, i) => {
    ;(el as HTMLElement).getBoundingClientRect = () => ({ top: i * 40, bottom: i * 40 + 40, left: 0, right: 800, width: 800, height: 40, x: 0, y: i * 40, toJSON: () => ({}) })
  })
  return rows.length
}

describe('Part 2: drag with the handle (pointer events)', () => {
  it('shows where the line will land and moves it there on release', async () => {
    const quote = crewAndCamera()
    await screenWith(quote)
    // Rows: Crew 0–40, DoP 40–80, Gaffer 80–120, Camera 120–160, Alexa 160–200, Extras 200–240.
    expect(layOut()).toBe(6)
    vi.mocked(api.post).mockResolvedValue(quote as never)
    fireEvent.pointerDown(screen.getByRole('button', { name: 'Drag DoP' }), { clientY: 60, button: 0 })
    act(() => {
      window.dispatchEvent(new window.PointerEvent('pointermove', { clientY: 150 }))
    })
    const indicator = screen.getByTestId('drop-indicator')
    expect(indicator.getAttribute('data-refused')).toBe('false')
    expect(indicator.style.top).toBe('159px')
    act(() => {
      window.dispatchEvent(new window.PointerEvent('pointerup', { clientY: 150 }))
    })
    await waitFor(() => expect(posted('/quotes/q1/move')).toEqual([{ kind: 'line', id: 'l1', group_id: 'g2', index: 0 }]))
    expect(screen.queryByTestId('drop-indicator')).toBeNull()
  })

  it('a refused drop snaps back: no request, and one line says why', async () => {
    const quote = makeQuote({
      groups: [
        { id: 'g1', parent_id: null, position: 10, title: 'Camera', description: null, subtotal: '0.00', uniform_period: true },
        { id: 'g2', parent_id: 'g1', position: 20, title: 'Lenses', description: null, subtotal: '0.00', uniform_period: true },
      ],
      lines: [line('l1', 'Alexa', 'g1', 10), line('l2', 'Primes', 'g2', 10)],
    })
    await screenWith(quote)
    // Rows: Camera 0–40, Alexa 40–80, Lenses 80–120, Primes 120–160.
    expect(layOut()).toBe(4)
    fireEvent.pointerDown(screen.getByRole('button', { name: 'Drag Camera' }), { clientY: 20, button: 0 })
    act(() => {
      window.dispatchEvent(new window.PointerEvent('pointermove', { clientY: 140 }))
    })
    expect(screen.getByTestId('drop-indicator').getAttribute('data-refused')).toBe('true')
    expect(screen.getByTestId('move-reason').textContent).toBe('“Camera” cannot go inside itself or inside one of its own groups.')
    act(() => {
      window.dispatchEvent(new window.PointerEvent('pointerup', { clientY: 140 }))
    })
    expect(screen.getByTestId('move-reason').textContent).toBe('Not moved: “Camera” cannot go inside itself or inside one of its own groups.')
    expect(posted('/quotes/q1/move')).toHaveLength(0)
  })

  it('Escape cancels a drag without a request', async () => {
    await screenWith(crewAndCamera())
    layOut()
    fireEvent.pointerDown(screen.getByRole('button', { name: 'Drag DoP' }), { clientY: 60, button: 0 })
    act(() => {
      window.dispatchEvent(new window.PointerEvent('pointermove', { clientY: 150 }))
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
      window.dispatchEvent(new window.PointerEvent('pointerup', { clientY: 150 }))
    })
    expect(posted('/quotes/q1/move')).toHaveLength(0)
    expect(screen.queryByTestId('drop-indicator')).toBeNull()
  })
})

describe('Part 3: add from the catalog', () => {
  it('searches the server, ticks several, and adds them in one request to the group', async () => {
    const quote = crewAndCamera()
    const picked = crewAndCamera({ lines: [...crewAndCamera().lines, line('l7', 'Alexa Mini', 'g2', 20, '840.00')] })
    serve(quote, {
      '/quotes/q1/pick-options': {
        options: [
          { source: 'item', id: 'i1', name: 'Alexa Mini', kind: 'equipment_rental', period_unit: 'day', unit_price: '300.0000', has_factor: true, sku: 'CAM-1', note: null },
          { source: 'location', id: 'loc1', name: 'Hotel Sacher', kind: 'travel', period_unit: 'night', unit_price: null, has_factor: false, sku: null, note: 'Locations have no price in FilmBill. Type it on the quote.' },
        ],
      },
    })
    render(<QuoteDetailScreen quoteId="q1" />)
    fireEvent.click(await screen.findByRole('button', { name: 'Add from catalog to Camera' }))
    const picker = await screen.findByTestId('catalog-picker')
    // Nothing ticked: the button is off and says why.
    expect(within(picker).getByTestId('picker-why').textContent).toBe('Tick at least one entry to add.')
    fireEvent.click(await within(picker).findByRole('checkbox', { name: 'Alexa Mini' }))
    fireEvent.click(within(picker).getByRole('checkbox', { name: 'Hotel Sacher' }))
    fireEvent.change(within(picker).getByRole('textbox', { name: 'Days' }), { target: { value: '2,5' } })
    vi.mocked(api.post).mockResolvedValue(picked as never)
    fireEvent.click(within(picker).getByRole('button', { name: 'Add 2 lines' }))
    await waitFor(() =>
      expect(posted('/quotes/q1/lines/pick')).toEqual([
        { group_id: 'g2', days: '2.5', picks: [{ source: 'item', id: 'i1' }, { source: 'location', id: 'loc1' }] },
      ]),
    )
    // The sum on screen is the server's answer.
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'Name of Alexa Mini' })).toBeTruthy())
  })
})

describe('Part 4: a quote from nothing', () => {
  it('New quote needs a customer and a subject, then sends no budget', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path.startsWith('/parties')) return { parties: [{ id: 'party1', name: 'Red Bull GmbH' }], total: 1 } as never
      if (path.startsWith('/projects')) return { projects: [{ id: 'p1', name: 'Spot Sommer 2026' }], total: 1 } as never
      if (path === '/quote-options') return { budgets: [], default_party_id: null, default_language: 'en' } as never
      throw new Error(`unexpected GET ${path}`)
    })
    vi.mocked(api.post).mockResolvedValue(makeQuote({ id: 'q9', budget_id: null }) as never)
    const created = vi.fn()
    render(<NewQuoteDialog open onOpenChange={() => undefined} onCreated={created} />)
    expect((await screen.findByTestId('new-quote-why')).textContent).toBe('Choose the customer.')
    fireEvent.change(await screen.findByRole('combobox', { name: 'Customer' }), { target: { value: 'party1' } })
    expect(screen.getByTestId('new-quote-why').textContent).toBe('Type a subject, for example the name of the shoot.')
    fireEvent.change(screen.getByRole('textbox', { name: 'Subject' }), { target: { value: 'Rough quote' } })
    await waitFor(() => expect((screen.getByRole('combobox', { name: 'Language' }) as HTMLSelectElement).value).toBe('en'))
    fireEvent.click(screen.getByRole('button', { name: 'Make the quote' }))
    await waitFor(() => expect(created).toHaveBeenCalledWith('q9'))
    expect(posted('/quotes')).toEqual([{ party_id: 'party1', project_id: null, language: 'en', title: 'Rough quote' }])
    // The dialog's fields sit in the shared grid.
    expect(screen.getByTestId('new-quote-grid').getAttribute('data-form-grid')).toBe('')
  })

  it('the list says "No budget" and can show only those', async () => {
    const summary = (id: string, budget: boolean) => ({
      ...makeQuote({ id }),
      budget_id: budget ? 'b1' : null,
      budget_name: budget ? 'Estimate' : null,
    })
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path.includes('without_budget=true')) return { quotes: [summary('q2', false)] } as never
      return { quotes: [summary('q1', true), summary('q2', false)] } as never
    })
    render(<QuotesTable emptyText="None" />)
    await waitFor(() => expect(screen.getAllByTestId('quote-budget').map((c) => c.textContent)).toEqual(['Estimate', 'No budget']))
    fireEvent.change(screen.getByRole('combobox', { name: 'Budget' }), { target: { value: 'none' } })
    await waitFor(() => expect(screen.getAllByTestId('quote-budget').map((c) => c.textContent)).toEqual(['No budget']))
    expect(vi.mocked(api.get).mock.calls.some(([p]) => p === '/quotes?without_budget=true')).toBe(true)
    expect(screen.getByTestId('quote-filters').getAttribute('data-form-grid')).toBe('')
  })
})

describe('Part 5: a budget from a quote', () => {
  it('is offered on a quote without a budget and creates the budget in one request', async () => {
    const quote = crewAndCamera({ budget_id: null, budget_name: null })
    await screenWith(quote)
    expect(screen.getByTestId('no-budget').textContent).toBe('No budget')
    vi.mocked(api.post).mockResolvedValue(
      crewAndCamera({
        budget_id: null,
        linked_budget: { id: 'b7', name: 'From AN-2026-0014', net: '7800.00', note: null, project_id: 'p1' },
      }) as never,
    )
    fireEvent.click(screen.getByTestId('create-budget'))
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Create budget' }))
    await waitFor(() => expect(posted('/quotes/q1/create-budget')).toHaveLength(1))
    expect((await screen.findByTestId('linked-budget')).textContent).toContain('From AN-2026-0014')
  })

  it('is off when the project has a budget, and says so', async () => {
    await screenWith(crewAndCamera({ budget_id: null, budget_from_quote_reason: 'This project already has a budget.' }))
    expect((screen.getByTestId('create-budget') as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByTestId('create-budget-reason').textContent).toBe('This project already has a budget.')
  })

  it('a linked quote shows the budget’s total and the server’s note when they differ', async () => {
    await screenWith(
      crewAndCamera({
        budget_id: null,
        linked_budget: { id: 'b7', name: 'Main budget', net: '9100.00', note: 'The budget now totals €9,100.00; this quote says €7,800.00.', project_id: 'p1' },
        budget_from_quote_reason: 'A budget was already made from this quote.',
      }),
    )
    expect(screen.getByTestId('linked-budget-note').textContent).toBe('The budget now totals €9,100.00; this quote says €7,800.00.')
    expect(screen.queryByTestId('create-budget')).toBeNull()
  })

  it('a quote made from a budget has no such button', async () => {
    await screenWith(crewAndCamera())
    expect(screen.queryByTestId('create-budget')).toBeNull()
  })
})

describe('Part 6: narrow screens', () => {
  it('the preview scales to its container, never above the real page', () => {
    expect(previewScale(A4_WIDTH_PX)).toBe(1)
    expect(previewScale(2000)).toBe(1)
    expect(previewScale(A4_WIDTH_PX / 2)).toBeCloseTo(0.5, 6)
    expect(previewScale(0)).toBe(1)
  })

  it('the preview follows its container’s width as it changes', () => {
    let notify: ((entries: { contentRect: { width: number } }[]) => void) | null = null
    const original = window.ResizeObserver
    ;(window as unknown as { ResizeObserver: unknown }).ResizeObserver = class {
      constructor(cb: (entries: { contentRect: { width: number } }[]) => void) {
        notify = cb
      }
      observe() {}
      disconnect() {}
    }
    try {
      render(<ScaledPreview html="<p>page</p>" />)
      act(() => notify?.([{ contentRect: { width: 600 } }]))
      const frame = screen.getByTitle('Quote preview')
      expect(frame.getAttribute('data-scale')).toBe((600 / A4_WIDTH_PX).toFixed(4))
      expect(frame.style.transform).toBe(`scale(${600 / A4_WIDTH_PX})`)
    } finally {
      ;(window as unknown as { ResizeObserver: unknown }).ResizeObserver = original
    }
  })

  it('an empty group says "No lines yet" in the editor', async () => {
    await screenWith(crewAndCamera())
    const hints = screen.getAllByTestId('group-empty')
    expect(hints).toHaveLength(1)
    expect(hints[0].textContent).toContain('No lines yet')
  })

  it('a long line name wraps instead of being cut off, and Enter saves it', async () => {
    const quote = crewAndCamera()
    await screenWith(quote)
    const name = screen.getByRole('textbox', { name: 'Name of DoP' }) as HTMLTextAreaElement
    expect(name.tagName).toBe('TEXTAREA')
    vi.mocked(api.patch).mockResolvedValue(quote as never)
    name.focus()
    fireEvent.change(name, { target: { value: 'Director of photography, second unit' } })
    // Enter leaves the field, which saves; no new line is typed.
    expect(fireEvent.keyDown(name, { key: 'Enter' })).toBe(false)
    expect(document.activeElement).not.toBe(name)
    await waitFor(() =>
      expect(vi.mocked(api.patch).mock.calls).toEqual([['/quotes/q1/lines/l1', { name: 'Director of photography, second unit' }]]),
    )
  })

  it('every figure of a line carries its own label for the two-row layout', async () => {
    await screenWith(crewAndCamera())
    const row = screen.getAllByTestId('quote-line')[0]
    const labels = Array.from(row.querySelectorAll('.ql-label')).map((el) => el.textContent)
    expect(labels).toEqual(['Amount', 'Days', 'Unit', 'Price', 'Discount %', 'VAT', 'Sum'])
  })

  it('the wide layout has a header for every column, including the move and delete controls', async () => {
    await screenWith(crewAndCamera())
    const header = screen.getByTestId('lines-header')
    const cells = Array.from(header.children).map((el) => el.textContent?.trim() ?? '')
    // The first cell is the drag handle's icon, the last names the row controls.
    expect(cells).toEqual(['', 'Name', 'Amount', 'Days', 'Unit', 'Price', 'Discount %', 'VAT', 'Sum', 'Move / delete'])
    expect(header.children[0].getAttribute('title')).toContain('Drag')
    expect(header.children[9].getAttribute('title')).toContain('delete')
  })

  it('a group row has the same cells as the header: handle, title, subtotal, buttons, controls', async () => {
    await screenWith(crewAndCamera())
    const group = screen.getAllByTestId('quote-group')[0].querySelector('.ql-group') as HTMLElement
    const parts = Array.from(group.children).map((el) => (el.matches('.ql-handle') ? 'handle' : el.matches('.ql-group-title') ? 'title' : el.matches('.ql-group-sum') ? 'sum' : el.matches('.ql-group-tools') ? 'tools' : el.matches('.ql-actions') ? 'actions' : '?'))
    expect(parts).toEqual(['handle', 'title', 'sum', 'tools', 'actions'])
    expect(within(group).getByTestId('group-subtotal').textContent).toContain('4,200.00')
    expect(within(group).getByRole('button', { name: 'Delete Crew' })).toBeTruthy()
  })
})

describe('Part 7: the Details form and payment terms', () => {
  it('every detail field sits in the one shared grid', async () => {
    await screenWith(crewAndCamera())
    const grid = screen.getByTestId('details-grid')
    expect(grid.getAttribute('data-form-grid')).toBe('')
    for (const name of ['Subject', 'Valid until', 'Your reference', 'Service from', 'Service until', 'Contact', 'Intro text', 'Closing text', 'Payment terms text']) {
      expect(within(grid).getAllByLabelText(name).length).toBeGreaterThan(0)
    }
    // The long texts take a whole row.
    expect(within(grid).getByRole('textbox', { name: 'Intro text' }).closest('[data-span="full"]')).not.toBeNull()
  })

  it('payment terms: three choices, the text always visible, and what the PDF prints', async () => {
    const quote = crewAndCamera({ payment_terms_choice: 'net14', payment_terms_text: '2 % Skonto', payment_terms_printed: 'Zahlbar innerhalb von 14 Tagen netto.\n2 % Skonto' })
    await screenWith(quote)
    const choice = screen.getByRole('combobox', { name: 'Payment terms' }) as HTMLSelectElement
    expect(Array.from(choice.options).map((o) => o.textContent)).toEqual(['14 days net', '30 days net', '– blank –'])
    expect(choice.value).toBe('net14')
    expect((screen.getByRole('textbox', { name: 'Payment terms text' }) as HTMLInputElement).value).toBe('2 % Skonto')
    expect(screen.getByTestId('payment-terms-printed').textContent).toBe('The PDF prints: Zahlbar innerhalb von 14 Tagen netto.\n2 % Skonto')
    vi.mocked(api.patch).mockResolvedValue(quote as never)
    fireEvent.change(choice, { target: { value: 'net30' } })
    await waitFor(() => expect(vi.mocked(api.patch).mock.calls).toEqual([['/quotes/q1', { payment_terms_choice: 'net30' }]]))
  })

  it('blank with no text: the screen says nothing is printed', async () => {
    await screenWith(crewAndCamera())
    expect(screen.getByTestId('payment-terms-printed').textContent).toBe('The PDF prints no payment terms.')
    expect(screen.getByRole('textbox', { name: 'Payment terms text' })).toBeTruthy()
  })

  it('Intro text grows with its content instead of scrolling', async () => {
    const spy = vi.spyOn(HTMLTextAreaElement.prototype, 'scrollHeight', 'get').mockReturnValue(240)
    try {
      await screenWith(crewAndCamera())
      const intro = screen.getByRole('textbox', { name: 'Intro text' }) as HTMLTextAreaElement
      expect(intro.style.height).toBe('240px')
      expect(intro.style.overflow).toBe('hidden')
    } finally {
      spy.mockRestore()
    }
  })
})
