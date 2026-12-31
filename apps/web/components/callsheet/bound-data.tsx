'use client'

import * as React from 'react'
import { Eye, EyeOff, RotateCcw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { fieldClass } from '@/components/design/fields'
import { TimeField } from '@/components/design/sheet-block-settings'
import type { Block } from '@/components/design/layout-ops'
import type { BoundLine } from './callsheet-api'

/**
 * What a selected block SHOWS on this call sheet, from the system, and what a
 * person typed over it (C1). Under the block's layout settings in the editor.
 *
 * Every value here is the server's: the resolver's data, with `overridden`
 * and `bound` per line. A typed value is marked **Edited** with a **Reset**
 * that brings the system's value back; a time can be set to **TBD**; a
 * person, a phone, an email, a guest or a hospital can be hidden — and hidden
 * means the server leaves it out of the sheet entirely.
 */

export interface BoundActions {
  override: (key: string, field: string, value: unknown) => Promise<void>
  reset: (key: string, field: string) => Promise<void>
  hide: (key: string, what: 'row' | 'phone' | 'email', hidden: boolean) => Promise<void>
  /** Overrides stored on the sheet for this block: hidden lines are absent
   *  from the data, so the flags come from here. */
  stored: Record<string, Record<string, unknown>>
}

function Edited({ on, onReset, disabled, what }: { on: boolean; onReset: () => void; disabled: boolean; what: string }) {
  const t = useT()
  if (!on) return null
  return (
    <span className="inline-flex items-center gap-0.5">
      <span className="rounded bg-status-warning/15 px-1 text-[10px] font-medium text-status-warning">{t('cb.edited')}</span>
      {!disabled && (
        <Button size="sm" variant="ghost" className="h-5 px-1 text-[10px]" aria-label={t('cb.resetAria', { what })} onClick={onReset}>
          <RotateCcw className="h-3 w-3" /> {t('cb.reset')}
        </Button>
      )}
    </span>
  )
}

function OverridableText({
  label,
  line,
  field,
  act,
  readOnly,
  className,
}: {
  label: string
  line: BoundLine
  field: string
  act: BoundActions
  readOnly: boolean
  className?: string
}) {
  const value = (line[field] as string | null | undefined) ?? ''
  const [text, setText] = React.useState(value)
  React.useEffect(() => setText(value), [value])
  const commit = () => {
    if (text.trim() !== value) void act.override(line.key, field, text.trim())
  }
  return (
    <span className="inline-flex items-center gap-1">
      <input
        aria-label={label}
        className={cn(fieldClass, 'h-7', className)}
        value={text}
        disabled={readOnly}
        onChange={(e) => setText(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === 'Enter') commit()
        }}
      />
      <Edited on={!!line.overridden?.[field]} disabled={readOnly} what={label} onReset={() => void act.reset(line.key, field)} />
    </span>
  )
}

function OverridableTime({ label, line, field, act, readOnly }: { label: string; line: BoundLine; field: string; act: BoundActions; readOnly: boolean }) {
  return (
    <span className="inline-flex items-center gap-1">
      <TimeField
        label={label}
        value={line[field] as string | null}
        disabled={readOnly}
        onChange={(value) => void act.override(line.key, field, value ?? 'TBD')}
      />
      <Edited on={!!line.overridden?.[field]} disabled={readOnly} what={label} onReset={() => void act.reset(line.key, field)} />
    </span>
  )
}

function HideToggle({ label, hidden, onToggle, readOnly }: { label: string; hidden: boolean; onToggle: () => void; readOnly: boolean }) {
  const t = useT()
  return (
    <Button
      size="sm"
      variant="ghost"
      className={cn('h-6 px-1 text-[11px]', hidden && 'text-status-warning')}
      aria-pressed={hidden}
      aria-label={hidden ? t('cb.showAria', { label }) : t('cb.hideAria', { label })}
      title={readOnly ? t('cb.readOnly') : hidden ? t('cb.showAgain', { label }) : t('cb.hideTitle', { label })}
      disabled={readOnly}
      onClick={onToggle}
    >
      {hidden ? <EyeOff className="h-3 w-3" /> : <Eye className="h-3 w-3" />}
      {hidden ? t('cb.hidden') : t('cb.shown')}
    </Button>
  )
}

const DRAG_PERSON = 'application/x-filmbill-person'

function CrewData({ data, act, readOnly }: { data: any; act: BoundActions; readOnly: boolean }) {
  const t = useT()
  const groups: { name: string; rows: BoundLine[] }[] = data?.groups ?? []
  const hiddenPeople = Object.entries(act.stored).filter(([, flags]) => flags.hidden)
  const [over, setOver] = React.useState<string | null>(null)
  return (
    <div className="space-y-2" data-testid="crew-data">
      {groups.length === 0 && <p className="text-xs text-text-tertiary">{t('cb.nobody')}</p>}
      {groups.map((group) => (
        <div
          key={group.name}
          data-testid="crew-group"
          onDragOver={(e) => {
            if (readOnly) return
            e.preventDefault()
            setOver(group.name)
          }}
          onDragLeave={() => setOver(null)}
          onDrop={(e) => {
            setOver(null)
            const key = e.dataTransfer.getData(DRAG_PERSON)
            if (!readOnly && key) void act.override(key, 'group', group.name)
          }}
          className={cn('space-y-1 rounded border border-border p-1', over === group.name && 'border-accent bg-accent/5')}
        >
          <h5 className="text-xs font-semibold text-text-secondary">{group.name}</h5>
          {group.rows.map((line) => (
            <div
              key={line.key}
              data-testid="crew-person"
              draggable={!readOnly}
              onDragStart={(e) => e.dataTransfer.setData(DRAG_PERSON, line.key)}
              className={cn('space-y-1 rounded bg-bg-secondary p-1 text-xs', !readOnly && 'cursor-grab')}
            >
              <div className="flex flex-wrap items-center gap-1">
                <span className="font-medium text-text-primary">{line.name as string}</span>
                {line.tentative ? <span className="italic text-text-tertiary">{t('cb.tentative')}</span> : null}
                {line.kind === 'manual' ? <span className="text-text-tertiary">{t('cb.typed')}</span> : null}
                <span className="ml-auto">
                  <HideToggle label={t('cb.onSheet', { name: String(line.name) })} hidden={false} readOnly={readOnly} onToggle={() => void act.hide(line.key, 'row', true)} />
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-text-tertiary">{t('cb.call')}</span>
                <OverridableTime label={t('cb.callOf', { name: String(line.name) })} line={line} field="call" act={act} readOnly={readOnly} />
                <span className="text-text-tertiary">{t('cb.wrap')}</span>
                <OverridableTime label={t('cb.wrapOf', { name: String(line.name) })} line={line} field="wrap" act={act} readOnly={readOnly} />
              </div>
              <div className="flex flex-wrap items-center gap-1">
                <OverridableText label={t('cb.positionOf', { name: String(line.name) })} line={line} field="position" act={act} readOnly={readOnly} className="w-28" />
                <OverridableText label={t('cb.groupOf', { name: String(line.name) })} line={line} field="group" act={act} readOnly={readOnly} className="w-24" />
              </div>
              <div className="flex flex-wrap items-center gap-1 text-text-secondary">
                <span>{t('cb.phone', { value: line.phone_hidden ? t('cb.hiddenParen') : (line.phone as string) || '—' })}</span>
                <HideToggle label={t('cb.phoneOf', { name: String(line.name) })} hidden={!!act.stored[line.key]?.hide_phone} readOnly={readOnly} onToggle={() => void act.hide(line.key, 'phone', !act.stored[line.key]?.hide_phone)} />
                <span>{t('cb.email', { value: line.email_hidden ? t('cb.hiddenParen') : (line.email as string) || '—' })}</span>
                <HideToggle label={t('cb.emailOf', { name: String(line.name) })} hidden={!!act.stored[line.key]?.hide_email} readOnly={readOnly} onToggle={() => void act.hide(line.key, 'email', !act.stored[line.key]?.hide_email)} />
              </div>
            </div>
          ))}
        </div>
      ))}
      {!readOnly && groups.length > 1 && <p className="text-[11px] text-text-tertiary">{t('cb.drag')}</p>}
      {hiddenPeople.length > 0 && (
        <div className="space-y-1">
          <h5 className="text-xs font-semibold text-text-secondary">{t('cb.hiddenTable')}</h5>
          {hiddenPeople.map(([key]) => (
            <div key={key} className="flex items-center gap-1 text-xs" data-testid="hidden-person">
              <span className="text-text-tertiary">{t('cb.hiddenPerson')}</span>
              <HideToggle label={t('cb.thisPerson')} hidden readOnly={readOnly} onToggle={() => void act.hide(key, 'row', false)} />
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

function KeyTimesData({ data, act, readOnly }: { data: any; act: BoundActions; readOnly: boolean }) {
  const t = useT()
  const rows: BoundLine[] = (data?.rows ?? []).map((r: any) => ({ ...r, key: r.id }))
  return (
    <div className="space-y-1" data-testid="key-times-data">
      {rows
        .filter((r) => r.source)
        .map((r) => (
          <div key={r.key} className="flex flex-wrap items-center gap-1 text-xs">
            <span className="w-32 truncate text-text-secondary">{r.label as string}</span>
            <OverridableTime label={t('cb.timeOf', { label: String(r.label) })} line={r} field="time" act={act} readOnly={readOnly} />
          </div>
        ))}
      <p className="text-[11px] text-text-tertiary">{t('cb.timesHint')}</p>
    </div>
  )
}

const WEATHER_FIELDS = ['sky', 'temp', 'rain', 'wind', 'sunrise', 'sunset', 'note'] as const

/** One line per forecast day; a typed value replaces the forecast's. */
function WeatherData({ data, act, readOnly }: { data: any; act: BoundActions; readOnly: boolean }) {
  const t = useT()
  const show: string[] = data?.show ?? []
  const shown = (field: string) => (field === 'note' ? true : field === 'sunrise' || field === 'sunset' ? show.includes('sun') : show.includes(field))
  return (
    <div className="space-y-2" data-testid="weather-data">
      {(data?.lines ?? []).map((line: BoundLine & { date: string }) => (
        <div key={line.key} className="space-y-1 rounded bg-bg-secondary p-1 text-xs" data-testid="weather-day">
          <span className="font-medium text-text-primary">{line.date}</span>
          {WEATHER_FIELDS.filter(shown).map((field) => (
            <div key={field} className="flex items-center gap-1">
              <span className="w-24 shrink-0 text-text-tertiary">{t(`cb.wx.${field}` as MessageKey)}</span>
              <OverridableText label={t('cb.wx.of', { what: t(`cb.wx.${field}` as MessageKey), day: line.date })} line={line} field={field} act={act} readOnly={readOnly} className="min-w-0 flex-1" />
            </div>
          ))}
        </div>
      ))}
      <p className="text-[11px] text-text-tertiary">{data?.as_of ? t('cb.wx.asOf', { when: data.as_of }) : t('cb.wx.none')}</p>
    </div>
  )
}

function PlacesData({ data, act, readOnly, what }: { data: any; act: BoundActions; readOnly: boolean; what: 'locations' | 'hotels' }) {
  const t = useT()
  const entries: any[] = data?.entries ?? []
  const hidden = Object.entries(act.stored).filter(([key, flags]) => flags.hidden && !key.includes(':'))
  return (
    <div className="space-y-1" data-testid={`${what}-data`}>
      {entries.map((entry) => (
        <div key={entry.key} className="space-y-1 rounded bg-bg-secondary p-1 text-xs">
          <div className="flex items-center gap-1">
            <OverridableText label={t('cb.nameOf', { name: String(entry.name) })} line={entry} field="name" act={act} readOnly={readOnly} className="flex-1" />
            <HideToggle label={entry.name} hidden={false} readOnly={readOnly} onToggle={() => void act.hide(entry.key, 'row', true)} />
          </div>
          {what === 'locations' && !entry.coordinates && <p className="text-status-warning">{t('cb.noPosition')}</p>}
          {what === 'hotels' &&
            (entry.guests ?? []).map((guest: any) => (
              <div key={guest.key} className="flex items-center gap-1 pl-2">
                <span>
                  {guest.name} · {guest.check_in} – {guest.check_out}
                </span>
                <HideToggle label={guest.name} hidden={false} readOnly={readOnly} onToggle={() => void act.hide(guest.key, 'row', true)} />
              </div>
            ))}
        </div>
      ))}
      {hidden.map(([key]) => (
        <div key={key} className="flex items-center gap-1 text-xs">
          <span className="text-text-tertiary">{what === 'locations' ? t('cb.hiddenLocation') : t('cb.hiddenHotel')}</span>
          <HideToggle label={t('cb.it')} hidden readOnly={readOnly} onToggle={() => void act.hide(key, 'row', false)} />
        </div>
      ))}
    </div>
  )
}

function EmergencyData({ data, act, readOnly }: { data: any; act: BoundActions; readOnly: boolean }) {
  const t = useT()
  const numbers: any[] = data?.numbers ?? []
  const stored = (act.stored.numbers ?? {}) as Record<string, unknown>
  return (
    <div className="space-y-1" data-testid="emergency-data">
      {numbers.map((n) => {
        const line: BoundLine = { key: 'numbers', [n.key]: n.number ?? '', overridden: { [n.key]: n.key in stored } }
        return (
          <div key={n.key} className="flex flex-wrap items-center gap-1 text-xs">
            <span className="w-36 truncate text-text-secondary">{n.label}</span>
            <OverridableText label={t('cb.numberOf', { label: String(n.label) })} line={line} field={n.key} act={act} readOnly={readOnly} className="w-28" />
          </div>
        )
      })}
      {(data?.hospitals ?? []).map((h: any) => (
        <div key={h.key} className="flex items-center gap-1 text-xs">
          <span className="flex-1">
            {h.name} {h.verified ? <span className="text-text-tertiary">({h.verified_text})</span> : <strong className="text-status-error">{t('cb.notVerified')}</strong>}
          </span>
          <HideToggle label={h.name} hidden={false} readOnly={readOnly} onToggle={() => void act.hide(h.key, 'row', true)} />
        </div>
      ))}
      <p className="text-[11px] text-text-tertiary">{t('cb.verifyHint')}</p>
    </div>
  )
}

function HeaderData({ block, edit, crew, readOnly }: { block: Block; edit: (change: (b: Block) => void) => void; crew: { key: string; name: string }[]; readOnly: boolean }) {
  const t = useT()
  const picks: { party_id: string; hidden?: boolean; hide_phone?: boolean }[] = block.settings.crew_contacts ?? []
  const set = (next: typeof picks) => edit((b) => void (b.settings = { ...b.settings, crew_contacts: next }))
  const available = crew.filter((c) => !picks.some((p) => p.party_id === c.key))
  return (
    <div className="space-y-1" data-testid="header-data">
      <h5 className="text-xs font-semibold text-text-secondary">{t('cb.mainContacts')}</h5>
      {picks.map((pick, i) => (
        <div key={pick.party_id} className="flex flex-wrap items-center gap-1 text-xs">
          <span className="flex-1">{crew.find((c) => c.key === pick.party_id)?.name ?? t('cb.gone')}</span>
          <label className="flex items-center gap-0.5">
            <input type="checkbox" checked={!!pick.hide_phone} disabled={readOnly} onChange={(e) => set(picks.map((p, j) => (j === i ? { ...p, hide_phone: e.target.checked } : p)))} />
            {t('cb.hidePhone')}
          </label>
          {!readOnly && (
            <Button size="sm" variant="ghost" className="h-6 px-1 text-[11px]" onClick={() => set(picks.filter((_, j) => j !== i))}>
              {t('cb.remove')}
            </Button>
          )}
        </div>
      ))}
      {!readOnly && (
        <select
          aria-label={t('cb.addContact')}
          className={fieldClass}
          value=""
          disabled={available.length === 0 || picks.length >= 8}
          title={available.length === 0 ? t('cb.allListed') : picks.length >= 8 ? t('cb.maxEight') : undefined}
          onChange={(e) => e.target.value && set([...picks, { party_id: e.target.value, hidden: false, hide_phone: false }])}
        >
          <option value="">{available.length === 0 ? t('cb.everyoneListed') : t('cb.addPerson')}</option>
          {available.map((c) => (
            <option key={c.key} value={c.key}>
              {c.name}
            </option>
          ))}
        </select>
      )}
      <p className="text-[11px] text-text-tertiary">{t('cb.saveKeep')}</p>
    </div>
  )
}

export function BoundData({
  block,
  data,
  act,
  readOnly,
  edit,
  crew,
}: {
  block: Block
  data: any
  act: BoundActions
  readOnly: boolean
  edit: (change: (b: Block) => void) => void
  crew: { key: string; name: string }[]
}) {
  const t = useT()
  let body: React.ReactNode = null
  if (block.type === 'crew_table') body = <CrewData data={data} act={act} readOnly={readOnly} />
  else if (block.type === 'key_times') body = <KeyTimesData data={data} act={act} readOnly={readOnly} />
  else if (block.type === 'weather') body = <WeatherData data={data} act={act} readOnly={readOnly} />
  else if (block.type === 'locations') body = <PlacesData data={data} act={act} readOnly={readOnly} what="locations" />
  else if (block.type === 'hotels') body = <PlacesData data={data} act={act} readOnly={readOnly} what="hotels" />
  else if (block.type === 'emergency') body = <EmergencyData data={data} act={act} readOnly={readOnly} />
  else if (block.type === 'header') body = <HeaderData block={block} edit={edit} crew={crew} readOnly={readOnly} />
  if (!body) return null
  return (
    <section className="space-y-2 border-t border-border pt-3" aria-label={t('cb.title')}>
      <h4 className="text-xs font-semibold text-text-secondary">{t('cb.title')}</h4>
      {!data && <p className="text-xs text-text-tertiary">{t('cb.saveSee')}</p>}
      {body}
    </section>
  )
}
