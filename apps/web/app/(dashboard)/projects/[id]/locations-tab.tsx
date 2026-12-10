'use client'

import * as React from 'react'
import { ExternalLink, Loader2, Map as MapIcon, Plus, X } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { Input } from '@/components/ui/input'
import { usePermissions } from '@/hooks/use-permissions'
import { dayLabel } from '@/lib/calendar-dates'
import { resolveApiMediaUrl } from '@/lib/utils'
import type {
  HospitalOffer,
  HospitalSuggestions,
  Location,
  PlaceUse,
  Project,
  GuestSuggestion,
  ProjectLocationEntry,
  ProjectLocations,
} from '@/types'
import { ALL_USES, LocationForm, USE_LABEL, usesText } from '@/components/locations/location-form'
import { LocationPicker } from '@/components/locations/location-picker'
import { StayRoutes } from './calendar/strip-crew'

/**
 * Project → Locations (L1b): every place this production uses, by use —
 * shooting locations, hotels (with their guests and dates, and the booking
 * confirmations), hospitals (with the ones OpenStreetMap suggests near the
 * shooting locations), restaurants, other. A place with several uses shows
 * in each of its sections.
 *
 * Nothing about a place is worked out here: links, map views, nights,
 * distances and the suggestions are the API's.
 */

type AttachmentDownload_ = { url: string }

const SECTIONS: { use: PlaceUse; title: string; empty: string }[] = [
  { use: 'shoot', title: 'Shooting locations', empty: 'No shooting location yet. Add one here, or pick one for a strip on the calendar.' },
  { use: 'hotel', title: 'Hotels', empty: 'No hotel yet. Add the hotels the crew stay at, then add each guest with their dates.' },
  { use: 'hospital', title: 'Hospitals', empty: 'No hospital yet. Add one of the suggestions below, or your own.' },
  { use: 'restaurant', title: 'Restaurants', empty: 'No restaurant yet.' },
  { use: 'other', title: 'Other', empty: 'Nothing else yet — parking, base camp, a station.' },
]

export function LocationsTab({ project, canEdit }: { project: Project; canEdit: boolean }) {
  const { can } = usePermissions()
  const canEditLocations = can('locations.edit')
  const base = `/projects/${project.id}`
  const [data, setData] = React.useState<ProjectLocations | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [creating, setCreating] = React.useState(false)
  const [editing, setEditing] = React.useState<Location | null>(null)

  const load = React.useCallback(async () => {
    try {
      setData(await api.get<ProjectLocations>(`${base}/locations`))
      setError(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'The locations could not be loaded. Try again.')
    }
  }, [base])

  React.useEffect(() => {
    void load()
  }, [load])

  // E-fixes: who may become a guest, with the dates the API suggests.
  const crew = data?.guest_suggestions ?? []

  // A link to one place (`#location-<id>-<use>`, from a crew row): scroll
  // to it once the list is there.
  React.useEffect(() => {
    if (!data || typeof window === 'undefined' || !window.location.hash) return
    document.getElementById(window.location.hash.slice(1))?.scrollIntoView({ block: 'center' })
  }, [data])

  /** Every write answers with the whole list; a refusal is shown as said. */
  const run = async (call: () => Promise<ProjectLocations>, failure: string) => {
    setError(null)
    try {
      setData(await call())
      return true
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : failure)
      return false
    }
  }

  if (!data) {
    return error ? (
      <p role="alert" className="mt-6 text-sm text-status-error">{error}</p>
    ) : (
      <p className="mt-6 flex items-center gap-2 text-sm text-text-secondary">
        <Loader2 className="h-4 w-4 animate-spin" /> Loading the locations…
      </p>
    )
  }

  const uses = ALL_USES.filter((u) => u !== 'hotel' || data.hotels_visible)
  const hasShootWithPin = data.locations.some((e) => e.location.uses.includes('shoot') && e.location.latitude)

  return (
    <div data-testid="project-locations" className="mt-6 space-y-6">
      {canEdit ? (
        <div className="flex flex-wrap items-start gap-3">
          <div className="min-w-[16rem] flex-1">
            <LocationPicker
              label="Add a location"
              testId="project-location-add"
              value={null}
              use={null}
              projectId={project.id}
              canEdit
              onChange={(id) =>
                id
                  ? run(() => api.post<ProjectLocations>(`${base}/locations`, { location_id: id }), 'The location could not be added. Try again.')
                  : undefined
              }
            />
            <p className="mt-0.5 text-2xs text-text-tertiary">
              Places from earlier projects are found here too — pick one instead of typing it again.
            </p>
          </div>
          {canEditLocations && (
            <button
              type="button"
              data-testid="project-location-new"
              onClick={() => setCreating(true)}
              className="inline-flex items-center gap-1 rounded-md bg-accent px-3 py-1.5 text-xs font-medium text-white"
            >
              <Plus className="h-3.5 w-3.5" /> New location
            </button>
          )}
        </div>
      ) : (
        <p data-testid="project-locations-read-only" className="text-xs text-text-tertiary">
          You can see this project&rsquo;s locations but not change them — that needs the project edit permission.
        </p>
      )}

      {creating && (
        <LocationForm
          projectId={project.id}
          uses={uses}
          canEdit
          canSeeContacts={can('parties.view')}
          onClose={() => setCreating(false)}
          onSaved={async () => {
            setCreating(false)
            await load()
          }}
        />
      )}
      {editing && (
        <LocationForm
          key={editing.id}
          location={editing}
          uses={uses}
          canEdit={canEditLocations}
          canSeeContacts={can('parties.view')}
          onClose={() => setEditing(null)}
          onSaved={async (saved) => {
            setEditing(saved)
            await load()
          }}
        />
      )}

      {error && (
        <p role="alert" data-testid="project-locations-error" className="rounded border border-status-error/40 bg-status-error/10 px-2 py-1 text-sm text-status-error">
          {error}
        </p>
      )}

      {SECTIONS.filter((section) => uses.includes(section.use)).map((section) => {
        const entries = data.locations.filter((e) => e.location.uses.includes(section.use))
        return (
          <section key={section.use} data-testid={`project-locations-${section.use}`} aria-label={section.title}>
            <h3 className="text-sm font-medium text-text-primary">{section.title}</h3>
            {entries.length === 0 && <p className="mt-1 text-xs text-text-tertiary">{section.empty}</p>}
            <div className="mt-2 space-y-2">
              {entries.map((entry) => (
                <LocationCard
                  key={entry.location.id}
                  entry={entry}
                  section={section.use}
                  base={base}
                  canEdit={canEdit}
                  crew={crew}
                  hotelsVisible={data.hotels_visible}
                  run={run}
                  onEdit={() => setEditing(entry.location)}
                />
              ))}
            </div>
            {section.use === 'hospital' && (
              <HospitalFinder base={base} canAdd={canEdit && canEditLocations} hasShootWithPin={hasShootWithPin} run={run} />
            )}
          </section>
        )
      })}
    </div>
  )
}

type Run = (call: () => Promise<ProjectLocations>, failure: string) => Promise<boolean>

function addressLine(location: Location): string {
  return [location.street, location.street2, [location.zip, location.city].filter(Boolean).join(' '), location.country]
    .filter(Boolean)
    .join(', ')
}

function LocationCard({
  entry,
  section,
  base,
  canEdit,
  crew,
  hotelsVisible,
  run,
  onEdit,
}: {
  entry: ProjectLocationEntry
  section: PlaceUse
  base: string
  canEdit: boolean
  crew: GuestSuggestion[]
  hotelsVisible: boolean
  run: Run
  onEdit: () => void
}) {
  const { location } = entry
  const stripNames = entry.strip_names ?? []
  const dayDates = entry.day_dates ?? []
  const [showMap, setShowMap] = React.useState(false)
  const isHotelSection = section === 'hotel'
  // A place's confirmations show once: in Hotels when it is a hotel, else in
  // its first section.
  const firstSection = ALL_USES.find((u) => location.uses.includes(u) && (u !== 'hotel' || hotelsVisible))
  const showsAttachments = location.uses.includes('hotel') && hotelsVisible ? isHotelSection : section === firstSection
  const where = [
    stripNames.length ? `Strip ${stripNames.join(', ')}` : null,
    dayDates.length ? `${dayDates.length === 1 ? 'Day' : 'Days'} ${dayDates.map((d) => dayLabel(d, false)).join(', ')}` : null,
  ].filter(Boolean)
  return (
    <article id={`location-${location.id}-${section}`} data-testid="project-location" data-name={location.name} className="scroll-mt-24 rounded-md border border-border p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="font-medium text-text-primary">{location.name}</h4>
        {!location.is_active && <span className="rounded bg-bg-tertiary px-1 text-2xs text-text-tertiary">archived</span>}
        <span className="text-2xs text-text-tertiary">{usesText(location.uses)}</span>
        {location.from_openstreetmap && <span className="text-2xs text-text-tertiary">· from OpenStreetMap</span>}
        <div className="ml-auto flex items-center gap-3 text-xs">
          {location.map_link && (
            <a data-testid="project-location-map-link" href={location.map_link} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-0.5 text-accent hover:underline">
              Open in maps <ExternalLink className="h-3 w-3" aria-hidden="true" />
            </a>
          )}
          {location.embed_link && (
            <button type="button" onClick={() => setShowMap(!showMap)} aria-expanded={showMap} className="inline-flex items-center gap-0.5 text-text-secondary hover:text-text-primary">
              <MapIcon className="h-3 w-3" /> {showMap ? 'Hide map' : 'Map'}
            </button>
          )}
          <button type="button" onClick={onEdit} className="text-text-secondary hover:text-text-primary">
            {canEdit ? 'Edit' : 'Details'}
          </button>
          {canEdit && (
            <button
              type="button"
              aria-label={`Remove ${location.name} from this project`}
              onClick={() => void run(() => api.post<ProjectLocations>(`${base}/locations/${location.id}/remove`), 'The location could not be removed. Try again.')}
              className="text-text-tertiary hover:text-status-error"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>
      <p className="text-xs text-text-secondary">
        {[addressLine(location), location.phone, location.emergency_phone ? `Emergency ${location.emergency_phone}` : null].filter(Boolean).join(' · ') || 'No address yet.'}
      </p>
      {where.length > 0 && <p className="text-2xs text-text-tertiary">{where.join(' · ')}</p>}
      {section === 'hospital' && (
        <p className="text-2xs text-text-tertiary">
          {location.verified ? `Verified by ${location.verified_by_name ?? 'a former member'} on ${location.verified_on}` : 'Not verified'}
        </p>
      )}
      {showMap && location.embed_link && (
        <iframe title={`Map of ${location.name}`} data-testid="project-location-map-view" src={location.embed_link} className="mt-2 h-56 w-full rounded-md border border-border" loading="lazy" />
      )}
      {isHotelSection && hotelsVisible && <Guests entry={entry} base={base} canEdit={canEdit} crew={crew} run={run} />}
      {section === 'restaurant' && hotelsVisible && <Bookings entry={entry} base={base} canEdit={canEdit} run={run} />}
      {showsAttachments && <Confirmations entry={entry} base={base} canEdit={canEdit} run={run} />}
    </article>
  )
}

function Guests({
  entry,
  base,
  canEdit,
  crew,
  run,
}: {
  entry: ProjectLocationEntry
  base: string
  canEdit: boolean
  crew: GuestSuggestion[]
  run: Run
}) {
  const [person, setPerson] = React.useState('')
  const [dates, setDates] = React.useState({ check_in: '', check_out: '' })
  const stays = entry.stays ?? []
  const patch = (stayId: string, body: Record<string, string>) =>
    run(() => api.patch<ProjectLocations>(`${base}/stays/${stayId}`, body), 'The stay could not be saved. Try again.')
  /** Picking a person fills in the dates the API suggests, so a new guest
   *  never starts with empty dates; they can be changed before adding. */
  const pick = (partyId: string) => {
    setPerson(partyId)
    const found = crew.find((c) => c.party_id === partyId)
    setDates({ check_in: found?.check_in ?? '', check_out: found?.check_out ?? '' })
  }
  const missing = !person
    ? crew.length === 0
      ? 'Nobody is on this project’s crew yet. Add crew to a strip first.'
      : 'Pick a crew member to add.'
    : !dates.check_in || !dates.check_out
      ? 'This person has no days on the project yet. Enter the check-in and check-out.'
      : null
  return (
    <div data-testid="hotel-guests" className="mt-2 border-t border-border/60 pt-2">
      <p className="text-xs font-medium text-text-secondary">Guests</p>
      {stays.length === 0 && <p className="text-2xs text-text-tertiary">Nobody stays here yet.</p>}
      <table className="mt-1 w-full text-xs">
        <tbody>
          {stays.map((stay) => (
            <tr key={stay.id} data-testid="hotel-guest">
              <td className="py-0.5 text-text-primary">{stay.party_name}</td>
              <td className="py-0.5">
                {canEdit ? (
                  <input type="date" aria-label={`Check-in of ${stay.party_name}`} defaultValue={stay.check_in} key={stay.check_in}
                    onBlur={(e) => e.target.value && e.target.value !== stay.check_in && void patch(stay.id, { check_in: e.target.value })}
                    className="h-7 rounded border border-border bg-bg-primary px-1" />
                ) : (
                  dayLabel(stay.check_in, false)
                )}
              </td>
              <td className="py-0.5">
                {canEdit ? (
                  <input type="date" aria-label={`Check-out of ${stay.party_name}`} defaultValue={stay.check_out} key={stay.check_out}
                    onBlur={(e) => e.target.value && e.target.value !== stay.check_out && void patch(stay.id, { check_out: e.target.value })}
                    className="h-7 rounded border border-border bg-bg-primary px-1" />
                ) : (
                  dayLabel(stay.check_out, false)
                )}
              </td>
              <td className="py-0.5 text-text-tertiary" data-testid="hotel-guest-nights">
                {stay.nights} {stay.nights === 1 ? 'night' : 'nights'}
              </td>
              <td className="py-0.5" data-testid="hotel-guest-routes">
                <StayRoutes routeTo={stay.route_link} routeBack={stay.route_back_link} missing={stay.route_missing} testId="hotel-guest" />
              </td>
              <td className="py-0.5 text-right">
                {canEdit && (
                  <button type="button" aria-label={`Remove ${stay.party_name} from ${entry.location.name}`}
                    onClick={() => void run(() => api.post<ProjectLocations>(`${base}/stays/${stay.id}/remove`), 'The guest could not be removed. Try again.')}
                    className="text-text-tertiary hover:text-status-error">
                    <X className="h-3 w-3" />
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {canEdit && (
        <div className="mt-1 flex flex-wrap items-center gap-2 text-xs">
          <select aria-label={`Add a guest to ${entry.location.name}`} value={person} onChange={(e) => pick(e.target.value)}
            className="h-7 rounded-md border border-border bg-bg-primary px-1.5">
            <option value="">Add a crew member…</option>
            {crew.map((c) => (
              <option key={c.party_id} value={c.party_id}>{c.party_name}</option>
            ))}
          </select>
          {person && (
            <>
              <input type="date" aria-label={`New guest check-in at ${entry.location.name}`} value={dates.check_in}
                onChange={(e) => setDates({ ...dates, check_in: e.target.value })} className="h-7 rounded border border-border bg-bg-primary px-1" />
              <input type="date" aria-label={`New guest check-out at ${entry.location.name}`} value={dates.check_out}
                onChange={(e) => setDates({ ...dates, check_out: e.target.value })} className="h-7 rounded border border-border bg-bg-primary px-1" />
            </>
          )}
          <button type="button" data-testid="hotel-guest-add" disabled={missing !== null}
            onClick={async () => {
              const ok = await run(
                () => api.post<ProjectLocations>(`${base}/locations/${entry.location.id}/stays`, { party_id: person, ...dates }),
                'The guest could not be added. Try again.',
              )
              if (ok) {
                setPerson('')
                setDates({ check_in: '', check_out: '' })
              }
            }}
            className="rounded-md border border-border px-2 py-1 disabled:opacity-50">
            Add guest
          </button>
          <span data-testid="hotel-guest-hint" className="text-2xs text-text-tertiary">
            {missing ?? 'Dates start as their first day on this project and the morning after their last.'}
          </span>
        </div>
      )}
    </div>
  )
}

/** E-fixes. Table bookings at a restaurant: date, time, booked under,
 *  people, reference, note — one row each, edited in place (saved when a
 *  field is left), removed with ×. Seen only by who may see hotels. */
function Bookings({ entry, base, canEdit, run }: { entry: ProjectLocationEntry; base: string; canEdit: boolean; run: Run }) {
  const bookings = entry.bookings ?? []
  const [draft, setDraft] = React.useState({ date: '', time: '', booked_under: '', people: '', reference: '', note: '' })
  const patch = (id: string, body: Record<string, unknown>) =>
    run(() => api.patch<ProjectLocations>(`${base}/bookings/${id}`, body), 'The booking could not be saved. Try again.')
  const missing = !draft.date ? 'Pick a date to add the booking.' : !draft.booked_under.trim() ? 'Enter the name the table is booked under.' : null
  const cell = 'h-7 rounded border border-border bg-bg-primary px-1'
  return (
    <div data-testid="restaurant-bookings" className="mt-2 border-t border-border/60 pt-2 text-xs">
      <p className="font-medium text-text-secondary">Bookings</p>
      {bookings.length === 0 && <p className="text-2xs text-text-tertiary">No table booked yet.</p>}
      {bookings.length > 0 && (
        <table className="mt-1 w-full">
          <thead>
            <tr className="text-left text-2xs text-text-tertiary">
              <th className="font-normal">Date</th>
              <th className="font-normal">Time</th>
              <th className="font-normal">Booked under</th>
              <th className="font-normal">People</th>
              <th className="font-normal">Reference</th>
              <th className="font-normal">Note</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {bookings.map((b) => {
              const label = `${b.booked_under} on ${dayLabel(b.date, false)}`
              return (
                <tr key={b.id} data-testid="restaurant-booking">
                  {canEdit ? (
                    <>
                      <td><input type="date" aria-label={`Date of ${label}`} defaultValue={b.date} key={`d${b.date}`} className={cell}
                        onBlur={(e) => e.target.value && e.target.value !== b.date && void patch(b.id, { date: e.target.value })} /></td>
                      <td><input type="time" aria-label={`Time of ${label}`} defaultValue={b.time?.slice(0, 5) ?? ''} key={`t${b.time}`} className={cell}
                        onBlur={(e) => e.target.value !== (b.time?.slice(0, 5) ?? '') && void patch(b.id, { time: e.target.value || null })} /></td>
                      <td><input aria-label={`Booked under, ${label}`} defaultValue={b.booked_under} key={`u${b.booked_under}`} className={cell}
                        onBlur={(e) => e.target.value.trim() !== b.booked_under && void patch(b.id, { booked_under: e.target.value })} /></td>
                      <td><input type="number" min={1} aria-label={`People, ${label}`} defaultValue={b.people ?? ''} key={`p${b.people}`} className={`${cell} w-14`}
                        onBlur={(e) => e.target.value !== String(b.people ?? '') && void patch(b.id, { people: e.target.value ? Number(e.target.value) : null })} /></td>
                      <td><input aria-label={`Reference, ${label}`} defaultValue={b.reference ?? ''} key={`r${b.reference}`} className={cell}
                        onBlur={(e) => e.target.value !== (b.reference ?? '') && void patch(b.id, { reference: e.target.value || null })} /></td>
                      <td><input aria-label={`Note, ${label}`} defaultValue={b.note ?? ''} key={`n${b.note}`} className={cell}
                        onBlur={(e) => e.target.value !== (b.note ?? '') && void patch(b.id, { note: e.target.value || null })} /></td>
                      <td className="text-right">
                        <button type="button" aria-label={`Remove the booking ${label}`}
                          onClick={() => void run(() => api.post<ProjectLocations>(`${base}/bookings/${b.id}/remove`), 'The booking could not be removed. Try again.')}
                          className="text-text-tertiary hover:text-status-error">
                          <X className="h-3 w-3" />
                        </button>
                      </td>
                    </>
                  ) : (
                    <>
                      <td>{dayLabel(b.date, false)}</td>
                      <td>{b.time?.slice(0, 5) ?? ''}</td>
                      <td className="text-text-primary">{b.booked_under}</td>
                      <td>{b.people ?? ''}</td>
                      <td>{b.reference ?? ''}</td>
                      <td>{b.note ?? ''}</td>
                      <td />
                    </>
                  )}
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
      {canEdit && (
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <input type="date" aria-label={`New booking date at ${entry.location.name}`} value={draft.date} onChange={(e) => setDraft({ ...draft, date: e.target.value })} className={cell} />
          <input type="time" aria-label={`New booking time at ${entry.location.name}`} value={draft.time} onChange={(e) => setDraft({ ...draft, time: e.target.value })} className={cell} />
          <input aria-label={`New booking: booked under, ${entry.location.name}`} placeholder="Booked under" value={draft.booked_under} onChange={(e) => setDraft({ ...draft, booked_under: e.target.value })} className={cell} />
          <input type="number" min={1} aria-label={`New booking: people, ${entry.location.name}`} placeholder="People" value={draft.people} onChange={(e) => setDraft({ ...draft, people: e.target.value })} className={`${cell} w-16`} />
          <input aria-label={`New booking: reference, ${entry.location.name}`} placeholder="Reference" value={draft.reference} onChange={(e) => setDraft({ ...draft, reference: e.target.value })} className={cell} />
          <input aria-label={`New booking: note, ${entry.location.name}`} placeholder="Note" value={draft.note} onChange={(e) => setDraft({ ...draft, note: e.target.value })} className={cell} />
          <button type="button" data-testid="restaurant-booking-add" disabled={missing !== null}
            onClick={async () => {
              const ok = await run(
                () =>
                  api.post<ProjectLocations>(`${base}/locations/${entry.location.id}/bookings`, {
                    date: draft.date,
                    time: draft.time || null,
                    booked_under: draft.booked_under.trim(),
                    people: draft.people ? Number(draft.people) : null,
                    reference: draft.reference.trim() || null,
                    note: draft.note.trim() || null,
                  }),
                'The booking could not be added. Try again.',
              )
              if (ok) setDraft({ date: '', time: '', booked_under: '', people: '', reference: '', note: '' })
            }}
            className="rounded-md border border-border px-2 py-1 disabled:opacity-50">
            Add booking
          </button>
          {missing && <span data-testid="restaurant-booking-missing" className="text-2xs text-text-tertiary">{missing}</span>}
        </div>
      )}
    </div>
  )
}

function Confirmations({ entry, base, canEdit, run }: { entry: ProjectLocationEntry; base: string; canEdit: boolean; run: Run }) {
  const [title, setTitle] = React.useState('')
  const [text, setText] = React.useState('')
  const [open, setOpen] = React.useState<string | null>(null)
  const fileRef = React.useRef<HTMLInputElement>(null)
  const location = entry.location
  const attachments = entry.attachments ?? []
  const upload = async (file: File) => {
    const form = new FormData()
    form.append('file', file)
    if (title.trim()) form.append('title', title.trim())
    const ok = await run(() => api.upload<ProjectLocations>(`${base}/locations/${location.id}/attachments`, form), 'The file could not be added. Try again.')
    if (ok) setTitle('')
    if (fileRef.current) fileRef.current.value = ''
  }
  const download = async (id: string) => {
    try {
      const link = await api.get<AttachmentDownload_>(`${base}/attachments/${id}/download`)
      // The API serves the file itself (a path on the API), so the same link
      // works on the LAN and through the tunnel.
      window.open(resolveApiMediaUrl(link.url) ?? link.url, '_blank', 'noopener')
    } catch {
      /* the list shows the file; a failed link is retried by clicking again */
    }
  }
  return (
    <div data-testid="location-confirmations" className="mt-2 border-t border-border/60 pt-2 text-xs">
      <p className="font-medium text-text-secondary">Booking confirmations</p>
      {attachments.length === 0 && <p className="text-2xs text-text-tertiary">None yet.</p>}
      <ul className="mt-1 space-y-1">
        {attachments.map((a) => (
          <li key={a.id} data-testid="location-confirmation" className="rounded border border-border/60 px-2 py-1">
            <div className="flex items-center gap-2">
              <span className="text-text-primary">{a.title}</span>
              <span className="text-2xs text-text-tertiary">
                {a.kind === 'file' ? a.file_name : 'text'}
                {a.created_by_name ? ` · ${a.created_by_name}` : ''}
              </span>
              {a.kind === 'file' ? (
                <button type="button" onClick={() => void download(a.id)} className="ml-auto text-accent hover:underline">Open</button>
              ) : (
                <button type="button" onClick={() => setOpen(open === a.id ? null : a.id)} className="ml-auto text-accent hover:underline">
                  {open === a.id ? 'Hide' : 'Show'}
                </button>
              )}
              {canEdit && (
                <button type="button" aria-label={`Remove ${a.title}`}
                  onClick={() => void run(() => api.post<ProjectLocations>(`${base}/attachments/${a.id}/remove`), 'The confirmation could not be removed. Try again.')}
                  className="text-text-tertiary hover:text-status-error">
                  <X className="h-3 w-3" />
                </button>
              )}
            </div>
            {open === a.id && a.body_text && (
              <pre data-testid="location-confirmation-text" className="mt-1 whitespace-pre-wrap font-sans text-text-secondary">{a.body_text}</pre>
            )}
          </li>
        ))}
      </ul>
      {canEdit && (
        <div className="mt-2 space-y-1">
          <Input aria-label={`Confirmation title for ${location.name}`} placeholder="Title, e.g. Booking.com 4711" value={title} onChange={(e) => setTitle(e.target.value)} className="h-8" />
          <div className="flex flex-wrap items-center gap-2">
            <input ref={fileRef} type="file" aria-label={`Attach a confirmation file to ${location.name}`}
              accept=".pdf,.eml,.msg,.txt,image/*"
              onChange={(e) => e.target.files?.[0] && void upload(e.target.files[0])} className="text-2xs" />
            <span className="text-2xs text-text-tertiary">PDF, email (.eml), picture or text, up to 15 MB.</span>
          </div>
          <textarea aria-label={`Paste a confirmation for ${location.name}`} value={text} onChange={(e) => setText(e.target.value)}
            placeholder="Or paste the email or message here" rows={3}
            className="block w-full rounded-md border border-border bg-bg-primary px-2 py-1 text-xs" />
          <button type="button" data-testid="location-confirmation-save-text" disabled={!text.trim()}
            onClick={async () => {
              const ok = await run(() => api.post<ProjectLocations>(`${base}/locations/${location.id}/attachments/text`, { title: title.trim() || null, text }), 'The text could not be saved. Try again.')
              if (ok) {
                setText('')
                setTitle('')
              }
            }}
            className="rounded-md border border-border px-2 py-1 disabled:opacity-50">
            Save pasted text
          </button>
          {!text.trim() && <span className="ml-2 text-2xs text-text-tertiary">Paste a text to save it.</span>}
        </div>
      )}
    </div>
  )
}

function HospitalFinder({ base, canAdd, hasShootWithPin, run }: { base: string; canAdd: boolean; hasShootWithPin: boolean; run: Run }) {
  const [answer, setAnswer] = React.useState<HospitalSuggestions | null>(null)
  const [loading, setLoading] = React.useState(false)

  const find = React.useCallback(async () => {
    setLoading(true)
    try {
      setAnswer(await api.get<HospitalSuggestions>(`${base}/hospital-suggestions`))
    } catch (err) {
      setAnswer({ groups: [], missing_coordinates: [], error: err instanceof ApiError ? err.detail : 'The hospital search did not answer. Try again.', error_kind: null, source: 'OpenStreetMap' })
    } finally {
      setLoading(false)
    }
  }, [base])

  // Found automatically: as soon as a shooting location has a position.
  React.useEffect(() => {
    if (hasShootWithPin) void find()
  }, [hasShootWithPin, find])

  const add = async (offer: HospitalOffer) => {
    const ok = await run(
      () =>
        api.post<ProjectLocations>(`${base}/hospital-suggestions/add`, {
          osm_ref: offer.osm_ref, name: offer.name, latitude: offer.latitude, longitude: offer.longitude,
          phone: offer.phone, street: offer.street, zip: offer.zip, city: offer.city, country: offer.country, website: offer.website,
        }),
      'The hospital could not be added. Try again.',
    )
    if (ok) await find()
  }

  return (
    <div data-testid="hospital-suggestions" className="mt-3 rounded-md border border-dashed border-border p-3 text-xs">
      <div className="flex items-center gap-2">
        <p className="font-medium text-text-secondary">Nearest hospitals (OpenStreetMap)</p>
        <button type="button" onClick={() => void find()} disabled={loading || !hasShootWithPin} className="ml-auto text-accent hover:underline disabled:opacity-50">
          {loading ? 'Searching…' : 'Search again'}
        </button>
      </div>
      {!hasShootWithPin && (
        <p className="text-2xs text-text-tertiary">
          Give a shooting location coordinates or a map link; the nearest hospitals are then found by themselves.
        </p>
      )}
      {answer?.error &&
        (answer.error_kind === 'cannot_connect' || answer.error_kind === 'blocked' ? (
          // E-fixes: not only red text — the section keeps working by hand.
          <div data-testid="hospital-search-offline" className="mt-1 rounded border border-border bg-bg-tertiary px-2 py-1.5 text-text-secondary">
            <p className="font-medium text-text-primary">{answer.error}</p>
            <p className="mt-0.5 text-2xs">
              Use <span className="font-medium">New location</span> above with the use Hospital, or pick one you added before.
              {answer.error_kind === 'blocked'
                ? 'The free map service refuses requests from this server, so searching again will not help. An administrator can set up a map server of their own (see the server guide).'
                : 'An administrator can check the server\u2019s internet access under Settings → Admin → Services.'}
            </p>
          </div>
        ) : (
          <p role="alert" data-testid="hospital-search-error" className="mt-1 text-status-error">
            {answer.error}
          </p>
        ))}
      {answer && (answer.missing_coordinates ?? []).length > 0 && (
        <p className="mt-1 text-2xs text-text-tertiary">
          No position for {(answer.missing_coordinates ?? []).join(', ')}: add coordinates or a map link to search near {(answer.missing_coordinates ?? []).length === 1 ? 'it' : 'them'} too.
        </p>
      )}
      {answer?.groups.map((group) => (
        <div key={group.shooting_locations.join('|')} data-testid="hospital-group" className="mt-2">
          <p className="text-text-secondary">Near {group.shooting_locations.join(', ')}</p>
          {group.offers.length === 0 && <p className="text-2xs text-text-tertiary">OpenStreetMap knows no hospital within reach. Add one by hand.</p>}
          <ul className="mt-1 space-y-1">
            {group.offers.map((offer) => (
              <li key={offer.osm_ref} data-testid="hospital-offer" className="flex flex-wrap items-center gap-2">
                <span className="text-text-primary">{offer.name}</span>
                <span className="text-2xs text-text-tertiary">
                  {offer.distance_km} km from {offer.nearest_to} ·{' '}
                  {offer.emergency ? 'emergency department' : 'emergency department not confirmed'}
                  {offer.phone ? ` · ${offer.phone}` : ''}
                </span>
                {offer.map_link && (
                  <a href={offer.map_link} target="_blank" rel="noopener noreferrer" className="text-accent hover:underline">map</a>
                )}
                {offer.in_project ? (
                  <span data-testid="hospital-offer-added" className="ml-auto text-2xs text-text-tertiary">On this project</span>
                ) : canAdd ? (
                  <button type="button" data-testid="hospital-offer-add" onClick={() => void add(offer)} className="ml-auto rounded-md border border-border px-2 py-0.5 hover:bg-bg-hover">
                    Add
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ))}
      <p className="mt-2 text-2xs text-text-tertiary">
        Suggestions from OpenStreetMap; check the emergency department before the shoot and mark the hospital verified.
      </p>
    </div>
  )
}
