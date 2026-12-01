'use client'

import * as React from 'react'
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, ChevronsLeftRight, CornerLeftUp, CornerRightDown, Minus, Plus, Trash2, Upload } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { ColourChoice, Field, NumberInput, fieldClass } from './fields'
import { RichTextEditor } from './rich-text'
import { ContainerDay, SHEET_BLOCK_TYPES, SheetBlockSettings, type DayOption } from './sheet-block-settings'
import {
  containerMode,
  convertWidth,
  isContainer,
  keyboardBlocked,
  stepWidth,
  widthBlocked,
  type Block,
  type BlockFrame,
  type BlockWidth,
  type KeyboardMove,
  type Location,
} from './layout-ops'
import type { AssetResponse, Catalog, LayoutCheck } from './design-api'
import type { Layout } from './layout-ops'

const POSITIONS = [
  { value: 'left', label: 'Left' },
  { value: 'center', label: 'Centre' },
  { value: 'right', label: 'Right' },
]

/** A button that does nothing must say why (rule 17c): the reason is its
 *  title AND visible text under the group when it is the one in focus. */
function MoveButton({
  label,
  icon: Icon,
  onClick,
  blocked,
  disabled,
}: {
  label: string
  icon: React.ElementType
  onClick: () => void
  blocked: string | null
  disabled?: boolean
}) {
  return (
    <Button
      size="sm"
      variant="secondary"
      className="h-7 px-2 text-xs"
      aria-label={label}
      title={blocked ?? label}
      aria-describedby={undefined}
      disabled={disabled || !!blocked}
      onClick={onClick}
    >
      <Icon className="h-3.5 w-3.5" />
      <span className="sr-only">{blocked ? ` — ${blocked}` : ''}</span>
    </Button>
  )
}

export interface SettingsActions {
  /** A change of arrangement or width: checked by the engine first. */
  structural: (make: (layout: Layout) => Layout | null) => void
  /** A change of content or style: applied at once. */
  edit: (change: (block: Block) => void) => void
  move: (move: KeyboardMove) => void
  into: () => void
  intoBlocked: string | null
  remove: () => void
  setWidth: (width: BlockWidth) => void
  setFrame: (frame: BlockFrame) => void
  pickImage: () => Promise<AssetResponse | null>
  openLibrary: () => void
}

export function BlockSettings({
  block,
  location,
  layout,
  check,
  catalog,
  assets,
  readOnly,
  automaticTitle,
  actions,
  dayOptions,
}: {
  block: Block
  location: Location
  layout: Layout
  check: LayoutCheck | null
  catalog: Catalog
  assets: AssetResponse[]
  readOnly: boolean
  automaticTitle: string
  actions: SettingsActions
  /** C1: the call sheet's days, for blocks bound to a day. */
  dayOptions?: DayOption[]
}) {
  const info = catalog.blocks.find((b) => b.type === block.type)
  const inFree = location.rowIndex === -1
  const free = isContainer(block) && containerMode(block) === 'free'
  const flowing = check?.flowing?.[block.id] ?? info?.behaviour === 'flowing'
  const s = block.settings
  const set = (key: string, value: unknown) => actions.edit((b) => void (b.settings = { ...b.settings, [key]: value }))
  const styles = catalog.text_styles
  const problems = (check?.problems ?? []).filter((p) => p.block_id === block.id)
  const [lastBlocked, setLastBlocked] = React.useState<string | null>(null)

  const move = (m: KeyboardMove) => {
    const why = keyboardBlocked(layout, block.id, m)
    if (why) setLastBlocked(why)
    else {
      setLastBlocked(null)
      actions.move(m)
    }
  }
  const widthMm = check?.widths_mm?.[block.id]
  const parentSpace = (() => {
    if (location.parentId === null) return check?.content_width_mm ?? 186
    const parentMm = check?.widths_mm?.[location.parentId]
    return parentMm ?? check?.content_width_mm ?? 186
  })()

  const styleSelect = (key: string, label: string) => (
    <Field label={label}>
      <select className={fieldClass} value={s[key] ?? ''} disabled={readOnly} onChange={(e) => set(key, e.target.value)}>
        {styles.map((t) => (
          <option key={t.name} value={t.name}>
            {t.label}
          </option>
        ))}
      </select>
    </Field>
  )

  return (
    <div className="space-y-4 text-sm" data-testid="block-settings">
      <div>
        <h3 className="font-semibold text-text-primary">{info?.label ?? block.type}</h3>
        <p className="text-xs text-text-tertiary">
          {free
            ? 'Fixed: a frame of fixed size; never splits across pages.'
            : flowing
              ? 'Grows with its content and splits across pages, so it needs a row of its own.'
              : 'Fixed: never splits across pages; moves to the next page whole.'}
        </p>
      </div>

      {problems.length > 0 && (
        <ul className="space-y-1 rounded border border-status-error/40 bg-status-error/10 p-2 text-xs text-status-error" role="alert">
          {problems.map((p) => (
            <li key={p.message}>{p.message}</li>
          ))}
        </ul>
      )}

      {/* ── Position: the keyboard path for everything a drag does ── */}
      {!readOnly && (
        <section className="space-y-1.5" aria-label="Position">
          <h4 className="text-xs font-semibold text-text-secondary">Position</h4>
          <div className="flex flex-wrap gap-1">
            <MoveButton label="Move up" icon={ArrowUp} onClick={() => move('up')} blocked={keyboardBlocked(layout, block.id, 'up')} />
            <MoveButton label="Move down" icon={ArrowDown} onClick={() => move('down')} blocked={keyboardBlocked(layout, block.id, 'down')} />
            <MoveButton label="Move left" icon={ArrowLeft} onClick={() => move('left')} blocked={keyboardBlocked(layout, block.id, 'left')} />
            <MoveButton label="Move right" icon={ArrowRight} onClick={() => move('right')} blocked={keyboardBlocked(layout, block.id, 'right')} />
            {!inFree && (
              <MoveButton
                label="Beside the row above"
                icon={ChevronsLeftRight}
                onClick={() => move('join_above')}
                blocked={keyboardBlocked(layout, block.id, 'join_above')}
              />
            )}
            <MoveButton label="Into the container before it" icon={CornerRightDown} onClick={actions.into} blocked={actions.intoBlocked} />
            <MoveButton label="Out of its container" icon={CornerLeftUp} onClick={() => move('out')} blocked={keyboardBlocked(layout, block.id, 'out')} />
            <MoveButton label="Remove" icon={Trash2} onClick={actions.remove} blocked={null} />
          </div>
          {lastBlocked && <p className="text-[11px] text-text-tertiary">{lastBlocked}</p>}
          <p className="text-[11px] text-text-tertiary">Hover a greyed-out button to see why it does nothing here.</p>
        </section>
      )}

      {/* ── Width, or the frame inside a free container ── */}
      {inFree ? (
        <section className="space-y-1.5" aria-label="Place in the frame">
          <h4 className="text-xs font-semibold text-text-secondary">Place in the frame (mm)</h4>
          <div className="grid grid-cols-4 gap-1.5">
            {(['x', 'y', 'w', 'h'] as const).map((k) => (
              <Field key={k} label={{ x: 'Left', y: 'Top', w: 'Width', h: 'Height' }[k]}>
                <NumberInput
                  label={`Frame ${k}`}
                  value={block.frame?.[k] ?? 0}
                  step={0.5}
                  min={0}
                  disabled={readOnly}
                  className="w-full"
                  onChange={(v) => actions.setFrame({ ...(block.frame ?? { x: 0, y: 0, w: 20, h: 10 }), [k]: v })}
                />
              </Field>
            ))}
          </div>
          <p className="text-[11px] text-text-tertiary">Arrow keys on the selected block move it by 1 mm, with Shift by 5 mm.</p>
        </section>
      ) : free ? (
        <section className="space-y-1.5" aria-label="Frame size">
          <h4 className="text-xs font-semibold text-text-secondary">Frame size (mm)</h4>
          <div className="flex gap-2">
            <Field label="Width">
              <NumberInput
                label="Frame width"
                value={block.width.value}
                min={5}
                max={500}
                disabled={readOnly}
                onChange={(v) => actions.setWidth({ unit: 'mm', value: v })}
              />
            </Field>
            <Field label="Height">
              <NumberInput
                label="Frame height"
                value={s.height_mm}
                min={5}
                max={400}
                disabled={readOnly}
                onChange={(v) => actions.structural((l) => withSetting(l, block.id, 'height_mm', v))}
              />
            </Field>
          </div>
        </section>
      ) : flowing ? (
        <p className="text-xs text-text-tertiary">Width: the full row (it grows, so it stands alone).</p>
      ) : (
        <section className="space-y-1.5" aria-label="Width">
          <h4 className="text-xs font-semibold text-text-secondary">Width</h4>
          <div className="flex flex-wrap items-center gap-1.5">
            <select
              aria-label="Width unit"
              className={cn(fieldClass, 'w-28')}
              value={block.width.unit}
              disabled={readOnly}
              onChange={(e) => actions.setWidth(convertWidth(e.target.value as BlockWidth['unit'], widthMm, parentSpace))}
            >
              <option value="cols">Columns</option>
              <option value="mm">mm</option>
              <option value="percent">Percent</option>
              <option value="fill">Fill the rest</option>
            </select>
            {block.width.unit !== 'fill' && (
              <NumberInput
                label="Width value"
                value={block.width.value}
                disabled={readOnly}
                onChange={(v) => actions.setWidth({ unit: block.width.unit, value: v })}
              />
            )}
            {!readOnly && (
              <>
                <MoveButton
                  label="Narrower"
                  icon={Minus}
                  blocked={widthBlocked(block.width, -1)}
                  onClick={() => {
                    const next = stepWidth(block.width, -1)
                    if (next) actions.setWidth(next)
                  }}
                />
                <MoveButton
                  label="Wider"
                  icon={Plus}
                  blocked={widthBlocked(block.width, 1)}
                  onClick={() => {
                    const next = stepWidth(block.width, 1)
                    if (next) actions.setWidth(next)
                  }}
                />
              </>
            )}
          </div>
          {widthMm !== undefined && <p className="text-[11px] text-text-tertiary">Now {Math.round(widthMm * 10) / 10} mm wide.</p>}
        </section>
      )}

      {/* ── Title ── */}
      {!free && (
        <section className="space-y-1.5" aria-label="Title">
          <div className="flex items-center gap-2">
            <h4 className="text-xs font-semibold text-text-secondary">Title</h4>
            <span
              data-testid="title-source"
              className={cn(
                'rounded px-1.5 text-[10px]',
                block.title.source === 'manual' ? 'bg-status-warning/15 text-status-warning' : 'bg-bg-tertiary text-text-tertiary',
              )}
            >
              {block.title.source === 'manual' ? 'Edited' : 'Automatic'}
            </span>
          </div>
          <input
            aria-label="Block title"
            className={fieldClass}
            value={block.title.text}
            disabled={readOnly}
            onChange={(e) => actions.edit((b) => void (b.title = { text: e.target.value, source: 'manual' }))}
          />
          {block.title.source === 'manual' && !readOnly && (
            <Button
              size="sm"
              variant="ghost"
              className="h-7 px-2 text-xs"
              onClick={() => actions.edit((b) => void (b.title = { text: automaticTitle, source: 'auto' }))}
            >
              Reset to automatic
            </Button>
          )}
          <p className="text-[11px] text-text-tertiary">
            {block.title.source === 'manual'
              ? 'You edited this title; new data never changes it.'
              : 'Comes from the data (a sample for now) and follows it until you edit it.'}
          </p>
          {s.title_style !== undefined && block.type !== 'header' && styleSelect('title_style', 'Title style')}
        </section>
      )}

      {/* ── The block's own options ── */}
      {block.type === 'header' && (
        <HeaderSettings block={block} set={set} readOnly={readOnly} assets={assets} actions={actions} styleSelect={styleSelect} />
      )}
      {block.type === 'free_text' && (
        <section className="space-y-2" aria-label="Text">
          <RichTextEditor
            label="Free text"
            value={s.html ?? ''}
            onChange={(html) => set('html', html)}
            assets={assets}
            onPickImage={actions.pickImage}
            disabled={readOnly}
          />
          {styleSelect('body_style', 'Text style')}
        </section>
      )}
      {block.type === 'contacts_table' && <ContactsSettings block={block} set={set} readOnly={readOnly} styleSelect={styleSelect} />}
      {SHEET_BLOCK_TYPES.includes(block.type) && (
        <SheetBlockSettings block={block} set={set} readOnly={readOnly} styleSelect={styleSelect} dayOptions={dayOptions} />
      )}
      {isContainer(block) && !free && <ContainerDay block={block} set={set} readOnly={readOnly} dayOptions={dayOptions} />}
      {isContainer(block) && <ContainerSettings block={block} set={set} readOnly={readOnly} actions={actions} />}

      {/* ── The four colours a block may change, and nothing else ── */}
      <section className="space-y-1.5" aria-label="Colours">
        <h4 className="text-xs font-semibold text-text-secondary">Colours</h4>
        <label className="flex items-center gap-1.5 text-xs text-text-secondary">
          <input
            type="checkbox"
            checked={!!block.style.outline}
            disabled={readOnly}
            onChange={(e) => actions.edit((b) => void (b.style = { ...b.style, outline: e.target.checked }))}
          />
          Outline
        </label>
        {(
          [
            ['outline_color', 'Outline colour'],
            ['background', 'Background'],
            ['header_background', 'Header background'],
            ['font_color', 'Font colour'],
          ] as const
        ).map(([key, label]) => (
          <Field key={key} label={label} group>
            <ColourChoice
              label={label}
              value={block.style[key]}
              tokens={catalog.palette_tokens}
              allowNone
              disabled={readOnly}
              onChange={(v) => actions.edit((b) => void (b.style = { ...b.style, [key]: v }))}
            />
          </Field>
        ))}
        <p className="text-[11px] text-text-tertiary">Sizes and fonts come from the theme’s text styles, so one theme change reaches every sheet.</p>
      </section>
    </div>
  )
}

function withSetting(layout: Layout, id: string, key: string, value: unknown): Layout {
  const next = JSON.parse(JSON.stringify(layout)) as Layout
  const stack = [...next.rows.flatMap((r) => r.blocks)]
  while (stack.length) {
    const b = stack.pop()!
    if (b.id === id) {
      b.settings = { ...b.settings, [key]: value }
      return next
    }
    stack.push(...(b.rows ?? []).flatMap((r) => r.blocks), ...(b.items ?? []))
  }
  return next
}

function LogoChoice({
  label,
  logo,
  onChange,
  allowBranding,
  assets,
  readOnly,
  pick,
}: {
  label: string
  logo: { source: string; asset_id: string | null }
  onChange: (logo: { source: string; asset_id: string | null }) => void
  allowBranding: boolean
  assets: AssetResponse[]
  readOnly: boolean
  pick: () => Promise<AssetResponse | null>
}) {
  const chosen = assets.find((a) => a.id === logo.asset_id)
  return (
    <Field label={label} group>
      <div className="flex flex-wrap items-center gap-1.5">
        <select
          className={cn(fieldClass, 'w-44')}
          aria-label={`${label} source`}
          value={logo.source}
          disabled={readOnly}
          onChange={(e) => onChange({ source: e.target.value, asset_id: e.target.value === 'asset' ? logo.asset_id : null })}
        >
          {allowBranding && <option value="branding">Company logo (Branding)</option>}
          <option value="asset">An uploaded image</option>
          <option value="none">None</option>
        </select>
        {logo.source === 'asset' && (
          <Button
            size="sm"
            variant="secondary"
            className="h-8 px-2 text-xs"
            disabled={readOnly}
            onClick={async () => {
              const asset = await pick()
              if (asset) onChange({ source: 'asset', asset_id: asset.id })
            }}
          >
            <Upload className="h-3.5 w-3.5" /> {chosen ? chosen.original_name || 'Change image' : 'Choose image'}
          </Button>
        )}
      </div>
    </Field>
  )
}

function HeaderSettings({
  block,
  set,
  readOnly,
  assets,
  actions,
  styleSelect,
}: {
  block: Block
  set: (key: string, value: unknown) => void
  readOnly: boolean
  assets: AssetResponse[]
  actions: SettingsActions
  styleSelect: (key: string, label: string) => React.ReactNode
}) {
  const s = block.settings
  const contacts: { name: string; role: string; phone: string; hidden?: boolean }[] = s.contacts ?? []
  const setContact = (i: number, change: Record<string, unknown>) =>
    set('contacts', contacts.map((c, j) => (j === i ? { ...c, ...change } : c)))
  const subtitle = s.subtitle ?? { text: '', source: 'auto' }
  return (
    <section className="space-y-2" aria-label="Header">
      <LogoChoice label="Logo" logo={s.logo} allowBranding assets={assets} readOnly={readOnly} pick={actions.pickImage} onChange={(v) => set('logo', v)} />
      <Field label="Logo position">
        <select className={fieldClass} value={s.logo_position} disabled={readOnly} onChange={(e) => set('logo_position', e.target.value)}>
          {POSITIONS.map((p) => (
            <option key={p.value} value={p.value}>
              {p.label}
            </option>
          ))}
        </select>
      </Field>
      <LogoChoice
        label="Second logo (sponsor or client)"
        logo={s.second_logo}
        allowBranding={false}
        assets={assets}
        readOnly={readOnly}
        pick={actions.pickImage}
        onChange={(v) => set('second_logo', v)}
      />
      <Field label="Second logo position">
        <select className={fieldClass} value={s.second_logo_position} disabled={readOnly} onChange={(e) => set('second_logo_position', e.target.value)}>
          {POSITIONS.map((p) => (
            <option key={p.value} value={p.value}>
              {p.label}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Logo height (mm)">
        <NumberInput label="Logo height" value={s.logo_height_mm} min={5} max={60} disabled={readOnly} onChange={(v) => set('logo_height_mm', v)} />
      </Field>
      <Field label={`Subtitle (${subtitle.source === 'manual' ? 'edited' : 'automatic'})`} hint="For example the shooting dates.">
        <input
          className={fieldClass}
          aria-label="Subtitle"
          value={subtitle.text}
          disabled={readOnly}
          onChange={(e) => set('subtitle', { text: e.target.value, source: 'manual' })}
        />
      </Field>
      {subtitle.source === 'manual' && !readOnly && (
        <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" onClick={() => set('subtitle', { text: '', source: 'auto' })}>
          Reset subtitle to automatic
        </Button>
      )}
      <div className="space-y-1">
        <h4 className="text-xs font-semibold text-text-secondary">Main contacts</h4>
        {contacts.map((c, i) => (
          <div key={i} className="grid grid-cols-[1fr_1fr] gap-1 rounded border border-border p-1.5">
            <input aria-label={`Contact ${i + 1} name`} placeholder="Name" className={fieldClass} value={c.name ?? ''} disabled={readOnly} onChange={(e) => setContact(i, { name: e.target.value })} />
            <input aria-label={`Contact ${i + 1} role`} placeholder="Role" className={fieldClass} value={c.role ?? ''} disabled={readOnly} onChange={(e) => setContact(i, { role: e.target.value })} />
            <input aria-label={`Contact ${i + 1} phone`} placeholder="Phone" className={fieldClass} value={c.phone ?? ''} disabled={readOnly} onChange={(e) => setContact(i, { phone: e.target.value })} />
            <div className="flex items-center gap-2 text-xs text-text-secondary">
              <label className="flex items-center gap-1">
                <input type="checkbox" checked={!!c.hidden} disabled={readOnly} onChange={(e) => setContact(i, { hidden: e.target.checked })} />
                Hide
              </label>
              {!readOnly && (
                <button type="button" className="ml-auto text-text-tertiary hover:text-status-error" aria-label={`Remove contact ${i + 1}`} onClick={() => set('contacts', contacts.filter((_, j) => j !== i))}>
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          </div>
        ))}
        {!readOnly &&
          (contacts.length < 8 ? (
            <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" onClick={() => set('contacts', [...contacts, { name: '', role: '', phone: '', hidden: false }])}>
              <Plus className="h-3.5 w-3.5" /> Add a main contact
            </Button>
          ) : (
            <p className="text-[11px] text-text-tertiary">A header shows up to eight main contacts.</p>
          ))}
      </div>
      {styleSelect('title_style', 'Title style')}
      {styleSelect('subtitle_style', 'Subtitle style')}
      {styleSelect('contact_style', 'Contacts style')}
    </section>
  )
}

function ContactsSettings({
  block,
  set,
  readOnly,
  styleSelect,
}: {
  block: Block
  set: (key: string, value: unknown) => void
  readOnly: boolean
  styleSelect: (key: string, label: string) => React.ReactNode
}) {
  const s = block.settings
  const columns: { key: string; title: string; visible: boolean; hide_details: boolean }[] = s.columns ?? []
  const setColumn = (i: number, change: Record<string, unknown>) =>
    set('columns', columns.map((c, j) => (j === i ? { ...c, ...change } : c)))
  const moveColumn = (i: number, d: -1 | 1) => {
    const next = [...columns]
    const [c] = next.splice(i, 1)
    next.splice(i + d, 0, c)
    set('columns', next)
  }
  return (
    <section className="space-y-2" aria-label="Columns">
      <h4 className="text-xs font-semibold text-text-secondary">Columns</h4>
      {columns.map((c, i) => (
        <div key={c.key} className="flex items-center gap-1.5">
          <input type="checkbox" aria-label={`Show ${c.key}`} checked={c.visible} disabled={readOnly} onChange={(e) => setColumn(i, { visible: e.target.checked })} />
          <input aria-label={`${c.key} column title`} className={cn(fieldClass, 'flex-1')} value={c.title} disabled={readOnly} onChange={(e) => setColumn(i, { title: e.target.value })} />
          {(c.key === 'phone' || c.key === 'email') && (
            <label className="flex items-center gap-1 text-[11px] text-text-secondary" title="Shows the text below instead of every phone number or email in this column">
              <input type="checkbox" checked={c.hide_details} disabled={readOnly} onChange={(e) => setColumn(i, { hide_details: e.target.checked })} />
              Hide
            </label>
          )}
          {!readOnly && (
            <>
              <button type="button" aria-label={`Move ${c.key} column up`} title={i === 0 ? 'Already the first column.' : 'Move up'} disabled={i === 0} onClick={() => moveColumn(i, -1)} className="text-text-tertiary disabled:opacity-40">
                <ArrowUp className="h-3.5 w-3.5" />
              </button>
              <button type="button" aria-label={`Move ${c.key} column down`} title={i === columns.length - 1 ? 'Already the last column.' : 'Move down'} disabled={i === columns.length - 1} onClick={() => moveColumn(i, 1)} className="text-text-tertiary disabled:opacity-40">
                <ArrowDown className="h-3.5 w-3.5" />
              </button>
            </>
          )}
        </div>
      ))}
      <label className="flex items-center gap-1.5 text-xs text-text-secondary">
        <input type="checkbox" checked={!!s.group_headings} disabled={readOnly} onChange={(e) => set('group_headings', e.target.checked)} />
        Group headings (such as “On site”, “Offsite”, “Talent”)
      </label>
      <Field label="Text for hidden details" hint="Shown instead of a phone number or email that is hidden.">
        <input className={fieldClass} value={s.hidden_text ?? ''} disabled={readOnly} onChange={(e) => set('hidden_text', e.target.value)} />
      </Field>
      <p className="text-[11px] text-text-tertiary">Hiding the details of one person is set on the person once crew are bound to the sheet; the sample shows a few hidden ones.</p>
      {styleSelect('body_style', 'Text style')}
      {styleSelect('head_style', 'Header row style')}
    </section>
  )
}

function ContainerSettings({
  block,
  set,
  readOnly,
  actions,
}: {
  block: Block
  set: (key: string, value: unknown) => void
  readOnly: boolean
  actions: SettingsActions
}) {
  const s = block.settings
  const mode = containerMode(block)
  const empty = mode === 'free' ? (block.items ?? []).length === 0 : (block.rows ?? []).length === 0
  return (
    <section className="space-y-2" aria-label="Container">
      <Field label="Mode" hint={empty ? undefined : 'Empty the container to change its mode.'}>
        <select
          className={fieldClass}
          value={mode}
          disabled={readOnly || !empty}
          onChange={(e) =>
            actions.structural((layout) => {
              const next = withSetting(layout, block.id, 'mode', e.target.value)
              const stack = next.rows.flatMap((r) => r.blocks)
              while (stack.length) {
                const b = stack.pop()!
                if (b.id === block.id) {
                  if (e.target.value === 'free') {
                    b.items = []
                    delete b.rows
                    b.width = { unit: 'mm', value: 80 }
                  } else {
                    b.rows = []
                    delete b.items
                  }
                  break
                }
                stack.push(...(b.rows ?? []).flatMap((r) => r.blocks), ...(b.items ?? []))
              }
              return next
            })
          }
        >
          <option value="flow">Flow: blocks in rows</option>
          <option value="free">Free: exact positions in a fixed frame</option>
        </select>
      </Field>
      <div className="flex gap-2">
        <Field label="Gap (mm)">
          <NumberInput label="Gap" value={s.gap_mm} min={0} max={30} step={0.5} disabled={readOnly} onChange={(v) => set('gap_mm', v)} />
        </Field>
        <Field label="Padding (mm)">
          <NumberInput label="Padding" value={s.padding_mm} min={0} max={30} step={0.5} disabled={readOnly} onChange={(v) => set('padding_mm', v)} />
        </Field>
      </div>
      {mode === 'flow' && (
        <div className="flex gap-2">
          <Field label="Horizontal">
            <select className={fieldClass} value={s.align_x} disabled={readOnly} onChange={(e) => set('align_x', e.target.value)}>
              <option value="start">Start</option>
              <option value="center">Centre</option>
              <option value="end">End</option>
              <option value="space-between">Spread</option>
            </select>
          </Field>
          <Field label="Vertical">
            <select className={fieldClass} value={s.align_y} disabled={readOnly} onChange={(e) => set('align_y', e.target.value)}>
              <option value="top">Top</option>
              <option value="middle">Middle</option>
              <option value="bottom">Bottom</option>
            </select>
          </Field>
        </div>
      )}
      {mode === 'free' && (
        <p className="text-[11px] text-text-tertiary">A free container holds only fixed blocks, and nothing may stick out of its frame.</p>
      )}
    </section>
  )
}
