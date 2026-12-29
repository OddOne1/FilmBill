import * as React from 'react'
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within, act } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn() },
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
vi.mock('next/navigation', () => ({ usePathname: () => '/projects/p1', useParams: () => ({ id: 'p1' }) }))

import { api, ApiError } from '@/lib/api'
import { datesBetween, monthGridFor } from '@/lib/calendar-dates'
import { StripGear, StripGearSummary, GEAR_PICKER_ROWS } from '../[id]/calendar/strip-gear'
import { MonthGrid } from '../[id]/calendar/month-grid'
import { GearTab } from '../[id]/gear-tab'
import { GearPlanner } from '../../catalog/equipment/gear-planner'
import { BookingsTab } from '../../catalog/[id]/gear/bookings-tab'
import type {
  CalendarStrip,
  DeviceAvailability,
  GearBooking,
  GearBookingsPreview,
  GearDay,
  GearWarning,
  ProjectGearStrip,
} from '@/types'

/**
 * Gear on the calendar (B2c-2 part 3; UI-2 made it one row per booking).
 *
 * Rendered with the API's own shapes. Under test is what the screens SEND —
 * the device and quantity, the ticked `ask` dependencies with their
 * quantities, a swap, a "book anyway" note, the note with the check and the
 * cross, the answer to "what about the batteries?", the picker's sort — and
 * which of the API's numbers they draw. Availability, shortages, counts and
 * weights are never worked out on the page.
 */

const SHOOT: CalendarStrip = {
  id: 'b1',
  kind: 'strip',
  type: 'shoot',
  label: 'Shoot',
  start_date: '2026-07-06',
  end_date: '2026-07-08',
  location: null,
  default_call_time: null,
  default_wrap_time: null,
  notes: null,
  position: null,
  is_active: true,
  counts: { shoot: 3 },
  days: datesBetween('2026-07-06', '2026-07-08').map((date) => ({
    id: `d-${date}`,
    block_id: 'b1',
    date,
    type: 'shoot',
    location: null,
    call_time: null,
    wrap_time: null,
    notes: null,
    effective_location: null,
    effective_call_time: null,
    effective_wrap_time: null,
    is_override: false,
    has_own_data: false,
    updated_at: '2026-11-27T10:00:00Z',
  })),
}

const HOLDER = {
  booking_id: 'other',
  project_id: 'p2',
  project_name: 'Doku',
  project_number: 'PRJ-2',
  block_id: 'b2',
  strip_name: 'Dreh',
  status: 'booked' as const,
  quantity: 2,
  dates: ['2026-07-07', '2026-07-08'],
}

const WARNING: GearWarning = {
  kind: 'overbooked',
  booking_id: 'g1',
  device_id: 'camA',
  device_name: 'Camera A',
  owned: 3,
  quantity: 2,
  shortage: 1,
  needed: 4,
  worst_day: '2026-07-07',
  dates: ['2026-07-07', '2026-07-08'],
  message:
    'Camera A is overbooked by 1 on 7 July 2026 – 8 July 2026: 3 owned, 2 wanted here. Doku (strip “Dreh”, booked 2) holds it there. Swap to an alternative, or book anyway with a note.',
  held_by: [HOLDER],
  alternatives: [
    {
      alternative_id: 'alt1',
      device_id: 'camB',
      name: 'Camera B',
      thumbnail_url: null,
      position: 0,
      note: 'needs a different mount',
      price_hint: 'about +150 per day',
      owned: 1,
      min_available: 1,
      worst_day: '2026-07-06',
      enough: false,
    },
  ],
}

function booking(overrides: Partial<GearBooking> = {}): GearBooking {
  return {
    id: 'g1',
    project_id: 'p1',
    project_name: '1000m',
    project_number: 'PRJ-1000',
    block_id: 'b1',
    strip_name: 'Shoot',
    device_id: 'camA',
    device_name: 'Camera A',
    category: 'Camera',
    thumbnail_url: null,
    quantity: 2,
    status: 'scheduled',
    status_note: null,
    booked_on: null,
    booked_by_name: null,
    added_via_booking_id: null,
    added_via_device_name: null,
    association_id: null,
    quantity_per_parent: null,
    follows_parent: false,
    overbooking_note: null,
    removal_note: null,
    weight_kg: '2.500',
    dates: ['2026-07-06', '2026-07-07', '2026-07-08'],
    warning: null,
    created_at: '2026-11-27T10:00:00Z',
    ...overrides,
  }
}

const BATTERY = booking({
  id: 'g2',
  device_id: 'bat',
  device_name: 'Battery',
  quantity: 4,
  added_via_booking_id: 'g1',
  added_via_device_name: 'Camera A',
  association_id: 'as-bat',
  quantity_per_parent: 2,
  follows_parent: true,
  weight_kg: '0.400',
})

function gearStrip(bookings: GearBooking[]): ProjectGearStrip {
  return {
    block_id: 'b1',
    strip_name: 'Shoot',
    type: 'shoot',
    start_date: '2026-07-06',
    end_date: '2026-07-08',
    // The API's counts, deliberately not what the rows would add up to, so
    // a page that counted for itself would show something else.
    counts: { scheduled: 6, booked: 0, overbooked: bookings.filter((b) => b.warning).length },
    total_weight_kg: '6.600',
    items_without_weight: 2,
    bookings,
  }
}

function day(date: string, numbers: Partial<GearDay>): GearDay {
  return { date, owned: 3, scheduled: 0, booked: 0, available: 3, overbooked: false, shortage: 0, holders: [], ...numbers }
}

/** Camera A over 6–8 July: 3 free on the 6th, 1 on the 7th, 2 on the 8th.
 *  The lowest day governs: 1 available, 1 booked, 1 scheduled. */
const CAMERA_A: DeviceAvailability = {
  device_id: 'camA',
  name: 'Camera A',
  category: 'Camera',
  thumbnail_url: null,
  owned: 3,
  min_available: 1,
  worst_day: '2026-07-07',
  scheduled: 1,
  booked: 1,
  overbooked: false,
  shortage: 0,
  days: [
    day('2026-07-06', {}),
    day('2026-07-07', { booked: 1, scheduled: 1, available: 1, holders: [{ ...HOLDER, quantity: 1, dates: ['2026-07-07'] }] }),
    day('2026-07-08', { booked: 1, available: 2 }),
  ],
}
const LIGHT: DeviceAvailability = {
  device_id: 'light',
  name: 'Light',
  category: 'Light',
  thumbnail_url: null,
  owned: 2,
  min_available: -1,
  worst_day: '2026-07-06',
  scheduled: 1,
  booked: 2,
  overbooked: true,
  shortage: 1,
  days: [
    day('2026-07-06', { owned: 2, booked: 2, scheduled: 1, available: -1, overbooked: true, shortage: 1, holders: [HOLDER] }),
    day('2026-07-07', { owned: 2, booked: 2, available: 0 }),
    day('2026-07-08', { owned: 2, booked: 1, available: 1 }),
  ],
}

function routeGets(devices: DeviceAvailability[] = [CAMERA_A, LIGHT], total = devices.length) {
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path.startsWith('/gear/availability'))
      return { range_start: '2026-07-06', range_end: '2026-07-08', devices, total, categories: ['Camera', 'Light', 'Power'] }
    throw new Error(`unexpected GET ${path}`)
  })
}

function renderGear(bookings: GearBooking[], { canEdit = true } = {}) {
  const onChanged = vi.fn()
  render(<StripGear projectId="p1" strip={SHOOT} gear={gearStrip(bookings)} canEdit={canEdit} onChanged={onChanged} />)
  return onChanged
}

const NO_SUGGESTIONS: GearBookingsPreview = {
  bookings: [
    { device_id: 'camA', device_name: 'Camera A', thumbnail_url: null, quantity: 2, via: 'direct', parent_device_id: null, association_id: null, dates: [], owned: 3, min_available: 1, available_after: -1 },
  ],
  suggestions: [],
}
const WITH_FILTER: GearBookingsPreview = {
  bookings: [
    ...NO_SUGGESTIONS.bookings,
    { device_id: 'bat', device_name: 'Battery', thumbnail_url: null, quantity: 4, via: 'always', parent_device_id: 'camA', association_id: 'as-bat', dates: [], owned: 6, min_available: 6, available_after: 2 },
  ],
  suggestions: [
    { parent_device_id: 'camA', parent_device_name: 'Camera A', association_id: 'as-filter', device_id: 'filter', device_name: 'Filter', thumbnail_url: null, quantity: 2, quantity_per_parent: 1, note: null },
  ],
}


/** The strip as the API holds it: `onChanged` reloads, as the tabs do. */
function Live({ initial, added }: { initial: GearBooking[]; added: GearBooking[] }) {
  const [list, setList] = React.useState(initial)
  return <StripGear projectId="p1" strip={SHOOT} gear={gearStrip(list)} canEdit onChanged={() => setList([...initial, ...added])} />
}

const row = (text: string) => screen.getAllByTestId('strip-gear-row').find((li) => li.textContent?.includes(text)) as HTMLElement

async function openPicker() {
  const user = userEvent.setup()
  await user.click(screen.getByTestId('gear-picker-search'))
  return { user, rows: await screen.findAllByTestId('gear-picker-row') }
}

async function chooseCamera(quantity = '2') {
  fireEvent.change(screen.getByTestId('gear-picker-quantity'), { target: { value: quantity } })
  const { rows } = await openPicker()
  fireEvent.mouseDown(rows[0])
}

const ASKS = {
  removed: false,
  booking: booking({ status: 'booked' }),
  dependents: [BATTERY],
  dependents_choice: null,
  question: 'Camera A was booked with 4 × Battery. Cancel them too, or keep them on the strip as bookings of their own?',
}
const REMOVED = { removed: true, booking: booking({ status: 'cancelled' }), dependents: [BATTERY], dependents_choice: 'cancel', question: null }

describe('the strip panel: one row per booking', () => {
  beforeEach(() => {
    // reset, not clear: a queued one-time answer must not leak into the next test.
    vi.resetAllMocks()
    routeGets()
  })

  it('a row shows quantity × device, the parent, days, status and the API’s overbooked sentence', () => {
    renderGear([booking({ warning: WARNING }), BATTERY])
    const rows = screen.getAllByTestId('strip-gear-row')
    expect(rows.map((li) => li.textContent)).toEqual([
      expect.stringContaining('2 × Camera A'),
      expect.stringContaining('4 × Battery · with Camera A'),
    ])
    expect(within(rows[0]).getByTestId('strip-gear-days-summary')).toHaveTextContent('6–8 Jul')
    expect(within(rows[0]).getByTestId('strip-gear-status')).toHaveTextContent('scheduled')
    expect(within(rows[0]).getByTestId('strip-gear-overbooked')).toHaveAttribute('title', WARNING.message)
    expect(within(rows[1]).queryByTestId('strip-gear-overbooked')).toBeNull()
    expect(screen.getByTestId('strip-gear-counts')).toHaveTextContent('6 scheduled')
  })

  it('no checkbox and no bulk button anywhere on a collapsed strip', () => {
    renderGear([booking(), BATTERY, booking({ id: 'g3', device_id: 'light', device_name: 'Light', status: 'booked' })])
    expect(screen.queryAllByRole('checkbox')).toEqual([])
    expect(document.querySelector('input[type="checkbox"]')).toBeNull()
    expect(screen.queryByText(/Mark selected as booked/)).toBeNull()
  })

  it('the note asks how it was confirmed while scheduled, and for a reason once booked', () => {
    renderGear([booking(), booking({ id: 'g3', device_id: 'light', device_name: 'Light', status: 'booked' })])
    expect(within(row('Camera A')).getByTestId('strip-gear-note')).toHaveAttribute('placeholder', 'Confirmed how? e.g. by phone')
    expect(within(row('Light')).getByTestId('strip-gear-note')).toHaveAttribute('placeholder', 'Reason (optional)')
  })

  it('scheduled: the check marks it booked and sends the note', async () => {
    vi.mocked(api.post).mockResolvedValue(booking({ status: 'booked' }))
    const onChanged = renderGear([booking()])
    fireEvent.change(screen.getByTestId('strip-gear-note'), { target: { value: 'by phone' } })
    fireEvent.click(screen.getByRole('button', { name: 'Mark booked' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/gear/g1/status', { status: 'booked', note: 'by phone' }))
    await waitFor(() => expect(onChanged).toHaveBeenCalled())
  })

  it('scheduled: the cross takes it off the strip at once (cancelled — gear has no declined), with the note', async () => {
    vi.mocked(api.post).mockResolvedValue({ removed: true, booking: booking({ status: 'cancelled' }), dependents: [], dependents_choice: null, question: null })
    renderGear([booking({ device_id: 'light', device_name: 'Light' })])
    fireEvent.change(screen.getByTestId('strip-gear-note'), { target: { value: 'not needed' } })
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/gear/g1/remove', { note: 'not needed' }))
    expect(screen.queryByTestId('strip-gear-confirm')).toBeNull()
    expect(vi.mocked(api.post).mock.calls.some(([path]) => String(path).endsWith('/status'))).toBe(false)
  })

  it('booked: the check is a muted mark, and the cross asks before cancelling', async () => {
    vi.mocked(api.post).mockResolvedValue({ removed: true, booking: booking({ status: 'cancelled' }), dependents: [], dependents_choice: null, question: null })
    renderGear([booking({ status: 'booked' })])
    expect(screen.queryByRole('button', { name: 'Mark booked' })).toBeNull()
    expect(screen.getByTestId('strip-gear-booked-mark')).toHaveTextContent('booked')
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(api.post).not.toHaveBeenCalled()
    expect(screen.getByTestId('strip-gear-confirm')).toHaveTextContent('Cancel 2 × Camera A on 6–8 Jul? It stays in the history.')
    fireEvent.click(screen.getByRole('button', { name: 'Keep' }))
    expect(screen.queryByTestId('strip-gear-confirm')).toBeNull()
    expect(api.post).not.toHaveBeenCalled()
    fireEvent.change(screen.getByTestId('strip-gear-note'), { target: { value: 'shoot cut' } })
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    fireEvent.click(screen.getByRole('button', { name: 'Cancel booking' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/gear/g1/remove', { note: 'shoot cut' }))
  })

  it('a booked parent: after the confirmation it still asks what happens to its dependents, and sends the answer', async () => {
    vi.mocked(api.post).mockResolvedValueOnce(ASKS).mockResolvedValueOnce(REMOVED)
    renderGear([booking({ status: 'booked' }), { ...BATTERY, status: 'booked' }])
    fireEvent.change(within(row('Camera A')).getByTestId('strip-gear-note'), { target: { value: 'shoot cut' } })
    fireEvent.click(within(row('Camera A')).getByRole('button', { name: 'Cancel' }))
    fireEvent.click(screen.getByRole('button', { name: 'Cancel booking' }))
    const question = await screen.findByTestId('strip-gear-dependents-question')
    expect(question).toHaveTextContent('Camera A was booked with 4 × Battery. Cancel them too, or keep them')
    // The first request names no answer: the API, not the page, decides to ask.
    expect(api.post).toHaveBeenNthCalledWith(1, '/projects/p1/gear/g1/remove', { note: 'shoot cut' })
    expect(api.post).toHaveBeenCalledTimes(1)
    fireEvent.click(within(question).getByTestId('strip-gear-dependents-cancel'))
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/projects/p1/gear/g1/remove', { note: 'shoot cut', dependents: 'cancel' }))
    await waitFor(() => expect(screen.queryByTestId('strip-gear-dependents-question')).toBeNull())
  })

  it('a scheduled parent asks about its dependents too; Keep them sends keep, Don’t remove sends nothing', async () => {
    vi.mocked(api.post)
      .mockResolvedValueOnce({ ...ASKS, booking: booking() })
      .mockResolvedValueOnce({ ...ASKS, booking: booking() })
      .mockResolvedValueOnce({ ...REMOVED, dependents_choice: 'keep' })
    renderGear([booking(), BATTERY])
    fireEvent.click(within(row('Camera A')).getByRole('button', { name: 'Cancel' }))
    const question = await screen.findByTestId('strip-gear-dependents-question')
    fireEvent.click(within(question).getByRole('button', { name: 'Don’t remove' }))
    expect(screen.queryByTestId('strip-gear-dependents-question')).toBeNull()
    expect(api.post).toHaveBeenCalledTimes(1)

    fireEvent.click(within(row('Camera A')).getByRole('button', { name: 'Cancel' }))
    fireEvent.click(within(await screen.findByTestId('strip-gear-dependents-question')).getByTestId('strip-gear-dependents-keep'))
    await waitFor(() => expect(api.post).toHaveBeenLastCalledWith('/projects/p1/gear/g1/remove', { note: null, dependents: 'keep' }))
  })

  it('removed bookings sit dimmed under “Not on this strip”, with Restore', async () => {
    vi.mocked(api.post).mockResolvedValue(booking())
    renderGear([booking({ id: 'g3', device_id: 'light', device_name: 'Light' }), booking({ status: 'cancelled', removal_note: 'shoot cut' })])
    expect(screen.getAllByTestId('strip-gear-row')).toHaveLength(1)
    const gone = screen.getByTestId('strip-gear-gone')
    expect(within(gone).getByText('Not on this strip (1)')).toBeInTheDocument()
    const goneRow = within(gone).getByTestId('strip-gear-gone-row')
    expect(goneRow).toHaveTextContent('2 × Camera A')
    expect(goneRow).toHaveTextContent('shoot cut')
    expect(goneRow.className).toMatch(/opacity-60/)
    fireEvent.click(within(goneRow).getByRole('button', { name: 'Restore' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/gear/g1/status', { status: 'scheduled', note: null }))
    expect(screen.queryByTestId('gear-overbooking-dialog')).toBeNull()
  })

  it('a restore that comes back short opens the overbooking popup', async () => {
    vi.mocked(api.post).mockResolvedValue(booking({ warning: WARNING }))
    renderGear([booking({ status: 'cancelled' })])
    fireEvent.click(screen.getByRole('button', { name: 'Restore' }))
    const dialog = await screen.findByTestId('gear-overbooking-dialog')
    expect(within(dialog).getByTestId('gear-overbooking-shortage')).toHaveTextContent('You own 3 Camera A. 4 are needed on these days.')
  })

  it('a refused restore shows the API’s sentence', async () => {
    vi.mocked(api.post).mockRejectedValue(new ApiError(409, 'Camera A is already on this strip again, added after this was removed. Change that booking instead.'))
    renderGear([booking({ status: 'cancelled' })])
    fireEvent.click(screen.getByRole('button', { name: 'Restore' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Camera A is already on this strip again, added after this was removed.')
  })

  it('every control works from the keyboard', async () => {
    vi.mocked(api.post).mockResolvedValue(booking({ status: 'booked' }))
    renderGear([booking()])
    const user = userEvent.setup()
    screen.getByTestId('strip-gear-note').focus()
    await user.keyboard('by mail')
    await user.tab()
    expect(screen.getByRole('button', { name: 'Mark booked' })).toHaveFocus()
    await user.keyboard('{Enter}')
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/projects/p1/gear/g1/status', { status: 'booked', note: 'by mail' }))
    await user.tab()
    expect(screen.getByRole('button', { name: 'Cancel' })).toHaveFocus()
    screen.getByTestId('strip-gear-name').focus()
    await user.keyboard('{Enter}')
    expect(screen.getByTestId('strip-gear-editor')).toBeInTheDocument()
  })

  it('a dependent changed by hand shows the API sentence that it no longer follows', async () => {
    vi.mocked(api.patch).mockResolvedValue({
      booking: { ...BATTERY, quantity: 5, follows_parent: false },
      warnings: [],
      recalculated: [],
      stopped_following: true,
      message: 'Battery no longer follows Camera A: its quantity and days stay as you set them.',
    })
    renderGear([booking(), BATTERY])
    fireEvent.click(within(row('Battery')).getByTestId('strip-gear-name'))
    expect(screen.getByText('Added with Camera A — 2 per Camera A, follows its quantity.')).toBeInTheDocument()
    expect(screen.getByTestId('strip-gear-save-quantity')).toBeDisabled()
    expect(screen.getByText('Change the number to save it.')).toBeInTheDocument()
    fireEvent.change(screen.getByTestId('strip-gear-quantity-input'), { target: { value: '5' } })
    fireEvent.click(screen.getByTestId('strip-gear-save-quantity'))
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/projects/p1/gear/g2', { quantity: 5 }))
    expect(await screen.findByTestId('strip-gear-notice')).toHaveTextContent(
      'Battery no longer follows Camera A: its quantity and days stay as you set them.',
    )
  })

  it('is read-only without projects.edit and says why', () => {
    renderGear([booking(), BATTERY, booking({ id: 'g9', status: 'cancelled', device_id: 'light', device_name: 'Light' })], { canEdit: false })
    expect(screen.getByTestId('strip-gear-read-only')).toHaveTextContent('needs the project edit permission')
    expect(screen.queryByTestId('gear-picker-search')).toBeNull()
    expect(screen.queryByTestId('strip-gear-note')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Mark booked' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Cancel' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Restore' })).toBeNull()
    fireEvent.click(within(row('Camera A')).getByTestId('strip-gear-name'))
    expect(screen.queryByTestId('strip-gear-save-days')).toBeNull()
  })
})

describe('the strip panel: the Add gear picker', () => {
  beforeEach(() => {
    // reset, not clear: a queued one-time answer must not leak into the next test.
    vi.resetAllMocks()
    routeGets()
  })

  it('opens on focus, asks for the first rows with the most available first, and draws the API’s numbers', async () => {
    renderGear([])
    expect(screen.queryByTestId('gear-picker-dropdown')).toBeNull()
    const { rows } = await openPicker()
    expect(api.get).toHaveBeenCalledWith(`/gear/availability?from=2026-07-06&to=2026-07-08&sort=available_first&limit=${GEAR_PICKER_ROWS}`)
    expect(within(rows[0]).getByText('Camera A')).toBeInTheDocument()
    expect(within(rows[0]).getByTestId('gear-picker-category-name')).toHaveTextContent('Camera')
    expect(within(rows[0]).getByTestId('device-thumb-placeholder')).toBeInTheDocument()
    const camera = within(rows[0]).getByTestId('gear-picker-availability')
    expect(camera).toHaveTextContent('3 owned · 1 available · 1 booked · 1 scheduled')
    expect(camera.getAttribute('title')).toBe(
      [
        'M 6 Jul: 3 available (0 booked, 0 scheduled)',
        'T 7 Jul: 1 available (1 booked, 1 scheduled)',
        'W 8 Jul: 2 available (1 booked, 0 scheduled)',
      ].join('\n'),
    )
    const light = within(rows[1]).getByTestId('gear-picker-availability')
    expect(light).toHaveTextContent('2 owned · -1 available · 2 booked · 1 scheduled')
    expect(light).toHaveAttribute('data-overbooked', 'true')
  })

  it('an empty search shows at most 8 rows, never the whole inventory', async () => {
    const twelve = Array.from({ length: 12 }, (_, i) => ({ ...CAMERA_A, device_id: `d${i}`, name: `Device ${String(i).padStart(2, '0')}` }))
    routeGets(twelve, 30)
    renderGear([])
    const { rows } = await openPicker()
    expect(rows).toHaveLength(GEAR_PICKER_ROWS)
    expect(GEAR_PICKER_ROWS).toBe(8)
    expect(screen.getByTestId('gear-picker-more')).toHaveTextContent('Showing 8 of 30. Type to narrow it down.')
  })

  it('a typed search asks for more, and a different sort is a different request', async () => {
    renderGear([])
    const { user } = await openPicker()
    expect(within(screen.getByTestId('gear-picker-sort')).getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Available first',
      'A–Z',
      'Booked first',
    ])
    await user.type(screen.getByTestId('gear-picker-search'), 'cam')
    await waitFor(() => expect(api.get).toHaveBeenCalledWith('/gear/availability?from=2026-07-06&to=2026-07-08&sort=available_first&q=cam&limit=50'))
    for (const sort of ['name', 'booked_first']) {
      fireEvent.change(screen.getByTestId('gear-picker-sort'), { target: { value: sort } })
      await waitFor(() => expect(api.get).toHaveBeenCalledWith(`/gear/availability?from=2026-07-06&to=2026-07-08&sort=${sort}&q=cam&limit=50`))
    }
  })

  it('the category filter lists the API’s categories and sends the one chosen', async () => {
    renderGear([])
    await openPicker()
    expect(within(screen.getByTestId('gear-picker-category')).getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Any category',
      'Camera',
      'Light',
      'Power',
    ])
    fireEvent.change(screen.getByTestId('gear-picker-category'), { target: { value: 'Power' } })
    await waitFor(() => expect(api.get).toHaveBeenCalledWith('/gear/availability?from=2026-07-06&to=2026-07-08&sort=available_first&category=Power&limit=8'))
  })

  it('without ask dependencies a choice is added at once; the list closes and the cursor goes to its note', async () => {
    vi.mocked(api.post).mockImplementation(async (path: string) => {
      if (path.endsWith('/preview')) return NO_SUGGESTIONS
      return { bookings: [booking(), BATTERY], warnings: [], suggestions: [] }
    })
    render(<Live initial={[]} added={[booking(), BATTERY]} />)
    await chooseCamera()
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/projects/p1/blocks/b1/gear', {
        bookings: [{ device_id: 'camA', quantity: 2, chosen_dependencies: [] }],
      }),
    )
    await waitFor(() => expect(within(row('Camera A')).getByTestId('strip-gear-note')).toHaveFocus())
    expect(screen.queryByTestId('gear-picker-dropdown')).toBeNull()
    expect(screen.getByTestId('strip-gear-notice')).toHaveTextContent('Camera A came with 4 × Battery.')
    expect(screen.queryByTestId('gear-dependencies-dialog')).toBeNull()
    expect(screen.getByTestId('gear-picker-quantity')).toHaveValue('1')
  })

  it('a quantity that is not a whole number stops a choice and says why', async () => {
    renderGear([])
    fireEvent.change(screen.getByTestId('gear-picker-quantity'), { target: { value: '0' } })
    expect(screen.getByTestId('gear-picker-quantity-hint')).toHaveTextContent('Type a whole number of at least 1 before choosing.')
    const { rows } = await openPicker()
    fireEvent.mouseDown(rows[0])
    expect(api.post).not.toHaveBeenCalled()
  })

  it('a device already on the strip is changed in its row, not added twice', async () => {
    renderGear([booking()])
    const { rows } = await openPicker()
    expect(within(rows[0]).getByTestId('gear-picker-here')).toHaveTextContent('on this strip — change the quantity there')
    fireEvent.mouseDown(rows[0])
    expect(api.post).not.toHaveBeenCalled()
  })

  it('the dependency popup lists the ask ones unticked with their quantities and the always ones as added automatically', async () => {
    vi.mocked(api.post).mockImplementation(async (path: string) => {
      if (path.endsWith('/preview')) return WITH_FILTER
      return { bookings: [booking(), BATTERY], warnings: [], suggestions: [] }
    })
    renderGear([])
    await chooseCamera()
    const dialog = await screen.findByTestId('gear-dependencies-dialog')
    expect(within(dialog).getByText('2 × Camera A: also book?')).toBeInTheDocument()
    expect(within(dialog).getByTestId('gear-dependency-always')).toHaveTextContent('Added automatically: 4 × Battery.')
    const filter = within(dialog).getByRole('checkbox', { name: 'Also book Filter' })
    expect(filter).not.toBeChecked()
    expect(within(dialog).getByTestId('gear-dependency-quantity')).toHaveValue('2')
    expect(api.post).toHaveBeenCalledTimes(1) // only the preview so far
    fireEvent.click(filter)
    fireEvent.change(within(dialog).getByTestId('gear-dependency-quantity'), { target: { value: '1' } })
    fireEvent.click(within(dialog).getByTestId('gear-dependencies-confirm'))
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/projects/p1/blocks/b1/gear', {
        bookings: [{ device_id: 'camA', quantity: 2, chosen_dependencies: [{ association_id: 'as-filter', quantity: 1 }] }],
      }),
    )
  })

  it('an ask dependency left unticked is not sent', async () => {
    vi.mocked(api.post).mockImplementation(async (path: string) => {
      if (path.endsWith('/preview')) return WITH_FILTER
      return { bookings: [booking(), BATTERY], warnings: [], suggestions: [] }
    })
    renderGear([])
    await chooseCamera()
    fireEvent.click(within(await screen.findByTestId('gear-dependencies-dialog')).getByTestId('gear-dependencies-confirm'))
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/projects/p1/blocks/b1/gear', {
        bookings: [{ device_id: 'camA', quantity: 2, chosen_dependencies: [] }],
      }),
    )
  })

  it('a save that comes back short opens the overbooking popup: who holds it, the alternatives, and Swap', async () => {
    vi.mocked(api.post).mockImplementation(async (path: string) => {
      if (path.endsWith('/preview')) return NO_SUGGESTIONS
      return { bookings: [booking({ warning: WARNING })], warnings: [WARNING], suggestions: [] }
    })
    vi.mocked(api.patch).mockResolvedValue({ booking: booking({ device_id: 'camB', device_name: 'Camera B' }), warnings: [], recalculated: [], stopped_following: false, message: null })
    renderGear([])
    await chooseCamera()
    const dialog = await screen.findByTestId('gear-overbooking-dialog')
    // UI-3 part 7: one plain sentence, the API's numbers (owned, needed).
    expect(within(dialog).getByTestId('gear-overbooking-shortage')).toHaveTextContent(/^You own 3 Camera A\. 4 are needed on these days\.$/)
    // Four parts, a dividing line between each, in this order.
    const section = within(dialog).getByTestId('gear-overbooking')
    expect(section.className).toContain('divide-y')
    expect(within(section).getAllByTestId('gear-overbooking-part').map((part) => part.dataset.part)).toEqual([
      'shortage',
      'held-by',
      'alternatives',
      'actions',
    ])
    // The alternative is a row with the same traffic light: 1 free, 2 wanted → amber.
    expect(within(dialog).getByTestId('gear-overbooking-alternative')).toHaveAttribute('data-light', 'amber')
    expect(within(dialog).getByTestId('gear-overbooking-held-by')).toHaveTextContent('Doku · strip “Dreh” · 7 Jul, 8 Jul · booked 2')
    const alternative = within(dialog).getByTestId('gear-overbooking-alternative')
    expect(within(alternative).getByTestId('gear-overbooking-alternative-availability')).toHaveTextContent('1 owned · 1 available on these days')
    expect(alternative).toHaveTextContent('needs a different mount · about +150 per day')
    fireEvent.click(within(alternative).getByTestId('gear-overbooking-swap'))
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/projects/p1/gear/g1', { device_id: 'camB' }))
    await waitFor(() => expect(screen.queryByTestId('gear-overbooking-dialog')).toBeNull())
    expect(screen.getByTestId('strip-gear-notice')).toHaveTextContent('Swapped Camera A for Camera B.')
  })

  it('Book anyway keeps the booking and records the note', async () => {
    vi.mocked(api.post).mockImplementation(async (path: string) => {
      if (path.endsWith('/preview')) return NO_SUGGESTIONS
      return { bookings: [booking({ warning: WARNING })], warnings: [WARNING], suggestions: [] }
    })
    vi.mocked(api.patch).mockResolvedValue({ booking: booking({ warning: WARNING, overbooking_note: 'renting in' }), warnings: [WARNING], recalculated: [], stopped_following: false, message: null })
    renderGear([])
    await chooseCamera()
    const dialog = await screen.findByTestId('gear-overbooking-dialog')
    fireEvent.change(within(dialog).getByTestId('gear-overbooking-note'), { target: { value: 'renting in' } })
    fireEvent.click(within(dialog).getByTestId('gear-overbooking-book-anyway'))
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/projects/p1/gear/g1', { overbooking_note: 'renting in' }))
    await waitFor(() => expect(screen.queryByTestId('gear-overbooking-dialog')).toBeNull())
    expect(screen.getByTestId('strip-gear-notice')).toHaveTextContent('Camera A is booked although it is short by 1.')
  })

  it('Cancel in the popup removes the booking with its dependencies', async () => {
    vi.mocked(api.post).mockImplementation(async (path: string) => {
      if (path.endsWith('/preview')) return NO_SUGGESTIONS
      if (path.endsWith('/remove')) return { removed: true, booking: booking({ status: 'cancelled' }), dependents: [], dependents_choice: null, question: null }
      return { bookings: [booking({ warning: WARNING })], warnings: [WARNING], suggestions: [] }
    })
    renderGear([])
    await chooseCamera()
    fireEvent.click(within(await screen.findByTestId('gear-overbooking-dialog')).getByTestId('gear-overbooking-cancel'))
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/projects/p1/gear/g1/remove', { note: 'Not booked: overbooked', dependents: 'cancel' }),
    )
  })

  it('from the keyboard: arrows move, Enter chooses, Escape closes', async () => {
    vi.mocked(api.post).mockImplementation(async (path: string) => {
      if (path.endsWith('/preview')) return { ...NO_SUGGESTIONS, bookings: [{ ...NO_SUGGESTIONS.bookings[0], device_id: 'light', device_name: 'Light' }] }
      return { bookings: [booking({ device_id: 'light', device_name: 'Light' })], warnings: [], suggestions: [] }
    })
    renderGear([])
    const { user, rows } = await openPicker()
    expect(rows[0]).toHaveAttribute('aria-selected', 'true')
    await user.keyboard('{Escape}')
    expect(screen.queryByTestId('gear-picker-dropdown')).toBeNull()
    await user.keyboard('{ArrowDown}')
    await screen.findAllByTestId('gear-picker-row')
    await user.keyboard('{ArrowDown}')
    expect(screen.getAllByTestId('gear-picker-row')[1]).toHaveAttribute('aria-selected', 'true')
    await user.keyboard('{Enter}')
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith('/projects/p1/blocks/b1/gear', {
        bookings: [{ device_id: 'light', quantity: 1, chosen_dependencies: [] }],
      }),
    )
  })

  it('closes when the person clicks elsewhere', async () => {
    renderGear([])
    await openPicker()
    act(() => {
      fireEvent.mouseDown(document.body)
    })
    expect(screen.queryByTestId('gear-picker-dropdown')).toBeNull()
  })
})

describe('the strip badge on the calendar', () => {
  it('reads "Gear: 6 booked · 2 scheduled" with a marker when something is overbooked', () => {
    render(
      <MonthGrid
        month="2026-07"
        weeks={monthGridFor('2026-07')}
        strips={[SHOOT]}
        today="2026-07-01"
        projectStart="2026-07-01"
        projectEnd={null}
        canEdit={false}
        selectedStripId={null}
        pick={null}
        onPickRange={() => {}}
        onPickDay={() => {}}
        onOpenStrip={() => {}}
        onMove={() => {}}
        onResize={() => {}}
        onShowDay={() => {}}
        gearCounts={{ b1: { booked: 6, scheduled: 2, overbooked: 1 } }}
      />,
    )
    expect(screen.getByTestId('strip-gear-badge')).toHaveTextContent('Gear: 6 booked · 2 scheduled')
    expect(screen.getByTestId('strip-gear-overbooked-marker')).toBeInTheDocument()
  })

  it('has no gear badge on a strip with no gear', () => {
    render(
      <MonthGrid
        month="2026-07"
        weeks={monthGridFor('2026-07')}
        strips={[SHOOT]}
        today="2026-07-01"
        projectStart="2026-07-01"
        projectEnd={null}
        canEdit={false}
        selectedStripId={null}
        pick={null}
        onPickRange={() => {}}
        onPickDay={() => {}}
        onOpenStrip={() => {}}
        onMove={() => {}}
        onResize={() => {}}
        onShowDay={() => {}}
        gearCounts={{ b1: { booked: 0, scheduled: 0, overbooked: 0 } }}
      />,
    )
    expect(screen.queryByTestId('strip-gear-badge')).toBeNull()
    expect(screen.queryByTestId('strip-gear-overbooked-marker')).toBeNull()
  })
})

describe('Gear → Planner', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    routeGets()
  })

  it('a traffic light per cell and no number in it: red overbooked, amber all in use, green still free', async () => {
    render(<GearPlanner categories={['Camera', 'Light']} />)
    const rows = await screen.findAllByTestId('gear-planner-row')
    const light = within(rows[1]).getAllByTestId('gear-planner-cell')
    // Light: 6 July overbooked (−1), 7 July 0 available, 8 July 1 available.
    expect(light.map((cell) => cell.dataset.light)).toEqual(['red', 'amber', 'green'])
    expect(light[0].className).toContain('bg-status-error')
    expect(light[1].className).toContain('bg-status-warning')
    expect(light[2].className).toContain('bg-status-success')
    // Camera A always has some free: green all week.
    expect(within(rows[0]).getAllByTestId('gear-planner-cell').map((cell) => cell.dataset.light)).toEqual(['green', 'green', 'green'])
    for (const cell of screen.getAllByTestId('gear-planner-cell')) expect(cell.textContent).toBe('')
    expect(screen.getByTestId('gear-light-legend')).toHaveTextContent('still available')
    expect(screen.getByTestId('gear-light-legend')).toHaveTextContent('everything owned is in use')
    expect(screen.getByTestId('gear-light-legend')).toHaveTextContent('overbooked')
  })

  it('a scheduled-only day that takes everything is amber, like a booked one', async () => {
    const held: DeviceAvailability = {
      ...CAMERA_A,
      days: [day('2026-07-06', { scheduled: 3, booked: 0, available: 0 }), day('2026-07-07', {}), day('2026-07-08', {})],
    }
    routeGets([held])
    render(<GearPlanner categories={['Camera']} />)
    const [row] = await screen.findAllByTestId('gear-planner-row')
    expect(within(row).getAllByTestId('gear-planner-cell')[0].dataset.light).toBe('amber')
  })

  it('a company entry that holds the device is named as one and opens in the Planner', async () => {
    const away = { ...HOLDER, booking_id: 'e-row', project_id: null, block_id: null, entry_id: 'e1', project_name: 'Office closed', strip_name: '' }
    routeGets([{ ...LIGHT, days: [day('2026-07-06', { owned: 2, booked: 2, available: 0, holders: [away] })] }])
    render(<GearPlanner categories={['Light']} />)
    const [row] = await screen.findAllByTestId('gear-planner-row')
    fireEvent.click(within(row).getAllByTestId('gear-planner-cell')[0])
    const [entry] = within(screen.getByTestId('gear-day-popup')).getAllByTestId('gear-popup-entry')
    expect(entry).toHaveTextContent('Office closed')
    expect(entry).toHaveTextContent('Company entry')
    expect(within(entry).getByTestId('gear-popup-strip-link')).toHaveAttribute('href', '/planner?entry=e1')
  })

  it('hover says it in a sentence; a click opens that day’s bookings with a link to the strip', async () => {
    render(<GearPlanner categories={['Camera', 'Light']} />)
    const rows = await screen.findAllByTestId('gear-planner-row')
    const camera = within(rows[0]).getAllByTestId('gear-planner-cell')
    expect(camera[1]).toHaveAttribute('title', 'Camera A · 7 Jul: you own 3, 1 booked, 1 scheduled, 1 available')
    const light = within(rows[1]).getAllByTestId('gear-planner-cell')
    expect(light[0]).toHaveAttribute('title', 'Light · 6 Jul: you own 2, 2 booked, 1 scheduled, short by 1')

    fireEvent.click(light[0])
    const popup = screen.getByTestId('gear-day-popup')
    const [entry] = within(popup).getAllByTestId('gear-popup-entry')
    expect(entry).toHaveTextContent('Doku · Dreh')
    expect(entry).toHaveTextContent('2 × · booked')
    expect(within(entry).getByTestId('gear-popup-strip-link')).toHaveAttribute('href', '/projects/p2?tab=calendar&strip=b2')
    expect(screen.queryByTestId('gear-planner-detail')).toBeNull()
  })

  it('sends the category', async () => {
    render(<GearPlanner categories={['Camera', 'Light']} />)
    await screen.findAllByTestId('gear-planner-row')
    fireEvent.change(screen.getByTestId('gear-planner-from'), { target: { value: '2026-07-06' } })
    fireEvent.change(screen.getByTestId('gear-planner-category'), { target: { value: 'Light' } })
    await waitFor(() => expect(api.get).toHaveBeenCalledWith('/gear/availability?from=2026-07-06&to=2026-07-12&category=Light'))
  })
})

describe('Project → Gear and the device Bookings tab', () => {
  beforeEach(() => vi.clearAllMocks())

  it('shows each strip with its total weight and the items without weight, as the API added them', async () => {
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      // The tab asks for the removed bookings too: they fill "Not on this strip".
      if (path === '/projects/p1/gear?include_cancelled=true')
        return { project_id: 'p1', counts: { scheduled: 6, booked: 0, overbooked: 0 }, total_weight_kg: '6.600', items_without_weight: 2, strips: [gearStrip([booking(), BATTERY])] }
      if (path === '/projects/p1/calendar') return { strips: [SHOOT] }
      throw new Error(`unexpected GET ${path}`)
    })
    const onOpenStrip = vi.fn()
    render(<GearTab project={{ id: 'p1' } as never} canEdit onOpenStrip={onOpenStrip} />)
    expect(await screen.findByTestId('project-gear-total')).toHaveTextContent('Total weight 6.600 kg · 2 items without weight')
    expect(screen.getByTestId('project-gear-weight')).toHaveTextContent('6.600 kg · 2 items without weight')
    expect(screen.getAllByTestId('strip-gear-row')).toHaveLength(2)
    fireEvent.click(screen.getByTestId('project-gear-open'))
    expect(onOpenStrip).toHaveBeenCalledWith('b1')
  })

  it('the device page lists its bookings in the order the API gave', async () => {
    vi.mocked(api.get).mockResolvedValue({
      device_id: 'camA',
      bookings: [booking(), booking({ id: 'g9', project_name: 'Doku', strip_name: 'Dreh', status: 'booked', dates: ['2026-07-11'] })],
    })
    render(<BookingsTab device={{ id: 'camA', name: 'Camera A' } as never} />)
    const rows = await screen.findAllByTestId('device-booking-row')
    expect(rows.map((row) => row.textContent)).toEqual([
      expect.stringContaining('1000m'),
      expect.stringContaining('Doku'),
    ])
    expect(rows[0]).toHaveTextContent('6 Jul – 8 July 2026 (3 days)')
    expect(within(rows[1]).getByTestId('device-booking-status')).toHaveTextContent('booked')
    expect(api.get).toHaveBeenCalledWith('/devices/camA/bookings')
  })
})


/** UI-3 part 7 (D205): the strip panel summarises; booking is on Project → Gear. */
describe('the strip panel’s Gear summary and Book gear →', () => {
  beforeEach(() => vi.clearAllMocks())

  it('reads the API’s counts, and Book gear → opens Project → Gear with this strip', () => {
    render(<StripGearSummary projectId="p1" strip={SHOOT} gear={{ ...gearStrip([booking()]), counts: { booked: 6, scheduled: 2, overbooked: 0 } }} />)
    const summary = screen.getByTestId('strip-gear-summary')
    expect(within(summary).getByRole('heading')).toHaveTextContent('Gear:')
    expect(within(summary).getByTestId('strip-gear-counts')).toHaveTextContent(/^6 booked · 2 scheduled$/)
    expect(screen.queryByTestId('strip-gear-overbooked-dot')).toBeNull()
    // No editor on the calendar any more: no picker, no booking rows.
    expect(screen.queryByTestId('gear-picker-search')).toBeNull()
    expect(screen.queryByTestId('strip-gear-row')).toBeNull()

    const link = screen.getByRole('link', { name: 'Book gear →' })
    expect(link).toHaveAttribute('href', '/projects/p1?tab=resources&sub=gear&strip=b1')
    window.history.replaceState(null, '', '/projects/p1?tab=calendar&strip=b1')
    fireEvent.click(link)
    expect(Object.fromEntries(new URLSearchParams(window.location.search))).toEqual({ tab: 'resources', sub: 'gear', strip: 'b1' })
  })

  it('a red dot when anything on the strip is overbooked', () => {
    render(<StripGearSummary projectId="p1" strip={SHOOT} gear={{ ...gearStrip([booking()]), counts: { booked: 1, scheduled: 0, overbooked: 1 } }} />)
    expect(screen.getByTestId('strip-gear-overbooked-dot')).toHaveAccessibleName('Something on this strip is overbooked')
  })

  it('Project → Gear with ?strip= selects that strip: outlined, and its Add gear search ready to type', async () => {
    const PREP = { ...SHOOT, id: 'b0', label: 'Prep' }
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path === '/projects/p1/gear?include_cancelled=true')
        return {
          project_id: 'p1',
          counts: { scheduled: 1, booked: 0, overbooked: 0 },
          total_weight_kg: '0.000',
          items_without_weight: 0,
          strips: [{ ...gearStrip([]), block_id: 'b0', strip_name: 'Prep' }, gearStrip([booking()])],
        }
      if (path === '/projects/p1/calendar') return { strips: [PREP, SHOOT] }
      if (path.startsWith('/gear/availability')) return { range_start: '2026-07-06', range_end: '2026-07-08', devices: [], total: 0, categories: [] }
      throw new Error(`unexpected GET ${path}`)
    })
    window.history.replaceState(null, '', '/projects/p1?tab=gear&strip=b1')
    render(<GearTab project={{ id: 'p1' } as never} canEdit onOpenStrip={() => {}} />)
    const cards = await screen.findAllByTestId('project-gear-strip')
    expect(cards.map((card) => card.dataset.selected ?? null)).toEqual([null, 'true'])
    expect(document.activeElement).toBe(within(cards[1]).getByTestId('gear-picker-search'))
  })

  it('alternatives carry the traffic light: green enough, amber not enough, red overbooked itself', async () => {
    const alt = WARNING.alternatives[0]
    const warning: GearWarning = {
      ...WARNING,
      alternatives: [
        { ...alt, alternative_id: 'a-green', device_id: 'g', name: 'Green cam', min_available: 2, enough: true },
        { ...alt, alternative_id: 'a-amber', device_id: 'a', name: 'Amber cam', min_available: 1, enough: false },
        { ...alt, alternative_id: 'a-red', device_id: 'r', name: 'Red cam', min_available: -1, enough: false },
      ],
    }
    vi.mocked(api.post).mockResolvedValue(booking({ warning }))
    renderGear([booking({ status: 'cancelled' })])
    fireEvent.click(screen.getByRole('button', { name: 'Restore' }))
    const dialog = await screen.findByTestId('gear-overbooking-dialog')
    const named = (row: HTMLElement) => ['Green', 'Amber', 'Red'].find((name) => row.textContent?.includes(`${name} cam`))
    expect(within(dialog).getAllByTestId('gear-overbooking-alternative').map((row) => [named(row), row.dataset.light])).toEqual([
      ['Green', 'green'],
      ['Amber', 'amber'],
      ['Red', 'red'],
    ])
    // The actions are unchanged.
    for (const action of ['gear-overbooking-swap', 'gear-overbooking-book-anyway', 'gear-overbooking-cancel']) {
      expect(within(dialog).getAllByTestId(action).length).toBeGreaterThan(0)
    }
  })
})
