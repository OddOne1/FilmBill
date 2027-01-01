'use client'

import * as React from 'react'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import { blockLabel } from './words'
import {
  containerMode,
  freeInner,
  isContainer,
  widthLabel,
  type Block,
  type BlockFrame,
  type Layout,
  type Row,
  type Target,
} from './layout-ops'
import type { Catalog, LayoutCheck } from './design-api'

/** Pixels per millimetre on the canvas, at most; less when the column is narrow. */
export const MAX_SCALE = 3

/** What is being dragged: a new block from the palette, or one already placed. */
export type DragPayload = { kind: 'new'; type: string; mode?: 'flow' | 'free' } | { kind: 'move'; id: string }

export const DRAG_MIME = 'application/x-filmbill-block'

interface CanvasProps {
  layout: Layout
  check: LayoutCheck | null
  catalog: Catalog
  selectedId: string | null
  onSelect: (id: string | null) => void
  /** A drop: the editor turns it into a candidate layout and asks the engine. */
  onDrop: (payload: DragPayload, target: Target) => void
  /** A frame child dragged or resized inside its free container. */
  onFrame: (id: string, frame: BlockFrame) => void
  readOnly: boolean
  dragging: React.MutableRefObject<DragPayload | null>
  /** Free-container positions snap to this many mm (an editor setting, not stored). */
  snapMm: number
}

/** Inside the canvas: the props plus the pixels per mm it settled on. */
type Inner = CanvasProps & { scale: number }

function readPayload(event: React.DragEvent, dragging: React.MutableRefObject<DragPayload | null>): DragPayload | null {
  if (dragging.current) return dragging.current
  try {
    const raw = event.dataTransfer?.getData(DRAG_MIME)
    return raw ? (JSON.parse(raw) as DragPayload) : null
  } catch {
    return null
  }
}

export function startDrag(event: React.DragEvent, payload: DragPayload, dragging: React.MutableRefObject<DragPayload | null>) {
  dragging.current = payload
  try {
    event.dataTransfer?.setData(DRAG_MIME, JSON.stringify(payload))
    if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move'
  } catch {
    /* jsdom / old browsers: the ref carries it */
  }
}

/** A place a block can be dropped. Highlights while something is over it. */
function DropZone({
  target,
  props,
  className,
  label,
  children,
}: {
  target: Target
  props: Inner
  className?: string
  label: string
  children?: React.ReactNode
}) {
  const [over, setOver] = React.useState(false)
  if (props.readOnly) return children ? <>{children}</> : null
  return (
    <div
      data-testid="drop-zone"
      data-drop={JSON.stringify(target)}
      aria-label={label}
      onDragOver={(e) => {
        e.preventDefault()
        e.stopPropagation()
        setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault()
        e.stopPropagation()
        setOver(false)
        const payload = readPayload(e, props.dragging)
        props.dragging.current = null
        if (payload) props.onDrop(payload, target)
      }}
      className={cn('transition-colors', over && 'bg-accent/30', className)}
    >
      {children}
    </div>
  )
}

function widthPx(props: Inner, block: Block, fallbackMm: number): number {
  const mm = props.check?.widths_mm?.[block.id]
  return Math.max((mm && mm > 0 ? mm : fallbackMm) * props.scale, 24)
}

function isFlowing(props: Inner, block: Block): boolean {
  const known = props.check?.flowing?.[block.id]
  if (known !== undefined) return known
  const behaviour = props.catalog.blocks.find((b) => b.type === block.type)?.behaviour
  return behaviour === 'flowing'
}

function RowsView({
  rows,
  parentId,
  innerMm,
  props,
}: {
  rows: Row[]
  parentId: string | null
  innerMm: number
  props: Inner
}) {
  const t = useT()
  return (
    <div className="flex flex-col">
      {rows.map((row, r) => (
        <React.Fragment key={row.id}>
          <DropZone
            target={{ kind: 'newRow', parentId, rowIndex: r }}
            props={props}
            label={t('dz.c.newRowBefore', { n: r + 1 })}
            className="h-3 rounded"
          />
          <div className="flex items-stretch" data-testid="canvas-row" data-row-id={row.id}>
            {row.blocks.map((block, i) => (
              <React.Fragment key={block.id}>
                <DropZone
                  target={{ kind: 'inRow', parentId, rowIndex: r, index: i }}
                  props={props}
                  label={t('dz.c.intoRow', { row: r + 1, position: i + 1 })}
                  className="w-1.5 shrink-0 rounded"
                />
                <BlockCard
                  block={block}
                  props={props}
                  fallbackMm={innerMm / row.blocks.length}
                  slot={{ parentId, rowIndex: r, index: i }}
                />
              </React.Fragment>
            ))}
            <DropZone
              target={{ kind: 'inRow', parentId, rowIndex: r, index: row.blocks.length }}
              props={props}
              label={t('dz.c.intoRowEnd', { row: r + 1 })}
              className="w-1.5 shrink-0 rounded"
            />
          </div>
        </React.Fragment>
      ))}
      <DropZone
        target={{ kind: 'newRow', parentId, rowIndex: rows.length }}
        props={props}
        label={rows.length ? t('dz.c.newRowEnd') : t('dz.c.dropHere')}
        className={cn('rounded', rows.length ? 'h-5' : 'flex h-14 items-center justify-center border border-dashed border-border text-[11px] text-text-tertiary')}
      >
        {!rows.length && (props.readOnly ? t('dz.c.empty') : t('dz.c.dropHere'))}
      </DropZone>
    </div>
  )
}

function BlockCard({
  block,
  props,
  fallbackMm,
  slot,
}: {
  block: Block
  props: Inner
  fallbackMm: number
  /** Where this card sits, so a drop ON it means beside it. */
  slot: { parentId: string | null; rowIndex: number; index: number }
}) {
  const t = useT()
  const [side, setSide] = React.useState<'before' | 'after' | null>(null)
  const sideOf = (e: React.DragEvent) => {
    const rect = (e.currentTarget as HTMLElement).getBoundingClientRect()
    return e.clientX < rect.left + rect.width / 2 ? 'before' : 'after'
  }
  const info = props.catalog.blocks.find((b) => b.type === block.type)
  const flowing = isFlowing(props, block)
  const selected = props.selectedId === block.id
  const problem = props.check?.problems?.find((p) => p.block_id === block.id)
  const width = flowing ? undefined : widthPx(props, block, fallbackMm)
  const free = isContainer(block) && containerMode(block) === 'free'
  const typeLabel = blockLabel(block.type, info?.label ?? block.type, t)
  const label = block.title?.text?.trim() || typeLabel
  return (
    <div
      data-testid="canvas-block"
      data-block-id={block.id}
      role="button"
      tabIndex={0}
      aria-pressed={selected}
      aria-label={`${typeLabel}: ${label}`}
      draggable={!props.readOnly}
      onDragStart={(e) => {
        e.stopPropagation()
        startDrag(e, { kind: 'move', id: block.id }, props.dragging)
      }}
      onDragEnd={() => {
        props.dragging.current = null
      }}
      // A drop on the card itself: before it on its left half, after it on
      // its right half — the thin strips between cards are easy to miss.
      onDragOver={(e) => {
        if (props.readOnly) return
        e.preventDefault()
        e.stopPropagation()
        setSide(sideOf(e))
      }}
      onDragLeave={() => setSide(null)}
      onDrop={(e) => {
        if (props.readOnly) return
        e.preventDefault()
        e.stopPropagation()
        const where = sideOf(e)
        setSide(null)
        const payload = readPayload(e, props.dragging)
        props.dragging.current = null
        if (!payload || (payload.kind === 'move' && payload.id === block.id)) return
        props.onDrop(payload, {
          kind: 'inRow',
          parentId: slot.parentId,
          rowIndex: slot.rowIndex,
          index: where === 'before' ? slot.index : slot.index + 1,
        })
      }}
      onClick={(e) => {
        e.stopPropagation()
        props.onSelect(block.id)
      }}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          props.onSelect(block.id)
        }
      }}
      // Its true width when the row has room; squeezed, never sticking out, when
      // the container's padding and the drop strips leave less.
      style={flowing ? undefined : { width, flex: `0 1 ${width}px` }}
      className={cn(
        'min-w-0 rounded border bg-bg-primary p-1.5 text-left text-xs outline-none',
        flowing && 'flex-1',
        selected ? 'border-accent ring-2 ring-accent/40' : 'border-border',
        problem && 'border-status-error',
        !props.readOnly && 'cursor-grab',
        'focus-visible:ring-2 focus-visible:ring-accent/60',
        side === 'before' && 'shadow-[inset_4px_0_0_0_var(--accent,#6366f1)]',
        side === 'after' && 'shadow-[inset_-4px_0_0_0_var(--accent,#6366f1)]',
      )}
    >
      <div className="flex items-center gap-1">
        <span className="truncate font-medium text-text-primary">{label}</span>
        <span className="ml-auto shrink-0 rounded bg-bg-tertiary px-1 text-[10px] text-text-tertiary">
          {flowing ? t('dz.c.grows') : t('dz.c.fixed')} · {free ? `${block.width.value} × ${block.settings.height_mm} mm` : widthLabel(block.width, t)}
        </span>
      </div>
      <div className="text-[10px] text-text-tertiary">{typeLabel}</div>
      {isContainer(block) && !free && (
        <div className="mt-1 rounded border border-dashed border-border p-1" onClick={(e) => e.stopPropagation()}>
          <RowsView
            rows={block.rows ?? []}
            parentId={block.id}
            innerMm={Math.max((props.check?.widths_mm?.[block.id] ?? fallbackMm) - 2 * Number(block.settings.padding_mm ?? 0), 10)}
            props={props}
          />
        </div>
      )}
      {free && <FreeFrame block={block} props={props} />}
    </div>
  )
}

/** A free container: children at exact mm positions, dragged and resized. */
function FreeFrame({ block, props }: { block: Block; props: Inner }) {
  const t = useT()
  const widthMm = Number(props.check?.widths_mm?.[block.id] ?? block.width.value ?? 80)
  const inner = freeInner(block, widthMm)
  const ref = React.useRef<HTMLDivElement>(null)
  const [live, setLive] = React.useState<{ id: string; frame: BlockFrame } | null>(null)
  // The card's padding and border leave a frame a little less than its true
  // width: it draws at the scale that fits, so it never sticks out.
  const room = React.useRef<HTMLDivElement>(null)
  const [available, setAvailable] = React.useState(0)
  React.useEffect(() => {
    const element = room.current
    if (!element || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width > 0) setAvailable(entry.contentRect.width)
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  const scale = available > 0 ? Math.min(props.scale, available / inner.w) : props.scale
  const snap = props.snapMm || 1
  const snapTo = (v: number) => Math.round(v / snap) * snap

  const begin = (event: React.PointerEvent, child: Block, mode: 'move' | 'resize') => {
    if (props.readOnly) return
    event.preventDefault()
    event.stopPropagation()
    props.onSelect(child.id)
    const start = { x: event.clientX, y: event.clientY }
    const origin = child.frame ?? { x: 0, y: 0, w: 20, h: 10 }
    let current = origin
    const moveHandler = (e: PointerEvent) => {
      const dx = (e.clientX - start.x) / scale
      const dy = (e.clientY - start.y) / scale
      current =
        mode === 'move'
          ? { ...origin, x: snapTo(origin.x + dx), y: snapTo(origin.y + dy) }
          : { ...origin, w: Math.max(snapTo(origin.w + dx), 2), h: Math.max(snapTo(origin.h + dy), 2) }
      setLive({ id: child.id, frame: current })
    }
    const up = () => {
      window.removeEventListener('pointermove', moveHandler)
      window.removeEventListener('pointerup', up)
      setLive(null)
      if (current !== origin) props.onFrame(child.id, current)
    }
    window.addEventListener('pointermove', moveHandler)
    window.addEventListener('pointerup', up)
  }

  const body = (
    <div
      ref={ref}
      data-testid="free-frame"
      className="relative mt-1 border border-dashed border-accent/60 bg-[repeating-linear-gradient(0deg,transparent,transparent_14px,rgba(0,0,0,0.04)_15px)]"
      style={{ width: inner.w * scale, height: inner.h * scale }}
      onClick={(e) => e.stopPropagation()}
    >
      {(block.items ?? []).map((child) => {
        const frame = live?.id === child.id ? live.frame : child.frame ?? { x: 0, y: 0, w: 20, h: 10 }
        const selected = props.selectedId === child.id
        return (
          <div
            key={child.id}
            data-testid="frame-child"
            data-block-id={child.id}
            role="button"
            tabIndex={0}
            aria-label={t('dz.c.frameAt', { name: child.title?.text || child.type, x: frame.x, y: frame.y })}
            onPointerDown={(e) => begin(e, child, 'move')}
            onClick={(e) => {
              e.stopPropagation()
              props.onSelect(child.id)
            }}
            className={cn(
              'absolute overflow-hidden rounded border bg-bg-primary/90 p-0.5 text-[10px]',
              selected ? 'border-accent ring-2 ring-accent/40' : 'border-border',
              !props.readOnly && 'cursor-move',
            )}
            style={{ left: frame.x * scale, top: frame.y * scale, width: frame.w * scale, height: frame.h * scale }}
          >
            <span className="truncate">{child.title?.text || blockLabel(child.type, props.catalog.blocks.find((b) => b.type === child.type)?.label ?? child.type, t)}</span>
            {!props.readOnly && (
              <span
                aria-hidden
                onPointerDown={(e) => begin(e, child, 'resize')}
                className="absolute bottom-0 right-0 h-2.5 w-2.5 cursor-nwse-resize bg-accent"
              />
            )}
          </div>
        )
      })}
    </div>
  )
  if (props.readOnly) return <div ref={room}>{body}</div>
  return (
    <div
      ref={room}
      onDragOver={(e) => {
        e.preventDefault()
        e.stopPropagation()
      }}
      onDrop={(e) => {
        e.preventDefault()
        e.stopPropagation()
        const payload = readPayload(e, props.dragging)
        props.dragging.current = null
        if (!payload) return
        const rect = ref.current?.getBoundingClientRect()
        const x = rect ? Math.max(snapTo((e.clientX - rect.left) / scale), 0) : 0
        const y = rect ? Math.max(snapTo((e.clientY - rect.top) / scale), 0) : 0
        props.onDrop(payload, { kind: 'free', parentId: block.id, x, y })
      }}
      data-testid="free-drop"
    >
      {body}
    </div>
  )
}

export function Canvas(props: CanvasProps) {
  const content = props.check?.content_width_mm ?? 186
  const outer = React.useRef<HTMLDivElement>(null)
  const [available, setAvailable] = React.useState(content * MAX_SCALE + 16)
  React.useEffect(() => {
    const element = outer.current
    if (!element || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width > 0) setAvailable(entry.contentRect.width)
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  // Never below 1.6 px/mm: narrower than that a block's name stops fitting,
  // and the canvas scrolls sideways instead.
  const scale = Math.max(1.6, Math.min(MAX_SCALE, (available - 16) / content))
  const inner: Inner = { ...props, scale }
  return (
    <div ref={outer} className="overflow-x-auto" onClick={() => props.onSelect(null)}>
      <div
        data-testid="canvas"
        className="mx-auto rounded border border-border bg-white/5 p-2"
        style={{ width: content * scale + 16 }}
      >
        <RowsView rows={props.layout.rows} parentId={null} innerMm={content} props={inner} />
      </div>
    </div>
  )
}
