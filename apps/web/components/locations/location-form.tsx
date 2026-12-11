'use client'

import * as React from 'react'
import { ExternalLink, MapPin } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { Input } from '@/components/ui/input'
import { CountrySelect } from '@/components/ui/country-select'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { cn } from '@/lib/utils'
import { useT, type TranslateFn } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { countryLabel } from '@/lib/countries'
import { compareWithLink, LinkMergeDialog, type LinkComparison, type LinkValues } from './link-merge-dialog'
import type {
  CoordinatesParsed,
  Location,
  LocationChange,
  LocationUsage,
  MapLinkResolved,
  Party,
  PartyPage,
  PlaceUse,
} from '@/types'

/**
 * One location: create or edit (L1). A panel in the page, the way Contacts
 * opens a new contact, and the same panel inline in the strip's side panel
 * ("New location…").
 *
 * **Nothing about a place is worked out here.** The Coordinates field sends
 * what was pasted to `/locations/coordinates` and shows the API's answer
 * ("Latitude 48.2082, Longitude 16.3738") or its sentence; the map link is
 * the API's `map_link`, rendered and never built; "in use" comes from
 * `/locations/{id}/usage`.
 */

export const USE_LABEL: Record<PlaceUse, string> = {
  shoot: 'Shooting location',
  hotel: 'Hotel',
  hospital: 'Hospital',
  restaurant: 'Restaurant',
  other: 'Other',
}

export const ALL_USES: PlaceUse[] = ['shoot', 'hotel', 'hospital', 'restaurant', 'other']

/** A use in the reader's language. */
export function placeUseWord(use: PlaceUse, t: TranslateFn): string {
  return t(`lf.use.${use}` as MessageKey)
}

export function usesText(uses: PlaceUse[], t: TranslateFn): string {
  return uses.map((use) => placeUseWord(use, t)).join(' · ')
}

interface Draft {
  name: string
  uses: PlaceUse[]
  source_link: string
  street: string
  street2: string
  zip: string
  city: string
  country: string | null
  coordinates: string
  phone: string
  email: string
  website: string
  emergency_phone: string
  access_notes: string
  notes: string
  contact_party_id: string | null
  contact_party_name: string | null
  contact_text: string
}

function draftFrom(location: Location | null, initialName: string, initialUses: PlaceUse[]): Draft {
  return {
    name: location?.name ?? initialName,
    uses: location?.uses ?? initialUses,
    source_link: location?.source_link ?? '',
    street: location?.street ?? '',
    street2: location?.street2 ?? '',
    zip: location?.zip ?? '',
    city: location?.city ?? '',
    country: location?.country ?? null,
    coordinates: location?.latitude && location?.longitude ? `${location.latitude}, ${location.longitude}` : '',
    phone: location?.phone ?? '',
    email: location?.email ?? '',
    website: location?.website ?? '',
    emergency_phone: location?.emergency_phone ?? '',
    access_notes: location?.access_notes ?? '',
    notes: location?.notes ?? '',
    contact_party_id: location?.contact_party_id ?? null,
    contact_party_name: location?.contact_party_name ?? null,
    contact_text: location?.contact_text ?? '',
  }
}

const TEXT_FIELDS = [
  'source_link',
  'street',
  'street2',
  'zip',
  'city',
  'phone',
  'email',
  'website',
  'emergency_phone',
  'access_notes',
  'notes',
  'contact_text',
] as const

/** What a save sends: every field, empty text as null, the pasted pair as
 *  text for the API to read. */
function payload(draft: Draft, original: Location | null): Record<string, unknown> {
  const body: Record<string, unknown> = { name: draft.name.trim(), uses: draft.uses, country: draft.country }
  for (const field of TEXT_FIELDS) body[field] = draft[field].trim() || null
  const originalPair = original?.latitude && original?.longitude ? `${original.latitude}, ${original.longitude}` : ''
  if (!original || draft.coordinates.trim() !== originalPair) body.coordinates = draft.coordinates.trim()
  body.contact_party_id = draft.contact_party_id
  return body
}

export function LocationForm({
  location = null,
  initialName = '',
  initialUses = ['shoot'],
  uses = ALL_USES,
  projectId = null,
  canEdit,
  canSeeContacts = false,
  onClose,
  onSaved,
}: {
  /** Null for a new location. */
  location?: Location | null
  initialName?: string
  initialUses?: PlaceUse[]
  /** The uses this form offers (Hotel only for who may see crew). */
  uses?: PlaceUse[]
  /** A new location is also added to this project's list. */
  projectId?: string | null
  canEdit: boolean
  canSeeContacts?: boolean
  onClose: () => void
  onSaved: (location: Location, message: string | null) => void | Promise<void>
}) {
  const t = useT()
  const [draft, setDraft] = React.useState<Draft>(() => draftFrom(location, initialName, initialUses))
  const [linkReading, setLinkReading] = React.useState<MapLinkResolved | null>(null)
  const [reading, setReading] = React.useState(false)
  const lastRead = React.useRef('')
  const [merging, setMerging] = React.useState<{ comparison: LinkComparison; answer: MapLinkResolved } | null>(null)
  const [parsed, setParsed] = React.useState<CoordinatesParsed | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [notice, setNotice] = React.useState<string | null>(null)
  const [saving, setSaving] = React.useState(false)
  const [usage, setUsage] = React.useState<LocationUsage | null>(null)
  const [confirmArchive, setConfirmArchive] = React.useState(false)
  const [verifyNote, setVerifyNote] = React.useState('')
  const [current, setCurrent] = React.useState<Location | null>(location)

  React.useEffect(() => {
    setCurrent(location)
    setDraft(draftFrom(location, initialName, initialUses))
    setLinkReading(null)
    setMerging(null)
    setParsed(null)
    setError(null)
    setNotice(null)
    setUsage(null)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location, initialName])

  React.useEffect(() => {
    if (!current) return
    api
      .get<LocationUsage>(`/locations/${current.id}/usage`)
      .then(setUsage)
      .catch(() => setUsage(null))
  }, [current])

  const set = <K extends keyof Draft>(key: K, value: Draft[K]) => setDraft((d) => ({ ...d, [key]: value }))

  const readCoordinates = async (text: string) => {
    if (!text.trim()) {
      setParsed(null)
      return
    }
    try {
      setParsed(await api.post<CoordinatesParsed>('/locations/coordinates', { text }))
    } catch {
      setParsed(null)
    }
  }

  /** Writes the link's values into the form — only the ones given. */
  const applyLink = (values: Partial<LinkValues>, answer: MapLinkResolved) => {
    setDraft((d) => ({
      ...d,
      ...(values.name !== undefined ? { name: values.name } : {}),
      ...(values.street !== undefined ? { street: values.street } : {}),
      ...(values.zip !== undefined ? { zip: values.zip } : {}),
      ...(values.city !== undefined ? { city: values.city } : {}),
      ...(values.country !== undefined ? { country: values.country || null } : {}),
      ...(values.coordinates !== undefined ? { coordinates: values.coordinates } : {}),
    }))
    if (values.coordinates !== undefined && answer.display) {
      setParsed({ ok: true, latitude: answer.latitude, longitude: answer.longitude, display: answer.display, refusal: null })
    }
  }

  /** A pasted Google / Apple Maps link: the API reads it (opening a short
   *  link once, looking up the address of its position where the link has
   *  none). E-fixes: nothing is overwritten silently — an empty field is
   *  filled, a field that differs goes to the dialog (`LinkMergeDialog`). */
  const readLink = async (url: string) => {
    lastRead.current = url.trim()
    if (!url.trim()) {
      setLinkReading(null)
      return
    }
    setReading(true)
    try {
      const current = draft.coordinates.trim()
      const answer = await api.post<MapLinkResolved>(
        '/locations/resolve-link',
        current ? { url, current_coordinates: current } : { url },
      )
      setLinkReading(answer)
      if (answer.ok) {
        const comparison = compareWithLink(
          { name: draft.name, street: draft.street, zip: draft.zip, city: draft.city, country: draft.country ?? '', coordinates: draft.coordinates },
          answer,
        )
        if (comparison.conflicts.length === 0) applyLink(comparison.fills, answer)
        else setMerging({ comparison, answer })
      }
    } catch {
      setLinkReading(null)
    } finally {
      setReading(false)
    }
  }

  const save = async () => {
    setSaving(true)
    setError(null)
    setNotice(null)
    try {
      const body = payload(draft, current)
      const change = current
        ? await api.patch<LocationChange>(`/locations/${current.id}`, body)
        : await api.post<LocationChange>('/locations', projectId ? { ...body, project_id: projectId } : body)
      setCurrent(change.location)
      setNotice(change.message ?? null)
      await onSaved(change.location, change.message ?? null)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('lf.saveFailed'))
    } finally {
      setSaving(false)
    }
  }

  const act = async (path: string, body: unknown, failure: string) => {
    setError(null)
    try {
      const change = await api.post<LocationChange>(path, body)
      setCurrent(change.location)
      await onSaved(change.location, change.message ?? null)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : failure)
    }
  }

  const nameMissing = !draft.name.trim()
  const title = current ? current.name : t('lf.new')
  const isHospital = draft.uses.includes('hospital')

  return (
    <div
      role="dialog"
      aria-label={current ? t('lf.dialogAria', { name: current.name }) : t('lf.new')}
      data-testid="location-form"
      className="mt-3 rounded-md border border-accent/40 bg-bg-secondary p-3 text-sm"
    >
      <div className="flex items-center gap-2">
        <MapPin className="h-4 w-4 text-text-tertiary" aria-hidden="true" />
        <h2 className="min-w-0 flex-1 truncate font-semibold text-text-primary">{title}</h2>
        {current && !current.is_active && (
          <span data-testid="location-archived" className="rounded bg-bg-tertiary px-1.5 py-0.5 text-2xs text-text-tertiary">
            {t('lf.archived')}
          </span>
        )}
        {current?.map_link && (
          <a
            data-testid="location-open-map"
            href={current.map_link}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 text-xs text-accent hover:underline"
          >
            {t('lf.openMaps')} <ExternalLink className="h-3 w-3" aria-hidden="true" />
          </a>
        )}
        <button
          type="button"
          onClick={onClose}
          className="rounded-md border border-border px-2 py-1 text-xs text-text-secondary hover:bg-bg-hover"
        >
          {canEdit ? t('common.cancel') : t('lf.close')}
        </button>
      </div>
      {!canEdit && (
        <p data-testid="location-read-only" className="mt-1 text-xs text-text-tertiary">
          {t('lf.readOnly')}
        </p>
      )}

      <fieldset disabled={!canEdit} className="mt-3 grid grid-cols-2 gap-2">
        <label className="col-span-2 text-xs text-text-secondary">
          {t('lf.name')}
          <Input aria-label={t('lf.nameAria')} value={draft.name} onChange={(e) => set('name', e.target.value)} />
        </label>
        <div className="col-span-2 text-xs text-text-secondary">
          {t('lf.usedAs')}
          <div role="group" aria-label={t('lf.usedAs')} className="mt-1 flex flex-wrap gap-1">
            {uses.map((use) => {
              const on = draft.uses.includes(use)
              return (
                <button
                  key={use}
                  type="button"
                  role="checkbox"
                  aria-checked={on}
                  onClick={() =>
                    set('uses', on ? draft.uses.filter((u) => u !== use) : ALL_USES.filter((u) => u === use || draft.uses.includes(u)))
                  }
                  className={cn(
                    'rounded-md border px-2 py-1 text-xs',
                    on ? 'border-accent bg-accent/10 text-text-primary' : 'border-border text-text-secondary',
                  )}
                >
                  {placeUseWord(use, t)}
                </button>
              )
            })}
          </div>
          <span className="mt-0.5 block text-2xs text-text-tertiary">
            {t('lf.usedHelp')}
          </span>
        </div>
        <label className="col-span-2 text-xs text-text-secondary">
          {t('lf.mapLink')}
          <Input
            aria-label={t('lf.mapLink')}
            placeholder={t('lf.mapLinkPh')}
            value={draft.source_link}
            onChange={(e) => {
              set('source_link', e.target.value)
              setLinkReading(null)
            }}
            onPaste={(e) => {
              // A paste REPLACES the link: pasted into a field that already
              // held one, the two used to run together into one long text.
              const pasted = e.clipboardData.getData('text').trim()
              if (!pasted) return
              e.preventDefault()
              set('source_link', pasted)
              setLinkReading(null)
              void readLink(pasted)
            }}
            onBlur={(e) => {
              // Not again for the link a paste has just read.
              if (e.target.value.trim() !== lastRead.current) void readLink(e.target.value)
            }}
          />
          {reading && <span className="mt-0.5 block text-2xs text-text-tertiary">{t('lf.reading')}</span>}
          {linkReading && (
            <span
              data-testid="location-link-answer"
              role={linkReading.ok ? 'status' : 'alert'}
              className={cn('mt-0.5 block text-2xs', linkReading.ok ? 'text-text-secondary' : 'text-status-error')}
            >
              {linkReading.ok
                ? [linkReading.name, linkReading.address, linkReading.display].filter(Boolean).join(' · ') || t('lf.read')
                : linkReading.refusal}
            </span>
          )}
          {linkReading?.ok && (linkReading.looked_up ?? []).length > 0 && (
            <span data-testid="location-link-looked-up" className="mt-0.5 block text-2xs text-text-tertiary">
              {t('lf.looked')}
            </span>
          )}
          {linkReading?.ok && linkReading.lookup_note && (
            <span data-testid="location-link-lookup-note" className="mt-0.5 block text-2xs text-text-tertiary">
              {linkReading.lookup_note}
            </span>
          )}
          {merging && (
            <LinkMergeDialog
              comparison={merging.comparison}
              distanceText={merging.answer.distance_text ?? null}
              countryName={(code) => countryLabel(code)}
              onApply={(values) => {
                applyLink(values, merging.answer)
                setMerging(null)
              }}
              onKeepAll={() => setMerging(null)}
            />
          )}
        </label>
        <label className="col-span-2 text-xs text-text-secondary">
          {t('lf.street')}
          <Input aria-label={t('lf.street')} value={draft.street} onChange={(e) => set('street', e.target.value)} />
        </label>
        <label className="col-span-2 text-xs text-text-secondary">
          {t('lf.street2')}
          <Input aria-label={t('lf.street2Aria')} value={draft.street2} onChange={(e) => set('street2', e.target.value)} />
        </label>
        <label className="text-xs text-text-secondary">
          {t('lf.zip')}
          <Input aria-label={t('lf.zip')} value={draft.zip} onChange={(e) => set('zip', e.target.value)} />
        </label>
        <label className="text-xs text-text-secondary">
          {t('lf.city')}
          <Input aria-label={t('lf.city')} value={draft.city} onChange={(e) => set('city', e.target.value)} />
        </label>
        <div className="col-span-2 text-xs text-text-secondary">
          {t('lf.country')}
          <CountrySelect aria-label={t('lf.country')} allowEmpty value={draft.country} onChange={(code) => set('country', code)} disabled={!canEdit} />
        </div>
        <label className="col-span-2 text-xs text-text-secondary">
          {t('lf.coordinates')}
          <Input
            aria-label={t('lf.coordinates')}
            placeholder={t('lf.coordinatesPh')}
            value={draft.coordinates}
            onChange={(e) => {
              set('coordinates', e.target.value)
              setParsed(null)
            }}
            onBlur={(e) => void readCoordinates(e.target.value)}
          />
          {parsed && (
            <span
              data-testid="location-coordinates-answer"
              role={parsed.ok ? 'status' : 'alert'}
              className={cn('mt-0.5 block text-2xs', parsed.ok ? 'text-text-secondary' : 'text-status-error')}
            >
              {parsed.ok ? parsed.display : parsed.refusal}
            </span>
          )}
          {!parsed && current?.coordinates_display && draft.coordinates.trim() && (
            <span className="mt-0.5 block text-2xs text-text-tertiary">{current.coordinates_display}</span>
          )}
        </label>
        <label className="text-xs text-text-secondary">
          {t('lf.phone')}
          <Input aria-label={t('lf.phone')} value={draft.phone} onChange={(e) => set('phone', e.target.value)} />
        </label>
        <label className="text-xs text-text-secondary">
          {t('lf.email')}
          <Input aria-label={t('lf.email')} value={draft.email} onChange={(e) => set('email', e.target.value)} />
        </label>
        <label className="text-xs text-text-secondary">
          {t('lf.website')}
          <Input aria-label={t('lf.website')} value={draft.website} onChange={(e) => set('website', e.target.value)} />
        </label>
        <label className="text-xs text-text-secondary">
          {t('lf.emergencyPhone')}
          <Input aria-label={t('lf.emergencyPhone')} value={draft.emergency_phone} onChange={(e) => set('emergency_phone', e.target.value)} />
        </label>
        <div className="col-span-2 text-xs text-text-secondary">
          {t('lf.contact')}
          {canSeeContacts && (
            <ContactPicker
              value={draft.contact_party_id ? { id: draft.contact_party_id, name: draft.contact_party_name ?? '' } : null}
              disabled={!canEdit}
              onChange={(party) => setDraft((d) => ({ ...d, contact_party_id: party?.id ?? null, contact_party_name: party?.name ?? null }))}
            />
          )}
          <Input
            aria-label={t('lf.contactTextAria')}
            placeholder={t('lf.contactTextPh')}
            value={draft.contact_text}
            onChange={(e) => set('contact_text', e.target.value)}
            className="mt-1"
          />
        </div>
        <label className="col-span-2 text-xs text-text-secondary">
          {t('lf.access')}
          <textarea
            aria-label={t('lf.accessAria')}
            value={draft.access_notes}
            onChange={(e) => set('access_notes', e.target.value)}
            placeholder={t('lf.accessPh')}
            className="mt-0.5 block w-full rounded-md border border-border bg-bg-primary px-2 py-1 text-sm"
            rows={2}
          />
        </label>
        <label className="col-span-2 text-xs text-text-secondary">
          {t('lf.notes')}
          <textarea
            aria-label={t('lf.notes')}
            value={draft.notes}
            onChange={(e) => set('notes', e.target.value)}
            className="mt-0.5 block w-full rounded-md border border-border bg-bg-primary px-2 py-1 text-sm"
            rows={2}
          />
          <span data-testid="location-notes-help" className="mt-0.5 block text-2xs text-text-tertiary">
            {t('lf.notesHelp')}
          </span>
        </label>
      </fieldset>

      {(linkReading?.embed_link || current?.embed_link) && (
        <iframe
          title={t('lf.mapOf', { name: draft.name || t('lf.theLocation') })}
          data-testid="location-map-view"
          src={(linkReading?.embed_link ?? current?.embed_link) as string}
          className="mt-3 h-48 w-full rounded-md border border-border"
          loading="lazy"
        />
      )}

      {isHospital && current && (
        <div data-testid="location-verified" className="mt-3 rounded-md border border-border p-2 text-xs">
          <p className="font-medium text-text-primary">
            {current.verified
              ? t('lf.verified', { name: current.verified_by_name ?? t('lf.formerMember'), date: current.verified_on ?? '' })
              : t('lf.notVerified')}
          </p>
          {current.verified && current.verification_note && (
            <p className="text-text-secondary">{current.verification_note}</p>
          )}
          <p className="text-text-tertiary">{t('lf.clears')}</p>
          <p className="text-text-tertiary">{t('lf.verifiedMeans')}</p>
          {canEdit && current.is_active && (
            <div className="mt-1 flex flex-wrap items-center gap-1.5">
              <Input
                aria-label={t('lf.verifyNote')}
                placeholder={t('lf.verifyNotePh')}
                value={verifyNote}
                onChange={(e) => setVerifyNote(e.target.value)}
                className="h-8 flex-1"
              />
              <button
                type="button"
                data-testid="location-verify"
                onClick={() => void act(`/locations/${current.id}/verify`, { note: verifyNote.trim() || null }, t('lf.verifyFailed'))}
                className="rounded-md border border-border px-2 py-1 text-xs text-text-primary hover:bg-bg-hover"
              >
                {t('lf.verify')}
              </button>
            </div>
          )}
        </div>
      )}
      {isHospital && !current && (
        <p className="mt-2 text-2xs text-text-tertiary">{t('lf.saveFirst')}</p>
      )}

      {notice && (
        <p role="status" data-testid="location-notice" className="mt-2 rounded bg-status-warning/10 px-2 py-1 text-xs text-status-warning">
          {notice}
        </p>
      )}
      {error && (
        <p role="alert" data-testid="location-error" className="mt-2 rounded border border-status-error/40 bg-status-error/10 px-2 py-1 text-xs text-status-error">
          {error}
        </p>
      )}

      {canEdit && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <button
            type="button"
            data-testid="location-save"
            disabled={saving || nameMissing}
            onClick={() => void save()}
            className="rounded-md bg-accent px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
          >
            {saving ? t('lf.saving') : current ? t('lf.save') : t('lf.create')}
          </button>
          {nameMissing && <span className="text-2xs text-text-tertiary">{t('lf.needName')}</span>}
          {current && current.is_active && (
            <button
              type="button"
              data-testid="location-archive"
              onClick={() => setConfirmArchive(true)}
              className="ml-auto text-xs text-status-error hover:underline"
            >
              {t('lf.archive')}
            </button>
          )}
          {current && !current.is_active && (
            <button
              type="button"
              data-testid="location-restore"
              onClick={() => void act(`/locations/${current.id}/restore`, undefined, t('lf.restoreFailed'))}
              className="ml-auto text-xs text-accent hover:underline"
            >
              {t('lf.restore')}
            </button>
          )}
        </div>
      )}

      {current && usage && (
        <div data-testid="location-usage" className="mt-3 border-t border-border pt-2 text-xs">
          <p className="font-medium text-text-secondary">
            {usage.count === 0 ? t('lf.notUsed') : t('lf.usedIn', { count: usage.count })}
          </p>
          <ul className="mt-1 space-y-0.5">
            {usage.uses.map((use, index) => (
              <li key={index} data-testid="location-use" className="text-text-secondary">
                {usageText(use, t)}
              </li>
            ))}
          </ul>
        </div>
      )}

      {current && (
        <ConfirmDialog
          open={confirmArchive}
          onOpenChange={setConfirmArchive}
          title={t('lf.archiveTitle', { name: current.name })}
          description={
            usage && usage.count > 0
              ? t('lf.archiveUsed', { count: usage.count, list: usage.uses.map((use) => usageText(use, t)).join('; ') })
              : t('lf.archiveUnused')
          }
          confirmLabel={t('lf.archive')}
          variant="danger"
          onConfirm={() => act(`/locations/${current.id}/archive`, undefined, t('lf.archiveFailed'))}
        />
      )}
    </div>
  )
}

export function usageText(use: LocationUsage['uses'][number], t: TranslateFn): string {
  const where = [use.project_name, use.strip_name].filter(Boolean).join(' · ')
  switch (use.kind) {
    case 'strip':
      return t('lf.u.strip', { where })
    case 'day':
      return `${where}: ${use.date}`
    case 'project':
      return t('lf.u.project', { where })
    case 'hotel_stay':
      return t('lf.u.stay', { where, name: use.party_name ?? t('lf.crewMember'), date: use.date ?? '' })
  }
}

/** Pick an on-site contact from Contacts — search by name, `GET /parties`. */
function ContactPicker({
  value,
  disabled,
  onChange,
}: {
  value: { id: string; name: string } | null
  disabled?: boolean
  onChange: (party: { id: string; name: string } | null) => void
}) {
  const t = useT()
  const [query, setQuery] = React.useState('')
  const [results, setResults] = React.useState<Party[]>([])

  React.useEffect(() => {
    if (!query.trim()) {
      setResults([])
      return
    }
    const handle = setTimeout(() => {
      api
        .get<PartyPage>(`/parties?search=${encodeURIComponent(query.trim())}&limit=8`)
        .then((page) => setResults(page.parties ?? []))
        .catch(() => setResults([]))
    }, 200)
    return () => clearTimeout(handle)
  }, [query])

  if (value) {
    return (
      <div data-testid="location-contact" className="mt-1 flex items-center gap-2">
        <span className="text-sm text-text-primary">{value.name}</span>
        {!disabled && (
          <button type="button" onClick={() => onChange(null)} className="text-2xs text-text-tertiary hover:underline">
            {t('lf.removeContact')}
          </button>
        )}
      </div>
    )
  }
  return (
    <div className="mt-1">
      <Input aria-label={t('lf.findContact')} placeholder={t('lf.pickContact')} value={query} onChange={(e) => setQuery(e.target.value)} disabled={disabled} />
      {results.length > 0 && (
        <ul className="mt-1 rounded-md border border-border bg-bg-primary">
          {results.map((party) => (
            <li key={party.id}>
              <button
                type="button"
                onClick={() => {
                  onChange({ id: party.id, name: party.name })
                  setQuery('')
                }}
                className="w-full px-2 py-1 text-left text-xs hover:bg-bg-hover"
              >
                {party.name}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
