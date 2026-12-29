'use client'

import * as React from 'react'
import {
  ArrowDown,
  ArrowUp,
  ChevronDown,
  ChevronRight,
  Copy,
  Plus,
  Search,
  Trash2,
} from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { formatAmount, NO_VALUE, maskAmount } from '@/lib/money'
import { useT, type TranslateFn } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { FinishedMarker } from './budget-glossary-ui'
import { LineSheet, type LineSheetField } from './budget-line-sheet'
import {
  isCalcGroupResult,
  type BudgetCalculated,
  type BudgetLine,
  type BudgetLineCreate,
  type BudgetLineUpdate,
  type BudgetSection,
  type BudgetSheet,
  type CalcChildResult,
  type CalcGroupResult,
  type CalcLineResult,
  type CalcWarning,
  type FactorExplanation,
  type ItemPage,
} from '@/types'

/**
 * The Budget sheet — a spreadsheet editor over `GET /budgets/{id}`.
 *
 * **It never computes money.** Every price, cost, margin and subtotal on this
 * screen is read out of `GET /budgets/{id}/calculated` (the engine's own
 * result, keyed by line and section id). An edit is a PATCH, and the numbers
 * change when the calculated view is fetched again — never because the
 * browser added something up. A section's subtotal is the engine's
 * `subtotal`, which already has the section's adjustments in it, and is
 * therefore NOT the sum of the lines above it; a browser sum would be wrong
 * the first time a section carried a discount.
 *
 * Inputs hold the API's strings. The only transformation is reading a German
 * decimal comma ("1.234,56") back into the API's form ("1234.56") — string
 * handling, not arithmetic.
 */

const PERIOD_UNITS = ['day', 'half_day', 'hour', 'night', 'week', 'month', 'flat', 'piece', 'km'] as const

/** Column order, also the order Enter/Tab walk. */
const COLUMNS = [
  'description',
  'quantity',
  'period',
  'unit',
  'unit_price',
  'discount',
  'unit_cost',
] as const
type Column = (typeof COLUMNS)[number]

/** `"3.0000"` → `"3"`, `"2.5000"` → `"2.5"`. Display of a stored string in an
 *  input; no number is constructed. */
export function trimZeros(value: string | null | undefined): string {
  if (!value) return ''
  if (!value.includes('.')) return value
  return value.replace(/0+$/, '').replace(/\.$/, '')
}

/** What somebody typed, in the API's decimal form. "1.234,56" and "1234,56"
 *  are German; "1234.56" is already right. */
export function toApiDecimal(typed: string): string {
  const text = typed.trim().replace(/\s/g, '')
  if (text.includes(',')) return text.replace(/\./g, '').replace(',', '.')
  return text
}

interface Results {
  lines: Map<string, CalcLineResult>
  groups: Map<string, CalcGroupResult>
}

/** Index the engine's result tree by id. A walk, not a calculation. */
function indexResults(calc: BudgetCalculated | null): Results {
  const lines = new Map<string, CalcLineResult>()
  const groups = new Map<string, CalcGroupResult>()
  const walk = (children: CalcChildResult[]) => {
    for (const child of children) {
      if (isCalcGroupResult(child)) {
        groups.set(child.id, child)
        walk(child.children)
      } else {
        lines.set(child.id, child)
      }
    }
  }
  if (calc) walk(calc.result.children)
  return { lines, groups }
}

function percentText(value: string | null | undefined): string {
  return value ? `${formatAmount(value)} %` : NO_VALUE
}

function factorTitle(explanation: FactorExplanation | undefined, t: TranslateFn): string | undefined {
  if (!explanation) return undefined
  const from =
    explanation.matched_days != null
      ? t('bs.f.row', { days: explanation.matched_days })
      : t('bs.f.noRow')
  return t('bs.f.title', {
    factor: trimZeros(explanation.factor),
    days: explanation.days,
    from,
    of: explanation.group_name ? t('bs.f.of', { name: explanation.group_name }) : '',
    rule: explanation.rule.replace(/_/g, ' '),
  })
}

export interface BudgetSheetProps {
  sheet: BudgetSheet
  calc: BudgetCalculated | null
  editable: boolean
  /** Re-fetch the sheet and the calculated view after a write. */
  onChange: () => Promise<void> | void
  onError: (message: string | null) => void
  /** Lines the API says are finished (B1.1), so the marker shows in this
   *  phase too. A lookup of the tracking view's own flag. */
  finishedLines?: Set<string>
}

export function BudgetSheetEditor({ sheet, calc, editable, onChange, onError, finishedLines }: BudgetSheetProps) {
  const t = useT()
  const results = React.useMemo(() => indexResults(calc), [calc])
  const explanations = React.useMemo(() => {
    const map = new Map<string, FactorExplanation>()
    for (const row of calc?.factors ?? []) map.set(row.line_id, row)
    return map
  }, [calc])
  const [collapsed, setCollapsed] = React.useState<Set<string>>(new Set())
  // `key → value` of the budget's globals, as the API sent them (computed
  // ones are counted by the server on every read). A lookup, not a sum.
  const globalValues = React.useMemo(
    () => new Map(sheet.globals.map((row) => [row.key, row.value])),
    [sheet.globals],
  )
  const container = React.useRef<HTMLDivElement>(null)

  const sections = [...sheet.sections].sort((a, b) => a.position - b.position)
  const topLevel = sections.filter((section) => !section.parent_id)
  const childrenOf = (id: string) => sections.filter((section) => section.parent_id === id)
  const linesOf = (id: string) =>
    sheet.lines
      .filter((line) => line.section_id === id)
      .sort((a, b) => a.position - b.position)

  // The rows in the order they are drawn — what Enter moves down through.
  const order: string[] = []
  const visit = (section: BudgetSection) => {
    if (collapsed.has(section.id)) return
    for (const line of linesOf(section.id)) order.push(line.id)
    for (const child of childrenOf(section.id)) visit(child)
  }
  topLevel.forEach(visit)
  const rowIndex = new Map(order.map((id, index) => [id, index]))

  const write = async (call: () => Promise<unknown>, failure: string) => {
    onError(null)
    try {
      await call()
      await onChange()
    } catch (err) {
      onError(err instanceof ApiError ? err.detail : failure)
    }
  }

  const patchLine = (line: BudgetLine, body: BudgetLineUpdate) =>
    write(() => api.patch(`/budgets/${sheet.budget.id}/lines/${line.id}`, body), t('bs.lineSaveFailed'))

  /** Move a line one place up or down within its section: the two rows
   *  trade positions, two PATCHes, two `budget_line.moved` events. */
  const swapLines = (a: BudgetLine, b: BudgetLine) =>
    write(async () => {
      await api.patch(`/budgets/${sheet.budget.id}/lines/${a.id}`, { position: b.position })
      await api.patch(`/budgets/${sheet.budget.id}/lines/${b.id}`, { position: a.position })
    }, t('bs.lineMoveFailed'))

  const swapSections = (a: BudgetSection, b: BudgetSection) =>
    write(async () => {
      await api.patch(`/budgets/${sheet.budget.id}/sections/${a.id}`, { position: b.position })
      await api.patch(`/budgets/${sheet.budget.id}/sections/${b.id}`, { position: a.position })
    }, t('bs.sectionMoveFailed'))

  const focusCell = (row: number, column: Column) => {
    const target = container.current?.querySelector<HTMLInputElement | HTMLSelectElement>(
      `[data-cell="${row}:${column}"]`,
    )
    target?.focus()
  }

  const toggle = (id: string) =>
    setCollapsed((previous) => {
      const next = new Set(previous)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })

  const warningsFor = (section: BudgetSection): CalcWarning[] =>
    (calc?.result.warnings ?? []).filter((warning) =>
      (warning.where ?? '').startsWith(`group ${section.name}`),
    )

  const renderSection = (section: BudgetSection, depth: number): React.ReactNode => {
    const group = results.groups.get(section.id)
    const siblings = depth === 0 ? topLevel : childrenOf(section.parent_id ?? '')
    const at = siblings.findIndex((row) => row.id === section.id)
    const lines = linesOf(section.id)
    const isCollapsed = collapsed.has(section.id)
    return (
      <React.Fragment key={section.id}>
        <tr data-testid="section-row" data-section={section.id} className="border-b border-border bg-bg-secondary">
          <td className="py-1.5 pr-2" colSpan={8}>
            <div className="flex items-center gap-1.5" style={{ paddingLeft: depth * 16 }}>
              <button
                type="button"
                aria-label={t(isCollapsed ? 'bs.expand' : 'bs.collapse', { name: section.name })}
                aria-expanded={!isCollapsed}
                onClick={() => toggle(section.id)}
                className="text-text-tertiary"
              >
                {isCollapsed ? <ChevronRight className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
              </button>
              {section.code && <span className="font-mono text-xs text-text-tertiary">{section.code}</span>}
              {editable ? (
                <input
                  aria-label={t('bs.sectionName', { name: section.name })}
                  defaultValue={section.name}
                  key={`${section.id}-${section.name}`}
                  onBlur={(event) => {
                    const name = event.target.value.trim()
                    if (!name || name === section.name) return
                    void write(
                      () => api.patch(`/budgets/${sheet.budget.id}/sections/${section.id}`, { name }),
                      t('bs.renameFailed'),
                    )
                  }}
                  className="rounded border border-transparent bg-transparent px-1 text-sm font-medium text-text-primary hover:border-border focus:border-border"
                />
              ) : (
                <span className="text-sm font-medium text-text-primary">{section.name}</span>
              )}
              {editable && (
                <span className="ml-2 flex items-center gap-1 text-text-tertiary">
                  <button
                    type="button"
                    aria-label={t('bs.moveUp', { name: section.name })}
                    disabled={at <= 0}
                    onClick={() => void swapSections(section, siblings[at - 1])}
                    className="disabled:opacity-30"
                  >
                    <ArrowUp className="h-3 w-3" />
                  </button>
                  <button
                    type="button"
                    aria-label={t('bs.moveDown', { name: section.name })}
                    disabled={at >= siblings.length - 1}
                    onClick={() => void swapSections(section, siblings[at + 1])}
                    className="disabled:opacity-30"
                  >
                    <ArrowDown className="h-3 w-3" />
                  </button>
                  {depth === 0 && (
                    <button
                      type="button"
                      onClick={() =>
                        void write(
                          () =>
                            api.post(`/budgets/${sheet.budget.id}/sections`, {
                              name: t('bs.newSub'),
                              parent_id: section.id,
                            }),
                          t('bs.subFailed'),
                        )
                      }
                      className="text-xs hover:text-text-primary max-md:min-h-11 max-md:px-2"
                    >
                      {t('bs.subBtn')}
                    </button>
                  )}
                  <button
                    type="button"
                    aria-label={t('bs.removeSection', { name: section.name })}
                    onClick={() =>
                      void write(
                        () => api.post(`/budgets/${sheet.budget.id}/sections/${section.id}/remove`),
                        t('bs.removeSectionFailed'),
                      )
                    }
                    className="hover:text-danger"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </span>
              )}
            </div>
          </td>
          {/* The engine's own subtotal for this section — after its
              adjustments, which is why it is not the sum of the rows. */}
          <td data-testid="section-subtotal" className="py-1.5 pr-2 text-right font-medium tabular-nums">
            {formatAmount(group?.subtotal)}
          </td>
          <td data-testid="section-cost" className="py-1.5 pr-2 text-right tabular-nums text-text-secondary">
            {formatAmount(group?.cost_subtotal)}
          </td>
          <td className="py-1.5 pr-2 text-right tabular-nums text-text-secondary">
            {percentText(group?.margin_percent)}
          </td>
          <td />
        </tr>
        {warningsFor(section).map((warning, index) => (
          <tr key={`w-${section.id}-${index}`}>
            <td colSpan={11} data-testid="sheet-warning" className="px-2 py-1 text-xs text-status-warning">
              ⚠ {warning.message}
            </td>
          </tr>
        ))}
        {!isCollapsed &&
          lines.map((line, index) => (
            <LineRow
              key={line.id}
              line={line}
              row={rowIndex.get(line.id) ?? 0}
              depth={depth}
              result={results.lines.get(line.id)}
              explanation={explanations.get(line.id)}
              globalValues={globalValues}
              finished={finishedLines?.has(line.id) ?? false}
              editable={editable}
              sections={sections}
              onPatch={(body) => void patchLine(line, body)}
              onMoveUp={index > 0 ? () => void swapLines(line, lines[index - 1]) : undefined}
              onMoveDown={index < lines.length - 1 ? () => void swapLines(line, lines[index + 1]) : undefined}
              onDuplicate={() =>
                void write(
                  () => api.post(`/budgets/${sheet.budget.id}/lines/${line.id}/duplicate`),
                  t('bs.dupFailed'),
                )
              }
              onRemove={() =>
                void write(
                  () => api.post(`/budgets/${sheet.budget.id}/lines/${line.id}/remove`),
                  t('bs.removeLineFailed'),
                )
              }
              focusCell={focusCell}
            />
          ))}
        {!isCollapsed && childrenOf(section.id).map((child) => renderSection(child, depth + 1))}
        {!isCollapsed && editable && (
          <tr>
            <td colSpan={11} className="py-1" style={{ paddingLeft: depth * 16 + 24 }}>
              <AddLine
                budgetId={sheet.budget.id}
                sectionId={section.id}
                onAdded={onChange}
                onError={onError}
              />
            </td>
          </tr>
        )}
      </React.Fragment>
    )
  }

  return (
    <div ref={container} className="mt-4 overflow-x-auto">
      <table data-testid="budget-sheet" className="w-full min-w-[64rem] text-sm max-md:min-w-[84rem] max-md:overflow-visible">
        <thead>
          <tr className="border-b border-border text-left text-xs text-text-tertiary">
            <th className="py-2 pr-2 font-medium max-md:sticky max-md:left-0 max-md:z-[1] max-md:min-w-[9rem] max-md:bg-bg-primary">{t('bs.h.name')}</th>
            <th className="py-2 pr-2 text-right font-medium">{t('bs.h.amount')}</th>
            <th className="py-2 pr-2 text-right font-medium">{t('bs.h.days')}</th>
            <th className="py-2 pr-2 font-medium">{t('bs.h.unit')}</th>
            <th className="py-2 pr-2 text-right font-medium">{t('bs.h.price')}</th>
            <th className="py-2 pr-2 text-right font-medium" title={t('bs.h.discountTip')}>{t('bs.h.discount')}</th>
            <th className="py-2 pr-2 text-right font-medium">{t('bs.h.sum')}</th>
            <th className="py-2 pr-2 text-right font-medium" title={t('bs.h.unitCostTip')}>{t('bs.h.unitCost')}</th>
            <th className="py-2 pr-2 text-right font-medium">{t('bs.h.cost')}</th>
            <th className="py-2 pr-2 text-right font-medium">{t('bs.h.margin')}</th>
            <th className="py-2" />
          </tr>
        </thead>
        <tbody>
          {topLevel.length === 0 && (
            <tr>
              <td colSpan={11} className="py-4 text-sm text-text-secondary">
                {editable ? t('bs.noSectionsAdd') : t('bs.noSections')}
              </td>
            </tr>
          )}
          {topLevel.map((section) => renderSection(section, 0))}
        </tbody>
      </table>
      {editable && (
        <button
          type="button"
          onClick={() =>
            void write(
              () => api.post(`/budgets/${sheet.budget.id}/sections`, { name: t('bs.newSection') }),
              t('bs.addSectionFailed'),
            )
          }
          className="mt-3 inline-flex items-center gap-1 text-sm text-text-secondary hover:text-text-primary"
        >
          <Plus className="h-3.5 w-3.5" /> {t('bs.sectionBtn')}
        </button>
      )}
    </div>
  )
}

function LineRow({
  line,
  row,
  depth,
  result,
  explanation,
  globalValues,
  finished,
  editable,
  sections,
  onPatch,
  onMoveUp,
  onMoveDown,
  onDuplicate,
  onRemove,
  focusCell,
}: {
  line: BudgetLine
  row: number
  depth: number
  result: CalcLineResult | undefined
  explanation: FactorExplanation | undefined
  globalValues: Map<string, string>
  finished: boolean
  editable: boolean
  sections: BudgetSection[]
  onPatch: (body: BudgetLineUpdate) => void
  onMoveUp?: () => void
  onMoveDown?: () => void
  onDuplicate: () => void
  onRemove: () => void
  focusCell: (row: number, column: Column) => void
}) {
  const t = useT()
  /** Which ref cell is open for typing; the others show their number. */
  const [editingRef, setEditingRef] = React.useState<Column | null>(null)
  const difference = line.catalog_difference
  const differsTitle = difference
    ? t('bs.differs', {
        name: difference.item_name,
        price: difference.catalog_unit_price ? t('bs.diffPrice', { price: maskAmount(difference.catalog_unit_price) }) : '',
        cost: difference.catalog_unit_cost ? t('bs.diffCost', { cost: maskAmount(difference.catalog_unit_cost) }) : '',
      })
    : undefined

  const quantityShown = line.quantity_ref ? `=${line.quantity_ref}` : trimZeros(line.quantity)
  const periodShown = line.period_ref ? `=${line.period_ref}` : trimZeros(line.period_value)
  const discountShown = !line.discount_mode
    ? ''
    : line.discount_mode === 'percent'
      ? `${trimZeros(line.discount_value)}%`
      : (line.discount_value ?? '')

  /** The cells that hold an amount, for "Hide amounts". A discount is one
   *  only when it is a fixed sum. */
  const holdsMoney = (column: Column) =>
    column === 'unit_price' || column === 'unit_cost' || (column === 'discount' && line.discount_mode === 'amount')

  /** One field typed → one PATCH body. */
  const bodyFor = (column: Column, typed: string): BudgetLineUpdate | null => {
    const text = typed.trim()
    switch (column) {
      case 'description':
        return text ? { description: text } : null
      case 'quantity':
        if (text.startsWith('=')) return { quantity_ref: text.slice(1).trim() }
        return line.quantity_ref
          ? { quantity: toApiDecimal(text), clear: ['quantity_ref'] }
          : { quantity: toApiDecimal(text) }
      case 'period':
        if (text.startsWith('=')) return { period_ref: text.slice(1).trim() }
        return line.period_ref
          ? { period_value: toApiDecimal(text), clear: ['period_ref'] }
          : { period_value: toApiDecimal(text) }
      case 'unit_price':
        return { unit_price: toApiDecimal(text) }
      case 'unit_cost':
        return { unit_cost: toApiDecimal(text) }
      case 'discount':
        if (!text) return { clear: ['discount'] }
        if (text.endsWith('%'))
          return { discount_mode: 'percent', discount_value: toApiDecimal(text.slice(0, -1)) }
        return { discount_mode: 'amount', discount_value: toApiDecimal(text) }
      default:
        return null
    }
  }

  const cell = (
    column: Column,
    shown: string,
    label: string,
    align: 'left' | 'right' = 'right',
    title?: string,
    autoFocus = false,
  ) => {
    if (!editable) {
      return (
        <span title={title} className={align === 'right' ? 'block text-right' : undefined}>
          {(holdsMoney(column) ? maskAmount(shown) : shown) || NO_VALUE}
        </span>
      )
    }
    return (
      <input
        aria-label={`${label} — ${line.description}`}
        data-cell={`${row}:${column}`}
        data-money={holdsMoney(column) || undefined}
        defaultValue={shown}
        key={`${column}-${shown}`}
        title={title}
        autoFocus={autoFocus}
        onBlur={(event) => {
          if (editingRef === column) setEditingRef(null)
          if (event.target.value === shown) return
          const body = bodyFor(column, event.target.value)
          if (body) onPatch(body)
        }}
        onKeyDown={(event) => {
          if (event.key === 'Enter') {
            event.preventDefault()
            ;(event.target as HTMLInputElement).blur()
            focusCell(row + 1, column)
          } else if (event.key === 'Escape') {
            ;(event.target as HTMLInputElement).value = shown
            ;(event.target as HTMLInputElement).blur()
          }
        }}
        className={`w-full rounded border border-transparent bg-transparent px-1 py-0.5 hover:border-border focus:border-border ${
          align === 'right' ? 'text-right tabular-nums' : ''
        }`}
      />
    )
  }

  /** A quantity or period that follows a global: the number it is charged
   *  at (the global's value, as the API sent it) with the key beside it.
   *  Focusing it — a click, or Tab/Enter from the next cell — opens the
   *  `=key` text for editing; typing a number there stops following. */
  const followed = (column: 'quantity' | 'period', ref: string, label: string) => {
    if (editable && editingRef === column) {
      return cell(column, `=${ref}`, label, 'right', undefined, true)
    }
    const value = globalValues.get(ref)
    const content = (
      <>
        <span data-testid="followed-value" className="tabular-nums">
          {value ? trimZeros(value) : NO_VALUE}
        </span>
        <span className="ml-1 max-w-[4.5rem] truncate rounded bg-bg-secondary px-1 text-[10px] text-text-tertiary">
          {ref}
        </span>
      </>
    )
    const title = value
      ? t('bs.followsTitle', { ref, value: trimZeros(value) })
      : t('bs.followsMissing', { ref })
    if (!editable) {
      return (
        <span title={title} className="flex items-center justify-end">
          {content}
        </span>
      )
    }
    return (
      <button
        type="button"
        aria-label={`${label} — ${line.description}`}
        data-cell={`${row}:${column}`}
        title={title}
        onFocus={() => setEditingRef(column)}
        className="flex w-full items-center justify-end rounded border border-transparent px-1 py-0.5 hover:border-border"
      >
        {content}
      </button>
    )
  }

  const sheetFields: LineSheetField[] = [
    { column: 'description', label: t('bs.h.name'), shown: line.description },
    { column: 'quantity', label: t('bs.h.amount'), shown: quantityShown, inputMode: line.quantity_ref ? undefined : 'decimal' },
    { column: 'period', label: t('bs.h.days'), shown: periodShown, inputMode: line.period_ref ? undefined : 'decimal' },
    { column: 'unit_price', label: t('bs.h.price'), shown: line.unit_price ?? '', inputMode: 'decimal', money: true },
    { column: 'discount', label: t('bs.h.discount'), shown: discountShown, money: holdsMoney('discount') },
    { column: 'unit_cost', label: t('bs.h.unitCost'), shown: line.unit_cost ?? '', inputMode: 'decimal', money: true },
  ]

  return (
    <tr data-testid="line-row" data-line={line.id} className="border-b border-border/60">
      <td className="py-0.5 pr-2 max-md:sticky max-md:left-0 max-md:z-[1] max-md:min-w-[9rem] max-md:bg-bg-primary" style={{ paddingLeft: depth * 16 + 20 }}>
        <div className="flex items-center gap-1">
          {cell('description', line.description, t('bs.h.name'), 'left')}
          <LineSheet
            name={line.description}
            editable={editable}
            fields={sheetFields}
            unit={{ value: line.period_unit, label: t(`ql.unit.${line.period_unit}` as MessageKey) }}
            unitOptions={PERIOD_UNITS.map((unit) => ({ value: unit, label: t(`ql.unit.${unit}` as MessageKey) }))}
            onUnit={(value) => onPatch({ period_unit: value as BudgetLineUpdate['period_unit'] })}
            net={result?.net}
            cost={result?.cost_net}
            margin={percentText(result?.margin_percent)}
            onCommit={(column, text) => {
              const body = bodyFor(column, text)
              if (body) onPatch(body)
            }}
            onDuplicate={onDuplicate}
            onRemove={onRemove}
          />
          {finished && <FinishedMarker />}
          {difference && (
            <span
              data-testid="differs-from-catalog"
              title={differsTitle}
              className="shrink-0 rounded border border-status-warning px-1 text-[10px] text-status-warning"
            >
              {t('bs.vsCatalog')}
            </span>
          )}
        </div>
        {(line.factor_source === 'catalog' || trimZeros(line.factor) !== '1') && (
          <div className="mt-0.5 text-[11px] text-status-warning" data-testid="legacy-factor" title={factorTitle(explanation, t)}>
            {t('bs.legacy', { factor: trimZeros(explanation ? explanation.factor : line.factor) })}{' '}
            {editable && (
              <button
                type="button"
                className="underline"
                onClick={() => onPatch({ factor: '1', factor_source: 'manual' })}
              >
                {t('bs.legacyRemove')}
              </button>
            )}
          </div>
        )}
      </td>
      <td className="w-24 py-0.5 pr-2">
        {line.quantity_ref
          ? followed('quantity', line.quantity_ref, t('bs.h.amount'))
          : cell('quantity', quantityShown, t('bs.h.amount'))}
      </td>
      <td className="w-24 py-0.5 pr-2">
        {line.period_ref ? followed('period', line.period_ref, t('bs.h.days')) : cell('period', periodShown, t('bs.h.days'))}
      </td>
      <td className="w-24 py-0.5 pr-2">
        {editable ? (
          <select
            aria-label={`${t('bs.h.unit')} — ${line.description}`}
            data-cell={`${row}:unit`}
            value={line.period_unit}
            onChange={(event) =>
              onPatch({ period_unit: event.target.value as BudgetLineUpdate['period_unit'] })
            }
            className="w-full rounded border border-transparent bg-transparent px-1 py-0.5 text-sm hover:border-border"
          >
            {PERIOD_UNITS.map((unit) => (
              <option key={unit} value={unit}>
                {t(`ql.unit.${unit}` as MessageKey)}
              </option>
            ))}
          </select>
        ) : (
          t(`ql.unit.${line.period_unit}` as MessageKey)
        )}
      </td>
      <td className="w-28 py-0.5 pr-2">{cell('unit_price', line.unit_price, t('bs.h.price'))}</td>
      <td className="w-20 py-0.5 pr-2">{cell('discount', discountShown, t('bs.h.discount'))}</td>
      <td data-testid="line-price" className="w-28 py-0.5 pr-2 text-right tabular-nums">
        {formatAmount(result?.net)}
      </td>
      <td className="w-28 py-0.5 pr-2">{cell('unit_cost', line.unit_cost, t('bs.h.unitCost'))}</td>
      <td data-testid="line-cost" className="w-28 py-0.5 pr-2 text-right tabular-nums text-text-secondary">
        {formatAmount(result?.cost_net)}
      </td>
      <td className="w-20 py-0.5 pr-2 text-right tabular-nums text-text-secondary">
        {percentText(result?.margin_percent)}
      </td>
      <td className="w-36 py-0.5 text-right">
        {editable && (
          <span className="inline-flex items-center gap-1 text-text-tertiary">
            <button type="button" aria-label={t('bs.moveLineUp', { name: line.description })} disabled={!onMoveUp} onClick={onMoveUp} className="disabled:opacity-30">
              <ArrowUp className="h-3 w-3" />
            </button>
            <button type="button" aria-label={t('bs.moveLineDown', { name: line.description })} disabled={!onMoveDown} onClick={onMoveDown} className="disabled:opacity-30">
              <ArrowDown className="h-3 w-3" />
            </button>
            <select
              aria-label={t('bs.moveToSection', { name: line.description })}
              value=""
              onChange={(event) => event.target.value && onPatch({ section_id: event.target.value })}
              className="w-6 bg-transparent text-xs"
            >
              <option value="">↦</option>
              {sections
                .filter((section) => section.id !== line.section_id)
                .map((section) => (
                  <option key={section.id} value={section.id}>
                    {section.code ? `${section.code} ` : ''}
                    {section.name}
                  </option>
                ))}
            </select>
            <button type="button" aria-label={t('bs.duplicate', { name: line.description })} onClick={onDuplicate}>
              <Copy className="h-3 w-3" />
            </button>
            <button type="button" aria-label={t('bs.removeLine', { name: line.description })} onClick={onRemove} className="hover:text-danger">
              <Trash2 className="h-3 w-3" />
            </button>
          </span>
        )}
      </td>
    </tr>
  )
}

/** "+ Line" (free text) and "+ From catalog" (search, pick — the API copies
 *  the item's rates into the line at that moment). */
function AddLine({
  budgetId,
  sectionId,
  onAdded,
  onError,
}: {
  budgetId: string
  sectionId: string
  onAdded: () => Promise<void> | void
  onError: (message: string | null) => void
}) {
  const t = useT()
  const [searching, setSearching] = React.useState(false)
  const [query, setQuery] = React.useState('')
  const [items, setItems] = React.useState<ItemPage['items']>([])

  React.useEffect(() => {
    if (!searching || !query.trim()) {
      setItems([])
      return
    }
    const handle = setTimeout(() => {
      void (async () => {
        try {
          const page = await api.get<ItemPage>(
            `/catalog/items?search=${encodeURIComponent(query.trim())}&limit=10`,
          )
          setItems(page?.items ?? [])
        } catch {
          setItems([])
        }
      })()
    }, 250)
    return () => clearTimeout(handle)
  }, [searching, query])

  const add = async (body: Partial<BudgetLineCreate>) => {
    onError(null)
    const payload: BudgetLineCreate = {
      section_id: sectionId,
      quantity: '1',
      period_value: '1',
      factor: '1',
      allow_negative: false,
      ...body,
    }
    try {
      await api.post(`/budgets/${budgetId}/lines`, payload)
      setSearching(false)
      setQuery('')
      await onAdded()
    } catch (err) {
      onError(err instanceof ApiError ? err.detail : t('bs.addLineFailed'))
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-3 text-xs text-text-secondary">
      <button
        type="button"
        onClick={() => void add({ description: t('bs.newLine') })}
        className="inline-flex items-center gap-1 hover:text-text-primary max-md:min-h-11 max-md:px-2"
      >
        <Plus className="h-3 w-3" /> {t('bs.lineBtn')}
      </button>
      <button
        type="button"
        onClick={() => setSearching(!searching)}
        className="inline-flex items-center gap-1 hover:text-text-primary max-md:min-h-11 max-md:px-2"
      >
        <Search className="h-3 w-3" /> {t('bs.fromCatalog')}
      </button>
      {searching && (
        <span className="relative">
          <input
            autoFocus
            aria-label={t('bs.searchCatalog')}
            value={query}
            placeholder={t('bs.skuOrName')}
            onChange={(event) => setQuery(event.target.value)}
            className="w-56 rounded border border-border bg-bg-primary px-2 py-0.5 text-sm"
          />
          {items.length > 0 && (
            <ul className="absolute z-10 mt-1 w-72 rounded-md border border-border bg-bg-primary shadow">
              {items.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    onClick={() => void add({ item_id: item.id })}
                    className="block w-full px-2 py-1 text-left text-sm hover:bg-bg-secondary"
                  >
                    <span className="font-mono text-xs text-text-tertiary">{item.sku}</span>{' '}
                    {item.display_name}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </span>
      )}
    </div>
  )
}

