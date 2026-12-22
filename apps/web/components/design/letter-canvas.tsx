'use client'

import * as React from 'react'
import { GridLayout, getCompactor, type Layout } from 'react-grid-layout'
import 'react-grid-layout/css/styles.css'
import { ArrowDown, ArrowUp, Plus, X } from 'lucide-react'
import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { useT } from '@/components/shared/i18n-provider'
import { letterBlockLabel } from './words'
import type { LetterBlock, LetterCatalog, LetterPlace } from './design-api'
import {
  addBlock,
  arrange,
  COLUMNS,
  MAX_H,
  moveToZone,
  nudge,
  placesOf,
  removeBlock,
  zoneBlocks,
  type Zone,
} from './letter-ops'

/** The text width of the page in mm (DIN 5008 Form B): what 12 columns are. */
const TEXT_WIDTH_MM = 165
/**
 * A dragged or resized block stops at its neighbours instead of pushing them
 * away. The library's default pushes, which silently rearranged a block the
 * drag only passed over.
 */
const STAY_PUT = getCompactor(null, false, true)
const ARROWS: Record<string, [number, number]> = {
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0],
  ArrowUp: [0, -1],
  ArrowDown: [0, 1],
}

function useWidth(initial: number) {
  const ref = React.useRef<HTMLDivElement>(null)
  const [width, setWidth] = React.useState(initial)
  React.useEffect(() => {
    const element = ref.current
    if (!element || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width > 0) setWidth(entry.contentRect.width)
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  return [ref, width] as const
}

const same = (a: LetterPlace, b: LetterPlace) => a.x === b.x && a.y === b.y && a.w === b.w && a.h === b.h

/**
 * The page as a designer (DD2): drag and resize the blocks above and below
 * the items table. The address block, the table and the footer have their
 * place already. What it looks like printed is the preview's job; this only
 * says where things go.
 *
 * Keyboard: the arrow keys move the focused block, Shift with them resizes it.
 */
export function LetterCanvas({
  blocks,
  catalog,
  standard,
  required,
  canEdit,
  onChange,
}: {
  blocks: LetterBlock[]
  catalog: LetterCatalog
  /** The standard page of the previewed document: where an added block goes. */
  standard: LetterBlock[]
  /** Block types the previewed document cannot do without. */
  required: string[]
  canEdit: boolean
  onChange: (blocks: LetterBlock[]) => void
}) {
  const t = useT()
  const [ref, width] = useWidth(600)
  const [taken, setTaken] = React.useState(false)
  const rowHeight = Math.max(14, (width * catalog.grid.row_mm) / TEXT_WIDTH_MM)
  const info = (type: string) => catalog.blocks.find((b) => b.type === type)
  const label = (type: string) => letterBlockLabel(type, info(type)?.label ?? type, t)
  const has = (type: string) => blocks.some((b) => b.type === type)
  const missing = catalog.blocks.filter((b) => !has(b.type))

  const change = (next: LetterBlock[]) => {
    setTaken(false)
    onChange(next)
  }

  const bar = (type: string, note: string, className: string) =>
    has(type) && (
      <div
        data-testid={`fixed-${type}`}
        className={cn(
          'flex items-center justify-between gap-2 rounded border border-dashed border-border bg-bg-secondary px-2 text-xs text-text-tertiary',
          className,
        )}
      >
        <span>
          <span className="font-medium text-text-secondary">{label(type)}</span> · {note}
        </span>
        {canEdit && removeButton(blocks.find((b) => b.type === type)!)}
      </div>
    )

  // A block the previewed document cannot do without offers no way out.
  const removeButton = (block: LetterBlock) => !required.includes(block.type) && (
    <button
      type="button"
      className="no-drag rounded p-0.5 text-text-tertiary hover:bg-bg-hover hover:text-text-primary"
      aria-label={t('dz.doc.remove', { block: label(block.type) })}
      onClick={() => change(removeBlock(blocks, block.id))}
    >
      <X className="h-3 w-3" />
    </button>
  )

  const zoneView = (zone: Zone) => {
    const own = zoneBlocks(blocks, zone)
    const places = placesOf(own)
    const apply = (layout: Layout) => {
      const next = Object.fromEntries(layout.map((l) => [l.i, { x: l.x, y: l.y, w: l.w, h: l.h }]))
      // A click that moved nothing is not a change.
      if (own.every((b) => !next[b.id] || same(next[b.id], places[b.id]))) return
      change(arrange(blocks, zone, next))
    }
    const key = (block: LetterBlock) => (event: React.KeyboardEvent) => {
      const step = ARROWS[event.key]
      if (!canEdit || !step || event.target !== event.currentTarget) return
      event.preventDefault()
      const [x, y] = step
      const next = nudge(blocks, zone, block.id, event.shiftKey ? { w: x, h: y } : { x, y })
      if (next) change(next)
      else setTaken(true)
    }
    return (
      <section aria-label={t(zone === 'above' ? 'dz.doc.above' : 'dz.doc.below')} data-testid={`zone-${zone}`}>
        <h4 className="mb-1 text-[11px] font-medium uppercase tracking-wide text-text-tertiary">
          {t(zone === 'above' ? 'dz.doc.above' : 'dz.doc.below')}
        </h4>
        {own.length === 0 ? (
          <p className="rounded border border-dashed border-border px-2 py-3 text-xs text-text-tertiary">
            {t('dz.doc.zoneEmpty')}
          </p>
        ) : (
          <GridLayout
            width={width}
            className="letter-grid rounded bg-bg-primary text-text-secondary"
            gridConfig={{ cols: COLUMNS, rowHeight, margin: [0, 0], containerPadding: [0, 0] }}
            compactor={STAY_PUT}
            dragConfig={{ enabled: canEdit, cancel: '.no-drag' }}
            resizeConfig={{ enabled: canEdit, handles: ['se', 'e'] }}
            layout={own.map((b) => ({ i: b.id, ...places[b.id], maxH: MAX_H }))}
            onDragStop={apply}
            onResizeStop={apply}
          >
            {own.map((block) => (
              <div
                key={block.id}
                tabIndex={0}
                data-testid={`block-${block.type}`}
                data-place={`${places[block.id].x},${places[block.id].y},${places[block.id].w},${places[block.id].h}`}
                aria-label={label(block.type)}
                onKeyDown={key(block)}
                className={cn(
                  'flex items-start justify-between gap-1 overflow-hidden rounded border border-border bg-bg-secondary px-2 py-0.5 text-xs text-text-primary focus:outline focus:outline-2 focus:outline-accent',
                  canEdit && 'cursor-move',
                )}
              >
                <span className="truncate">
                  {label(block.type)}
                  {required.includes(block.type) && <span className="text-text-tertiary"> · {t('dz.doc.required')}</span>}
                </span>
                {canEdit && (
                  <span className="flex shrink-0 items-center">
                    <button
                      type="button"
                      className="no-drag rounded p-0.5 text-text-tertiary hover:bg-bg-hover hover:text-text-primary"
                      aria-label={t(zone === 'above' ? 'dz.doc.moveBelow' : 'dz.doc.moveAbove', { block: label(block.type) })}
                      onClick={() => change(moveToZone(blocks, block.id, zone === 'above' ? 'below' : 'above'))}
                    >
                      {zone === 'above' ? <ArrowDown className="h-3 w-3" /> : <ArrowUp className="h-3 w-3" />}
                    </button>
                    {removeButton(block)}
                  </span>
                )}
              </div>
            ))}
          </GridLayout>
        )}
      </section>
    )
  }

  return (
    <div className="space-y-2" data-testid="letter-canvas">
      <div ref={ref} className="max-w-[640px] space-y-2">
        {bar('letterhead', t('dz.doc.fixedAddress'), 'h-20')}
        {zoneView('above')}
        {bar('items_table', t('dz.doc.fixedTable'), 'h-14')}
        {zoneView('below')}
        {bar('footer_columns', t('dz.doc.fixedFooter'), 'h-10')}
      </div>
      {taken && (
        <p role="status" className="text-xs text-status-warning">
          {t('dz.doc.taken')}
        </p>
      )}
      {canEdit && missing.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-text-secondary">{t('dz.doc.add')}</span>
          {missing.map((b) => (
            <Button key={b.type} size="sm" variant="secondary" onClick={() => change(addBlock(blocks, standard, b.type))}>
              <Plus className="h-3 w-3" /> {label(b.type)}
            </Button>
          ))}
        </div>
      )}
      <p className="text-[11px] text-text-tertiary">{t('dz.doc.canvasNote')}</p>
    </div>
  )
}
