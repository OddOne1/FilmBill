'use client'

import * as React from 'react'
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, ChevronsLeftRight, CornerLeftUp, CornerRightDown, Minus, Plus, Trash2, Upload } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { blockLabel, styleLabel } from './words'
import { ColourChoice, Field, NumberInput, fieldClass } from './fields'
import { RichTextEditor } from './rich-text'
import { ContainerDay, SHEET_BLOCK_TYPES, SheetBlockSettings } from './sheet-block-settings'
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

const POSITIONS: { value: string; label: MessageKey }[] = [
  { value: 'left', label: 'dz.b.pos.left' },
  { value: 'center', label: 'dz.b.pos.center' },
  { value: 'right', label: 'dz.b.pos.right' },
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
}) {
  const t = useT()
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
    const why = keyboardBlocked(layout, block.id, m, t)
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
        {styles.map((style) => (
          <option key={style.name} value={style.name}>
            {styleLabel(style.name, style.label, t)}
          </option>
        ))}
      </select>
    </Field>
  )

  return (
    <div className="space-y-4 text-sm" data-testid="block-settings">
      <div>
        <h3 className="font-semibold text-text-primary">{blockLabel(block.type, info?.label ?? block.type, t)}</h3>
        <p className="text-xs text-text-tertiary">
          {free
            ? t('dz.b.behaveFree')
            : flowing
              ? t('dz.b.behaveFlowing')
              : t('dz.b.behaveFixed')}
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
        <section className="space-y-1.5" aria-label={t('dz.b.position')}>
          <h4 className="text-xs font-semibold text-text-secondary">{t('dz.b.position')}</h4>
          <div className="flex flex-wrap gap-1">
            <MoveButton label={t('dz.b.moveUp')} icon={ArrowUp} onClick={() => move('up')} blocked={keyboardBlocked(layout, block.id, 'up', t)} />
            <MoveButton label={t('dz.b.moveDown')} icon={ArrowDown} onClick={() => move('down')} blocked={keyboardBlocked(layout, block.id, 'down', t)} />
            <MoveButton label={t('dz.b.moveLeft')} icon={ArrowLeft} onClick={() => move('left')} blocked={keyboardBlocked(layout, block.id, 'left', t)} />
            <MoveButton label={t('dz.b.moveRight')} icon={ArrowRight} onClick={() => move('right')} blocked={keyboardBlocked(layout, block.id, 'right', t)} />
            {!inFree && (
              <MoveButton
                label={t('dz.b.joinAbove')}
                icon={ChevronsLeftRight}
                onClick={() => move('join_above')}
                blocked={keyboardBlocked(layout, block.id, 'join_above', t)}
              />
            )}
            <MoveButton label={t('dz.b.intoBefore')} icon={CornerRightDown} onClick={actions.into} blocked={actions.intoBlocked} />
            <MoveButton label={t('dz.b.outOf')} icon={CornerLeftUp} onClick={() => move('out')} blocked={keyboardBlocked(layout, block.id, 'out', t)} />
            <MoveButton label={t('dz.b.remove')} icon={Trash2} onClick={actions.remove} blocked={null} />
          </div>
          {lastBlocked && <p className="text-[11px] text-text-tertiary">{lastBlocked}</p>}
          <p className="text-[11px] text-text-tertiary">{t('dz.b.hoverWhy')}</p>
        </section>
      )}

      {/* ── Width, or the frame inside a free container ── */}
      {inFree ? (
        <section className="space-y-1.5" aria-label={t('dz.b.placeInFrame')}>
          <h4 className="text-xs font-semibold text-text-secondary">{t('dz.b.placeInFrameMm')}</h4>
          <div className="grid grid-cols-4 gap-1.5">
            {(['x', 'y', 'w', 'h'] as const).map((k) => (
              <Field key={k} label={{ x: t('dz.e.side.left'), y: t('dz.e.side.top'), w: t('dz.b.width'), h: t('dz.b.height') }[k]}>
                <NumberInput
                  label={t('dz.b.frameAria', { k })}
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
          <p className="text-[11px] text-text-tertiary">{t('dz.b.arrowHint')}</p>
        </section>
      ) : free ? (
        <section className="space-y-1.5" aria-label={t('dz.b.frameSize')}>
          <h4 className="text-xs font-semibold text-text-secondary">{t('dz.b.frameSizeMm')}</h4>
          <div className="flex gap-2">
            <Field label={t('dz.b.width')}>
              <NumberInput
                label={t('dz.b.frameWidth')}
                value={block.width.value}
                min={5}
                max={500}
                disabled={readOnly}
                onChange={(v) => actions.setWidth({ unit: 'mm', value: v })}
              />
            </Field>
            <Field label={t('dz.b.height')}>
              <NumberInput
                label={t('dz.b.frameHeight')}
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
        <p className="text-xs text-text-tertiary">{t('dz.b.fullRow')}</p>
      ) : (
        <section className="space-y-1.5" aria-label={t('dz.b.width')}>
          <h4 className="text-xs font-semibold text-text-secondary">{t('dz.b.width')}</h4>
          <div className="flex flex-wrap items-center gap-1.5">
            <select
              aria-label={t('dz.b.widthUnit')}
              className={cn(fieldClass, 'w-28')}
              value={block.width.unit}
              disabled={readOnly}
              onChange={(e) => actions.setWidth(convertWidth(e.target.value as BlockWidth['unit'], widthMm, parentSpace))}
            >
              <option value="cols">{t('dz.b.unitCols')}</option>
              <option value="mm">{t('dz.b.unitMm')}</option>
              <option value="percent">{t('dz.b.unitPercent')}</option>
              <option value="fill">{t('dz.b.unitFill')}</option>
            </select>
            {block.width.unit !== 'fill' && (
              <NumberInput
                label={t('dz.b.widthValue')}
                value={block.width.value}
                disabled={readOnly}
                onChange={(v) => actions.setWidth({ unit: block.width.unit, value: v })}
              />
            )}
            {!readOnly && (
              <>
                <MoveButton
                  label={t('dz.b.narrower')}
                  icon={Minus}
                  blocked={widthBlocked(block.width, -1, t)}
                  onClick={() => {
                    const next = stepWidth(block.width, -1)
                    if (next) actions.setWidth(next)
                  }}
                />
                <MoveButton
                  label={t('dz.b.wider')}
                  icon={Plus}
                  blocked={widthBlocked(block.width, 1, t)}
                  onClick={() => {
                    const next = stepWidth(block.width, 1)
                    if (next) actions.setWidth(next)
                  }}
                />
              </>
            )}
          </div>
          {widthMm !== undefined && <p className="text-[11px] text-text-tertiary">{t('dz.b.nowMm', { mm: Math.round(widthMm * 10) / 10 })}</p>}
        </section>
      )}

      {/* ── Title ── */}
      {!free && (
        <section className="space-y-1.5" aria-label={t('dz.b.title')}>
          <div className="flex items-center gap-2">
            <h4 className="text-xs font-semibold text-text-secondary">{t('dz.b.title')}</h4>
            <span
              data-testid="title-source"
              className={cn(
                'rounded px-1.5 text-[10px]',
                block.title.source === 'manual' ? 'bg-status-warning/15 text-status-warning' : 'bg-bg-tertiary text-text-tertiary',
              )}
            >
              {block.title.source === 'manual' ? t('dz.b.edited') : t('dz.b.automatic')}
            </span>
          </div>
          <input
            aria-label={t('dz.b.titleAria')}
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
              {t('dz.b.resetAuto')}
            </Button>
          )}
          <p className="text-[11px] text-text-tertiary">
            {block.title.source === 'manual'
              ? t('dz.b.titleManual')
              : t('dz.b.titleAuto')}
          </p>
          {s.title_style !== undefined && block.type !== 'header' && styleSelect('title_style', t('dz.b.titleStyle'))}
        </section>
      )}

      {/* ── The block's own options ── */}
      {block.type === 'header' && (
        <HeaderSettings block={block} set={set} readOnly={readOnly} assets={assets} actions={actions} styleSelect={styleSelect} />
      )}
      {block.type === 'free_text' && (
        <section className="space-y-2" aria-label={t('dz.b.text')}>
          <RichTextEditor
            label={blockLabel('free_text', 'Free text', t)}
            value={s.html ?? ''}
            onChange={(html) => set('html', html)}
            assets={assets}
            onPickImage={actions.pickImage}
            disabled={readOnly}
          />
          {styleSelect('body_style', t('dz.b.textStyle'))}
        </section>
      )}
      {block.type === 'contacts_table' && <ContactsSettings block={block} set={set} readOnly={readOnly} styleSelect={styleSelect} />}
      {SHEET_BLOCK_TYPES.includes(block.type) && (
        <SheetBlockSettings block={block} set={set} readOnly={readOnly} styleSelect={styleSelect} />
      )}
      {isContainer(block) && !free && <ContainerDay block={block} set={set} readOnly={readOnly} />}
      {isContainer(block) && <ContainerSettings block={block} set={set} readOnly={readOnly} actions={actions} />}

      {/* ── The four colours a block may change, and nothing else ── */}
      <section className="space-y-1.5" aria-label={t('dz.b.colours')}>
        <h4 className="text-xs font-semibold text-text-secondary">{t('dz.b.colours')}</h4>
        <label className="flex items-center gap-1.5 text-xs text-text-secondary">
          <input
            type="checkbox"
            checked={!!block.style.outline}
            disabled={readOnly}
            onChange={(e) => actions.edit((b) => void (b.style = { ...b.style, outline: e.target.checked }))}
          />
          {t('dz.b.outline')}
        </label>
        {(
          [
            ['outline_color', t('dz.b.outlineColour')],
            ['background', t('dz.b.background')],
            ['header_background', t('dz.palette.header_background')],
            ['font_color', t('dz.b.fontColour')],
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
        <p className="text-[11px] text-text-tertiary">{t('dz.b.coloursNote')}</p>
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
  const t = useT()
  const chosen = assets.find((a) => a.id === logo.asset_id)
  return (
    <Field label={label} group>
      <div className="flex flex-wrap items-center gap-1.5">
        <select
          className={cn(fieldClass, 'w-44')}
          aria-label={t('dz.b.logoSource', { label })}
          value={logo.source}
          disabled={readOnly}
          onChange={(e) => onChange({ source: e.target.value, asset_id: e.target.value === 'asset' ? logo.asset_id : null })}
        >
          {allowBranding && <option value="branding">{t('dz.b.logoBranding')}</option>}
          <option value="asset">{t('dz.b.logoAsset')}</option>
          <option value="none">{t('dz.b.logoNone')}</option>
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
            <Upload className="h-3.5 w-3.5" /> {chosen ? chosen.original_name || t('dz.b.changeImage') : t('dz.b.chooseImage')}
          </Button>
        )}
      </div>
    </Field>
  )
}

export function HeaderSettings({
  block,
  set,
  readOnly,
  assets,
  actions,
  styleSelect,
  contentOnly,
}: {
  block: Block
  set: (key: string, value: unknown) => void
  readOnly: boolean
  assets: AssetResponse[]
  actions: Pick<SettingsActions, 'pickImage'>
  styleSelect: (key: string, label: string) => React.ReactNode
  /** A call sheet's form: the logos, the subtitle and the contacts, not where they sit. */
  contentOnly?: boolean
}) {
  const t = useT()
  const s = block.settings
  const contacts: { name: string; role: string; phone: string; hidden?: boolean }[] = s.contacts ?? []
  const setContact = (i: number, change: Record<string, unknown>) =>
    set('contacts', contacts.map((c, j) => (j === i ? { ...c, ...change } : c)))
  const subtitle = s.subtitle ?? { text: '', source: 'auto' }
  return (
    <section className="space-y-2" aria-label={t('dz.b.header')}>
      <LogoChoice label={t('dz.b.logo')} logo={s.logo} allowBranding assets={assets} readOnly={readOnly} pick={actions.pickImage} onChange={(v) => set('logo', v)} />
      {!contentOnly && (
        <Field label={t('dz.b.logoPosition')}>
          <select className={fieldClass} value={s.logo_position} disabled={readOnly} onChange={(e) => set('logo_position', e.target.value)}>
            {POSITIONS.map((p) => (
              <option key={p.value} value={p.value}>
                {t(p.label)}
              </option>
            ))}
          </select>
        </Field>
      )}
      <LogoChoice
        label={t('dz.b.secondLogo')}
        logo={s.second_logo}
        allowBranding={false}
        assets={assets}
        readOnly={readOnly}
        pick={actions.pickImage}
        onChange={(v) => set('second_logo', v)}
      />
      {!contentOnly && (
        <>
          <Field label={t('dz.b.secondLogoPosition')}>
            <select className={fieldClass} value={s.second_logo_position} disabled={readOnly} onChange={(e) => set('second_logo_position', e.target.value)}>
              {POSITIONS.map((p) => (
                <option key={p.value} value={p.value}>
                  {t(p.label)}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t('dz.b.logoHeightMm')}>
            <NumberInput label={t('dz.b.logoHeight')} value={s.logo_height_mm} min={5} max={60} disabled={readOnly} onChange={(v) => set('logo_height_mm', v)} />
          </Field>
        </>
      )}
      <Field label={subtitle.source === 'manual' ? t('dz.b.subtitleEdited') : t('dz.b.subtitleAuto')} hint={t('dz.b.subtitleHint')}>
        <input
          className={fieldClass}
          aria-label={t('dz.b.subtitle')}
          value={subtitle.text}
          disabled={readOnly}
          onChange={(e) => set('subtitle', { text: e.target.value, source: 'manual' })}
        />
      </Field>
      {subtitle.source === 'manual' && !readOnly && (
        <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" onClick={() => set('subtitle', { text: '', source: 'auto' })}>
          {t('dz.b.subtitleReset')}
        </Button>
      )}
      <div className="space-y-1">
        <h4 className="text-xs font-semibold text-text-secondary">{t('dz.b.mainContacts')}</h4>
        {contacts.map((c, i) => (
          <div key={i} className="grid grid-cols-[1fr_1fr] gap-1 rounded border border-border p-1.5">
            <input aria-label={t('dz.b.contactName', { n: i + 1 })} placeholder={t('dz.b.phName')} className={fieldClass} value={c.name ?? ''} disabled={readOnly} onChange={(e) => setContact(i, { name: e.target.value })} />
            <input aria-label={t('dz.b.contactRole', { n: i + 1 })} placeholder={t('dz.b.phRole')} className={fieldClass} value={c.role ?? ''} disabled={readOnly} onChange={(e) => setContact(i, { role: e.target.value })} />
            <input aria-label={t('dz.b.contactPhone', { n: i + 1 })} placeholder={t('dz.b.phPhone')} className={fieldClass} value={c.phone ?? ''} disabled={readOnly} onChange={(e) => setContact(i, { phone: e.target.value })} />
            <div className="flex items-center gap-2 text-xs text-text-secondary">
              <label className="flex items-center gap-1">
                <input type="checkbox" checked={!!c.hidden} disabled={readOnly} onChange={(e) => setContact(i, { hidden: e.target.checked })} />
                {t('dz.b.hide')}
              </label>
              {!readOnly && (
                <button type="button" className="ml-auto text-text-tertiary hover:text-status-error" aria-label={t('dz.b.removeContact', { n: i + 1 })} onClick={() => set('contacts', contacts.filter((_, j) => j !== i))}>
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          </div>
        ))}
        {!readOnly &&
          (contacts.length < 8 ? (
            <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" onClick={() => set('contacts', [...contacts, { name: '', role: '', phone: '', hidden: false }])}>
              <Plus className="h-3.5 w-3.5" /> {t('dz.b.addContact')}
            </Button>
          ) : (
            <p className="text-[11px] text-text-tertiary">{t('dz.b.maxContacts')}</p>
          ))}
      </div>
      {!contentOnly && styleSelect('title_style', t('dz.b.titleStyle'))}
      {!contentOnly && styleSelect('subtitle_style', t('dz.b.subtitleStyle'))}
      {!contentOnly && styleSelect('contact_style', t('dz.b.contactsStyle'))}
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
  const t = useT()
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
    <section className="space-y-2" aria-label={t('dz.b.columns')}>
      <h4 className="text-xs font-semibold text-text-secondary">{t('dz.b.columns')}</h4>
      {columns.map((c, i) => (
        <div key={c.key} className="flex items-center gap-1.5">
          <input type="checkbox" aria-label={t('dz.b.showColumn', { key: c.key })} checked={c.visible} disabled={readOnly} onChange={(e) => setColumn(i, { visible: e.target.checked })} />
          <input aria-label={t('dz.b.columnTitle', { key: c.key })} className={cn(fieldClass, 'flex-1')} value={c.title} disabled={readOnly} onChange={(e) => setColumn(i, { title: e.target.value })} />
          {(c.key === 'phone' || c.key === 'email') && (
            <label className="flex items-center gap-1 text-[11px] text-text-secondary" title={t('dz.b.hideDetailsTitle')}>
              <input type="checkbox" checked={c.hide_details} disabled={readOnly} onChange={(e) => setColumn(i, { hide_details: e.target.checked })} />
              {t('dz.b.hide')}
            </label>
          )}
          {!readOnly && (
            <>
              <button type="button" aria-label={t('dz.b.columnUp', { key: c.key })} title={i === 0 ? t('dz.b.firstColumn') : t('dz.b.moveUp')} disabled={i === 0} onClick={() => moveColumn(i, -1)} className="text-text-tertiary disabled:opacity-40">
                <ArrowUp className="h-3.5 w-3.5" />
              </button>
              <button type="button" aria-label={t('dz.b.columnDown', { key: c.key })} title={i === columns.length - 1 ? t('dz.b.lastColumn') : t('dz.b.moveDown')} disabled={i === columns.length - 1} onClick={() => moveColumn(i, 1)} className="text-text-tertiary disabled:opacity-40">
                <ArrowDown className="h-3.5 w-3.5" />
              </button>
            </>
          )}
        </div>
      ))}
      <label className="flex items-center gap-1.5 text-xs text-text-secondary">
        <input type="checkbox" checked={!!s.group_headings} disabled={readOnly} onChange={(e) => set('group_headings', e.target.checked)} />
        {t('dz.b.groupHeadings')}
      </label>
      <Field label={t('dz.b.hiddenText')} hint={t('dz.b.hiddenTextHint')}>
        <input className={fieldClass} value={s.hidden_text ?? ''} disabled={readOnly} onChange={(e) => set('hidden_text', e.target.value)} />
      </Field>
      <p className="text-[11px] text-text-tertiary">{t('dz.b.hiddenNote')}</p>
      {styleSelect('body_style', t('dz.b.textStyle'))}
      {styleSelect('head_style', t('dz.b.headStyle'))}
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
  const t = useT()
  const s = block.settings
  const mode = containerMode(block)
  const empty = mode === 'free' ? (block.items ?? []).length === 0 : (block.rows ?? []).length === 0
  return (
    <section className="space-y-2" aria-label={t('dz.b.container')}>
      <Field label={t('dz.b.mode')} hint={empty ? undefined : t('dz.b.modeHint')}>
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
          <option value="flow">{t('dz.b.modeFlow')}</option>
          <option value="free">{t('dz.b.modeFree')}</option>
        </select>
      </Field>
      <div className="flex gap-2">
        <Field label={t('dz.b.gapMm')}>
          <NumberInput label={t('dz.b.gap')} value={s.gap_mm} min={0} max={30} step={0.5} disabled={readOnly} onChange={(v) => set('gap_mm', v)} />
        </Field>
        <Field label={t('dz.b.paddingMm')}>
          <NumberInput label={t('dz.b.padding')} value={s.padding_mm} min={0} max={30} step={0.5} disabled={readOnly} onChange={(v) => set('padding_mm', v)} />
        </Field>
      </div>
      {mode === 'flow' && (
        <div className="flex gap-2">
          <Field label={t('dz.b.horizontal')}>
            <select className={fieldClass} value={s.align_x} disabled={readOnly} onChange={(e) => set('align_x', e.target.value)}>
              <option value="start">{t('dz.b.alignStart')}</option>
              <option value="center">{t('dz.b.pos.center')}</option>
              <option value="end">{t('dz.b.alignEnd')}</option>
              <option value="space-between">{t('dz.b.alignSpread')}</option>
            </select>
          </Field>
          <Field label={t('dz.b.vertical')}>
            <select className={fieldClass} value={s.align_y} disabled={readOnly} onChange={(e) => set('align_y', e.target.value)}>
              <option value="top">{t('dz.e.side.top')}</option>
              <option value="middle">{t('dz.b.alignMiddle')}</option>
              <option value="bottom">{t('dz.e.side.bottom')}</option>
            </select>
          </Field>
        </div>
      )}
      {mode === 'free' && (
        <p className="text-[11px] text-text-tertiary">{t('dz.b.freeNote')}</p>
      )}
    </section>
  )
}
