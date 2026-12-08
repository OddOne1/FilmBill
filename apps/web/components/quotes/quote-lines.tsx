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
    return act(() => docApi.move(quote.id, { kind, id, group_id: target.group_id, index: target.index }), 'The move was not saved. Try again.')
  }

  const stepBy = (kind: Kind, id: string, direction: -1 | 1) => {
    const outcome = step(quote, rows, kind, id, direction)
    if (outcome.ok) void moveTo(kind, id, outcome.target)
    else setMessage(outcome.reason)
  }

  const addLine = (group: string | null) => {
    setMessage(null)
    return act(
      () => docApi.addLine(quote.id, { name: 'New line', kind: 'other', period_unit: 'flat', group_id: group }),
      'The line was not added. Try again.',
    )
  }

  const addGroup = (parent: string | null) => {
    setMessage(null)
    return act(() => docApi.addGroup(quote.id, { title: parent ? 'New sub-group' : 'New group', parent_id: parent }), 'The group was not added. Try again.')
  }

  const removeGroup = (group: QuoteGroup) => {
    setMessage(null)
    if (lineCount(rows, group.id) > 0) {
      setRemoving(group)
      return
    }
    // No line anywhere inside: nothing to ask. Empty sub-groups go with it.
    const hasChildren = childrenOf(rows, group.id).length > 0
    void act(() => docApi.removeGroup(quote.id, group.id, hasChildren ? 'with_lines' : undefined), 'The group was not deleted. Try again.')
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
      current = { ...current, drop: dropAt(quote, rows, boxes, kind, id, e.clientY - origin()) }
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
      if (!outcome.ok) setMessage(`Not moved: ${outcome.reason}`)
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
      destinations={editable ? destinations(quote, rows, kind, id) : []}
      onStep={(direction) => stepBy(kind, id, direction)}
      onMoveTo={(container) => void moveTo(kind, id, endOf(rows, kind, id, container))}
      onRemove={onRemove}
    />
  )

  const handle = (kind: Kind, id: string, name: string) => (
    <button
      type="button"
      aria-label={`Drag ${name}`}
      title={off ? lockedReason ?? undefined : 'Drag to move. Arrow keys move one place.'}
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
    <section aria-label="Lines" className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-semibold text-text-primary">Lines</h2>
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
          <span title="Drag a row by its handle to move it.">
            <GripVertical className="h-3.5 w-3.5" />
          </span>
          <span>Name</span>
          <span>Amount</span>
          <span>Days</span>
          <span>Unit</span>
          <span>Price</span>
          <span title="Percent off this line. A line is amount × days × price, less the discount.">Discount %</span>
          <span>VAT</span>
          <span className="text-right">Sum</span>
          <span title="Move up, move down, move to another group, delete.">Move / delete</span>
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
                          label={`Group ${group.title}`}
                          value={group.title}
                          className="font-medium"
                          onSave={(title) => void act(() => docApi.updateGroup(quote.id, group.id, { title }), 'The group was not renamed. Try again.')}
                        />
                      ) : (
                        <span className="font-medium">{group.title}</span>
                      )}
                    </div>
                    <span className="ql-group-sum mt-1.5 text-sm font-medium tabular-nums" data-testid="group-subtotal">
                      {money(group.subtotal)}
                    </span>
                    <div className="ql-group-tools flex flex-wrap items-center gap-1">
                      <Button size="sm" variant="ghost" disabled={off} title={off ? lockedReason ?? undefined : undefined} onClick={() => void addLine(group.id)} aria-label={`Add line to ${group.title}`}>
                        <Plus className="h-3.5 w-3.5" /> Line
                      </Button>
                      <Button size="sm" variant="ghost" disabled={off} title={off ? lockedReason ?? undefined : undefined} onClick={() => setPicking({ group: group.id })} aria-label={`Add from catalog to ${group.title}`}>
                        <Library className="h-3.5 w-3.5" /> Catalog
                      </Button>
                      {row.depth === 0 && (
                        <Button size="sm" variant="ghost" disabled={off} title={off ? lockedReason ?? undefined : undefined} onClick={() => void addGroup(group.id)} aria-label={`Add sub-group to ${group.title}`}>
                          <FolderPlus className="h-3.5 w-3.5" /> Sub-group
                        </Button>
                      )}
                    </div>
                    {controls('group', row.id, group.title, () => removeGroup(group))}
                  </div>
                  {empty && (
                    <p className="border-b border-border py-1.5 text-xs italic text-text-tertiary" style={{ paddingLeft: `${row.depth + 1.75}rem` }} data-testid="group-empty">
                      No lines yet. Empty groups are left out of the PDF.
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
                    void act(() => docApi.removeLine(quote.id, line.id), 'The line was not deleted. Try again.')
                  })}
                  onUpdate={(body) =>
                    void act(() => docApi.updateLine(quote.id, line.id, body), `“${line.name}” was not changed. Check the value and try again.`)
                  }
                />
              </div>
            )
          })}
          {rows.length === 0 && (
            <p className="py-3 text-sm text-text-secondary" data-testid="quote-empty">
              No lines yet. Add a line, pick from the catalog, or add a group.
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
          <Plus className="h-3.5 w-3.5" /> Add line
        </Button>
        <Button size="sm" variant="secondary" disabled={off} title={off ? lockedReason ?? undefined : undefined} onClick={() => setPicking({ group: null })} data-testid="add-from-catalog">
          <Library className="h-3.5 w-3.5" /> Add from catalog
        </Button>
        <Button size="sm" variant="secondary" disabled={off} title={off ? lockedReason ?? undefined : undefined} onClick={() => void addGroup(null)} data-testid="add-group">
          <FolderPlus className="h-3.5 w-3.5" /> Add group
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
            void act(() => docApi.removeGroup(quote.id, group.id, mode), 'The group was not deleted. Try again.')
          }}
        />
      )}
      <CatalogPicker
        open={picking !== null}
        onOpenChange={(open) => !open && setPicking(null)}
        title={picking?.group ? `Add from catalog to “${groupById.get(picking.group)?.title ?? 'the group'}”` : 'Add from catalog'}
        description="Gear, services and crew roles from the catalog, and your locations. Each one is copied onto the quote as it is now — name, unit, price and VAT — and stays editable. Changing the catalog later does not change this quote."
        currency={quote.currency}
        search={searchPicks}
        onAdd={async (picks: PickedEntry[], days: string | null) => {
          const target = picking?.group ?? null
          let next: QuoteDetail
          try {
            next = await docApi.pick(quote.id, { group_id: target, days, picks })
          } catch (e) {
            throw new Error(errorText(e, 'The entries were not added. Try again.'))
          }
          await act(async () => next, 'The entries were not added. Try again.')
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
  const why = off ? reason ?? undefined : undefined
  const icon = 'rounded p-1 text-text-tertiary hover:bg-bg-hover disabled:opacity-40 disabled:hover:bg-transparent'
  return (
    <div className="ql-actions flex items-center gap-0.5" data-row-kind={kind} data-row-id={id}>
      <button type="button" className={icon} aria-label={`Move ${name} up`} title={why ?? 'Move up'} disabled={off} onClick={() => onStep(-1)}>
        <ArrowUp className="h-3.5 w-3.5" />
      </button>
      <button type="button" className={icon} aria-label={`Move ${name} down`} title={why ?? 'Move down'} disabled={off} onClick={() => onStep(1)}>
        <ArrowDown className="h-3.5 w-3.5" />
      </button>
      <select
        aria-label={`Move ${name} to`}
        title={why ?? 'Move to another group'}
        disabled={off || places.length === 0}
        value=""
        className={cn(fieldClass, 'h-7 w-[5.5rem] px-1 text-xs')}
        onChange={(e) => {
          if (e.target.value === '') return
          onMoveTo(e.target.value === 'top' ? null : e.target.value)
        }}
      >
        <option value="">Move to…</option>
        {places.map((p) => (
          <option key={p.group_id ?? 'top'} value={p.group_id ?? 'top'}>
            {p.label}
          </option>
        ))}
      </select>
      <button type="button" className={icon} aria-label={`Delete ${name}`} title={why ?? 'Delete'} disabled={off} onClick={onRemove}>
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
  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(30rem,94vw)] -translate-x-1/2 -translate-y-1/2 space-y-3 rounded-lg border border-border bg-bg-primary p-4 shadow-xl">
          <div className="flex items-center gap-2">
            <Dialog.Title className="text-sm font-semibold text-text-primary">Delete “{group.title}”?</Dialog.Title>
            <Dialog.Close className="ml-auto rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label="Close">
              <X className="h-4 w-4" />
            </Dialog.Close>
          </div>
          <Dialog.Description className="text-xs text-text-secondary">
            “{group.title}” has {lines} {lines === 1 ? 'line' : 'lines'} in it. Kept lines move up one level, in their order. The quote&rsquo;s history keeps a record either way.
          </Dialog.Description>
          <div className="flex flex-wrap justify-end gap-2">
            <Button size="sm" variant="secondary" disabled={busy} onClick={() => onChoose('keep_lines')}>
              Delete group only, keep the lines
            </Button>
            <Button size="sm" disabled={busy} onClick={() => onChoose('with_lines')}>
              Delete group and its {lines} {lines === 1 ? 'line' : 'lines'}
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
            {editable ? <BlurInput label={`Name of ${line.name}`} value={line.name} wrap onSave={(name) => onUpdate({ name })} /> : <span className="break-words">{line.name}</span>}
            {line.description && <div className="break-words text-xs text-text-tertiary">{line.description}</div>}
            {!line.from_budget && <div className="text-[11px] text-text-tertiary">Added on the quote</div>}
            {trimZeros(line.factor) !== '1' && (
              <div className="text-[11px] text-status-warning" data-testid="legacy-factor">
                This line still has a ×{trimZeros(line.factor)} multiplier from an older version, so its sum is amount × days × price × {trimZeros(line.factor)}.{' '}
                {editable ? (
                  <button type="button" className="underline" disabled={busy} onClick={() => onUpdate({ factor: '1' })}>
                    Remove the multiplier
                  </button>
                ) : null}
              </div>
            )}
          </div>
          {controls}
        </div>
        <div className="ql-figures">
          {figure('ql-amount', 'Amount', editable ? <BlurInput label={`Amount of ${line.name}`} inputMode="decimal" value={trimZeros(line.quantity)} onSave={decimal('quantity')} /> : formatQuantity(line.quantity))}
          {figure('ql-days', 'Days', editable ? <BlurInput label={`Days of ${line.name}`} inputMode="decimal" value={trimZeros(line.period_value)} onSave={decimal('period_value')} /> : formatQuantity(line.period_value))}
          {figure(
            'ql-unit',
            'Unit',
            <select aria-label={`Unit of ${line.name}`} className={fieldClass} value={line.period_unit} disabled={!editable} onChange={(e) => onUpdate({ period_unit: e.target.value as LineUpdate['period_unit'] })}>
              {PERIOD_UNITS.map((u) => (
                <option key={u} value={u}>
                  {u.replace('_', ' ')}
                </option>
              ))}
            </select>,
          )}
          {figure('ql-price', 'Price', editable ? <BlurInput label={`Price of ${line.name}`} inputMode="decimal" value={trimZeros(line.unit_price)} onSave={decimal('unit_price')} /> : money(line.unit_price))}
          {figure(
            'ql-discount',
            'Discount %',
            editable ? (
              <BlurInput
                label={`Discount of ${line.name}`}
                inputMode="decimal"
                value={line.discount_mode === 'percent' ? trimZeros(line.discount_value) : ''}
                disabled={line.discount_mode === 'amount'}
                title={line.discount_mode === 'amount' ? 'This line has a discount as an amount, set in the budget.' : undefined}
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
            'VAT',
            <select
              aria-label={`VAT of ${line.name}`}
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
              {!line.tax_code && <option value="">No code</option>}
              {quote.tax_codes.map((c) => (
                <option key={c.code} value={c.code}>
                  {c.code} · {formatQuantity(c.rate)} %
                </option>
              ))}
            </select>,
          )}
          {figure(
            'ql-sum text-right',
            'Sum',
            <span className="mt-1.5 block tabular-nums" data-testid="line-net">
              {money(line.net)}
            </span>,
          )}
        </div>
      </div>
      {(overridden || pendingCode) && (
        <div className="mt-1 rounded border border-status-warning/50 bg-status-warning/10 px-2 py-1.5 text-xs text-text-primary" data-testid="tax-override-warning">
          <AlertTriangle className="mr-1 inline h-3 w-3" />
          The tax engine proposed {line.tax_proposed_code ?? 'no code'}
          {line.tax_proposed_rule ? ` (${line.tax_proposed_rule})` : ''}.{' '}
          {pendingCode ? (
            <span className="inline-flex flex-wrap items-center gap-2">
              Say why this line uses {pendingCode}:
              <input aria-label={`Reason for ${line.name}`} className={cn(fieldClass, 'h-7 w-72 max-w-full')} value={reason} onChange={(e) => setReason(e.target.value)} />
              <Button
                size="sm"
                disabled={!reason.trim()}
                title={reason.trim() ? undefined : 'Say why first. The reason is kept in the audit log.'}
                onClick={() => {
                  onUpdate({ tax_override_code: pendingCode, tax_override_reason: reason.trim() })
                  setPendingCode(null)
                  setReason('')
                }}
              >
                Use {pendingCode}
              </Button>
              {!reason.trim() && <span className="text-text-tertiary">Say why first. The reason is kept in the audit log.</span>}
            </span>
          ) : (
            <span>
              This line uses {line.tax_override_code}: {line.tax_override_reason}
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
  const docApi = useDocumentApi()
  const [type, setType] = React.useState<'surcharge' | 'discount'>('surcharge')
  const [label, setLabel] = React.useState('')
  const [value, setValue] = React.useState('')
  const [scope, setScope] = React.useState('')
  const money = (v: string | null | undefined) => formatMoney(v, quote.currency)
  const why = off ? lockedReason : !label.trim() ? 'Name it first, for example “Production fee”.' : !value.trim() ? 'Type the percentage.' : null
  return (
    <div className="space-y-2 pt-2">
      {quote.adjustments.length > 0 && (
        <ul className="space-y-1 text-sm" data-testid="quote-adjustments">
          {quote.adjustments.map((a) => (
            <li key={a.id} className="flex items-center gap-2 text-text-secondary">
              <span>
                {a.label} · {a.type === 'discount' ? '−' : '+'}
                {a.mode === 'percent' ? `${formatQuantity(a.value)} %` : money(a.value)}
                {a.group_id ? ` on ${quote.groups.find((g) => g.id === a.group_id)?.title ?? 'a group'}` : ' on the whole quote'}
              </span>
              {editable && (
                <button
                  type="button"
                  aria-label={`Remove ${a.label}`}
                  className="rounded p-1 text-text-tertiary hover:bg-bg-hover"
                  onClick={() => void act(() => docApi.removeAdjustment(quote.id, a.id), 'The fee or discount was not removed. Try again.')}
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
          <Field label="Fee or discount">
            <select aria-label="Fee or discount" className={cn(fieldClass, 'w-32')} value={type} onChange={(e) => setType(e.target.value as 'surcharge' | 'discount')}>
              <option value="surcharge">Fee</option>
              <option value="discount">Discount</option>
            </select>
          </Field>
          <Field label="Name">
            <input aria-label="Fee or discount name" className={cn(fieldClass, 'w-44')} value={label} onChange={(e) => setLabel(e.target.value)} />
          </Field>
          <Field label="%">
            <input aria-label="Percentage" inputMode="decimal" className={cn(fieldClass, 'w-20')} value={value} onChange={(e) => setValue(e.target.value)} />
          </Field>
          <Field label="On">
            <select aria-label="On" className={cn(fieldClass, 'w-44')} value={scope} onChange={(e) => setScope(e.target.value)}>
              <option value="">The whole quote</option>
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
              }, 'The fee or discount was not added. Check the percentage and try again.')
            }
          >
            Add
          </Button>
          {why && !off && <span className="text-xs text-text-tertiary">{why}</span>}
        </div>
      )}
    </div>
  )
}
