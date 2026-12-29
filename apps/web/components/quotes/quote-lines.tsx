'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { AlertTriangle, ArrowDown, ArrowUp, FolderPlus, GripVertical, Library, Plus, Trash2, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Field, fieldClass } from '@/components/design/fields'
import { errorText } from '@/components/design/design-api'
import { CatalogPicker, type PickedEntry } from '@/components/shared/catalog-picker'
import { formatMoney, formatQuantity } from '@/lib/money'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { BlurInput, toApiDecimal, trimZeros } from './quote-inputs'
import { quoteApi, type DocumentApi, type LineUpdate, type QuoteDetail, type QuoteGroup, type QuoteLine } from './quote-api'
import {
  childrenOf,
  destinations,
  dropAt,
  endOf,
  lineCount,
  rowsOf,
  step,
  type Box,
  type Drop,
  type Kind,
  type Row,
  type Target,
} from './quote-tree'

const PERIOD_UNITS = ['day', 'half_day', 'hour', 'night', 'week', 'month', 'flat', 'piece', 'km'] as const

type Act = (call: () => Promise<QuoteDetail>, fallback: string) => Promise<void>

interface DragState {
  kind: Kind
  id: string
  boxes: Box[]
  drop: Drop | null
}

/**
 * Which document type the editor is writing to (I1). Quotes, invoices and
 * credit notes share this editor; the screen that owns it provides its API,
 * and the quote's is the default so nothing that renders it alone changes.
 */
export const DocumentApiContext = React.createContext<DocumentApi>(quoteApi as unknown as DocumentApi)
const useDocumentApi = () => React.useContext(DocumentApiContext)


/**
 * The quote's lines and groups (Q2 Parts 1, 2, 3 and 6).
 *
 * The order is `quote.tree`, the server's one walk that the preview and the
 * PDF are built from too — nothing here sorts. Every change (add, delete,
 * move, pick) is one request whose answer is the whole quote, re-priced by
 * the engine; the sums on screen are the server's strings (rule 2).
 *
 * Moving has two ways, both required: the up / down / "Move to…" controls on
 * every row (touch, mouse and keyboard), and a drag on the handle built on
 * pointer events — not HTML5 drag and drop, which Safari and the iPad make
 * unreliable. A drop point the server would refuse is shown as refused while
 * dragging; letting go there changes nothing and says why in one line.
 */
export function LinesEditor({
  quote,
  editable,
  lockedReason,
  busy,
  act,
}: {
  quote: QuoteDetail
  editable: boolean
  /** Why nothing here can be changed; shown beside every control (17c). */
  lockedReason: string | null
  busy: boolean
  act: Act
}) {
  const t = useT()
  const docApi = useDocumentApi()
  const rows = React.useMemo(() => rowsOf(quote), [quote])
  const [message, setMessage] = React.useState<string | null>(null)
  const [removing, setRemoving] = React.useState<QuoteGroup | null>(null)
  const [picking, setPicking] = React.useState<{ group: string | null } | null>(null)
  const [drag, setDrag] = React.useState<DragState | null>(null)
  const listRef = React.useRef<HTMLDivElement | null>(null)
  const rowEls = React.useRef(new Map<string, HTMLElement>())
  const off = !editable || busy
  const money = (v: string | null | undefined) => formatMoney(v, quote.currency)
  const groupById = React.useMemo(() => new Map(quote.groups.map((g) => [g.id, g])), [quote.groups])
  const lineById = React.useMemo(() => new Map(quote.lines.map((l) => [l.id, l])), [quote.lines])

  const searchPicks = React.useCallback(async (q: string) => (await docApi.pickOptions(quote.id, q)).options, [docApi, quote.id])

  const moveTo = (kind: Kind, id: string, target: Target) => {
    setMessage(null)
    return act(() => docApi.move(quote.id, { kind, id, group_id: target.group_id, index: target.index }), t('ql.moveFailed'))
  }

  const stepBy = (kind: Kind, id: string, direction: -1 | 1) => {
    const outcome = step(quote, rows, kind, id, direction, t)
    if (outcome.ok) void moveTo(kind, id, outcome.target)
    else setMessage(outcome.reason)
  }

  const addLine = (group: string | null) => {
    setMessage(null)
    return act(
      () => docApi.addLine(quote.id, { name: t('ql.newLine'), kind: 'other', period_unit: 'flat', group_id: group }),
      t('ql.lineNotAdded'),
    )
  }

  const addGroup = (parent: string | null) => {
    setMessage(null)
    return act(() => docApi.addGroup(quote.id, { title: parent ? t('ql.newSubgroup') : t('ql.newGroup'), parent_id: parent }), t('ql.groupNotAdded'))
  }

  const removeGroup = (group: QuoteGroup) => {
    setMessage(null)
    if (lineCount(rows, group.id) > 0) {
      setRemoving(group)
      return
    }
    // No line anywhere inside: nothing to ask. Empty sub-groups go with it.
    const hasChildren = childrenOf(rows, group.id).length > 0
    void act(() => docApi.removeGroup(quote.id, group.id, hasChildren ? 'with_lines' : undefined), t('ql.groupNotDeleted'))
  }

  // ── Drag on the handle, with pointer events ──────────────────────────────

  const measure = (): Box[] => {
    const list = listRef.current
    if (!list) return []
    const origin = list.getBoundingClientRect().top
    return rows.flatMap((r) => {
      const el = rowEls.current.get(`${r.kind}:${r.id}`)
      if (!el) return []
      const box = el.getBoundingClientRect()
      return [{ kind: r.kind, id: r.id, top: box.top - origin, bottom: box.bottom - origin }]
    })
  }

  const startDrag = (kind: Kind, id: string, event: React.PointerEvent) => {
    if (off || event.button > 0) return
    event.preventDefault()
    setMessage(null)
    const boxes = measure()
    const origin = () => listRef.current?.getBoundingClientRect().top ?? 0
    let current: DragState = { kind, id, boxes, drop: null }
    setDrag(current)

    const onMove = (e: PointerEvent) => {
      current = { ...current, drop: dropAt(quote, rows, boxes, kind, id, e.clientY - origin(), t) }
      setDrag(current)
    }
    const finish = (commit: boolean) => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
      window.removeEventListener('pointercancel', onCancel)
      window.removeEventListener('keydown', onKey)
      setDrag(null)
      if (!commit || !current.drop) return
      const { outcome } = current.drop
      if (!outcome.ok) setMessage(t('ql.notMoved', { reason: outcome.reason }))
      else if (outcome.target) void moveTo(kind, id, outcome.target)
    }
    const onUp = () => finish(true)
    const onCancel = () => finish(false)
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') finish(false)
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('pointercancel', onCancel)
    window.addEventListener('keydown', onKey)
  }

  const register = (kind: Kind, id: string) => (el: HTMLElement | null) => {
    if (el) rowEls.current.set(`${kind}:${id}`, el)
    else rowEls.current.delete(`${kind}:${id}`)
  }

  const controls = (kind: Kind, id: string, name: string, onRemove: () => void) => (
    <RowControls
      kind={kind}
      id={id}
      name={name}
      off={off}
      reason={lockedReason}
      destinations={editable ? destinations(quote, rows, kind, id, t) : []}
      onStep={(direction) => stepBy(kind, id, direction)}
      onMoveTo={(container) => void moveTo(kind, id, endOf(rows, kind, id, container))}
      onRemove={onRemove}
    />
  )

  const handle = (kind: Kind, id: string, name: string) => (
    <button
      type="button"
      aria-label={t('ql.drag', { name })}
      title={off ? lockedReason ?? undefined : t('ql.dragTip')}
      disabled={off}
      className="ql-handle mt-1.5 flex h-6 w-5 cursor-grab touch-none items-center justify-center rounded text-text-tertiary hover:bg-bg-hover disabled:cursor-default disabled:opacity-40"
      onPointerDown={(e) => startDrag(kind, id, e)}
      onKeyDown={(e) => {
        if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
          e.preventDefault()
          stepBy(kind, id, e.key === 'ArrowUp' ? -1 : 1)
        }
      }}
      data-testid="drag-handle"
    >
      <GripVertical className="h-4 w-4" />
    </button>
  )

  const dragging = (kind: Kind, id: string) => drag?.kind === kind && drag.id === id
  const refused = drag?.drop && !drag.drop.outcome.ok ? drag.drop.outcome.reason : null

  return (
    <section aria-label={t('ql.title')} className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-semibold text-text-primary">{t('ql.title')}</h2>
        {lockedReason && (
          <span className="text-xs text-text-tertiary" data-testid="lines-locked">
            {lockedReason}
          </span>
        )}
      </div>
      {(message || refused) && (
        <p role="status" className="text-xs text-status-warning" data-testid="move-reason">
          {refused ?? message}
        </p>
      )}

      <div className="quote-lines-host">
        <div className="ql-header border-b border-border pb-1 text-xs text-text-tertiary" aria-hidden="true" data-testid="lines-header">
          <span title={t('ql.dragHeader')}>
            <GripVertical className="h-3.5 w-3.5" />
          </span>
          <span>{t('ql.colName')}</span>
          <span>{t('ql.colAmount')}</span>
          <span>{t('ql.colDays')}</span>
          <span>{t('ql.colUnit')}</span>
          <span>{t('ql.colPrice')}</span>
          <span title={t('ql.colDiscountTip')}>{t('ql.colDiscount')}</span>
          <span>{t('ql.colVat')}</span>
          <span className="text-right">{t('ql.colSum')}</span>
          <span title={t('ql.colMoveTip')}>{t('ql.colMove')}</span>
        </div>
        <div ref={listRef} className="relative" data-testid="quote-lines">
          {rows.map((row) => {
            if (row.kind === 'group') {
              const group = groupById.get(row.id)
              if (!group) return null
              const empty = childrenOf(rows, row.id).length === 0
              return (
                <div key={`g:${row.id}`} ref={register('group', row.id)} className={cn(dragging('group', row.id) && 'opacity-40')} data-testid="quote-group">
                  <div className="ql-group border-b border-border bg-bg-secondary/50 py-1.5" style={{ '--ql-depth': `${row.depth}rem` } as React.CSSProperties}>
                    {handle('group', row.id, group.title)}
                    <div className="ql-group-title">
                      {editable ? (
                        <BlurInput
                          label={t('ql.groupLabel', { title: group.title })}
                          value={group.title}
                          className="font-medium"
                          onSave={(title) => void act(() => docApi.updateGroup(quote.id, group.id, { title }), t('ql.groupNotRenamed'))}
                        />
                      ) : (
                        <span className="font-medium">{group.title}</span>
                      )}
                    </div>
                    <span className="ql-group-sum mt-1.5 text-sm font-medium tabular-nums" data-testid="group-subtotal">
                      {money(group.subtotal)}
                    </span>
                    <div className="ql-group-tools flex flex-wrap items-center gap-1">
                      <Button size="sm" variant="ghost" disabled={off} title={off ? lockedReason ?? undefined : undefined} onClick={() => void addLine(group.id)} aria-label={t('ql.addLineTo', { title: group.title })}>
                        <Plus className="h-3.5 w-3.5" /> {t('ql.btnLine')}
                      </Button>
                      <Button size="sm" variant="ghost" disabled={off} title={off ? lockedReason ?? undefined : undefined} onClick={() => setPicking({ group: group.id })} aria-label={t('ql.addCatalogTo', { title: group.title })}>
                        <Library className="h-3.5 w-3.5" /> {t('ql.btnCatalog')}
                      </Button>
                      {row.depth === 0 && (
                        <Button size="sm" variant="ghost" disabled={off} title={off ? lockedReason ?? undefined : undefined} onClick={() => void addGroup(group.id)} aria-label={t('ql.addSubgroupTo', { title: group.title })}>
                          <FolderPlus className="h-3.5 w-3.5" /> {t('ql.btnSubgroup')}
                        </Button>
                      )}
                    </div>
                    {controls('group', row.id, group.title, () => removeGroup(group))}
                  </div>
                  {empty && (
                    <p className="border-b border-border py-1.5 text-xs italic text-text-tertiary" style={{ paddingLeft: `${row.depth + 1.75}rem` }} data-testid="group-empty">
                      {t('ql.groupEmpty')}
                    </p>
                  )}
                </div>
              )
            }
            const line = lineById.get(row.id)
            if (!line) return null
            return (
              <div key={`l:${row.id}`} ref={register('line', row.id)} className={cn(dragging('line', row.id) && 'opacity-40')}>
                <LineRow
                  quote={quote}
                  line={line}
                  depth={row.depth}
                  editable={editable}
                  busy={busy}
                  money={money}
                  handle={handle('line', line.id, line.name)}
                  controls={controls('line', line.id, line.name, () => {
                    setMessage(null)
                    void act(() => docApi.removeLine(quote.id, line.id), t('ql.lineNotDeleted'))
                  })}
                  onUpdate={(body) =>
                    void act(() => docApi.updateLine(quote.id, line.id, body), t('ql.lineNotChanged', { name: line.name }))
                  }
                />
              </div>
            )
          })}
          {rows.length === 0 && (
            <p className="py-3 text-sm text-text-secondary" data-testid="quote-empty">
              {t('ql.empty')}
            </p>
          )}
          {drag?.drop?.line && (
            <div
              aria-hidden="true"
              data-testid="drop-indicator"
              data-refused={refused ? 'true' : 'false'}
              className={cn('pointer-events-none absolute right-0 h-0.5 rounded', refused ? 'bg-status-error' : 'bg-accent')}
              style={{ top: drag.drop.line.y - 1, left: `${drag.drop.line.depth + 1.5}rem` }}
            />
          )}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2 pt-1">
        <Button size="sm" variant="secondary" disabled={off} title={off ? lockedReason ?? undefined : undefined} onClick={() => void addLine(null)} data-testid="add-line-end">
          <Plus className="h-3.5 w-3.5" /> {t('ql.addLine')}
        </Button>
        <Button size="sm" variant="secondary" disabled={off} title={off ? lockedReason ?? undefined : undefined} onClick={() => setPicking({ group: null })} data-testid="add-from-catalog">
          <Library className="h-3.5 w-3.5" /> {t('ql.addFromCatalog')}
        </Button>
        <Button size="sm" variant="secondary" disabled={off} title={off ? lockedReason ?? undefined : undefined} onClick={() => void addGroup(null)} data-testid="add-group">
          <FolderPlus className="h-3.5 w-3.5" /> {t('ql.addGroup')}
        </Button>
        {!editable && lockedReason && <span className="text-xs text-text-tertiary">{lockedReason}</span>}
      </div>

      <Adjustments quote={quote} editable={editable} off={off} lockedReason={lockedReason} act={act} />

      {removing && (
        <RemoveGroupDialog
          group={removing}
          lines={lineCount(rows, removing.id)}
          busy={busy}
          onClose={() => setRemoving(null)}
          onChoose={(mode) => {
            const group = removing
            setRemoving(null)
            void act(() => docApi.removeGroup(quote.id, group.id, mode), t('ql.groupNotDeleted'))
          }}
        />
      )}
      <CatalogPicker
        open={picking !== null}
        onOpenChange={(open) => !open && setPicking(null)}
        title={picking?.group ? t('ql.pickTitleGroup', { title: groupById.get(picking.group)?.title ?? t('ql.pickFallback') }) : t('ql.addFromCatalog')}
        description={t('ql.pickDesc')}
        currency={quote.currency}
        search={searchPicks}
        onAdd={async (picks: PickedEntry[], days: string | null) => {
          const target = picking?.group ?? null
          let next: QuoteDetail
          try {
            next = await docApi.pick(quote.id, { group_id: target, days, picks })
          } catch (e) {
            throw new Error(errorText(e, t('ql.entriesNotAdded')))
          }
          await act(async () => next, t('ql.entriesNotAdded'))
        }}
      />
    </section>
  )
}

/** Up, down, "Move to…" and delete: the way to move that always works. */
function RowControls({
  kind,
  id,
  name,
  off,
  reason,
  destinations: places,
  onStep,
  onMoveTo,
  onRemove,
}: {
  kind: Kind
  id: string
  name: string
  off: boolean
  reason: string | null
  destinations: { group_id: string | null; label: string }[]
  onStep: (direction: -1 | 1) => void
  onMoveTo: (container: string | null) => void
  onRemove: () => void
}) {
  const t = useT()
  const why = off ? reason ?? undefined : undefined
  const icon = 'rounded p-1 text-text-tertiary hover:bg-bg-hover disabled:opacity-40 disabled:hover:bg-transparent'
  return (
    <div className="ql-actions flex items-center gap-0.5" data-row-kind={kind} data-row-id={id}>
      <button type="button" className={icon} aria-label={t('ql.moveUpOf', { name })} title={why ?? t('ql.up')} disabled={off} onClick={() => onStep(-1)}>
        <ArrowUp className="h-3.5 w-3.5" />
      </button>
      <button type="button" className={icon} aria-label={t('ql.moveDownOf', { name })} title={why ?? t('ql.down')} disabled={off} onClick={() => onStep(1)}>
        <ArrowDown className="h-3.5 w-3.5" />
      </button>
      <select
        aria-label={t('ql.moveToOf', { name })}
        title={why ?? t('ql.moveToGroup')}
        disabled={off || places.length === 0}
        value=""
        className={cn(fieldClass, 'h-7 w-[5.5rem] px-1 text-xs')}
        onChange={(e) => {
          if (e.target.value === '') return
          onMoveTo(e.target.value === 'top' ? null : e.target.value)
        }}
      >
        <option value="">{t('ql.moveToOpt')}</option>
        {places.map((p) => (
          <option key={p.group_id ?? 'top'} value={p.group_id ?? 'top'}>
            {p.label}
          </option>
        ))}
      </select>
      <button type="button" className={icon} aria-label={t('ql.deleteOf', { name })} title={why ?? t('common.delete')} disabled={off} onClick={onRemove}>
        <Trash2 className="h-3.5 w-3.5" />
      </button>
    </div>
  )
}

/** Deleting a group with lines asks one question with two answers. */
function RemoveGroupDialog({
  group,
  lines,
  busy,
  onClose,
  onChoose,
}: {
  group: QuoteGroup
  lines: number
  busy: boolean
  onClose: () => void
  onChoose: (mode: 'with_lines' | 'keep_lines') => void
}) {
  const t = useT()
  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(30rem,94vw)] -translate-x-1/2 -translate-y-1/2 space-y-3 rounded-lg border border-border bg-bg-primary p-4 shadow-xl">
          <div className="flex items-center gap-2">
            <Dialog.Title className="text-sm font-semibold text-text-primary">{t('ql.rmTitle', { title: group.title })}</Dialog.Title>
            <Dialog.Close className="ml-auto rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label={t('common.close')}>
              <X className="h-4 w-4" />
            </Dialog.Close>
          </div>
          <Dialog.Description className="text-xs text-text-secondary">
            {t('ql.rmText', { title: group.title, count: lines })}
          </Dialog.Description>
          <div className="flex flex-wrap justify-end gap-2">
            <Button size="sm" variant="secondary" disabled={busy} onClick={() => onChoose('keep_lines')}>
              {t('ql.rmKeep')}
            </Button>
            <Button size="sm" disabled={busy} onClick={() => onChoose('with_lines')}>
              {t('ql.rmAll', { count: lines })}
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

function LineRow({
  quote,
  line,
  depth,
  editable,
  busy,
  money,
  handle,
  controls,
  onUpdate,
}: {
  quote: QuoteDetail
  line: QuoteLine
  depth: number
  editable: boolean
  busy: boolean
  money: (v: string | null | undefined) => string
  handle: React.ReactNode
  controls: React.ReactNode
  onUpdate: (body: LineUpdate) => void
}) {
  const t = useT()
  const [pendingCode, setPendingCode] = React.useState<string | null>(null)
  const [reason, setReason] = React.useState('')
  const overridden = !!line.tax_override_code && line.tax_override_code !== line.tax_proposed_code
  const decimal = (key: 'quantity' | 'period_value' | 'unit_price' | 'discount_value') => (next: string) =>
    onUpdate(key === 'discount_value' ? { discount_mode: 'percent', discount_value: next.trim() ? toApiDecimal(next) : null } : { [key]: toApiDecimal(next) })
  const figure = (cls: string, label: string, children: React.ReactNode) => (
    <div className={cls}>
      <span className="ql-label">{label}</span>
      {children}
    </div>
  )
  return (
    <div className="border-b border-border py-1" data-testid="quote-line">
      <div className="ql-line text-sm">
        <div className="ql-head">
          {handle}
          <div className="ql-name" style={{ paddingLeft: `${depth}rem` }}>
            {editable ? <BlurInput label={t('ql.nameOf', { name: line.name })} value={line.name} wrap onSave={(name) => onUpdate({ name })} /> : <span className="break-words">{line.name}</span>}
            {line.description && <div className="break-words text-xs text-text-tertiary">{line.description}</div>}
            {!line.from_budget && <div className="text-[11px] text-text-tertiary">{t('ql.addedOnQuote')}</div>}
            {trimZeros(line.factor) !== '1' && (
              <div className="text-[11px] text-status-warning" data-testid="legacy-factor">
                {t('ql.legacy', { factor: trimZeros(line.factor) })}{' '}
                {editable ? (
                  <button type="button" className="underline" disabled={busy} onClick={() => onUpdate({ factor: '1' })}>
                    {t('ql.legacyRemove')}
                  </button>
                ) : null}
              </div>
            )}
          </div>
          {controls}
        </div>
        <div className="ql-figures">
          {figure('ql-amount', t('ql.colAmount'), editable ? <BlurInput label={t('ql.amountOf', { name: line.name })} inputMode="decimal" plain value={trimZeros(line.quantity)} onSave={decimal('quantity')} /> : formatQuantity(line.quantity))}
          {figure('ql-days', t('ql.colDays'), editable ? <BlurInput label={t('ql.daysOf', { name: line.name })} inputMode="decimal" plain value={trimZeros(line.period_value)} onSave={decimal('period_value')} /> : formatQuantity(line.period_value))}
          {figure(
            'ql-unit',
            t('ql.colUnit'),
            <select aria-label={t('ql.unitOf', { name: line.name })} className={fieldClass} value={line.period_unit} disabled={!editable} onChange={(e) => onUpdate({ period_unit: e.target.value as LineUpdate['period_unit'] })}>
              {PERIOD_UNITS.map((u) => (
                <option key={u} value={u}>
                  {t(`ql.unit.${u}` as MessageKey)}
                </option>
              ))}
            </select>,
          )}
          {figure('ql-price', t('ql.colPrice'), editable ? <BlurInput label={t('ql.priceOf', { name: line.name })} inputMode="decimal" value={trimZeros(line.unit_price)} onSave={decimal('unit_price')} /> : money(line.unit_price))}
          {figure(
            'ql-discount',
            t('ql.colDiscount'),
            editable ? (
              <BlurInput
                label={t('ql.discountOf', { name: line.name })}
                inputMode="decimal"
                plain={line.discount_mode === 'percent'}
                value={line.discount_mode === 'percent' ? trimZeros(line.discount_value) : ''}
                disabled={line.discount_mode === 'amount'}
                title={line.discount_mode === 'amount' ? t('ql.discountAmountTip') : undefined}
                onSave={decimal('discount_value')}
              />
            ) : line.discount_value ? (
              line.discount_mode === 'percent' ? `${formatQuantity(line.discount_value)} %` : money(line.discount_value)
            ) : (
              ''
            ),
          )}
          {figure(
            'ql-vat',
            t('ql.colVat'),
            <select
              aria-label={t('ql.vatOf', { name: line.name })}
              className={cn(fieldClass, overridden && 'border-status-warning bg-status-warning/10')}
              value={pendingCode ?? line.tax_code ?? ''}
              disabled={!editable || busy}
              onChange={(e) => {
                const code = e.target.value
                if (code === line.tax_proposed_code) {
                  setPendingCode(null)
                  onUpdate({ tax_override_code: null })
                } else {
                  setPendingCode(code)
                }
              }}
            >
              {!line.tax_code && <option value="">{t('ql.noCode')}</option>}
              {quote.tax_codes.map((c) => (
                <option key={c.code} value={c.code}>
                  {c.code} · {formatQuantity(c.rate)} %
                </option>
              ))}
            </select>,
          )}
          {figure(
            'ql-sum text-right',
            t('ql.colSum'),
            <span className="mt-1.5 block tabular-nums" data-testid="line-net">
              {money(line.net)}
            </span>,
          )}
        </div>
      </div>
      {(overridden || pendingCode) && (
        <div className="mt-1 rounded border border-status-warning/50 bg-status-warning/10 px-2 py-1.5 text-xs text-text-primary" data-testid="tax-override-warning">
          <AlertTriangle className="mr-1 inline h-3 w-3" />
          {t('ql.taxProposed', { code: line.tax_proposed_code ?? t('ql.taxNoCode'), rule: line.tax_proposed_rule ? ` (${line.tax_proposed_rule})` : '' })}{' '}
          {pendingCode ? (
            <span className="inline-flex flex-wrap items-center gap-2">
              {t('ql.sayWhy', { code: pendingCode })}
              <input aria-label={t('ql.reasonFor', { name: line.name })} className={cn(fieldClass, 'h-7 w-72 max-w-full')} value={reason} onChange={(e) => setReason(e.target.value)} />
              <Button
                size="sm"
                disabled={!reason.trim()}
                title={reason.trim() ? undefined : t('ql.sayWhyFirst')}
                onClick={() => {
                  onUpdate({ tax_override_code: pendingCode, tax_override_reason: reason.trim() })
                  setPendingCode(null)
                  setReason('')
                }}
              >
                {t('ql.useCode', { code: pendingCode })}
              </Button>
              {!reason.trim() && <span className="text-text-tertiary">{t('ql.sayWhyFirst')}</span>}
            </span>
          ) : (
            <span>
              {t('ql.usesCode', { code: line.tax_override_code ?? '', reason: line.tax_override_reason ?? '' })}
            </span>
          )}
        </div>
      )}
    </div>
  )
}

/** Fees and discounts on the whole quote or one group (Part 4: "like any other quote"). */
function Adjustments({
  quote,
  editable,
  off,
  lockedReason,
  act,
}: {
  quote: QuoteDetail
  editable: boolean
  off: boolean
  lockedReason: string | null
  act: Act
}) {
  const t = useT()
  const docApi = useDocumentApi()
  const [type, setType] = React.useState<'surcharge' | 'discount'>('surcharge')
  const [label, setLabel] = React.useState('')
  const [value, setValue] = React.useState('')
  const [scope, setScope] = React.useState('')
  const money = (v: string | null | undefined) => formatMoney(v, quote.currency)
  const why = off ? lockedReason : !label.trim() ? t('ql.adjNeedName') : !value.trim() ? t('ql.adjNeedValue') : null
  return (
    <div className="space-y-2 pt-2">
      {quote.adjustments.length > 0 && (
        <ul className="space-y-1 text-sm" data-testid="quote-adjustments">
          {quote.adjustments.map((a) => (
            <li key={a.id} className="flex items-center gap-2 text-text-secondary">
              <span>
                {a.label} · {a.type === 'discount' ? '−' : '+'}
                {a.mode === 'percent' ? `${formatQuantity(a.value)} %` : money(a.value)}
                {a.group_id ? t('ql.adjOnGroup', { group: quote.groups.find((g) => g.id === a.group_id)?.title ?? t('ql.adjGroupFallback') }) : t('ql.adjWhole')}
              </span>
              {editable && (
                <button
                  type="button"
                  aria-label={t('ql.removeOf', { label: a.label })}
                  className="rounded p-1 text-text-tertiary hover:bg-bg-hover"
                  onClick={() => void act(() => docApi.removeAdjustment(quote.id, a.id), t('ql.adjNotRemoved'))}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {editable && (
        <div className="flex flex-wrap items-end gap-2" data-testid="add-adjustment">
          <Field label={t('ql.feeOrDiscount')}>
            <select aria-label={t('ql.feeOrDiscount')} className={cn(fieldClass, 'w-32')} value={type} onChange={(e) => setType(e.target.value as 'surcharge' | 'discount')}>
              <option value="surcharge">{t('ql.fee')}</option>
              <option value="discount">{t('ql.discount')}</option>
            </select>
          </Field>
          <Field label={t('ql.colName')}>
            <input aria-label={t('ql.adjName')} className={cn(fieldClass, 'w-44')} value={label} onChange={(e) => setLabel(e.target.value)} />
          </Field>
          <Field label="%">
            <input aria-label={t('ql.percentage')} data-plain inputMode="decimal" className={cn(fieldClass, 'w-20')} value={value} onChange={(e) => setValue(e.target.value)} />
          </Field>
          <Field label={t('ql.on')}>
            <select aria-label={t('ql.on')} className={cn(fieldClass, 'w-44')} value={scope} onChange={(e) => setScope(e.target.value)}>
              <option value="">{t('ql.wholeQuote')}</option>
              {quote.groups.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.title}
                </option>
              ))}
            </select>
          </Field>
          <Button
            size="sm"
            variant="secondary"
            disabled={!!why}
            title={why ?? undefined}
            onClick={() =>
              void act(async () => {
                const next = await docApi.addAdjustment(quote.id, {
                  type,
                  label: label.trim(),
                  mode: 'percent',
                  value: toApiDecimal(value),
                  group_id: scope || null,
                })
                setLabel('')
                setValue('')
                return next
              }, t('ql.adjNotAdded'))
            }
          >
            {t('ql.add')}
          </Button>
          {why && !off && <span className="text-xs text-text-tertiary">{why}</span>}
        </div>
      )}
    </div>
  )
}
