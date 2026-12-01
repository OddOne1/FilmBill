'use client'

import * as React from 'react'
import { ArrowDown, ArrowUp, Plus, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { parseTsv, scheduleRowsFromTsv, timeOrNull } from '@/components/callsheet/tsv'
import { Field, NumberInput, fieldClass } from './fields'
import { newId, type Block } from './layout-ops'

/**
 * The settings of the call sheet's own blocks (C1): crew table, key times,
 * schedule, locations, hotels, emergency, table — and a flow container's day.
 *
 * Layout settings only: what the block shows and how. The DATA a block is
 * bound to (the people, the times the system knows, the places) and what a
 * person typed over it are the call sheet's, edited under these settings in
 * the call sheet editor (`components/callsheet/bound-data.tsx`).
 */

export const SHEET_BLOCK_TYPES = ['crew_table', 'key_times', 'schedule', 'locations', 'hotels', 'emergency', 'custom_table']

export type DayOption = { value: string; label: string }

const CREW_COLUMN_LABELS: Record<string, string> = {
  name: 'Name',
  position: 'Position',
  group: 'Department',
  call: 'Call',
  wrap: 'Wrap',
  phone: 'Phone',
  email: 'Email',
  hotel: 'Hotel',
}

const KEY_TIME_LABELS: Record<string, string> = {
  kt_crew_call: 'General crew call',
  kt_camera_ready: 'Camera ready',
  kt_lunch: 'Lunch',
  kt_wrap: 'Wrap',
}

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
        placeholder="TBD"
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
          aria-label={`${label}: TBD`}
          checked={tbd}
          disabled={disabled || tbd}
          onChange={(e) => {
            if (e.target.checked) onChange(null)
          }}
        />
        TBD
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
  if (days && days.length > 0) {
    return (
      <Field label="Day">
        <select className={fieldClass} value={value ?? ''} disabled={readOnly} onChange={(e) => onChange(e.target.value || null)}>
          <option value="">{emptyLabel}</option>
          {days.map((d) => (
            <option key={d.value} value={d.value}>
              {d.label}
            </option>
          ))}
          {value && !days.some((d) => d.value === value) && <option value={value}>{value} (not on this sheet)</option>}
        </select>
      </Field>
    )
  }
  return (
    <Field label="Day" hint="Set when the layout is used for a call sheet; empty means the sheet's first day.">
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

function RowButtons({ index, count, move, remove, readOnly, what }: { index: number; count: number; move: (from: number, to: number) => void; remove: () => void; readOnly: boolean; what: string }) {
  if (readOnly) return null
  return (
    <span className="flex gap-0.5">
      <Button size="sm" variant="ghost" className="h-6 px-1" aria-label={`Move ${what} up`} title={index === 0 ? 'This is the first row.' : `Move ${what} up`} disabled={index === 0} onClick={() => move(index, index - 1)}>
        <ArrowUp className="h-3 w-3" />
      </Button>
      <Button size="sm" variant="ghost" className="h-6 px-1" aria-label={`Move ${what} down`} title={index === count - 1 ? 'This is the last row.' : `Move ${what} down`} disabled={index === count - 1} onClick={() => move(index, index + 1)}>
        <ArrowDown className="h-3 w-3" />
      </Button>
      <Button size="sm" variant="ghost" className="h-6 px-1" aria-label={`Remove ${what}`} onClick={remove}>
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
        title={text.trim() ? undefined : 'Paste rows copied from a spreadsheet first.'}
        onClick={() => {
          onPaste(text)
          setText('')
        }}
      >
        Add the pasted rows
      </Button>
      {!text.trim() && <p className="mt-1 text-[11px] text-text-tertiary">Paste rows copied from a spreadsheet first.</p>}
    </details>
  )
}

export function SheetBlockSettings({
  block,
  set,
  readOnly,
  styleSelect,
  dayOptions,
}: {
  block: Block
  set: (key: string, value: unknown) => void
  readOnly: boolean
  styleSelect: (key: string, label: string) => React.ReactNode
  dayOptions?: DayOption[]
}) {
  const s = block.settings
  switch (block.type) {
    case 'crew_table':
      return <CrewTableSettings s={s} set={set} readOnly={readOnly} styleSelect={styleSelect} days={dayOptions} />
    case 'key_times':
      return <KeyTimesSettings s={s} set={set} readOnly={readOnly} days={dayOptions} />
    case 'schedule':
      return <ScheduleSettings s={s} set={set} readOnly={readOnly} days={dayOptions} />
    case 'custom_table':
      return <CustomTableSettings s={s} set={set} readOnly={readOnly} />
    case 'locations':
      return (
        <section className="space-y-1.5" aria-label="Locations">
          <Check label="QR code to the map" checked={s.show_qr} disabled={readOnly} onChange={(v) => set('show_qr', v)} />
          <Check label="Printed map link" checked={s.show_map_link} disabled={readOnly} onChange={(v) => set('show_map_link', v)} />
          <Check label="Coordinates" checked={s.show_coordinates} disabled={readOnly} onChange={(v) => set('show_coordinates', v)} />
          <p className="text-[11px] text-text-tertiary">Every shooting location of the sheet’s days, from the strip and its days.</p>
        </section>
      )
    case 'hotels':
      return (
        <section className="space-y-1.5" aria-label="Hotels">
          <Check label="Guests with check-in and check-out" checked={s.show_guests} disabled={readOnly} onChange={(v) => set('show_guests', v)} />
          <Check label="Route from the hotel to the set" checked={s.show_route} disabled={readOnly} onChange={(v) => set('show_route', v)} />
        </section>
      )
    case 'emergency':
      return (
        <section className="space-y-1.5" aria-label="Emergency">
          <Check label="The project's hospitals" checked={s.show_hospitals} disabled={readOnly} onChange={(v) => set('show_hospitals', v)} />
          <p className="text-[11px] text-text-tertiary">
            Numbers start from the first shooting location’s country (Austria, Germany, Switzerland and the EU’s 112 only). Check them, and type over
            them on the call sheet.
          </p>
        </section>
      )
    default:
      return null
  }
}

/** A flow container's day: a call sheet's day section takes its title from it. */
export function ContainerDay({ block, set, readOnly, dayOptions }: { block: Block; set: (key: string, value: unknown) => void; readOnly: boolean; dayOptions?: DayOption[] }) {
  return <DayField value={block.settings.day} onChange={(v) => set('day', v)} days={dayOptions} readOnly={readOnly} emptyLabel="No day (no date title)" />
}

function CrewTableSettings({ s, set, readOnly, styleSelect, days }: { s: any; set: (k: string, v: unknown) => void; readOnly: boolean; styleSelect: (k: string, l: string) => React.ReactNode; days?: DayOption[] }) {
  const columns: { key: string; title: string; visible: boolean; hide: boolean }[] = s.columns ?? []
  const setColumn = (i: number, change: Record<string, unknown>) => set('columns', columns.map((c, j) => (j === i ? { ...c, ...change } : c)))
  const manual: any[] = s.manual_rows ?? []
  const setManual = (i: number, change: Record<string, unknown>) => set('manual_rows', manual.map((r, j) => (j === i ? { ...r, ...change } : r)))
  return (
    <section className="space-y-2" aria-label="Crew table">
      <Field label="People">
        <select className={fieldClass} value={s.bind} disabled={readOnly} onChange={(e) => set('bind', e.target.value)}>
          <option value="day">One day</option>
          <option value="all">All days of the sheet</option>
        </select>
      </Field>
      {s.bind === 'day' && <DayField value={s.day} onChange={(v) => set('day', v)} days={days} readOnly={readOnly} emptyLabel="All days of the sheet" />}
      <div className="space-y-1">
        <h4 className="text-xs font-semibold text-text-secondary">Columns</h4>
        {columns.map((c, i) => (
          <div key={c.key} className="flex items-center gap-1.5 text-xs">
            <input type="checkbox" aria-label={`Show the ${CREW_COLUMN_LABELS[c.key]} column`} checked={c.visible} disabled={readOnly} onChange={(e) => setColumn(i, { visible: e.target.checked })} />
            <input
              aria-label={`${CREW_COLUMN_LABELS[c.key]} column title`}
              className={cn(fieldClass, 'h-7 flex-1')}
              placeholder={CREW_COLUMN_LABELS[c.key]}
              value={c.title ?? ''}
              disabled={readOnly}
              onChange={(e) => setColumn(i, { title: e.target.value })}
            />
            {(c.key === 'phone' || c.key === 'email') && (
              <label className="flex items-center gap-0.5 text-[11px] text-text-secondary" title="Prints the hidden text instead; the values are left out of the sheet entirely.">
                <input type="checkbox" checked={!!c.hide} disabled={readOnly} onChange={(e) => setColumn(i, { hide: e.target.checked })} />
                Hide all
              </label>
            )}
          </div>
        ))}
        <p className="text-[11px] text-text-tertiary">An empty title prints the column’s name in the sheet’s language.</p>
      </div>
      <Check label="Group headings (by the role's category)" checked={s.group_headings} disabled={readOnly} onChange={(v) => set('group_headings', v)} />
      <Field label="Text for hidden details">
        <input className={fieldClass} placeholder="Via production office" value={s.hidden_text ?? ''} disabled={readOnly} onChange={(e) => set('hidden_text', e.target.value)} />
      </Field>
      <div className="space-y-1">
        <h4 className="text-xs font-semibold text-text-secondary">Typed rows</h4>
        {manual.map((r, i) => (
          <div key={r.id} className="grid grid-cols-2 gap-1 rounded border border-border p-1.5">
            <input aria-label={`Typed row ${i + 1} name`} placeholder="Name" className={fieldClass} value={r.name ?? ''} disabled={readOnly} onChange={(e) => setManual(i, { name: e.target.value })} />
            <input aria-label={`Typed row ${i + 1} position`} placeholder="Position" className={fieldClass} value={r.position ?? ''} disabled={readOnly} onChange={(e) => setManual(i, { position: e.target.value })} />
            <input aria-label={`Typed row ${i + 1} group`} placeholder="Group" className={fieldClass} value={r.group ?? ''} disabled={readOnly} onChange={(e) => setManual(i, { group: e.target.value })} />
            <input aria-label={`Typed row ${i + 1} phone`} placeholder="Phone" className={fieldClass} value={r.phone ?? ''} disabled={readOnly} onChange={(e) => setManual(i, { phone: e.target.value })} />
            <TimeField label={`Typed row ${i + 1} call`} value={r.call} disabled={readOnly} onChange={(v) => setManual(i, { call: v })} />
            <TimeField label={`Typed row ${i + 1} wrap`} value={r.wrap} disabled={readOnly} onChange={(v) => setManual(i, { wrap: v })} />
            <div className="col-span-2 flex justify-end">
              <RowButtons index={i} count={manual.length} what="typed row" readOnly={readOnly} move={(a, b) => set('manual_rows', moved(manual, a, b))} remove={() => set('manual_rows', manual.filter((_, j) => j !== i))} />
            </div>
          </div>
        ))}
        {!readOnly && (
          <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => set('manual_rows', [...manual, { id: newId('m'), name: '', position: '', group: '', call: null, wrap: null }])}>
            <Plus className="h-3 w-3" /> Add a typed row
          </Button>
        )}
      </div>
      {styleSelect('body_style', 'Text style')}
      {styleSelect('head_style', 'Header row style')}
    </section>
  )
}

function KeyTimesSettings({ s, set, readOnly, days }: { s: any; set: (k: string, v: unknown) => void; readOnly: boolean; days?: DayOption[] }) {
  const rows: any[] = s.rows ?? []
  const setRow = (i: number, change: Record<string, unknown>) => set('rows', rows.map((r, j) => (j === i ? { ...r, ...change } : r)))
  return (
    <section className="space-y-2" aria-label="Key times">
      <DayField value={s.day} onChange={(v) => set('day', v)} days={days} readOnly={readOnly} emptyLabel="The sheet's first day" />
      {rows.map((r, i) => (
        <div key={r.id} className="space-y-1 rounded border border-border p-1.5">
          <input
            aria-label={`Time ${i + 1} label`}
            className={fieldClass}
            placeholder={KEY_TIME_LABELS[r.label_key] ?? 'Label'}
            value={r.label ?? ''}
            disabled={readOnly}
            onChange={(e) => setRow(i, { label: e.target.value })}
          />
          <div className="flex flex-wrap items-center gap-1.5">
            <select aria-label={`Time ${i + 1} comes from`} className={cn(fieldClass, 'w-36')} value={r.source ?? ''} disabled={readOnly} onChange={(e) => setRow(i, { source: e.target.value || null })}>
              <option value="">Typed here</option>
              <option value="call">The day’s call</option>
              <option value="wrap">The day’s wrap</option>
            </select>
            {r.source ? (
              <span className="text-[11px] text-text-tertiary">From the day; type over it on the call sheet.</span>
            ) : (
              <TimeField label={`Time ${i + 1}`} value={r.time} disabled={readOnly} onChange={(v) => setRow(i, { time: v })} />
            )}
            <RowButtons index={i} count={rows.length} what="time" readOnly={readOnly} move={(a, b) => set('rows', moved(rows, a, b))} remove={() => set('rows', rows.filter((_, j) => j !== i))} />
          </div>
        </div>
      ))}
      {!readOnly && (
        <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => set('rows', [...rows, { id: newId('k'), label: '', label_key: null, source: null, time: null }])}>
          <Plus className="h-3 w-3" /> Add a time
        </Button>
      )}
      <p className="text-[11px] text-text-tertiary">Sunrise, sunset or weather can be added as typed rows for now.</p>
    </section>
  )
}

function ScheduleSettings({ s, set, readOnly, days }: { s: any; set: (k: string, v: unknown) => void; readOnly: boolean; days?: DayOption[] }) {
  const rows: any[] = s.rows ?? []
  const setRow = (i: number, change: Record<string, unknown>) => set('rows', rows.map((r, j) => (j === i ? { ...r, ...change } : r)))
  return (
    <section className="space-y-2" aria-label="Schedule">
      <DayField value={s.day} onChange={(v) => set('day', v)} days={days} readOnly={readOnly} emptyLabel="The sheet's first day" />
      {rows.map((r, i) => (
        <div key={r.id} className="space-y-1 rounded border border-border p-1.5" data-testid="schedule-row">
          <div className="flex items-center gap-1.5">
            <TimeField label={`Schedule row ${i + 1} time`} value={r.time} disabled={readOnly} onChange={(v) => setRow(i, { time: v })} />
            <RowButtons index={i} count={rows.length} what="schedule row" readOnly={readOnly} move={(a, b) => set('rows', moved(rows, a, b))} remove={() => set('rows', rows.filter((_, j) => j !== i))} />
          </div>
          <input aria-label={`Schedule row ${i + 1} activity`} placeholder="Activity" className={fieldClass} value={r.activity ?? ''} disabled={readOnly} onChange={(e) => setRow(i, { activity: e.target.value })} />
          <div className="grid grid-cols-2 gap-1">
            <input aria-label={`Schedule row ${i + 1} place`} placeholder="Place" className={fieldClass} value={r.place ?? ''} disabled={readOnly} onChange={(e) => setRow(i, { place: e.target.value })} />
            <input aria-label={`Schedule row ${i + 1} people`} placeholder="People / notes" className={fieldClass} value={r.notes ?? ''} disabled={readOnly} onChange={(e) => setRow(i, { notes: e.target.value })} />
          </div>
        </div>
      ))}
      {!readOnly && (
        <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => set('rows', [...rows, { id: newId('s'), time: null, activity: '', place: '', notes: '' }])}>
          <Plus className="h-3 w-3" /> Add a row
        </Button>
      )}
      <PasteBox
        label="Paste from a spreadsheet"
        hint={'08:00\tSetup\tStudio Wien\tCamera team'}
        readOnly={readOnly}
        onPaste={(text) => set('rows', [...rows, ...scheduleRowsFromTsv(text, newId)])}
      />
    </section>
  )
}

function CustomTableSettings({ s, set, readOnly }: { s: any; set: (k: string, v: unknown) => void; readOnly: boolean }) {
  const columns: any[] = s.columns ?? []
  const rows: any[] = s.rows ?? []
  const setColumn = (i: number, change: Record<string, unknown>) => set('columns', columns.map((c, j) => (j === i ? { ...c, ...change } : c)))
  const setCell = (i: number, column: string, value: string) =>
    set('rows', rows.map((r, j) => (j === i ? { ...r, cells: { ...(r.cells ?? {}), [column]: value } } : r)))
  const paste = (text: string) => {
    const lines = parseTsv(text)
    const wide = Math.max(columns.length, ...lines.map((l) => l.length))
    const cols = [...columns]
    while (cols.length < Math.min(wide, 12)) cols.push({ id: newId('c'), title: `Column ${cols.length + 1}`, width: { unit: 'fill', value: null } })
    set('columns', cols)
    set('rows', [...rows, ...lines.map((cells) => ({ id: newId('r'), cells: Object.fromEntries(cols.map((c, k) => [c.id, cells[k] ?? ''])) }))])
  }
  return (
    <section className="space-y-2" aria-label="Table">
      <h4 className="text-xs font-semibold text-text-secondary">Columns</h4>
      {columns.map((c, i) => (
        <div key={c.id} className="flex flex-wrap items-center gap-1">
          <input aria-label={`Column ${i + 1} title`} className={cn(fieldClass, 'h-7 w-28')} value={c.title ?? ''} disabled={readOnly} onChange={(e) => setColumn(i, { title: e.target.value })} />
          <select aria-label={`Column ${i + 1} width unit`} className={cn(fieldClass, 'h-7 w-20')} value={c.width?.unit ?? 'fill'} disabled={readOnly} onChange={(e) => setColumn(i, { width: { unit: e.target.value, value: e.target.value === 'fill' ? null : c.width?.value ?? 3 } })}>
            <option value="fill">fill</option>
            <option value="cols">cols</option>
            <option value="mm">mm</option>
            <option value="percent">%</option>
          </select>
          {c.width?.unit !== 'fill' && (
            <NumberInput label={`Column ${i + 1} width`} value={c.width?.value ?? 3} min={1} max={500} disabled={readOnly} className="w-16" onChange={(v) => setColumn(i, { width: { unit: c.width.unit, value: v } })} />
          )}
          <RowButtons index={i} count={columns.length} what="column" readOnly={readOnly} move={(a, b) => set('columns', moved(columns, a, b))} remove={() => set('columns', columns.filter((_, j) => j !== i))} />
        </div>
      ))}
      {!readOnly && columns.length < 12 && (
        <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => set('columns', [...columns, { id: newId('c'), title: `Column ${columns.length + 1}`, width: { unit: 'fill', value: null } }])}>
          <Plus className="h-3 w-3" /> Add a column
        </Button>
      )}
      <h4 className="text-xs font-semibold text-text-secondary">Rows</h4>
      {rows.map((r, i) => (
        <div key={r.id} className="flex flex-wrap items-center gap-1" data-testid="table-row">
          {columns.map((c) => (
            <input key={c.id} aria-label={`Row ${i + 1} ${c.title}`} className={cn(fieldClass, 'h-7 w-24')} value={r.cells?.[c.id] ?? ''} disabled={readOnly} onChange={(e) => setCell(i, c.id, e.target.value)} />
          ))}
          <RowButtons index={i} count={rows.length} what="row" readOnly={readOnly} move={(a, b) => set('rows', moved(rows, a, b))} remove={() => set('rows', rows.filter((_, j) => j !== i))} />
        </div>
      ))}
      {!readOnly && (
        <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => set('rows', [...rows, { id: newId('r'), cells: {} }])}>
          <Plus className="h-3 w-3" /> Add a row
        </Button>
      )}
      <PasteBox label="Paste from a spreadsheet" hint={'OS 123\t07:15\tVIE → MUC\tAnna, Ben'} readOnly={readOnly} onPaste={paste} />
      <p className="text-[11px] text-text-tertiary">A cell may say TBD.</p>
    </section>
  )
}
