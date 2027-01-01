'use client'

import * as React from 'react'
import { ArrowDown, ArrowUp, Plus, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { parseTsv, scheduleRowsFromTsv, timeOrNull } from '@/components/callsheet/tsv'
import { Field, NumberInput, fieldClass } from './fields'
import { newId, type Block } from './layout-ops'

/**
 * The settings of the call sheet's own blocks (C1): crew table, key times,
 * schedule, locations, hotels, emergency, table — and a flow container's day.
 *
 * Used twice. The company's layout designer shows everything. A project's
 * call sheet is a form (`components/callsheet/sheet-form.tsx`) and passes
 * `contentOnly`: only what somebody fills in for this production (rows,
 * times, typed people), not how the block looks. The DATA a block is bound to
 * and what a person typed over it are in `components/callsheet/bound-data.tsx`.
 */

export const SHEET_BLOCK_TYPES = ['crew_table', 'key_times', 'schedule', 'locations', 'hotels', 'emergency', 'custom_table', 'weather']

export type DayOption = { value: string; label: string }

const CREW_COLUMN_KEYS = ['name', 'position', 'group', 'call', 'wrap', 'phone', 'email', 'hotel']
const KEY_TIME_KEYS = ['kt_crew_call', 'kt_camera_ready', 'kt_lunch', 'kt_wrap']

/** A time cell: the time, or TBD (a missing time is never a blank, never a guess). */
export function TimeField({
  label,
  value,
  onChange,
  disabled,
}: {
  label: string
  value: string | null | undefined
  onChange: (value: string | null) => void
  disabled?: boolean
}) {
  const t = useT()
  const [text, setText] = React.useState(value ?? '')
  React.useEffect(() => setText(value ?? ''), [value])
  const tbd = !value
  const commit = () => {
    const parsed = timeOrNull(text)
    if (parsed !== (value ?? null)) onChange(parsed)
    else setText(value ?? '')
  }
  return (
    <span className="inline-flex items-center gap-1">
      <input
        aria-label={label}
        className={cn(fieldClass, 'w-16 px-1 text-center')}
        placeholder={t('dz.s.tbd')}
        value={text}
        disabled={disabled}
        onChange={(e) => setText(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === 'Enter') commit()
        }}
      />
      <label className="flex items-center gap-0.5 text-[11px] text-text-secondary">
        <input
          type="checkbox"
          aria-label={t('dz.s.tbdAria', { label })}
          checked={tbd}
          disabled={disabled || tbd}
          onChange={(e) => {
            if (e.target.checked) onChange(null)
          }}
        />
        {t('dz.s.tbd')}
      </label>
    </span>
  )
}

function DayField({
  value,
  onChange,
  days,
  readOnly,
  emptyLabel,
}: {
  value: string | null | undefined
  onChange: (value: string | null) => void
  days?: DayOption[]
  readOnly: boolean
  emptyLabel: string
}) {
  const t = useT()
  if (days && days.length > 0) {
    return (
      <Field label={t('dz.s.day')}>
        <select className={fieldClass} value={value ?? ''} disabled={readOnly} onChange={(e) => onChange(e.target.value || null)}>
          <option value="">{emptyLabel}</option>
          {days.map((d) => (
            <option key={d.value} value={d.value}>
              {d.label}
            </option>
          ))}
          {value && !days.some((d) => d.value === value) && <option value={value}>{t('dz.s.notOnSheet', { value })}</option>}
        </select>
      </Field>
    )
  }
  return (
    <Field label={t('dz.s.day')} hint={t('dz.s.dayHint')}>
      <input type="date" className={fieldClass} value={value ?? ''} disabled={readOnly} onChange={(e) => onChange(e.target.value || null)} />
    </Field>
  )
}

function Check({ label, checked, onChange, disabled }: { label: string; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  return (
    <label className="flex items-center gap-1.5 text-xs text-text-secondary">
      <input type="checkbox" checked={!!checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      {label}
    </label>
  )
}

function RowButtons({ index, count, move, remove, readOnly, what: whatKey }: { index: number; count: number; move: (from: number, to: number) => void; remove: () => void; readOnly: boolean; what: MessageKey }) {
  const t = useT()
  if (readOnly) return null
  const what = t(whatKey)
  return (
    <span className="flex gap-0.5">
      <Button size="sm" variant="ghost" className="h-6 px-1" aria-label={t('dz.s.up', { what })} title={index === 0 ? t('dz.s.firstRow') : t('dz.s.up', { what })} disabled={index === 0} onClick={() => move(index, index - 1)}>
        <ArrowUp className="h-3 w-3" />
      </Button>
      <Button size="sm" variant="ghost" className="h-6 px-1" aria-label={t('dz.s.down', { what })} title={index === count - 1 ? t('dz.s.lastRow') : t('dz.s.down', { what })} disabled={index === count - 1} onClick={() => move(index, index + 1)}>
        <ArrowDown className="h-3 w-3" />
      </Button>
      <Button size="sm" variant="ghost" className="h-6 px-1" aria-label={t('dz.s.removeWhat', { what })} onClick={remove}>
        <Trash2 className="h-3 w-3" />
      </Button>
    </span>
  )
}

function moved<T>(list: T[], from: number, to: number): T[] {
  const out = [...list]
  const [item] = out.splice(from, 1)
  out.splice(to, 0, item)
  return out
}

function PasteBox({ label, hint, onPaste, readOnly }: { label: string; hint: string; onPaste: (text: string) => void; readOnly: boolean }) {
  const t = useT()
  const [text, setText] = React.useState('')
  if (readOnly) return null
  return (
    <details className="rounded border border-border p-1.5 text-xs">
      <summary className="cursor-pointer text-text-secondary">{label}</summary>
      <textarea
        aria-label={label}
        className="mt-1 h-20 w-full rounded border border-border bg-bg-primary p-1 font-mono text-[11px]"
        placeholder={hint}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <Button
        size="sm"
        variant="secondary"
        className="h-7 px-2 text-xs"
        disabled={!text.trim()}
        title={text.trim() ? undefined : t('dz.s.pasteFirst')}
        onClick={() => {
          onPaste(text)
          setText('')
        }}
      >
        {t('dz.s.addPasted')}
      </Button>
      {!text.trim() && <p className="mt-1 text-[11px] text-text-tertiary">{t('dz.s.pasteFirst')}</p>}
    </details>
  )
}

export function SheetBlockSettings({
  block,
  set,
  readOnly,
  styleSelect,
  dayOptions,
  contentOnly,
  hideDay,
}: {
  block: Block
  set: (key: string, value: unknown) => void
  readOnly: boolean
  styleSelect: (key: string, label: string) => React.ReactNode
  dayOptions?: DayOption[]
  /** A call sheet's form: fill-in fields only, nothing about the look. */
  contentOnly?: boolean
  /** The block sits in a day section, which already says which day it is. */
  hideDay?: boolean
}) {
  const t = useT()
  const s = block.settings
  switch (block.type) {
    case 'crew_table':
      return <CrewTableSettings s={s} set={set} readOnly={readOnly} styleSelect={styleSelect} days={dayOptions} contentOnly={contentOnly} hideDay={hideDay} />
    case 'key_times':
      return <KeyTimesSettings s={s} set={set} readOnly={readOnly} days={dayOptions} hideDay={hideDay} />
    case 'schedule':
      return <ScheduleSettings s={s} set={set} readOnly={readOnly} days={dayOptions} hideDay={hideDay} />
    case 'weather':
      if (contentOnly && hideDay) return null
      return (
        <section className="space-y-1.5" aria-label={t('dz.block.weather')}>
          {!hideDay && <DayField value={s.day} onChange={(v) => set('day', v)} days={dayOptions} readOnly={readOnly} emptyLabel={t('dz.s.firstDay')} />}
          {!contentOnly && <p className="text-[11px] text-text-tertiary">{t('dz.s.weatherNote')}</p>}
        </section>
      )
    case 'custom_table':
      return <CustomTableSettings s={s} set={set} readOnly={readOnly} contentOnly={contentOnly} />
    case 'locations':
      if (contentOnly) return null
      return (
        <section className="space-y-1.5" aria-label={t('dz.s.locations')}>
          <Check label={t('dz.s.qr')} checked={s.show_qr} disabled={readOnly} onChange={(v) => set('show_qr', v)} />
          <Check label={t('dz.s.mapLink')} checked={s.show_map_link} disabled={readOnly} onChange={(v) => set('show_map_link', v)} />
          <Check label={t('dz.s.coords')} checked={s.show_coordinates} disabled={readOnly} onChange={(v) => set('show_coordinates', v)} />
          <p className="text-[11px] text-text-tertiary">{t('dz.s.locationsNote')}</p>
        </section>
      )
    case 'hotels':
      if (contentOnly) return null
      return (
        <section className="space-y-1.5" aria-label={t('dz.s.hotels')}>
          <Check label={t('dz.s.guests')} checked={s.show_guests} disabled={readOnly} onChange={(v) => set('show_guests', v)} />
          <Check label={t('dz.s.route')} checked={s.show_route} disabled={readOnly} onChange={(v) => set('show_route', v)} />
        </section>
      )
    case 'emergency':
      if (contentOnly) return null
      return (
        <section className="space-y-1.5" aria-label={t('dz.s.emergency')}>
          <Check label={t('dz.s.hospitals')} checked={s.show_hospitals} disabled={readOnly} onChange={(v) => set('show_hospitals', v)} />
          <p className="text-[11px] text-text-tertiary">{t('dz.s.emergencyNote')}</p>
        </section>
      )
    default:
      return null
  }
}

/** A flow container's day: a call sheet's day section takes its title from it. */
export function ContainerDay({ block, set, readOnly, dayOptions }: { block: Block; set: (key: string, value: unknown) => void; readOnly: boolean; dayOptions?: DayOption[] }) {
  const t = useT()
  return <DayField value={block.settings.day} onChange={(v) => set('day', v)} days={dayOptions} readOnly={readOnly} emptyLabel={t('dz.s.noDay')} />
}

function CrewTableSettings({ s, set, readOnly, styleSelect, days, contentOnly, hideDay }: { s: any; set: (k: string, v: unknown) => void; readOnly: boolean; styleSelect: (k: string, l: string) => React.ReactNode; days?: DayOption[]; contentOnly?: boolean; hideDay?: boolean }) {
  const t = useT()
  const columnName = (key: string) => (CREW_COLUMN_KEYS.includes(key) ? t(`dz.s.col.${key}` as MessageKey) : key)
  const columns: { key: string; title: string; visible: boolean; hide: boolean }[] = s.columns ?? []
  const setColumn = (i: number, change: Record<string, unknown>) => set('columns', columns.map((c, j) => (j === i ? { ...c, ...change } : c)))
  const manual: any[] = s.manual_rows ?? []
  const setManual = (i: number, change: Record<string, unknown>) => set('manual_rows', manual.map((r, j) => (j === i ? { ...r, ...change } : r)))
  return (
    <section className="space-y-2" aria-label={t('dz.s.crewTable')}>
      {!contentOnly && (
        <Field label={t('dz.s.people')}>
          <select className={fieldClass} value={s.bind} disabled={readOnly} onChange={(e) => set('bind', e.target.value)}>
            <option value="day">{t('dz.s.oneDay')}</option>
            <option value="all">{t('dz.s.allDays')}</option>
          </select>
        </Field>
      )}
      {s.bind === 'day' && !hideDay && <DayField value={s.day} onChange={(v) => set('day', v)} days={days} readOnly={readOnly} emptyLabel={t('dz.s.allDays')} />}
      {!contentOnly && (
      <div className="space-y-1">
        <h4 className="text-xs font-semibold text-text-secondary">{t('dz.b.columns')}</h4>
        {columns.map((c, i) => (
          <div key={c.key} className="flex items-center gap-1.5 text-xs">
            <input type="checkbox" aria-label={t('dz.s.showCol', { label: columnName(c.key) })} checked={c.visible} disabled={readOnly} onChange={(e) => setColumn(i, { visible: e.target.checked })} />
            <input
              aria-label={t('dz.s.colTitle', { label: columnName(c.key) })}
              className={cn(fieldClass, 'h-7 flex-1')}
              placeholder={columnName(c.key)}
              value={c.title ?? ''}
              disabled={readOnly}
              onChange={(e) => setColumn(i, { title: e.target.value })}
            />
            {(c.key === 'phone' || c.key === 'email') && (
              <label className="flex items-center gap-0.5 text-[11px] text-text-secondary" title={t('dz.s.hideAllTitle')}>
                <input type="checkbox" checked={!!c.hide} disabled={readOnly} onChange={(e) => setColumn(i, { hide: e.target.checked })} />
                {t('dz.s.hideAll')}
              </label>
            )}
          </div>
        ))}
        <p className="text-[11px] text-text-tertiary">{t('dz.s.emptyTitle')}</p>
      </div>
      )}
      {!contentOnly && <Check label={t('dz.s.groupHeadings')} checked={s.group_headings} disabled={readOnly} onChange={(v) => set('group_headings', v)} />}
      <Field label={t('dz.b.hiddenText')}>
        <input className={fieldClass} placeholder={t('dz.s.viaOffice')} value={s.hidden_text ?? ''} disabled={readOnly} onChange={(e) => set('hidden_text', e.target.value)} />
      </Field>
      <div className="space-y-1">
        <h4 className="text-xs font-semibold text-text-secondary">{t('dz.s.typedRows')}</h4>
        {manual.map((r, i) => (
          <div key={r.id} className="grid grid-cols-2 gap-1 rounded border border-border p-1.5">
            <input aria-label={t('dz.s.typedName', { n: i + 1 })} placeholder={t('dz.b.phName')} className={fieldClass} value={r.name ?? ''} disabled={readOnly} onChange={(e) => setManual(i, { name: e.target.value })} />
            <input aria-label={t('dz.s.typedPosition', { n: i + 1 })} placeholder={t('dz.s.col.position')} className={fieldClass} value={r.position ?? ''} disabled={readOnly} onChange={(e) => setManual(i, { position: e.target.value })} />
            <input aria-label={t('dz.s.typedGroup', { n: i + 1 })} placeholder={t('dz.s.phGroup')} className={fieldClass} value={r.group ?? ''} disabled={readOnly} onChange={(e) => setManual(i, { group: e.target.value })} />
            <input aria-label={t('dz.s.typedPhone', { n: i + 1 })} placeholder={t('dz.b.phPhone')} className={fieldClass} value={r.phone ?? ''} disabled={readOnly} onChange={(e) => setManual(i, { phone: e.target.value })} />
            <TimeField label={t('dz.s.typedCall', { n: i + 1 })} value={r.call} disabled={readOnly} onChange={(v) => setManual(i, { call: v })} />
            <TimeField label={t('dz.s.typedWrap', { n: i + 1 })} value={r.wrap} disabled={readOnly} onChange={(v) => setManual(i, { wrap: v })} />
            <div className="col-span-2 flex justify-end">
              <RowButtons index={i} count={manual.length} what="dz.s.what.typedRow" readOnly={readOnly} move={(a, b) => set('manual_rows', moved(manual, a, b))} remove={() => set('manual_rows', manual.filter((_, j) => j !== i))} />
            </div>
          </div>
        ))}
        {!readOnly && (
          <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => set('manual_rows', [...manual, { id: newId('m'), name: '', position: '', group: '', call: null, wrap: null }])}>
            <Plus className="h-3 w-3" /> {t('dz.s.addTyped')}
          </Button>
        )}
      </div>
      {!contentOnly && styleSelect('body_style', t('dz.b.textStyle'))}
      {!contentOnly && styleSelect('head_style', t('dz.b.headStyle'))}
    </section>
  )
}

function KeyTimesSettings({ s, set, readOnly, days, hideDay }: { s: any; set: (k: string, v: unknown) => void; readOnly: boolean; days?: DayOption[]; hideDay?: boolean }) {
  const t = useT()
  const rows: any[] = s.rows ?? []
  const setRow = (i: number, change: Record<string, unknown>) => set('rows', rows.map((r, j) => (j === i ? { ...r, ...change } : r)))
  return (
    <section className="space-y-2" aria-label={t('dz.s.keyTimes')}>
      {!hideDay && <DayField value={s.day} onChange={(v) => set('day', v)} days={days} readOnly={readOnly} emptyLabel={t('dz.s.firstDay')} />}
      {rows.map((r, i) => (
        <div key={r.id} className="space-y-1 rounded border border-border p-1.5">
          <input
            aria-label={t('dz.s.timeLabel', { n: i + 1 })}
            className={fieldClass}
            placeholder={KEY_TIME_KEYS.includes(r.label_key) ? t(`dz.s.kt.${r.label_key}` as MessageKey) : t('dz.s.phLabel')}
            value={r.label ?? ''}
            disabled={readOnly}
            onChange={(e) => setRow(i, { label: e.target.value })}
          />
          <div className="flex flex-wrap items-center gap-1.5">
            <select aria-label={t('dz.s.timeFrom', { n: i + 1 })} className={cn(fieldClass, 'w-36')} value={r.source ?? ''} disabled={readOnly} onChange={(e) => setRow(i, { source: e.target.value || null })}>
              <option value="">{t('dz.s.typedHere')}</option>
              <option value="call">{t('dz.s.dayCall')}</option>
              <option value="wrap">{t('dz.s.dayWrap')}</option>
            </select>
            {r.source ? (
              <span className="text-[11px] text-text-tertiary">{t('dz.s.fromDay')}</span>
            ) : (
              <TimeField label={t('dz.s.timeN', { n: i + 1 })} value={r.time} disabled={readOnly} onChange={(v) => setRow(i, { time: v })} />
            )}
            <RowButtons index={i} count={rows.length} what="dz.s.what.time" readOnly={readOnly} move={(a, b) => set('rows', moved(rows, a, b))} remove={() => set('rows', rows.filter((_, j) => j !== i))} />
          </div>
        </div>
      ))}
      {!readOnly && (
        <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => set('rows', [...rows, { id: newId('k'), label: '', label_key: null, source: null, time: null }])}>
          <Plus className="h-3 w-3" /> {t('dz.s.addTime')}
        </Button>
      )}
      <p className="text-[11px] text-text-tertiary">{t('dz.s.ktNote')}</p>
    </section>
  )
}

function ScheduleSettings({ s, set, readOnly, days, hideDay }: { s: any; set: (k: string, v: unknown) => void; readOnly: boolean; days?: DayOption[]; hideDay?: boolean }) {
  const t = useT()
  const rows: any[] = s.rows ?? []
  const setRow = (i: number, change: Record<string, unknown>) => set('rows', rows.map((r, j) => (j === i ? { ...r, ...change } : r)))
  return (
    <section className="space-y-2" aria-label={t('dz.s.schedule')}>
      {!hideDay && <DayField value={s.day} onChange={(v) => set('day', v)} days={days} readOnly={readOnly} emptyLabel={t('dz.s.firstDay')} />}
      {rows.map((r, i) => (
        <div key={r.id} className="space-y-1 rounded border border-border p-1.5" data-testid="schedule-row">
          <div className="flex items-center gap-1.5">
            <TimeField label={t('dz.s.rowTime', { n: i + 1 })} value={r.time} disabled={readOnly} onChange={(v) => setRow(i, { time: v })} />
            <RowButtons index={i} count={rows.length} what="dz.s.what.scheduleRow" readOnly={readOnly} move={(a, b) => set('rows', moved(rows, a, b))} remove={() => set('rows', rows.filter((_, j) => j !== i))} />
          </div>
          <input aria-label={t('dz.s.rowActivity', { n: i + 1 })} placeholder={t('dz.s.phActivity')} className={fieldClass} value={r.activity ?? ''} disabled={readOnly} onChange={(e) => setRow(i, { activity: e.target.value })} />
          <div className="grid grid-cols-2 gap-1">
            <input aria-label={t('dz.s.rowPlace', { n: i + 1 })} placeholder={t('dz.s.phPlace')} className={fieldClass} value={r.place ?? ''} disabled={readOnly} onChange={(e) => setRow(i, { place: e.target.value })} />
            <input aria-label={t('dz.s.rowPeople', { n: i + 1 })} placeholder={t('dz.s.phPeople')} className={fieldClass} value={r.notes ?? ''} disabled={readOnly} onChange={(e) => setRow(i, { notes: e.target.value })} />
          </div>
        </div>
      ))}
      {!readOnly && (
        <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => set('rows', [...rows, { id: newId('s'), time: null, activity: '', place: '', notes: '' }])}>
          <Plus className="h-3 w-3" /> {t('dz.s.addRow')}
        </Button>
      )}
      <PasteBox
        label={t('dz.s.paste')}
        hint={'08:00\tSetup\tStudio Wien\tCamera team'}
        readOnly={readOnly}
        onPaste={(text) => set('rows', [...rows, ...scheduleRowsFromTsv(text, newId)])}
      />
    </section>
  )
}

function CustomTableSettings({ s, set, readOnly, contentOnly }: { s: any; set: (k: string, v: unknown) => void; readOnly: boolean; contentOnly?: boolean }) {
  const t = useT()
  const columns: any[] = s.columns ?? []
  const rows: any[] = s.rows ?? []
  const setColumn = (i: number, change: Record<string, unknown>) => set('columns', columns.map((c, j) => (j === i ? { ...c, ...change } : c)))
  const setCell = (i: number, column: string, value: string) =>
    set('rows', rows.map((r, j) => (j === i ? { ...r, cells: { ...(r.cells ?? {}), [column]: value } } : r)))
  const paste = (text: string) => {
    const lines = parseTsv(text)
    const wide = Math.max(columns.length, ...lines.map((l) => l.length))
    const cols = [...columns]
    while (cols.length < Math.min(wide, 12)) cols.push({ id: newId('c'), title: t('dz.s.colN', { n: cols.length + 1 }), width: { unit: 'fill', value: null } })
    set('columns', cols)
    set('rows', [...rows, ...lines.map((cells) => ({ id: newId('r'), cells: Object.fromEntries(cols.map((c, k) => [c.id, cells[k] ?? ''])) }))])
  }
  return (
    <section className="space-y-2" aria-label={t('dz.s.table')}>
      <h4 className="text-xs font-semibold text-text-secondary">{t('dz.b.columns')}</h4>
      {columns.map((c, i) => (
        <div key={c.id} className="flex flex-wrap items-center gap-1">
          <input aria-label={t('dz.s.colNTitle', { n: i + 1 })} className={cn(fieldClass, 'h-7', contentOnly ? 'min-w-40 flex-1' : 'w-28')} value={c.title ?? ''} disabled={readOnly} onChange={(e) => setColumn(i, { title: e.target.value })} />
          {!contentOnly && <select aria-label={t('dz.s.colNUnit', { n: i + 1 })} className={cn(fieldClass, 'h-7 w-20')} value={c.width?.unit ?? 'fill'} disabled={readOnly} onChange={(e) => setColumn(i, { width: { unit: e.target.value, value: e.target.value === 'fill' ? null : c.width?.value ?? 3 } })}>
            <option value="fill">{t('dz.s.unitFill')}</option>
            <option value="cols">{t('dz.s.unitCols')}</option>
            <option value="mm">mm</option>
            <option value="percent">%</option>
          </select>}
          {!contentOnly && c.width?.unit !== 'fill' && (
            <NumberInput label={t('dz.s.colNWidth', { n: i + 1 })} value={c.width?.value ?? 3} min={1} max={500} disabled={readOnly} className="w-16" onChange={(v) => setColumn(i, { width: { unit: c.width.unit, value: v } })} />
          )}
          <RowButtons index={i} count={columns.length} what="dz.s.what.column" readOnly={readOnly} move={(a, b) => set('columns', moved(columns, a, b))} remove={() => set('columns', columns.filter((_, j) => j !== i))} />
        </div>
      ))}
      {!readOnly && columns.length < 12 && (
        <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => set('columns', [...columns, { id: newId('c'), title: t('dz.s.colN', { n: columns.length + 1 }), width: { unit: 'fill', value: null } }])}>
          <Plus className="h-3 w-3" /> {t('dz.s.addColumn')}
        </Button>
      )}
      <h4 className="text-xs font-semibold text-text-secondary">{t('dz.s.rows')}</h4>
      {rows.map((r, i) => (
        <div key={r.id} className="flex flex-wrap items-center gap-1" data-testid="table-row">
          {columns.map((c) => (
            <input key={c.id} aria-label={t('dz.s.cell', { n: i + 1, title: c.title })} className={cn(fieldClass, 'h-7', contentOnly ? 'min-w-32 flex-1' : 'w-24')} value={r.cells?.[c.id] ?? ''} disabled={readOnly} onChange={(e) => setCell(i, c.id, e.target.value)} />
          ))}
          <RowButtons index={i} count={rows.length} what="dz.s.what.row" readOnly={readOnly} move={(a, b) => set('rows', moved(rows, a, b))} remove={() => set('rows', rows.filter((_, j) => j !== i))} />
        </div>
      ))}
      {!readOnly && (
        <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => set('rows', [...rows, { id: newId('r'), cells: {} }])}>
          <Plus className="h-3 w-3" /> {t('dz.s.addRow')}
        </Button>
      )}
      <PasteBox label={t('dz.s.paste')} hint={'OS 123\t07:15\tVIE → MUC\tAnna, Ben'} readOnly={readOnly} onPaste={paste} />
      <p className="text-[11px] text-text-tertiary">{t('dz.s.cellNote')}</p>
    </section>
  )
}
