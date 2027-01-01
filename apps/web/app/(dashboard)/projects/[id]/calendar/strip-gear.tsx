'use client'

import * as React from 'react'
import { useT, type TranslateFn } from '@/components/shared/i18n-provider'
import * as Dialog from '@radix-ui/react-dialog'
import { AlertTriangle, Check, ChevronDown, ChevronRight, X } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { writeUrlParams } from '@/lib/use-url-state'
import { cn } from '@/lib/utils'
import { datesBetween, dayLabel as dayLabelIn, weekdayLetter as weekdayLetterIn, type IsoDate } from '@/lib/calendar-dates'
import type { MessageKey } from '@/lib/i18n/keys'
import { useCalendarWords } from './shared'
import type {
  CalendarStrip,
  DeviceAvailability,
  GearAvailability,
  GearBooking,
  GearBookingsCreated,
  GearBookingsPreview,
  GearBookingUpdated,
  GearRemoveResult,
  GearStripCounts,
  GearSuggestion,
  GearWarning,
  ProjectGearStrip,
} from '@/types'
import { DeviceThumb } from '../../../catalog/equipment/gear-chrome'
import { LIGHT_CLASS, lightWord, type GearLight } from '../../../catalog/equipment/gear-planner'
import { daysRangeText } from './strip-crew'

/**
 * The strip panel's Gear section (B2c-2; UI-2 made it one row per booking),
 * below Crew. The same component on the calendar's strip panel and on
 * Project → Gear.
 *
 * At the top an **Add gear** search field: focusing or typing opens a
 * dropdown of devices with the strip's numbers in SCOPE's words — **owned ·
 * available · booked · scheduled**, the lowest day governing, the days on
 * hover — all of it the API's (`GET /gear/availability`); nothing is counted
 * here. Choosing one asks the API what that adds (`…/gear/preview`): with
 * `ask` dependencies the dependency popup opens first, as before; otherwise
 * it is added as scheduled at once and the cursor goes to its note.
 *
 * Then one row per booking: thumbnail, quantity × device, status, one note
 * field, a **green check** (Mark booked) and a **red cross**. Gear has no
 * "declined": the cross always removes (`cancelled`) — at once while
 * scheduled, after asking once booked — and a parent with dependents still
 * asks what happens to them. Removed bookings sit dimmed under **Not on this
 * strip** with Restore. Quantity and days are behind the name. A save, a
 * restore or an add that comes back short opens the overbooking popup.
 *
 * No checkboxes and no bulk button (the API's bulk route stays). Without
 * `projects.edit` it is read-only and says why (17c).
 */

export function gearCountsText(counts: GearStripCounts | null | undefined, t: TranslateFn): string {
  if (!counts) return ''
  const parts: string[] = []
  if (counts.booked) parts.push(t('cal.nBooked', { count: counts.booked }))
  if (counts.scheduled) parts.push(t('cal.nScheduled', { count: counts.scheduled }))
  return parts.join(' · ')
}

/** SCOPE §4.4.7's words, the API's numbers: the lowest day governs. */
export function availabilityLine(device: DeviceAvailability, t: TranslateFn): string {
  return t('sg.availability', { owned: device.owned, available: device.min_available, booked: device.booked, scheduled: device.scheduled })
}

/** The hover: one line per day, as the API counted it. */
export function dayBreakdown(device: DeviceAvailability, t: TranslateFn, locale = 'en-GB'): string {
  return device.days
    .map((day) =>
      t('sg.dayLine', {
        day: `${weekdayLetterIn(day.date, locale)} ${dayLabelIn(day.date, false, locale)}`,
        available: day.available,
        booked: day.booked,
        scheduled: day.scheduled,
      }),
    )
    .join('\n')
}

/** An alternative's traffic light over the booking's days, from the API's
 *  numbers: red when it is overbooked itself, amber when it cannot cover
 *  this booking, green when it can. */
export function alternativeLight(alt: { min_available: number; enough: boolean }): GearLight {
  if (alt.min_available < 0) return 'red'
  if (!alt.enough) return 'amber'
  return 'green'
}

const STATUS_CHIP: Record<string, string> = {
  scheduled: 'bg-status-warning/15 text-status-warning',
  booked: 'bg-status-success/15 text-status-success',
  cancelled: 'bg-bg-tertiary text-text-tertiary',
}

/** A status in the reader's language. */
function statusWord(t: TranslateFn, status: string): string {
  return ['scheduled', 'booked', 'declined', 'cancelled'].includes(status)
    ? t(`sc.status.${status}` as MessageKey)
    : status
}

type Act = <T>(call: () => Promise<T>, failure: string) => Promise<T | null>

export function StripGear({
  projectId,
  strip,
  gear,
  canEdit,
  onChanged,
  embedded = false,
  focusPicker = false,
}: {
  projectId: string
  strip: CalendarStrip
  /** This strip's entry of `GET /projects/{id}/gear?include_cancelled=true`;
   *  null while loading. */
  gear: ProjectGearStrip | null
  canEdit: boolean
  onChanged: () => Promise<void> | void
  /** Inside a card that already names the strip (Project → Gear). */
  embedded?: boolean
  /** UI-3 part 7: arrived here from the strip's Book gear →: the search is
   *  ready to type into. */
  focusPicker?: boolean
}) {
  const t = useT()
  const [warnings, setWarnings] = React.useState<GearWarning[]>([])
  const [notice, setNotice] = React.useState<string | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [focusId, setFocusId] = React.useState<string | null>(null)

  React.useEffect(() => {
    setWarnings([])
    setNotice(null)
    setFocusId(null)
  }, [strip.id])

  const all = gear?.bookings ?? []
  const onStrip = all.filter((b) => b.status !== 'cancelled')
  const gone = all.filter((b) => b.status === 'cancelled')

  const act: Act = async (call, failure) => {
    setBusy(true)
    setError(null)
    try {
      const result = await call()
      await onChanged()
      return result
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : failure)
      return null
    } finally {
      setBusy(false)
    }
  }

  const restore = async (booking: GearBooking) => {
    const result = await act(
      () => api.post<GearBooking>(`/projects/${projectId}/gear/${booking.id}/status`, { status: 'scheduled', note: null }),
      t('sg.restoreFailed'),
    )
    // Back on the strip, it may be short now: the same popup as an add.
    if (result?.warning) setWarnings([result.warning])
  }

  return (
    <section
      data-testid="strip-gear"
      aria-label={embedded ? t('sg.gearOn', { name: strip.label ?? strip.type }) : t('sg.title')}
      className={embedded ? 'mt-2' : 'mt-5 border-t border-border pt-4'}
    >
      <div className="flex items-center gap-2">
        {!embedded && <h3 className="text-sm font-medium text-text-primary">{t('sg.title')}</h3>}
        <span data-testid="strip-gear-counts" className="text-xs text-text-tertiary">
          {gearCountsText(gear?.counts, t) || (gear ? t('sg.nothingYet') : '')}
        </span>
      </div>
      {!canEdit && (
        <p data-testid="strip-gear-read-only" className="mt-1 text-xs text-text-tertiary">
          {t('sg.readOnly')}
        </p>
      )}

      {canEdit && (
        <GearPicker
          projectId={projectId}
          strip={strip}
          autoFocus={focusPicker}
          onStrip={onStrip}
          onAdded={async (created) => {
            await onChanged()
            setWarnings(created.warnings)
            const [first, ...rest] = created.bookings
            // Only what came WITH it is worth a line; the row itself shows the rest.
            setNotice(first && rest.length ? t('sg.cameWith', { first: first.device_name, rest: rest.map((b) => `${b.quantity} × ${b.device_name}`).join(', ') }) : null)
            setFocusId(first?.id ?? null)
          }}
        />
      )}

      {notice && (
        <p role="status" data-testid="strip-gear-notice" className="mt-2 text-xs text-text-secondary">
          {notice}
        </p>
      )}
      {error && (
        <p role="alert" className="mt-2 text-xs text-status-error">
          {error}
        </p>
      )}

      {gear && onStrip.length === 0 && (
        <p className="mt-2 text-xs text-text-secondary">
          {canEdit ? t('sg.noneEdit') : t('sg.none')}
        </p>
      )}

      <ul className="mt-2 space-y-1">
        {onStrip.map((booking) => (
          <GearRow
            key={booking.id}
            projectId={projectId}
            strip={strip}
            booking={booking}
            canEdit={canEdit}
            busy={busy}
            act={act}
            focusNote={focusId === booking.id}
            onWarnings={setWarnings}
            onNotice={setNotice}
          />
        ))}
      </ul>

      {gone.length > 0 && (
        <details data-testid="strip-gear-gone" className="mt-2 text-xs">
          <summary className="cursor-pointer text-text-secondary">{t('sc.gone', { count: gone.length })}</summary>
          <ul className="mt-1 space-y-1">
            {gone.map((booking) => (
              <li
                key={booking.id}
                data-testid="strip-gear-gone-row"
                data-status={booking.status}
                className="flex flex-wrap items-center gap-2 rounded border border-border/40 px-2 py-1 opacity-60"
              >
                <DeviceThumb url={booking.thumbnail_url} name={booking.device_name} size={20} />
                <span className="text-text-primary">
                  {booking.quantity} × {booking.device_name}
                </span>
                <span className={cn('rounded px-1.5 py-0.5 text-2xs', STATUS_CHIP.cancelled)}>{t('sc.status.cancelled')}</span>
                {booking.removal_note && <span className="text-text-tertiary">{booking.removal_note}</span>}
                {canEdit && (
                  <button
                    type="button"
                    data-testid="strip-gear-restore"
                    disabled={busy}
                    onClick={() => void restore(booking)}
                    className="ml-auto rounded border border-border px-2 py-0.5 text-text-primary focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
                  >
                    {t('sc.restore')}
                  </button>
                )}
              </li>
            ))}
          </ul>
        </details>
      )}

      <OverbookingDialog
        projectId={projectId}
        warnings={warnings}
        onClose={() => setWarnings([])}
        act={act}
        onDone={(message) => {
          setWarnings([])
          if (message) setNotice(message)
        }}
      />
    </section>
  )
}

// ─── The strip panel's summary ──────────────────────────────────────────────

/**
 * UI-3 part 7 (D205): on the calendar's strip panel the Gear section is a
 * summary and a link, not the whole editor: "Gear: 6 booked · 2 scheduled",
 * a red dot when anything on the strip is overbooked, and **Book gear →**,
 * which opens Project → Gear with this strip selected (`?tab=resources&sub=gear&strip=…`),
 * where the booking rows and the picker are. The counts are the API's.
 */
export function StripGearSummary({
  projectId,
  strip,
  gear,
}: {
  projectId: string
  strip: CalendarStrip
  gear: ProjectGearStrip | null
}) {
  const t = useT()
  const counts = gearCountsText(gear?.counts, t)
  const overbooked = (gear?.counts?.overbooked ?? 0) > 0
  const href = `/projects/${projectId}?tab=resources&sub=gear&strip=${strip.id}`
  return (
    <section data-testid="strip-gear-summary" aria-label={t('sg.title')} className="mt-5 flex flex-wrap items-center gap-2 border-t border-border pt-4">
      <h3 className="text-sm font-medium text-text-primary">{t('sg.summaryTitle')}</h3>
      <span data-testid="strip-gear-counts" className="text-xs text-text-secondary">
        {counts || (gear ? t('sg.nothingYetLc') : '')}
      </span>
      {overbooked && (
        <span
          data-testid="strip-gear-overbooked-dot"
          title={t('sg.overbookedAria')}
          aria-label={t('sg.overbookedAria')}
          className={cn('h-2.5 w-2.5 rounded-full', LIGHT_CLASS.red)}
        />
      )}
      <a
        data-testid="strip-gear-book"
        href={href}
        onClick={(event) => {
          // A real link (it opens in a new tab too); in this tab it moves the
          // project page to Gear without a reload.
          if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return
          event.preventDefault()
          writeUrlParams({ tab: 'resources', sub: 'gear', strip: strip.id })
        }}
        className="ml-auto text-xs font-medium text-accent hover:underline"
      >
        {t('sg.bookGear')}
      </a>
    </section>
  )
}

// ─── One booking ────────────────────────────────────────────────────────────

function GearRow({
  projectId,
  strip,
  booking,
  canEdit,
  busy,
  act,
  focusNote,
  onWarnings,
  onNotice,
}: {
  projectId: string
  strip: CalendarStrip
  booking: GearBooking
  canEdit: boolean
  busy: boolean
  act: Act
  focusNote: boolean
  onWarnings: (warnings: GearWarning[]) => void
  onNotice: (message: string | null) => void
}) {
  const t = useT()
  const { intl } = useCalendarWords()
  const [open, setOpen] = React.useState(false)
  const [note, setNote] = React.useState('')
  const [confirming, setConfirming] = React.useState(false)
  const [asking, setAsking] = React.useState<GearRemoveResult | null>(null)
  const noteRef = React.useRef<HTMLInputElement>(null)
  const base = `/projects/${projectId}/gear/${booking.id}`
  const booked = booking.status === 'booked'
  const label = `${booking.quantity} × ${booking.device_name}`

  React.useEffect(() => {
    if (focusNote) noteRef.current?.focus()
  }, [focusNote])

  const markBooked = async () => {
    const result = await act(
      () => api.post<GearBooking>(`${base}/status`, { status: 'booked', note: note.trim() || null }),
      t('sc.statusFailed'),
    )
    if (result) setNote('')
  }

  /** The cross: `cancelled`, always. A parent with dependents is not
   *  removed until the person says what happens to them. */
  const remove = async (dependents?: 'cancel' | 'keep') => {
    const result = await act(
      () => api.post<GearRemoveResult>(`${base}/remove`, { note: note.trim() || null, ...(dependents ? { dependents } : {}) }),
      t('sg.removeFailed'),
    )
    setConfirming(false)
    if (result && !result.removed) setAsking(result)
    else {
      setAsking(null)
      if (result) setNote('')
    }
  }

  return (
    <li
      data-testid="strip-gear-row"
      data-status={booking.status}
      className={cn('rounded border border-border/60 px-2 py-1.5', booking.added_via_booking_id && 'ml-4')}
    >
      <div className="flex flex-wrap items-center gap-2">
        <DeviceThumb url={booking.thumbnail_url} name={booking.device_name} size={24} />
        <button
          type="button"
          data-testid="strip-gear-name"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className="inline-flex min-w-0 items-center gap-1 text-left text-sm text-text-primary hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
        >
          {open ? <ChevronDown className="h-3 w-3 shrink-0" aria-hidden="true" /> : <ChevronRight className="h-3 w-3 shrink-0" aria-hidden="true" />}
          <span className="truncate">
            <span data-testid="strip-gear-quantity">{booking.quantity}</span> × {booking.device_name}
            {booking.added_via_device_name && <span className="text-text-tertiary">{t('sg.with', { name: booking.added_via_device_name })}</span>}
          </span>
        </button>
        <span data-testid="strip-gear-days-summary" className="text-xs text-text-secondary">
          {daysRangeText(booking.dates, t, intl)}
        </span>
        {booking.warning && (
          <span
            data-testid="strip-gear-overbooked"
            title={booking.warning.message}
            className="inline-flex items-center gap-0.5 rounded bg-status-error/15 px-1 text-2xs text-status-error"
          >
            <AlertTriangle className="h-3 w-3" aria-hidden="true" /> {t('sg.overbooked')}
          </span>
        )}
        <span data-testid="strip-gear-status" className={cn('rounded px-1.5 py-0.5 text-2xs', STATUS_CHIP[booking.status])}>
          {statusWord(t, booking.status)}
        </span>
        {canEdit && (
          <div className="ml-auto flex items-center gap-1">
            <input
              ref={noteRef}
              data-testid="strip-gear-note"
              aria-label={t('sc.noteFor', { name: booking.device_name })}
              value={note}
              onChange={(event) => setNote(event.target.value)}
              placeholder={booked ? t('sc.reasonPh') : t('sc.confirmedPh')}
              className="h-7 w-56 max-w-full rounded-md border border-border bg-bg-secondary px-2 text-xs"
            />
            {booked ? (
              <span data-testid="strip-gear-booked-mark" className="inline-flex h-7 items-center px-1 text-2xs text-text-tertiary">
                {t('sc.status.booked')}
              </span>
            ) : (
              <button
                type="button"
                data-testid="strip-gear-book"
                aria-label={t('sc.markBooked')}
                title={t('sc.markBooked')}
                disabled={busy}
                onClick={() => void markBooked()}
                className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-status-success/40 text-status-success hover:bg-status-success/10 focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-50"
              >
                <Check className="h-4 w-4" aria-hidden="true" />
              </button>
            )}
            <button
              type="button"
              data-testid="strip-gear-cross"
              aria-label={t('sc.cancel')}
              title={booked ? t('sc.cancelBooking') : t('sg.takeOff')}
              disabled={busy}
              onClick={() => (booked ? setConfirming(true) : void remove())}
              className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-status-error/40 text-status-error hover:bg-status-error/10 focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-50"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        )}
      </div>
      {confirming && (
        <div role="alertdialog" aria-label={t('sc.cancelName', { name: label })} data-testid="strip-gear-confirm" className="mt-2 flex flex-wrap items-center gap-2 rounded bg-status-error/10 px-2 py-1.5 text-xs">
          <span className="text-text-primary">
            {t('sg.cancelText', { label, days: daysRangeText(booking.dates, t, intl) })}
          </span>
          <button
            type="button"
            data-testid="strip-gear-confirm-cancel"
            disabled={busy}
            onClick={() => void remove()}
            className="rounded bg-status-error px-2 py-1 font-medium text-white disabled:opacity-50"
          >
            {t('sc.cancelBtn')}
          </button>
          <button type="button" data-testid="strip-gear-confirm-keep" onClick={() => setConfirming(false)} className="rounded border border-border px-2 py-1">
            {t('sc.keep')}
          </button>
        </div>
      )}
      {asking && (
        <div data-testid="strip-gear-dependents-question" role="alertdialog" className="mt-2 rounded border border-status-warning/40 bg-status-warning/10 p-2 text-xs">
          <p className="text-text-primary">{asking.question}</p>
          <div className="mt-1.5 flex gap-2">
            <button type="button" data-testid="strip-gear-dependents-cancel" disabled={busy} onClick={() => void remove('cancel')} className="rounded bg-accent px-2 py-1 font-medium text-white">
              {t('sg.cancelThem')}
            </button>
            <button type="button" data-testid="strip-gear-dependents-keep" disabled={busy} onClick={() => void remove('keep')} className="rounded border border-border px-2 py-1">
              {t('sg.keepThem')}
            </button>
            <button type="button" onClick={() => setAsking(null)} className="ml-auto text-text-tertiary">
              {t('sg.dontRemove')}
            </button>
          </div>
        </div>
      )}
      {open && (
        <BookingEditor
          projectId={projectId}
          strip={strip}
          booking={booking}
          canEdit={canEdit}
          busy={busy}
          act={act}
          onWarnings={onWarnings}
          onNotice={onNotice}
        />
      )}
    </li>
  )
}

/** Behind the name: the warning, how it was confirmed, the quantity and the
 *  days. */
function BookingEditor({
  projectId,
  strip,
  booking,
  canEdit,
  busy,
  act,
  onWarnings,
  onNotice,
}: {
  projectId: string
  strip: CalendarStrip
  booking: GearBooking
  canEdit: boolean
  busy: boolean
  act: Act
  onWarnings: (warnings: GearWarning[]) => void
  onNotice: (message: string | null) => void
}) {
  const t = useT()
  const { typeLabel, dayLabel, weekdayLetter } = useCalendarWords()
  const base = `/projects/${projectId}/gear/${booking.id}`
  const dates = datesBetween(strip.start_date, strip.end_date)
  const stripDays = new Map(strip.days.map((day) => [day.date, day]))
  const initial = React.useMemo(() => new Set(booking.dates), [booking.dates])
  const [days, setDays] = React.useState<Set<IsoDate>>(initial)
  const [quantity, setQuantity] = React.useState(String(booking.quantity))
  React.useEffect(() => setDays(initial), [initial])
  React.useEffect(() => setQuantity(String(booking.quantity)), [booking.quantity])

  const editable = canEdit
  const wholeQuantity = /^\d+$/.test(quantity.trim()) && Number(quantity) >= 1

  const patch = async (body: Record<string, unknown>, failure: string) => {
    const result = await act(() => api.patch<GearBookingUpdated>(base, body), failure)
    if (result) {
      onWarnings(result.warnings)
      onNotice(
        result.message ??
          (result.recalculated.length
            ? t('sg.alsoChanged', { list: result.recalculated.map((b) => `${b.quantity} × ${b.device_name}`).join(', ') })
            : null),
      )
    }
  }

  return (
    <div data-testid="strip-gear-editor" className="mt-2 space-y-2 border-t border-border/60 pt-2 text-xs">
      {booking.warning && (
        <p data-testid="strip-gear-warning" className="flex gap-1.5 rounded border border-status-error/40 bg-status-error/10 px-2 py-1 text-status-error">
          <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
          <span>{booking.warning.message}</span>
        </p>
      )}
      {booking.overbooking_note && <p className="text-text-secondary">{t('sg.bookedAnyway', { note: booking.overbooking_note })}</p>}
      {booking.status_note && (
        <p className="text-text-secondary">
          {booking.status === 'booked' ? t('sc.confirmed') : t('sc.note')}
          {booking.status_note}
          {booking.booked_by_name ? ` (${booking.booked_by_name})` : ''}
        </p>
      )}
      {booking.added_via_device_name && (
        <p className="text-text-tertiary">
          {t('sg.addedWith', { name: booking.added_via_device_name })}
          {booking.follows_parent ? t('sg.follows', { per: String(booking.quantity_per_parent ?? ''), name: booking.added_via_device_name }) : t('sg.byHand')}
        </p>
      )}

      <label className="flex items-center gap-1.5 text-text-secondary">
        {t('sg.quantity')}
        <input
          data-testid="strip-gear-quantity-input"
          inputMode="numeric"
          disabled={!editable || busy}
          value={quantity}
          onChange={(event) => setQuantity(event.target.value)}
          className="h-7 w-16 rounded-md border border-border bg-bg-secondary px-2"
        />
        {editable && (
          <button
            type="button"
            data-testid="strip-gear-save-quantity"
            disabled={busy || !wholeQuantity || Number(quantity) === booking.quantity}
            onClick={() => void patch({ quantity: Number(quantity) }, t('sg.quantityFailed'))}
            className="rounded border border-border px-2 py-0.5 disabled:opacity-50"
          >
            {t('sg.saveQuantity')}
          </button>
        )}
        {editable && !wholeQuantity && <span className="text-2xs text-text-tertiary">{t('sg.wholeNumber')}</span>}
        {editable && wholeQuantity && Number(quantity) === booking.quantity && (
          <span className="text-2xs text-text-tertiary">{t('sg.changeNumber')}</span>
        )}
      </label>

      <fieldset data-testid="strip-gear-days">
        <legend className="text-text-secondary">{t('sc.days')}</legend>
        <ul className="mt-1 space-y-0.5">
          {dates.map((date) => {
            const day = stripDays.get(date)
            return (
              <li key={date} className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  aria-label={t('sg.neededOn', { date: dayLabel(date, true) })}
                  data-testid="strip-gear-day"
                  data-date={date}
                  disabled={!editable}
                  checked={days.has(date)}
                  onChange={(event) => {
                    const next = new Set(days)
                    if (event.target.checked) next.add(date)
                    else next.delete(date)
                    setDays(next)
                  }}
                />
                <span className="w-20 text-text-primary">
                  {weekdayLetter(date)} {dayLabel(date)}
                </span>
                <span className="text-text-tertiary">{day ? typeLabel(day.type) : t('sc.noDay')}</span>
              </li>
            )
          })}
        </ul>
        {editable && (
          <button
            type="button"
            data-testid="strip-gear-save-days"
            disabled={busy}
            onClick={() =>
              void patch(
                // Only days inside the strip (a shortened strip drops the rest).
                { dates: Array.from(days).filter((d) => d >= strip.start_date && d <= strip.end_date).sort() },
                t('sc.daysFailed'),
              )
            }
            className="mt-1 rounded border border-border px-2 py-0.5"
          >
            {t('sc.saveDays')}
          </button>
        )}
      </fieldset>
    </div>
  )
}

// ─── The picker ─────────────────────────────────────────────────────────────

/** At most this many rows show at a time; an empty search shows exactly
 *  these first ones by the chosen sort, never the whole inventory. */
export const GEAR_PICKER_ROWS = 8
const GEAR_SEARCH_LIMIT = 50

const GEAR_SORTS = [{ key: 'available_first' }, { key: 'name' }, { key: 'booked_first' }]

function GearPicker({
  projectId,
  strip,
  onStrip,
  onAdded,
  autoFocus = false,
}: {
  projectId: string
  strip: CalendarStrip
  /** What is on the strip now: a device already there by its own route is
   *  changed in its row, not added twice. */
  onStrip: GearBooking[]
  onAdded: (created: GearBookingsCreated) => Promise<void> | void
  autoFocus?: boolean
}) {
  const t = useT()
  const { dayLabel, intl } = useCalendarWords()
  const [search, setSearch] = React.useState('')
  const [category, setCategory] = React.useState('')
  const [sort, setSort] = React.useState('available_first')
  const [quantity, setQuantity] = React.useState('1')
  const [open, setOpen] = React.useState(false)
  const [active, setActive] = React.useState(0)
  const [data, setData] = React.useState<GearAvailability | null>(null)
  const [picked, setPicked] = React.useState<string | null>(null)
  const [preview, setPreview] = React.useState<GearBookingsPreview | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const container = React.useRef<HTMLDivElement>(null)
  const listId = `gear-picker-list-${strip.id}`
  const direct = new Set(onStrip.filter((b) => !b.added_via_booking_id).map((b) => b.device_id))

  React.useEffect(() => {
    if (!open) return
    const params = new URLSearchParams({ from: strip.start_date, to: strip.end_date, sort })
    if (search.trim()) params.set('q', search.trim())
    if (category) params.set('category', category)
    params.set('limit', String(search.trim() ? GEAR_SEARCH_LIMIT : GEAR_PICKER_ROWS))
    const handle = setTimeout(() => {
      api
        .get<GearAvailability>(`/gear/availability?${params.toString()}`)
        .then((loaded) => {
          setData(loaded)
          setError(null)
        })
        .catch((err) => setError(err instanceof ApiError ? err.detail : t('sg.gearLoadFailed')))
    }, 150)
    return () => clearTimeout(handle)
  }, [open, strip.start_date, strip.end_date, search, category, sort, t])

  React.useEffect(() => {
    if (!open) return
    const away = (event: MouseEvent) => {
      // The dependency popup is portalled outside; a click there is not "away".
      if (preview) return
      if (container.current && !container.current.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', away)
    return () => document.removeEventListener('mousedown', away)
  }, [open, preview])

  const devices = data ? (search.trim() ? data.devices : data.devices.slice(0, GEAR_PICKER_ROWS)) : []
  React.useEffect(() => setActive(0), [data])

  const wholeQuantity = /^\d+$/.test(quantity.trim()) && Number(quantity) >= 1
  const entry = (deviceId: string, chosen: { association_id: string; quantity: number | null }[] = []) => ({
    device_id: deviceId,
    quantity: Number(quantity),
    chosen_dependencies: chosen.map((c) => (c.quantity ? c : { association_id: c.association_id })),
  })

  const create = async (deviceId: string, chosen: { association_id: string; quantity: number | null }[] = []) => {
    setBusy(true)
    setError(null)
    try {
      const created = await api.post<GearBookingsCreated>(`/projects/${projectId}/blocks/${strip.id}/gear`, { bookings: [entry(deviceId, chosen)] })
      setPreview(null)
      setPicked(null)
      setQuantity('1')
      setSearch('')
      setOpen(false)
      await onAdded(created)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('sg.addFailed'))
    } finally {
      setBusy(false)
    }
  }

  const choose = async (device: DeviceAvailability) => {
    if (busy || direct.has(device.device_id) || !wholeQuantity) return
    setBusy(true)
    setError(null)
    setPicked(device.device_id)
    try {
      const planned = await api.post<GearBookingsPreview>(`/projects/${projectId}/blocks/${strip.id}/gear/preview`, {
        bookings: [entry(device.device_id)],
      })
      if (planned.suggestions.length > 0) {
        setPreview(planned)
        setBusy(false)
        return
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('sg.addFailed'))
      setBusy(false)
      return
    }
    setBusy(false)
    await create(device.device_id)
  }

  const onKey = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Escape') {
      setOpen(false)
      return
    }
    if (!open && (event.key === 'ArrowDown' || event.key === 'Enter')) {
      setOpen(true)
      return
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setActive((index) => Math.min(index + 1, Math.max(devices.length - 1, 0)))
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      setActive((index) => Math.max(index - 1, 0))
    } else if (event.key === 'Enter' && devices[active]) {
      event.preventDefault()
      void choose(devices[active])
    }
  }

  return (
    <div ref={container} data-testid="gear-picker" className="relative mt-2 text-xs" onFocus={() => setOpen(true)}>
      <input
        data-testid="gear-picker-search"
        autoFocus={autoFocus}
        role="combobox"
        aria-label={t('sg.addGear')}
        aria-expanded={open}
        aria-controls={listId}
        aria-activedescendant={open && devices[active] ? `${listId}-${devices[active].device_id}` : undefined}
        value={search}
        onChange={(event) => {
          setSearch(event.target.value)
          setOpen(true)
        }}
        onKeyDown={onKey}
        placeholder={t('sg.addGearPh')}
        className="h-8 w-full rounded-md border border-border bg-bg-primary px-2 text-sm"
      />
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <label className="inline-flex items-center gap-1 text-text-secondary">
          {t('sc.sort')}
          <select
            data-testid="gear-picker-sort"
            value={sort}
            onChange={(event) => setSort(event.target.value)}
            className="h-6 rounded-md border border-border bg-bg-primary px-1"
          >
            {GEAR_SORTS.map((entry) => (
              <option key={entry.key} value={entry.key}>
                {t(`sg.sort.${entry.key}` as MessageKey)}
              </option>
            ))}
          </select>
        </label>
        <select
          data-testid="gear-picker-category"
          aria-label={t('sg.category')}
          value={category}
          onChange={(event) => setCategory(event.target.value)}
          className="h-6 rounded-md border border-border bg-bg-primary px-1"
        >
          <option value="">{t('sg.anyCategory')}</option>
          {(data?.categories ?? []).map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
        <label className="inline-flex items-center gap-1 text-text-secondary">
          {t('sg.quantity')}
          <input
            data-testid="gear-picker-quantity"
            inputMode="numeric"
            value={quantity}
            onChange={(event) => setQuantity(event.target.value)}
            className="h-6 w-12 rounded-md border border-border bg-bg-primary px-2"
          />
        </label>
        {!wholeQuantity && <span data-testid="gear-picker-quantity-hint" className="text-text-tertiary">{t('sg.wholeBefore')}</span>}
      </div>

      {open && (
        <div data-testid="gear-picker-dropdown" className="absolute left-0 right-0 z-20 mt-1 rounded-md border border-border bg-bg-primary p-1 shadow-lg">
          <p className="px-2 pb-1 text-2xs text-text-tertiary">
            {t('sg.forDays', { from: dayLabel(strip.start_date, true), to: dayLabel(strip.end_date, true) })}
          </p>
          {error && (
            <p role="alert" className="p-2 text-status-error">
              {error}
            </p>
          )}
          {data === null ? (
            !error && <p className="p-2 text-text-secondary">{t('sg.loading')}</p>
          ) : devices.length === 0 ? (
            <p data-testid="gear-picker-empty" className="p-2 text-text-secondary">
              {t('sg.empty')}
            </p>
          ) : (
            <ul id={listId} role="listbox" aria-label={t('sg.listAria')} className="max-h-[22rem] overflow-y-auto">
              {devices.map((device, index) => {
                const here = direct.has(device.device_id)
                return (
                  <li
                    key={device.device_id}
                    id={`${listId}-${device.device_id}`}
                    role="option"
                    aria-selected={index === active}
                    aria-disabled={here || !wholeQuantity}
                    data-testid="gear-picker-row"
                    onMouseDown={(event) => {
                      event.preventDefault()
                      void choose(device)
                    }}
                    onMouseEnter={() => setActive(index)}
                    className={cn(
                      'flex cursor-pointer items-center gap-2 rounded px-2 py-1.5',
                      index === active && 'bg-bg-secondary',
                      here && 'cursor-default opacity-60',
                      busy && picked === device.device_id && 'opacity-60',
                    )}
                  >
                    <DeviceThumb url={device.thumbnail_url} name={device.name} size={28} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm text-text-primary">{device.name}</span>
                      <span className="flex flex-wrap gap-x-2 text-text-tertiary">
                        {device.category && <span data-testid="gear-picker-category-name">{device.category}</span>}
                        <span
                          data-testid="gear-picker-availability"
                          data-overbooked={device.overbooked ? 'true' : undefined}
                          title={dayBreakdown(device, t, intl)}
                          className={cn(device.min_available > 0 ? 'text-status-success' : 'text-status-error')}
                        >
                          {availabilityLine(device, t)}
                        </span>
                        {here && <span data-testid="gear-picker-here">{t('sg.onStrip')}</span>}
                      </span>
                    </span>
                  </li>
                )
              })}
            </ul>
          )}
          {data && data.total > devices.length && (
            <p data-testid="gear-picker-more" className="px-2 pt-1 text-text-tertiary">
              {t('sc.showing', { shown: devices.length, total: data.total })}
            </p>
          )}
        </div>
      )}

      <DependencyDialog
        preview={preview}
        busy={busy}
        onCancel={() => {
          setPreview(null)
          setPicked(null)
        }}
        onConfirm={(chosen) => picked && void create(picked, chosen)}
      />
    </div>
  )
}

// ─── The dependency popup ───────────────────────────────────────────────────

function DependencyDialog({
  preview,
  busy,
  onCancel,
  onConfirm,
}: {
  preview: GearBookingsPreview | null
  busy: boolean
  onCancel: () => void
  onConfirm: (chosen: { association_id: string; quantity: number | null }[]) => void
}) {
  const t = useT()
  const [ticked, setTicked] = React.useState<Map<string, string>>(new Map())
  React.useEffect(() => setTicked(new Map()), [preview])
  const parent = preview?.bookings.find((b) => b.via === 'direct')
  const always = preview?.bookings.filter((b) => b.via === 'always') ?? []
  const suggestions: GearSuggestion[] = preview?.suggestions ?? []
  const invalid = Array.from(ticked.values()).some((value) => !/^\d+$/.test(value.trim()) || Number(value) < 1)

  return (
    <Dialog.Root open={preview !== null} onOpenChange={(open) => !open && onCancel()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
        <Dialog.Content
          data-testid="gear-dependencies-dialog"
          className="fixed left-1/2 top-1/2 z-50 max-h-[85vh] w-full max-w-md -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-xl border border-border bg-bg-secondary p-5 text-xs shadow-xl"
        >
          <Dialog.Title className="text-sm font-semibold text-text-primary">
            {parent ? t('sg.alsoBookTitle', { qty: parent.quantity, name: parent.device_name }) : t('sg.alsoBook')}
          </Dialog.Title>
          <Dialog.Description className="mt-1 text-text-tertiary">
            {t('sg.alsoBookDesc', { name: parent?.device_name ?? t('sg.device') })}
          </Dialog.Description>
          <ul className="mt-3 space-y-1">
            {suggestions.map((suggestion) => {
              const on = ticked.has(suggestion.association_id)
              return (
                <li key={suggestion.association_id} data-testid="gear-dependency-ask" className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    aria-label={t('sg.alsoBookAria', { name: suggestion.device_name })}
                    checked={on}
                    onChange={(event) => {
                      const next = new Map(ticked)
                      if (event.target.checked) next.set(suggestion.association_id, String(suggestion.quantity))
                      else next.delete(suggestion.association_id)
                      setTicked(next)
                    }}
                  />
                  <span className="flex-1 text-text-primary">{suggestion.device_name}</span>
                  <input
                    aria-label={t('sg.quantityOf', { name: suggestion.device_name })}
                    data-testid="gear-dependency-quantity"
                    inputMode="numeric"
                    disabled={!on}
                    value={on ? ticked.get(suggestion.association_id) : String(suggestion.quantity)}
                    onChange={(event) => setTicked(new Map(ticked).set(suggestion.association_id, event.target.value))}
                    className="h-7 w-14 rounded-md border border-border bg-bg-primary px-2"
                  />
                </li>
              )
            })}
          </ul>
          {always.length > 0 && (
            <div data-testid="gear-dependency-always" className="mt-3 text-text-secondary">
              {t('sg.auto', { list: always.map((b) => `${b.quantity} × ${b.device_name}`).join(', ') })}
            </div>
          )}
          <div className="mt-4 flex justify-end gap-2">
            <button type="button" onClick={onCancel} className="rounded border border-border px-3 py-1">
              {t('common.cancel')}
            </button>
            <button
              type="button"
              data-testid="gear-dependencies-confirm"
              disabled={busy || invalid}
              onClick={() =>
                onConfirm(
                  Array.from(ticked.entries()).map(([association_id, value]) => {
                    const suggested = suggestions.find((s) => s.association_id === association_id)
                    return { association_id, quantity: suggested && Number(value) === suggested.quantity ? null : Number(value) }
                  }),
                )
              }
              className="rounded bg-accent px-3 py-1 font-medium text-white disabled:opacity-50"
            >
              {t('sg.addToStrip')}
            </button>
          </div>
          {invalid && <p className="mt-1 text-right text-2xs text-text-tertiary">{t('sg.invalid')}</p>}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

// ─── The overbooking popup ──────────────────────────────────────────────────

export function OverbookingDialog({
  projectId,
  warnings,
  onClose,
  act,
  onDone,
}: {
  projectId: string
  warnings: GearWarning[]
  onClose: () => void
  act: Act
  onDone: (message: string | null) => void
}) {
  const t = useT()
  const { dayLabel } = useCalendarWords()
  const [notes, setNotes] = React.useState<Record<string, string>>({})
  React.useEffect(() => setNotes({}), [warnings])
  const [handled, setHandled] = React.useState<Set<string>>(new Set())
  React.useEffect(() => setHandled(new Set()), [warnings])
  const open = warnings.some((w) => !handled.has(w.booking_id))

  const settle = (bookingId: string, message: string | null) => {
    const next = new Set(handled).add(bookingId)
    setHandled(next)
    if (warnings.every((w) => next.has(w.booking_id))) onDone(message)
  }

  const swap = async (warning: GearWarning, deviceId: string, name: string) => {
    const result = await act(
      () => api.patch<GearBookingUpdated>(`/projects/${projectId}/gear/${warning.booking_id}`, { device_id: deviceId }),
      t('sg.swapFailed'),
    )
    if (result) settle(warning.booking_id, t('sg.swapped', { from: warning.device_name, to: name }))
  }
  const bookAnyway = async (warning: GearWarning) => {
    const note = (notes[warning.booking_id] ?? '').trim()
    if (note) {
      const result = await act(
        () => api.patch<GearBookingUpdated>(`/projects/${projectId}/gear/${warning.booking_id}`, { overbooking_note: note }),
        t('sg.noteFailed'),
      )
      if (!result) return
    }
    settle(warning.booking_id, t('sg.bookedShort', { name: warning.device_name, n: warning.shortage }))
  }
  const cancel = async (warning: GearWarning) => {
    const result = await act(
      () =>
        api.post<GearRemoveResult>(`/projects/${projectId}/gear/${warning.booking_id}/remove`, {
          note: 'Not booked: overbooked',
          dependents: 'cancel',
        }),
      t('sg.cancelFailed'),
    )
    if (result) settle(warning.booking_id, t('sg.notBooked', { name: warning.device_name }))
  }

  return (
    <Dialog.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
        <Dialog.Content
          data-testid="gear-overbooking-dialog"
          className="fixed left-1/2 top-1/2 z-50 max-h-[88vh] w-full max-w-xl -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-xl border border-border bg-bg-secondary p-6 text-xs shadow-xl"
        >
          <Dialog.Title className="text-sm font-semibold text-text-primary">{t('sg.notEnough')}</Dialog.Title>
          <Dialog.Description className="mt-1 text-text-tertiary">
            {t('sg.overDesc')}
          </Dialog.Description>
          {warnings
            .filter((warning) => !handled.has(warning.booking_id))
            .map((warning) => (
              // UI-3 part 7: four parts with a line between each — the
              // shortage, who holds it, the alternatives, the actions.
              <section key={warning.booking_id} data-testid="gear-overbooking" className="mt-5 divide-y divide-border border-t border-border">
                <div data-testid="gear-overbooking-part" data-part="shortage" className="py-4">
                  <p data-testid="gear-overbooking-shortage" className="text-sm font-medium text-status-error">
                    {t('sg.youOwn', { owned: warning.owned, name: warning.device_name, needed: warning.needed })}
                  </p>
                  <p className="mt-1 text-text-secondary">
                    {t('sg.short', { n: warning.shortage, dates: warning.dates.map((d) => dayLabel(d)).join(', ') })}
                  </p>
                </div>
                {warning.held_by.length > 0 && (
                  <div data-testid="gear-overbooking-part" data-part="held-by" className="py-4">
                    <p className="font-medium text-text-secondary">{t('sg.whoHas')}</p>
                    <ul data-testid="gear-overbooking-held-by" className="mt-2 space-y-1 text-text-secondary">
                      {warning.held_by.map((holder) => (
                        <li key={holder.booking_id}>
                          {holder.entry_id
                            ? t('sg.holderEntry', { title: holder.project_name, dates: holder.dates.map((d) => dayLabel(d)).join(', '), qty: holder.quantity })
                            : t('sg.holder', { project: holder.project_name, strip: holder.strip_name, dates: holder.dates.map((d) => dayLabel(d)).join(', '), status: statusWord(t, holder.status), qty: holder.quantity })}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                <div data-testid="gear-overbooking-part" data-part="alternatives" className="py-4">
                  <p className="font-medium text-text-secondary">{t('sg.alternatives')}</p>
                  {warning.alternatives.length > 0 ? (
                    <ul className="mt-2 divide-y divide-border/60">
                      {warning.alternatives.map((alt) => {
                        const light = alternativeLight(alt)
                        return (
                          <li key={alt.alternative_id} data-testid="gear-overbooking-alternative" data-light={light} className="flex items-center gap-3 py-2">
                            <span
                              data-testid="gear-overbooking-alternative-light"
                              title={lightWord(light, t)}
                              className={cn('h-2.5 w-2.5 shrink-0 rounded-full', LIGHT_CLASS[light])}
                            />
                            <DeviceThumb url={alt.thumbnail_url} name={alt.name} size={24} />
                            <span className="min-w-0 flex-1">
                              <span className="text-text-primary">{alt.name}</span>
                              <span data-testid="gear-overbooking-alternative-availability" className="ml-1 text-text-secondary">
                                {t('sg.altAvail', { owned: alt.owned, available: alt.min_available })}
                              </span>
                              {(alt.note || alt.price_hint) && (
                                <span className="block text-text-tertiary">{[alt.note, alt.price_hint].filter(Boolean).join(' · ')}</span>
                              )}
                            </span>
                            <button
                              type="button"
                              data-testid="gear-overbooking-swap"
                              onClick={() => void swap(warning, alt.device_id, alt.name)}
                              className="rounded border border-border px-2 py-1"
                            >
                              {t('sg.swap')}
                            </button>
                          </li>
                        )
                      })}
                    </ul>
                  ) : (
                    <p className="mt-2 text-text-tertiary">{t('sg.noAlt', { name: warning.device_name })}</p>
                  )}
                </div>
                <div data-testid="gear-overbooking-part" data-part="actions" className="flex flex-wrap items-center gap-2 pt-4">
                  <input
                    aria-label={t('sg.whyAnyway', { name: warning.device_name })}
                    data-testid="gear-overbooking-note"
                    value={notes[warning.booking_id] ?? ''}
                    onChange={(event) => setNotes({ ...notes, [warning.booking_id]: event.target.value })}
                    placeholder={t('sg.whyPh')}
                    className="h-8 flex-1 rounded-md border border-border bg-bg-primary px-2"
                  />
                  <button
                    type="button"
                    data-testid="gear-overbooking-book-anyway"
                    onClick={() => void bookAnyway(warning)}
                    className="rounded bg-accent px-2.5 py-1.5 font-medium text-white"
                  >
                    {t('sg.bookAnyway')}
                  </button>
                  <button
                    type="button"
                    data-testid="gear-overbooking-cancel"
                    onClick={() => void cancel(warning)}
                    className="rounded border border-border px-2.5 py-1.5"
                  >
                    {t('sc.cancelBtn')}
                  </button>
                </div>
              </section>
            ))}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
