'use client'

import * as React from 'react'
import { ChevronDown, ChevronRight, Plus, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import { AssetLibrary } from '@/components/design/asset-library'
import { HeaderSettings } from '@/components/design/block-settings'
import { Field, fieldClass } from '@/components/design/fields'
import { RichTextEditor } from '@/components/design/rich-text'
import { SHEET_BLOCK_TYPES, SheetBlockSettings, type DayOption } from '@/components/design/sheet-block-settings'
import { blockLabel } from '@/components/design/words'
import { childrenOf, isContainer, removeBlock, updateBlock, type Block, type Layout } from '@/components/design/layout-ops'
import { designApi, type AssetResponse, type Catalog } from '@/components/design/design-api'
import { BoundData, type BoundActions } from './bound-data'
import { addSection, addWeather, canRemove, hasBlockType, isAdded, isEmptyBlock } from './sheet-form-ops'
import { shortDay } from './callsheet-api'

/**
 * A project's call sheet as a form (Mathias, 2027-01-01): the sections of its
 * layout, in the layout's order, each with what somebody fills in or changes
 * for this production. How the sheet LOOKS (arrangement, widths, colours,
 * page) is the company's layout designer's; nothing here moves a block.
 *
 * Typed fields edit a draft of the sheet's rows that the editor saves; values
 * typed over the system's and hidden people are saved at once (`actionsFor`).
 */

/** Block types with nothing to fill in on a call sheet. */
const NOTHING_TO_FILL = ['contacts_table']
const BOUND_ONLY = ['locations', 'hotels', 'emergency']

export function SheetForm({
  layout,
  onChange,
  catalog,
  data,
  days,
  readOnly,
  canEditAssets,
  actionsFor,
  crew,
  marks,
  focus,
}: {
  layout: Layout
  /** A change of the draft, as a function of the newest one. */
  onChange: (change: (current: Layout) => Layout) => void
  catalog: Catalog
  /** The server's data per block id; undefined until loaded or saved. */
  data: Record<string, unknown>
  /** The sheet's days (ISO). */
  days: string[]
  readOnly: boolean
  canEditAssets: boolean
  actionsFor: (blockId: string) => BoundActions
  crew: { key: string; name: string }[]
  marks: Record<string, string>
  /** Open this section and scroll to it; `n` repeats a request. */
  focus: { id: string; n: number } | null
}) {
  const t = useT()
  const intl = useIntlLocale()
  const [open, setOpen] = React.useState<Set<string>>(() => new Set())
  const [assets, setAssets] = React.useState<AssetResponse[]>([])
  const [library, setLibrary] = React.useState<{ open: boolean; resolve?: (a: AssetResponse | null) => void }>({ open: false })
  const dayOptions: DayOption[] = days.map((d) => ({ value: d, label: shortDay(d, intl) }))

  const loadAssets = React.useCallback(async () => {
    try {
      setAssets((await designApi.assets()).assets)
    } catch {
      /* the library says so when opened */
    }
  }, [])
  React.useEffect(() => {
    void loadAssets()
  }, [loadAssets])

  const toggle = (id: string) =>
    setOpen((current) => {
      const next = new Set(current)
      if (!next.delete(id)) next.add(id)
      return next
    })

  React.useEffect(() => {
    if (!focus) return
    setOpen((current) => new Set(current).add(focus.id))
    // After the section has opened.
    const timer = window.setTimeout(() => document.getElementById(`cs-block-${focus.id}`)?.scrollIntoView?.({ behavior: 'smooth', block: 'start' }), 0)
    return () => window.clearTimeout(timer)
  }, [focus])

  const pickImage = () => new Promise<AssetResponse | null>((resolve) => setLibrary({ open: true, resolve }))
  const edit = (id: string, change: (block: Block) => void) => onChange((current) => updateBlock(current, id, change))
  const remove = (id: string) => onChange((current) => removeBlock(current, id))
  const add = (type: 'free_text' | 'custom_table') => {
    const added = addSection(layout, catalog, type, (n) => t('dz.s.colN', { n }))
    onChange(() => added.layout)
    setOpen((current) => new Set(current).add(added.id))
  }

  const nameOf = (block: Block): string => {
    if (block.title?.source === 'manual' && block.title.text.trim()) return block.title.text.trim()
    const resolved = (data[block.id] as { title?: string } | undefined)?.title
    // A text block's automatic title says what it is for ("Notes", "General remarks").
    if (block.type === 'free_text' && resolved) return resolved
    return blockLabel(block.type, catalog.blocks.find((b) => b.type === block.type)?.label ?? block.type, t)
  }

  const fields = (block: Block, inDay: boolean) => {
    const set = (key: string, value: unknown) => edit(block.id, (b) => void (b.settings = { ...b.settings, [key]: value }))
    const bound = (
      <BoundData block={block} data={data[block.id]} act={actionsFor(block.id)} readOnly={readOnly} edit={(change) => edit(block.id, change)} crew={crew} />
    )
    const settings = SHEET_BLOCK_TYPES.includes(block.type) && !BOUND_ONLY.includes(block.type) && (
      <SheetBlockSettings block={block} set={set} readOnly={readOnly} styleSelect={() => null} dayOptions={dayOptions} contentOnly hideDay={inDay} />
    )
    const title = (block.type === 'free_text' || block.type === 'custom_table') && (
      <Field label={t('cs.fm.heading')}>
        <input
          className={fieldClass}
          aria-label={t('cs.fm.heading')}
          value={block.title?.source === 'manual' ? block.title.text : ''}
          placeholder={nameOf({ ...block, title: { text: '', source: 'auto' } })}
          disabled={readOnly}
          onChange={(e) =>
            edit(block.id, (b) => {
              const text = e.target.value
              b.title = text ? { text, source: 'manual' } : { text: catalog.blocks.find((x) => x.type === b.type)?.default_block.title?.text ?? '', source: 'auto' }
            })
          }
        />
      </Field>
    )
    const entries = (data[block.id] as { entries?: unknown[] } | undefined)?.entries
    return (
      <>
        {title}
        {block.type === 'header' && (
          <HeaderSettings block={block} set={set} readOnly={readOnly} assets={assets} actions={{ pickImage }} styleSelect={() => null} contentOnly />
        )}
        {block.type === 'free_text' && (
          <RichTextEditor
            label={nameOf(block)}
            value={block.settings.html ?? ''}
            onChange={(html) => set('html', html)}
            assets={assets}
            onPickImage={pickImage}
            disabled={readOnly}
          />
        )}
        {block.type === 'crew_table' && bound}
        {settings}
        {block.type !== 'crew_table' && bound}
        {(block.type === 'locations' || block.type === 'hotels') && entries?.length === 0 && (
          <p className="text-xs text-text-tertiary">{t(block.type === 'locations' ? 'cs.fm.noLocations' : 'cs.fm.noHotels')}</p>
        )}
      </>
    )
  }

  const section = (block: Block, inDay: boolean) => {
    if (NOTHING_TO_FILL.includes(block.type)) return null
    const isOpen = open.has(block.id)
    const Chevron = isOpen ? ChevronDown : ChevronRight
    return (
      <section key={block.id} id={`cs-block-${block.id}`} data-testid={`section-${block.id}`} className="scroll-mt-16 rounded border border-border bg-bg-secondary">
        <button
          type="button"
          className="flex w-full items-center gap-2 p-2 text-left text-sm"
          aria-expanded={isOpen}
          data-testid={`open-${block.id}`}
          onClick={() => toggle(block.id)}
        >
          <Chevron className="h-4 w-4 shrink-0 text-text-tertiary" />
          <span className="min-w-0 break-words font-medium text-text-primary">{nameOf(block)}</span>
          {marks[block.id] && (
            <span data-testid="block-mark" className="shrink-0 rounded bg-status-warning/15 px-1 text-[10px] font-medium text-status-warning">
              {marks[block.id]}
            </span>
          )}
          {isAdded(block) && <span className="shrink-0 rounded bg-accent/15 px-1 text-[10px] font-medium text-accent">{t('cs.fm.added')}</span>}
          {isEmptyBlock(block) && <span className="ml-auto shrink-0 text-xs text-text-tertiary">{t('cs.fm.empty')}</span>}
        </button>
        {isOpen && (
          <div className="space-y-2 border-t border-border p-2">
            {isAdded(block) && !readOnly && <p className="text-[11px] text-text-tertiary">{t('cs.fm.placeHint')}</p>}
            {fields(block, inDay)}
            {canRemove(block) && !readOnly && (
              <Button size="sm" variant="ghost" className="h-7 px-2 text-xs text-status-error" onClick={() => remove(block.id)}>
                <Trash2 className="h-3.5 w-3.5" /> {t('cs.fm.remove')}
              </Button>
            )}
          </div>
        )}
      </section>
    )
  }

  const render = (block: Block, inDay: boolean): React.ReactNode => {
    if (!isContainer(block)) return section(block, inDay)
    const day = typeof block.settings.day === 'string' && block.settings.day ? block.settings.day : null
    const manual = block.title?.source === 'manual' ? block.title.text.trim() : ''
    const title = manual || (day ? shortDay(day, intl) : '')
    const children = childrenOf(block).map((child) => render(child, inDay || !!day))
    const offSheet = !!day && !days.includes(day)
    return (
      <div key={block.id} id={`cs-block-${block.id}`} data-testid={`group-${block.id}`} className={cn('scroll-mt-16 space-y-2', title && 'pt-2')}>
        {title && <h3 className="text-sm font-semibold text-text-primary">{title}</h3>}
        {offSheet && (
          <div className="flex flex-wrap items-center gap-2 text-xs text-status-warning">
            <span>{t('cs.fm.dayGone')}</span>
            {!readOnly && (
              <Button size="sm" variant="secondary" className="h-7 px-2 text-xs" onClick={() => remove(block.id)}>
                <Trash2 className="h-3.5 w-3.5" /> {t('cs.fm.removeDay')}
              </Button>
            )}
          </div>
        )}
        {children}
      </div>
    )
  }

  return (
    <div className="space-y-2" data-testid="sheet-form">
      {layout.rows.flatMap((row) => row.blocks).map((block) => render(block, false))}
      {!readOnly && (
        <div className="flex flex-wrap gap-2 pt-1">
          <Button size="sm" variant="secondary" onClick={() => add('free_text')}>
            <Plus className="h-3.5 w-3.5" /> {t('cs.fm.addText')}
          </Button>
          <Button size="sm" variant="secondary" onClick={() => add('custom_table')}>
            <Plus className="h-3.5 w-3.5" /> {t('cs.fm.addTable')}
          </Button>
          {!hasBlockType(layout, 'weather') && catalog.blocks.some((b) => b.type === 'weather') && (
            <Button size="sm" variant="secondary" onClick={() => onChange((current) => addWeather(current, catalog))}>
              <Plus className="h-3.5 w-3.5" /> {t('cs.fm.addWeather')}
            </Button>
          )}
        </div>
      )}
      <AssetLibrary
        open={library.open}
        onOpenChange={(next) => {
          if (!next) {
            library.resolve?.(null)
            setLibrary({ open: false })
          }
        }}
        assets={assets}
        onAssetsChanged={loadAssets}
        canEdit={canEditAssets}
        onChoose={
          library.resolve
            ? (asset) => {
                library.resolve?.(asset)
                setLibrary({ open: false })
              }
            : undefined
        }
      />
    </div>
  )
}
