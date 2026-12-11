'use client'

import * as React from 'react'
import { Archive, ChevronRight, Copy, ImageIcon } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { useT, type TranslateFn } from '@/components/shared/i18n-provider'
import { blockLabel } from './words'
import { AssetLibrary } from './asset-library'
import { BlockSettings } from './block-settings'
import { Canvas, startDrag, type DragPayload } from './canvas'
import { Field, NumberInput, fieldClass } from './fields'
import {
  ancestors,
  childrenOf,
  findBlock,
  insertBlock,
  intoContainerTarget,
  isContainer,
  keyboardTarget,
  moveBlock,
  newId,
  removeBlock,
  updateBlock,
  type Block,
  type BlockFrame,
  type BlockWidth,
  type KeyboardMove,
  type Layout,
  type Page,
  type Target,
} from './layout-ops'
import { PreviewPane, type PreviewSource } from './preview-pane'
import type { MessageKey } from '@/lib/i18n/keys'
import { RestoreButton, useUnsavedGuard } from './themes-tab'
import {
  automaticTitle,
  designApi,
  errorText,
  freshBlock,
  layoutOf,
  type AssetResponse,
  type Catalog,
  type LayoutCheck,
  type LayoutResponse,
  type SampleSize,
  type ThemeResponse,
} from './design-api'

/**
 * C1: the same editor for a call sheet ("sheet mode"). The call sheet keeps
 * its own copy of a layout, saves it through its own route, previews it with
 * the production's REAL data, and adds the data-bound controls (overrides,
 * hiding, the people) under the block settings. Nothing here is copied: the
 * call sheet passes these in and the editor stays one component.
 */
export interface SheetMode {
  /** Drawn instead of the layout's name and theme fields. */
  toolbar?: React.ReactNode
  /** Saves the layout; resolves to the saved state (a sheet's rows as a layout). */
  save: (layout: Layout) => Promise<LayoutResponse>
  /** The call sheet's preview routes (real data, no sample size). */
  previewSource: PreviewSource
  /** Changes when the data behind the page changed (an override, a strip edit). */
  refreshToken?: string | number
  /** Why everything is read-only, when it is (rule 17c). */
  readOnlyReason?: string
  /** The sheet's days, for blocks bound to a day. */
  dayOptions?: { value: string; label: string }[]
  /** More settings for the selected block: the data it shows and its overrides. */
  blockExtras?: (block: Block, edit: (change: (b: Block) => void) => void, layout: Layout) => React.ReactNode
  /** A word on a block in the canvas ("Changed"). */
  marks?: Record<string, string>
  /** Select this block (a warning's or a change's jump link); `n` repeats a request. */
  selectRequest?: { id: string; n: number } | null
}

/** How long typing waits before the engine is asked about the new state. */
const CHECK_DEBOUNCE_MS = 300

/** The container a block could step into with the keyboard: the block just
 *  before it in its row, or the last block of the row above. */
function containerBefore(layout: Layout, id: string): Block | null {
  const found = findBlock(layout, id)
  if (!found || found.location.rowIndex === -1) return null
  const { parentId, rowIndex, index } = found.location
  const rows = parentId === null ? layout.rows : findBlock(layout, parentId)?.block.rows ?? []
  const candidates = [rows[rowIndex]?.blocks[index - 1], rowIndex > 0 ? rows[rowIndex - 1].blocks.at(-1) : undefined]
  return candidates.find((b): b is Block => !!b && isContainer(b)) ?? null
}

export function LayoutEditor({
  saved,
  catalog,
  themes,
  canEdit,
  onSaved,
  onDirtyChange,
  sheet,
}: {
  saved: LayoutResponse
  catalog: Catalog
  themes: ThemeResponse[]
  canEdit: boolean
  onSaved: (layout: LayoutResponse) => void
  onDirtyChange?: (dirty: boolean) => void
  sheet?: SheetMode
}) {
  const t = useT()
  const readOnly = !canEdit || !saved.is_active
  const [layout, setLayoutState] = React.useState<Layout>(() => layoutOf(saved))
  const [name, setName] = React.useState(saved.name)
  const [themeId, setThemeId] = React.useState<string | null>(saved.theme_id)
  const [check, setCheck] = React.useState<LayoutCheck | null>(null)
  const [selectedId, setSelectedId] = React.useState<string | null>(null)
  const [refusal, setRefusal] = React.useState<string | null>(null)
  const [message, setMessage] = React.useState<{ kind: 'ok' | 'error'; text: string } | null>(null)
  const [saving, setSaving] = React.useState(false)
  const [sampleSize, setSampleSize] = React.useState<SampleSize>(10)
  const [snapMm, setSnapMm] = React.useState(1)
  const [assets, setAssets] = React.useState<AssetResponse[]>([])
  const [library, setLibrary] = React.useState<{ open: boolean; resolve?: (a: AssetResponse | null) => void }>({ open: false })
  const dragging = React.useRef<DragPayload | null>(null)

  // The latest layout and its verdict, for the queue below (a closure would
  // see the layout from when the move was asked for, not when it runs).
  const layoutRef = React.useRef(layout)
  const checkRef = React.useRef<{ key: string; result: LayoutCheck } | null>(null)
  const setLayout = (next: Layout) => {
    layoutRef.current = next
    setLayoutState(next)
  }

  const savedState = React.useMemo(
    () => JSON.stringify({ name: saved.name, theme: saved.theme_id, ...layoutOf(saved) }),
    [saved],
  )
  const dirty = JSON.stringify({ name, theme: themeId, ...layout }) !== savedState
  useUnsavedGuard(dirty && !readOnly)
  React.useEffect(() => onDirtyChange?.(dirty && !readOnly), [dirty, readOnly, onDirtyChange])
  const selectRequest = sheet?.selectRequest
  React.useEffect(() => {
    if (selectRequest) setSelectedId(selectRequest.id)
  }, [selectRequest])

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

  // ── The engine's verdict on what is on screen (widths, growing, problems)
  const layoutKey = JSON.stringify(layout)
  React.useEffect(() => {
    if (checkRef.current?.key === layoutKey) {
      setCheck(checkRef.current.result)
      return
    }
    const timer = window.setTimeout(() => {
      const key = layoutKey
      designApi
        .check(layoutRef.current)
        .then((result) => {
          checkRef.current = { key, result }
          if (JSON.stringify(layoutRef.current) === key) setCheck(result)
        })
        .catch(() => {
          /* an unknown verdict never blocks anything (rule 17c); saving asks again */
        })
    }, CHECK_DEBOUNCE_MS)
    return () => window.clearTimeout(timer)
  }, [layoutKey])

  // ── Structural changes: asked of the engine BEFORE they are applied ──────
  const queue = React.useRef<Promise<void>>(Promise.resolve())
  const structural = React.useCallback((make: (current: Layout) => Layout | null, select?: string) => {
    queue.current = queue.current.then(async () => {
      const current = layoutRef.current
      const candidate = make(current)
      if (!candidate) return
      const currentKey = JSON.stringify(current)
      let before: LayoutCheck | null = checkRef.current?.key === currentKey ? checkRef.current.result : null
      let after: LayoutCheck
      try {
        ;[before, after] = await Promise.all([before ? Promise.resolve(before) : designApi.check(current), designApi.check(candidate)])
      } catch {
        // The engine could not be asked; the move goes ahead and the save
        // is checked anyway — an unknown answer never blocks (rule 17c).
        setRefusal(null)
        setLayout(candidate)
        if (select) setSelectedId(select)
        return
      }
      checkRef.current = { key: JSON.stringify(candidate), result: after }
      const known = new Set((before?.problems ?? []).map((p) => p.message))
      const fresh = after.problems.filter((p) => !known.has(p.message))
      if (fresh.length > 0) {
        setRefusal(fresh.map((p) => p.message).join(' '))
        return
      }
      setRefusal(null)
      setLayout(candidate)
      setCheck(after)
      if (select) setSelectedId(select)
    })
    return queue.current
  }, [])

  const edit = (id: string, change: (block: Block) => void) => setLayout(updateBlock(layoutRef.current, id, change))

  const onDrop = (payload: DragPayload, target: Target) => {
    if (readOnly) return
    if (payload.kind === 'new') {
      const block = freshBlock(catalog, payload.type, newId, payload.mode)
      if (target.kind === 'free') block.frame = { x: target.x, y: target.y, w: 40, h: 15 }
      void structural((l) => insertBlock(l, block, target), block.id)
    } else {
      void structural((l) => moveBlock(l, payload.id, target), payload.id)
    }
  }

  const add = (type: string, mode?: 'flow' | 'free') => {
    const block = freshBlock(catalog, type, newId, mode)
    void structural((l) => {
      // Into the selected flow container, else after the selected block's row, else at the end.
      const sel = selectedId ? findBlock(l, selectedId) : null
      if (sel && isContainer(sel.block)) {
        const t = intoContainerTarget(l, sel.block.id)
        if (t?.kind === 'free') block.frame = { x: 0, y: 0, w: 40, h: 15 }
        if (t) return insertBlock(l, block, t)
      }
      if (sel && sel.location.rowIndex !== -1) {
        return insertBlock(l, block, { kind: 'newRow', parentId: sel.location.parentId, rowIndex: sel.location.rowIndex + 1 })
      }
      return insertBlock(l, block, { kind: 'newRow', parentId: null, rowIndex: l.rows.length })
    }, block.id)
  }

  const pickImage = () =>
    new Promise<AssetResponse | null>((resolve) => {
      setLibrary({ open: true, resolve })
    })

  const save = async () => {
    setSaving(true)
    setMessage(null)
    try {
      const result = sheet
        ? await sheet.save(layoutRef.current)
        : await designApi.updateLayout(saved.id, {
            name: name.trim(),
            theme_id: themeId,
            page: layout.page,
            rows: layout.rows,
            expected_version: saved.version,
          })
      setMessage({ kind: 'ok', text: t('dz.e.saved') })
      onSaved(result)
    } catch (e) {
      setMessage({ kind: 'error', text: errorText(e, t('dz.e.saveFailed')) })
    } finally {
      setSaving(false)
    }
  }

  const act = async (what: () => Promise<LayoutResponse>, ok: string, fallback: string) => {
    setMessage(null)
    try {
      const result = await what()
      setMessage({ kind: 'ok', text: ok })
      onSaved(result)
    } catch (e) {
      setMessage({ kind: 'error', text: errorText(e, fallback) })
    }
  }

  const selected = selectedId ? findBlock(layout, selectedId) : null
  const trail = selectedId ? ancestors(layout, selectedId) : []

  // Arrow keys nudge a block inside a free frame (1 mm, Shift 5 mm).
  const onKeyDown = (event: React.KeyboardEvent) => {
    if (readOnly || !selected || selected.location.rowIndex !== -1) return
    if ((event.target as HTMLElement).closest('input,select,textarea,[contenteditable="true"]')) return
    const step = event.shiftKey ? 5 : 1
    const d = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[event.key]
    if (!d) return
    event.preventDefault()
    const frame = selected.block.frame ?? { x: 0, y: 0, w: 20, h: 10 }
    void structural((l) =>
      moveBlock(l, selected.block.id, {
        kind: 'free',
        parentId: selected.location.parentId!,
        x: Math.max(frame.x + d[0], 0),
        y: Math.max(frame.y + d[1], 0),
      }),
    )
  }

  const setFrame = (id: string, frame: BlockFrame) =>
    void structural((l) => updateBlock(l, id, (b) => void (b.frame = frame)))

  const previewBody = React.useMemo(
    () => ({ page: layout.page, rows: layout.rows, theme_id: themeId }),
    [layout, themeId],
  )
  const page = layout.page
  const setPage = (change: Partial<Page>) => setLayout({ ...layoutRef.current, page: { ...layoutRef.current.page, ...change } })

  return (
    <div className="space-y-3" onKeyDown={onKeyDown}>
      {readOnly && (
        <p className="rounded border border-border bg-bg-secondary px-3 py-2 text-xs text-text-secondary">
          {sheet?.readOnlyReason
            ? sheet.readOnlyReason
            : saved.is_active
              ? t('dz.e.readOnly')
              : t('dz.e.archivedNote')}
        </p>
      )}
      <div className="flex flex-wrap items-end gap-2">
        {sheet ? (
          sheet.toolbar
        ) : (
        <>
        <Field label={t('dz.name')} className="min-w-[14rem] flex-1">
          <input className={fieldClass} value={name} disabled={readOnly} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label={t('dz.e.theme')}>
          <select className={cn(fieldClass, 'w-48')} value={themeId ?? ''} disabled={readOnly} onChange={(e) => setThemeId(e.target.value || null)}>
            <option value="">{t('dz.e.defaultTheme')}</option>
            {themes.map((theme) => (
              <option key={theme.id} value={theme.id}>
                {theme.name}
              </option>
            ))}
          </select>
        </Field>
        </>
        )}
        {!readOnly && (
          <>
            <Button size="sm" onClick={save} disabled={saving || !dirty || !name.trim()}>
              {saving ? t('settings.saving') : t('dz.e.save')}
            </Button>
            <span className={cn('text-xs', dirty ? 'text-status-warning' : 'text-text-tertiary')} data-testid="dirty-mark">
              {dirty ? t('dz.unsavedTag') : t('dz.e.allSaved')}
            </span>
            {!name.trim() && <span className="text-xs text-status-error">{t('dz.e.needsName')}</span>}
          </>
        )}
        <div className="ml-auto flex gap-2">
          <Button size="sm" variant="secondary" onClick={() => setLibrary({ open: true })}>
            <ImageIcon className="h-3.5 w-3.5" /> {t('dz.e.images')}
          </Button>
          {canEdit && saved.is_active && !sheet && (
            <>
              <Button size="sm" variant="secondary" onClick={() => act(() => designApi.duplicateLayout(saved.id), t('dz.e.duplicated'), t('dz.e.duplicateFailed'))}>
                <Copy className="h-3.5 w-3.5" /> {t('dz.duplicate')}
              </Button>
              <Button size="sm" variant="secondary" onClick={() => act(() => designApi.archiveLayout(saved.id), t('dz.e.archived'), t('dz.e.archiveFailed'))}>
                <Archive className="h-3.5 w-3.5" /> {t('dz.archive')}
              </Button>
            </>
          )}
          {canEdit && !saved.is_active && !sheet && <RestoreButton id={saved.id} kind="layout" onDone={() => designApi.layout(saved.id).then(onSaved)} />}
        </div>
      </div>
      {message && (
        <p role={message.kind === 'error' ? 'alert' : 'status'} className={cn('text-xs', message.kind === 'error' ? 'text-status-error' : 'text-status-success')}>
          {message.text}
        </p>
      )}

      {/* Side by side from 1900 px; below that the preview goes under the
          editor at full width, so the canvas keeps room to work in. */}
      <div className="grid gap-3 lg:grid-cols-[8.5rem_minmax(0,1fr)_19rem] min-[1900px]:grid-cols-[8.5rem_minmax(0,1fr)_19rem_minmax(24rem,32rem)]">
        {/* ── Palette ── */}
        <aside className="space-y-2" aria-label={t('dz.e.blocks')}>
          <h3 className="text-xs font-semibold text-text-secondary">{t('dz.e.blocks')}</h3>
          {paletteEntries(catalog, t).map((entry) => (
            <div
              key={entry.key}
              draggable={!readOnly}
              onDragStart={(e) => startDrag(e, { kind: 'new', type: entry.type, mode: entry.mode }, dragging)}
              onDragEnd={() => {
                dragging.current = null
              }}
              data-testid={`palette-${entry.key}`}
              className={cn('rounded border border-border bg-bg-secondary p-1.5 text-xs', !readOnly && 'cursor-grab')}
            >
              <div className="font-medium text-text-primary">{entry.label}</div>
              <div className="text-[10px] text-text-tertiary">{entry.note}</div>
              {!readOnly && (
                <button type="button" className="mt-1 text-[11px] text-accent hover:underline" onClick={() => add(entry.type, entry.mode)}>
                  {selected && isContainer(selected.block) ? t('dz.e.addInto') : selected ? t('dz.e.addBelow') : t('dz.e.addEnd')}
                </button>
              )}
            </div>
          ))}
          <p className="text-[10px] text-text-tertiary">{t('dz.e.dragHint')}</p>
        </aside>

        {/* ── The page ── */}
        <div className="min-w-0 space-y-2">
          <nav aria-label={t('dz.e.whereYouAre')} className="flex flex-wrap items-center gap-1 text-xs text-text-secondary" data-testid="breadcrumb">
            <button type="button" className="hover:underline" onClick={() => setSelectedId(null)}>
              {t('dz.e.page')}
            </button>
            {[...trail, ...(selected ? [selected.block] : [])].map((b) => (
              <React.Fragment key={b.id}>
                <ChevronRight className="h-3 w-3" />
                <button type="button" className={cn('hover:underline', b.id === selectedId && 'font-medium text-text-primary')} onClick={() => setSelectedId(b.id)}>
                  {b.title?.text?.trim() || blockLabel(b.type, catalog.blocks.find((x) => x.type === b.type)?.label ?? b.type, t)}
                </button>
              </React.Fragment>
            ))}
          </nav>
          {refusal && (
            <p role="alert" data-testid="refusal" className="rounded border border-status-error/40 bg-status-error/10 px-2 py-1.5 text-xs text-status-error">
              {refusal}
            </p>
          )}
          <Canvas
            layout={layout}
            check={check}
            catalog={catalog}
            selectedId={selectedId}
            onSelect={setSelectedId}
            onDrop={onDrop}
            onFrame={setFrame}
            readOnly={readOnly}
            dragging={dragging}
            snapMm={snapMm}
            marks={sheet?.marks}
          />
          {(check?.problems ?? []).filter((p) => !p.block_id).length > 0 && (
            <ul className="space-y-0.5 text-xs text-status-error" role="alert">
              {check!.problems.filter((p) => !p.block_id).map((p) => (
                <li key={p.message}>{p.message}</li>
              ))}
            </ul>
          )}
        </div>

        {/* ── Settings: the selected block, or the page ── */}
        <aside className="min-w-0 space-y-3" aria-label={t('settings.title')}>
          {selected ? (
            <>
            <BlockSettings
              key={selected.block.id}
              block={selected.block}
              location={selected.location}
              layout={layout}
              check={check}
              catalog={catalog}
              assets={assets}
              readOnly={readOnly}
              automaticTitle={automaticTitle(catalog, selected.block.type)}
              actions={{
                structural: (make) => void structural(make),
                edit: (change) => edit(selected.block.id, change),
                move: (m: KeyboardMove) => {
                  const target = keyboardTarget(layoutRef.current, selected.block.id, m)
                  if (target) void structural((l) => moveBlock(l, selected.block.id, target))
                },
                into: () => {
                  const container = containerBefore(layoutRef.current, selected.block.id)
                  if (!container) return
                  void structural((l) => {
                    const target = intoContainerTarget(l, container.id)
                    if (!target) return null
                    const moved = moveBlock(l, selected.block.id, target)
                    if (moved && target.kind === 'free') {
                      return updateBlock(moved, selected.block.id, (b) => void (b.frame = b.frame ?? { x: 0, y: 0, w: 40, h: 15 }))
                    }
                    return moved
                  })
                },
                intoBlocked: containerBefore(layout, selected.block.id) ? null : t('dz.e.noContainer'),
                remove: () => {
                  setSelectedId(null)
                  void structural((l) => removeBlock(l, selected.block.id))
                },
                setWidth: (width: BlockWidth) => void structural((l) => updateBlock(l, selected.block.id, (b) => void (b.width = width))),
                setFrame: (frame) => setFrame(selected.block.id, frame),
                pickImage,
                openLibrary: () => setLibrary({ open: true }),
              }}
              dayOptions={sheet?.dayOptions}
            />
            {sheet?.blockExtras?.(selected.block, (change) => edit(selected.block.id, change), layout)}
            </>
          ) : (
            <PageSettings page={page} setPage={setPage} readOnly={readOnly} snapMm={snapMm} setSnapMm={setSnapMm} blockCount={layout.rows.reduce((n, r) => n + r.blocks.reduce((m, b) => m + 1 + countInside(b), 0), 0)} />
          )}
        </aside>

        {/* ── The preview ── */}
        <div className="h-[720px] lg:col-span-3 min-[1900px]:col-span-1 min-[1900px]:h-auto min-[1900px]:min-h-[640px]">
          <PreviewPane
            body={previewBody}
            sampleSize={sampleSize}
            onSampleSize={setSampleSize}
            showSampleSize={!sheet}
            source={sheet?.previewSource}
            refreshToken={sheet?.refreshToken}
          />
        </div>
      </div>

      <AssetLibrary
        open={library.open}
        onOpenChange={(open) => {
          if (!open) {
            library.resolve?.(null)
            setLibrary({ open: false })
          }
        }}
        assets={assets}
        onAssetsChanged={loadAssets}
        canEdit={canEdit}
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

interface PaletteEntry {
  key: string
  type: string
  mode?: 'flow' | 'free'
  label: string
  note: string
}

/** The palette: each block type, the container twice (flow and free). */
function paletteEntries(catalog: Catalog, t: TranslateFn): PaletteEntry[] {
  return catalog.blocks.flatMap((b): PaletteEntry[] =>
    b.type === 'container'
      ? [
          { key: 'container-flow', type: b.type, mode: 'flow', label: t('dz.e.containerFlow'), note: t('dz.e.containerFlowNote') },
          { key: 'container-free', type: b.type, mode: 'free', label: t('dz.e.containerFree'), note: t('dz.e.containerFreeNote') },
        ]
      : [{ key: b.type, type: b.type, label: blockLabel(b.type, b.label, t), note: b.behaviour === 'flowing' ? t('dz.e.noteGrows') : t('dz.e.noteFixed') }],
  )
}

function countInside(block: Block): number {
  return childrenOf(block).reduce((n, b) => n + 1 + countInside(b), 0)
}

function PageSettings({
  page,
  setPage,
  readOnly,
  snapMm,
  setSnapMm,
  blockCount,
}: {
  page: Page
  setPage: (change: Partial<Page>) => void
  readOnly: boolean
  snapMm: number
  setSnapMm: (mm: number) => void
  blockCount: number
}) {
  const t = useT()
  const margins = page.margins_mm
  return (
    <div className="space-y-3 text-sm" data-testid="page-settings">
      <div>
        <h3 className="font-semibold text-text-primary">{t('dz.e.page')}</h3>
        <p className="text-xs text-text-tertiary">
          {t('dz.e.pageSummary', { count: blockCount })}
        </p>
      </div>
      <div className="flex gap-2">
        <Field label={t('dz.e.size')}>
          <select className={fieldClass} value={page.size} disabled={readOnly} onChange={(e) => setPage({ size: e.target.value as Page['size'] })}>
            <option value="A4">A4</option>
            <option value="Letter">Letter</option>
          </select>
        </Field>
        <Field label={t('dz.e.orientation')}>
          <select className={fieldClass} value={page.orientation} disabled={readOnly} onChange={(e) => setPage({ orientation: e.target.value as Page['orientation'] })}>
            <option value="portrait">{t('dz.e.portrait')}</option>
            <option value="landscape">{t('dz.e.landscape')}</option>
          </select>
        </Field>
      </div>
      <div className="grid grid-cols-4 gap-1.5">
        {(['top', 'right', 'bottom', 'left'] as const).map((side) => (
          <Field key={side} label={t(`dz.e.side.${side}` as MessageKey)}>
            <NumberInput
              label={t(`dz.e.margin.${side}` as MessageKey)}
              value={margins[side]}
              min={0}
              max={60}
              disabled={readOnly}
              className="w-full"
              onChange={(v) => setPage({ margins_mm: { ...margins, [side]: v } })}
            />
          </Field>
        ))}
      </div>
      <label className="flex items-center gap-1.5 text-xs text-text-secondary">
        <input type="checkbox" checked={page.page_numbers} disabled={readOnly} onChange={(e) => setPage({ page_numbers: e.target.checked })} />
        {t('dz.e.pageNumbers')}
      </label>
      <div className="flex gap-2">
        <Field label={t('dz.e.colGap')}>
          <NumberInput label={t('dz.e.colGapAria')} value={page.column_gap_mm} min={0} max={30} step={0.5} disabled={readOnly} onChange={(v) => setPage({ column_gap_mm: v })} />
        </Field>
        <Field label={t('dz.e.rowGap')}>
          <NumberInput label={t('dz.e.rowGapAria')} value={page.row_gap_mm} min={0} max={30} step={0.5} disabled={readOnly} onChange={(v) => setPage({ row_gap_mm: v })} />
        </Field>
      </div>
      <Field label={t('dz.e.snap')} hint={t('dz.e.snapHint')}>
        <select className={fieldClass} value={snapMm} onChange={(e) => setSnapMm(Number(e.target.value))}>
          <option value={0.5}>0.5 mm</option>
          <option value={1}>1 mm</option>
          <option value={5}>5 mm</option>
        </select>
      </Field>
    </div>
  )
}

