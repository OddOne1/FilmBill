'use client'

import * as React from 'react'
import { ArrowDown, ArrowUp, GripVertical } from 'lucide-react'
import { useT } from '@/components/shared/i18n-provider'
import { walk, type Layout } from '@/components/design/layout-ops'
import type { PageOnScreen } from '@/components/design/preview-pane'
import { gapsFor, isAdded, placeSection, type Gap } from './sheet-form-ops'

/**
 * The added sections, movable on the preview itself (Mathias, 2027-01-01):
 * each has a small handle to drag it to another place on the page, and two
 * arrows that move it one place. The layout's own sections have none.
 */
export function PlaceOverlay({
  page,
  layout,
  onChange,
  seen,
}: {
  page: PageOnScreen
  layout: Layout
  onChange: (change: (current: Layout) => Layout) => void
  /** The added sections the page has shown before; the overlay comes and goes
   *  with each new rendering, so its owner remembers. */
  seen: React.MutableRefObject<Set<string> | null>
}) {
  const t = useT()
  const ref = React.useRef<HTMLDivElement>(null)
  const [drag, setDrag] = React.useState<{ id: string; gap: Gap; y: number } | null>(null)
  const added = walk(layout.rows)
    .map((entry) => entry.block)
    .filter(isAdded)

  const find = (attribute: 'data-block-id' | 'data-row-id', id: string) => page.doc.querySelector(`[${attribute}="${CSS_escape(id)}"]`)
  /** Screen pixels from the top of the page to a gap; null when the page does not show it yet. */
  const gapY = (gap: Gap): number | null => {
    const next = gap.before ? find('data-row-id', gap.before) : null
    if (next) return next.getBoundingClientRect().top * page.scale
    const previous = gap.after ? find('data-row-id', gap.after) : null
    return previous ? previous.getBoundingClientRect().bottom * page.scale : null
  }

  // A section just added is at the end of a long page: show it.
  React.useEffect(() => {
    const shown = added.filter((b) => find('data-block-id', b.id))
    if (seen.current) {
      const fresh = shown.find((b) => !seen.current!.has(b.id))
      const element = fresh && find('data-block-id', fresh.id)
      if (element) page.box.scrollTop = Math.max(element.getBoundingClientRect().top * page.scale - 80, 0)
    }
    seen.current = new Set(shown.map((b) => b.id))
    // Once per rendered page.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page.doc])

  const move = (id: string, gap: Gap) => onChange((current) => placeSection(current, id, gap))

  const nearest = (id: string, clientY: number) => {
    const y = clientY - (ref.current?.getBoundingClientRect().top ?? 0)
    let best: { gap: Gap; y: number } | null = null
    for (const gap of gapsFor(layout, id).gaps) {
      const at = gapY(gap)
      if (at !== null && (!best || Math.abs(at - y) < Math.abs(best.y - y))) best = { gap, y: at }
    }
    return best
  }

  const onPointerMove = (event: React.PointerEvent) => {
    if (!drag) return
    // Near the edge of the box the page scrolls along.
    const box = page.box.getBoundingClientRect()
    if (event.clientY < box.top + 48) page.box.scrollTop -= 16
    else if (event.clientY > box.bottom - 48) page.box.scrollTop += 16
    const target = nearest(drag.id, event.clientY)
    if (target) setDrag({ id: drag.id, ...target })
  }

  const drop = () => {
    if (drag) move(drag.id, drag.gap)
    setDrag(null)
  }

  return (
    <div ref={ref} className="pointer-events-none absolute inset-0" data-testid="place-overlay">
      {added.map((block) => {
        const element = find('data-block-id', block.id)
        if (!element) return null
        const rect = element.getBoundingClientRect()
        const { gaps, current } = gapsFor(layout, block.id)
        const name = block.title?.source === 'manual' ? block.title.text : block.type === 'custom_table' ? t('cs.fm.table') : t('cs.fm.text')
        const button = 'pointer-events-auto flex h-6 min-w-6 items-center justify-center rounded text-white hover:bg-white/20 disabled:opacity-40'
        return (
          <div
            key={block.id}
            data-testid={`place-${block.id}`}
            className="absolute rounded border-2 border-dashed border-accent"
            style={{ left: rect.left * page.scale, top: rect.top * page.scale, width: rect.width * page.scale, height: Math.max(rect.height * page.scale, 24) }}
          >
            <div className="absolute right-0 top-0 flex items-center gap-0.5 rounded-bl rounded-tr bg-accent px-0.5">
              <button
                type="button"
                className={`${button} cursor-grab touch-none gap-0.5 px-1 text-[11px]`}
                aria-label={t('cs.fm.drag', { name })}
                onPointerDown={(e) => {
                  e.currentTarget.setPointerCapture?.(e.pointerId)
                  const at = gaps[current]
                  if (at) setDrag({ id: block.id, gap: at, y: gapY(at) ?? rect.top * page.scale })
                }}
                onPointerMove={onPointerMove}
                onPointerUp={drop}
                onPointerCancel={() => setDrag(null)}
              >
                <GripVertical className="h-3.5 w-3.5" /> {t('cs.fm.move')}
              </button>
              <button
                type="button"
                className={button}
                aria-label={t('cs.fm.up', { name })}
                title={current <= 0 ? t('cs.fm.atTop') : t('cs.fm.up', { name })}
                disabled={current <= 0}
                onClick={() => move(block.id, gaps[current - 1])}
              >
                <ArrowUp className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                className={button}
                aria-label={t('cs.fm.down', { name })}
                title={current >= gaps.length - 1 ? t('cs.fm.atBottom') : t('cs.fm.down', { name })}
                disabled={current >= gaps.length - 1}
                onClick={() => move(block.id, gaps[current + 1])}
              >
                <ArrowDown className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )
      })}
      {drag && <div data-testid="place-line" className="absolute left-0 right-0 h-1 -translate-y-1/2 rounded bg-accent" style={{ top: drag.y }} />}
    </div>
  )
}

/** Block and row ids are plain words and digits; quotes and backslashes are all a selector minds. */
function CSS_escape(value: string): string {
  return value.replace(/["\\]/g, '\\$&')
}
