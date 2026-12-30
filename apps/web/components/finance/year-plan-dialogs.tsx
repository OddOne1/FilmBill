'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { X } from 'lucide-react'
import { api } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { Field, fieldClass } from '@/components/design/fields'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import { monthName } from '@/components/finance/year-plan-view'
import type { MessageKey } from '@/lib/i18n/keys'
import type { YearPlan, YearPlanCell, YearPlanEntry, YearPlanEntryData, YearPlanFrequency, YearPlanRow } from '@/types'

/**
 * A typed amount as the API reads it. "22.000,50" and "22.000" are German
 * thousands; "22000.50" is left as it is. Text in, text out: no number is made.
 */
export function typedAmount(text: string): string {
  const value = text.replace(/\s/g, '')
  if (value.includes(',')) return value.replace(/\./g, '').replace(',', '.')
  if (/^-?\d{1,3}(\.\d{3})+$/.test(value)) return value.replace(/\./g, '')
  return value
}

/** The API's amount as it is typed in this language. */
function toField(value: string, locale: string): string {
  return locale.startsWith('de') ? value.replace('.', ',') : value
}

/** Saves, and keeps the dialog open with the server's sentence when refused. */
function useSave(onSaved: () => void, onClose: () => void) {
  const t = useT()
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  async function save(send: () => Promise<unknown>) {
    setBusy(true)
    setError(null)
    try {
      await send()
      onSaved()
      onClose()
    } catch (e) {
      setError(e instanceof Error && e.message ? e.message : t('yearPlan.saveFailed'))
    } finally {
      setBusy(false)
    }
  }
  return { busy, error, save }
}

function Frame({
  title,
  description,
  onClose,
  onSubmit,
  error,
  children,
  actions,
}: {
  title: string
  description?: string
  onClose: () => void
  onSubmit: () => void
  error: string | null
  children: React.ReactNode
  actions: React.ReactNode
}) {
  const t = useT()
  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content
          className="fixed left-1/2 top-1/2 z-50 max-h-[90vh] w-[min(28rem,94vw)] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-lg border border-border bg-bg-primary p-4 shadow-xl"
          {...(description ? {} : { 'aria-describedby': undefined })}
        >
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault()
              onSubmit()
            }}
          >
            <div className="flex items-center gap-2">
              <Dialog.Title className="text-sm font-semibold text-text-primary">{title}</Dialog.Title>
              <Dialog.Close className="ml-auto rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label={t('yearPlan.close')}>
                <X className="h-4 w-4" />
              </Dialog.Close>
            </div>
            {description && <Dialog.Description className="text-xs text-text-secondary">{description}</Dialog.Description>}
            {children}
            {error && (
              <p role="alert" className="text-xs text-status-error">
                {error}
              </p>
            )}
            <div className="flex flex-wrap items-center justify-end gap-2">{actions}</div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

export function CellDialog({
  plan,
  row,
  cell,
  name,
  basis,
  onEditRow,
  onClose,
  onSaved,
}: {
  plan: YearPlan
  row: YearPlanRow
  cell: YearPlanCell
  name: string
  basis: 'net' | 'gross'
  onEditRow: () => void
  onClose: () => void
  onSaved: () => void
}) {
  const t = useT()
  const locale = useIntlLocale()
  const { busy, error, save } = useSave(onSaved, onClose)
  const empty = !cell.edited && cell.items.length === 0
  const before = empty ? '' : toField(cell.net, locale)
  const [net, setNet] = React.useState(before)
  const [gross, setGross] = React.useState('')
  const money = (value: string) => formatMoney(value, plan.currency, locale)

  const put = (values: { net: string | null; gross: string | null }) =>
    api.put('/year-plan/cells', { year: plan.year, currency: plan.currency, row_key: row.key, month: cell.month, ...values })

  function submit() {
    // Saving what is already there would pin an automatic figure for nothing.
    if ((net === before && !gross.trim()) || !net.trim()) return onClose()
    void save(() => put({ net: typedAmount(net), gross: gross.trim() ? typedAmount(gross) : null }))
  }

  return (
    <Frame
      title={`${name} · ${monthName(cell.month, locale, 'long')} ${plan.year}`}
      onClose={onClose}
      onSubmit={submit}
      error={error}
      actions={
        <>
          {row.entry_id && (
            <Button type="button" variant="secondary" size="sm" className="mr-auto" onClick={onEditRow}>
              {t('yearPlan.editRow')}
            </Button>
          )}
          {cell.edited && (
            <Button type="button" variant="secondary" size="sm" disabled={busy} title={busy ? t('yearPlan.saving') : undefined} onClick={() => void save(() => put({ net: null, gross: null }))}>
              {t('yearPlan.backToAuto')}
            </Button>
          )}
          <Button type="submit" size="sm" loading={busy}>
            {t('yearPlan.save')}
          </Button>
        </>
      }
    >
      {cell.items.length > 0 && (
        <ul className="max-h-48 divide-y divide-border overflow-y-auto text-sm" aria-label={t('yearPlan.behind')}>
          {cell.items.map((item, index) => (
            <li key={index} className="flex items-baseline gap-3 py-1">
              <span className="min-w-0 flex-1 truncate">{item.label}</span>
              <span className="tabular-nums">{money(basis === 'gross' ? item.gross : item.net)}</span>
            </li>
          ))}
        </ul>
      )}
      {cell.edited && (
        <p className="text-xs text-text-secondary">
          {t('yearPlan.automatic', { amount: money(basis === 'gross' ? cell.auto_gross : cell.auto_net) })}
        </p>
      )}
      <Field label={t('yearPlan.netAmount', { currency: plan.currency })}>
        <input inputMode="decimal" className={fieldClass} value={net} onChange={(e) => setNet(e.target.value)} />
      </Field>
      <Field label={t('yearPlan.grossAmount', { currency: plan.currency })} hint={t('yearPlan.grossHint')}>
        <input inputMode="decimal" className={fieldClass} value={gross} onChange={(e) => setGross(e.target.value)} />
      </Field>
    </Frame>
  )
}

const FREQUENCIES: readonly { value: YearPlanFrequency; label: MessageKey }[] = [
  { value: 'monthly', label: 'yearPlan.freq.monthly' },
  { value: 'quarterly', label: 'yearPlan.freq.quarterly' },
  { value: 'yearly', label: 'yearPlan.freq.yearly' },
  { value: 'once', label: 'yearPlan.freq.once' },
  { value: 'salary14', label: 'yearPlan.freq.salary14' },
]

const MONTHS = Array.from({ length: 12 }, (_, i) => i + 1)
const pad = (month: number) => String(month).padStart(2, '0')

/** Month and year as two lists: Safari on a Mac has no month field. */
function MonthYear({
  label,
  value,
  onChange,
  years,
  none,
}: {
  label: string
  /** `YYYY-MM`, or empty when `none` is offered. */
  value: string
  onChange: (value: string) => void
  years: number[]
  none?: string
}) {
  const t = useT()
  const locale = useIntlLocale()
  const [year, month] = value ? value.split('-') : ['', '']
  return (
    <Field label={label} group>
      <span className="flex gap-2">
        <select
          aria-label={t('yearPlan.monthOf', { label })}
          className={fieldClass}
          value={month}
          onChange={(e) => onChange(e.target.value ? `${year || years[0]}-${e.target.value}` : '')}
        >
          {none && <option value="">{none}</option>}
          {MONTHS.map((m) => (
            <option key={m} value={pad(m)}>
              {monthName(m, locale, 'long')}
            </option>
          ))}
        </select>
        {value && (
          <select aria-label={t('yearPlan.yearOf', { label })} className={cn(fieldClass, 'w-28')} value={year} onChange={(e) => onChange(`${e.target.value}-${month}`)}>
            {years.map((y) => (
              <option key={y} value={String(y)}>
                {y}
              </option>
            ))}
          </select>
        )}
      </span>
    </Field>
  )
}

export function EntryDialog({
  plan,
  entry,
  direction,
  onClose,
  onSaved,
}: {
  plan: YearPlan
  entry: YearPlanEntry | null
  direction: 'in' | 'out'
  onClose: () => void
  onSaved: () => void
}) {
  const t = useT()
  const locale = useIntlLocale()
  const { busy, error, save } = useSave(onSaved, onClose)
  const [label, setLabel] = React.useState(entry?.label ?? '')
  const [amount, setAmount] = React.useState(entry ? toField(entry.amount, locale) : '')
  const [rate, setRate] = React.useState(entry ? toField(entry.tax_rate, locale) : '0')
  const [frequency, setFrequency] = React.useState<YearPlanFrequency>(entry?.frequency ?? 'monthly')
  const [first, setFirst] = React.useState(entry ? entry.first_month.slice(0, 7) : `${plan.year}-01`)
  const [last, setLast] = React.useState(entry?.last_month?.slice(0, 7) ?? '')
  const [extra1, setExtra1] = React.useState(entry?.extra_month_1 ?? 6)
  const [extra2, setExtra2] = React.useState(entry?.extra_month_2 ?? 11)
  const [removing, setRemoving] = React.useState(false)

  const around = [plan.year, ...(entry ? [Number(entry.first_month.slice(0, 4))] : [])]
  const lowest = Math.min(...around) - 3
  const years = Array.from({ length: Math.max(...around) + 6 - lowest }, (_, i) => lowest + i)

  function submit() {
    const body: YearPlanEntryData = {
      direction,
      label,
      currency: entry?.currency ?? plan.currency,
      amount: typedAmount(amount),
      tax_rate: typedAmount(rate) || '0',
      frequency,
      first_month: `${first}-01`,
      last_month: frequency !== 'once' && last ? `${last}-01` : null,
      extra_month_1: frequency === 'salary14' ? extra1 : null,
      extra_month_2: frequency === 'salary14' ? extra2 : null,
    }
    void save(() => (entry ? api.put(`/year-plan/entries/${entry.id}`, body) : api.post('/year-plan/entries', body)))
  }

  const title = entry
    ? t('yearPlan.editRow')
    : t(direction === 'in' ? 'yearPlan.addIncome' : 'yearPlan.addCost')
  const missing = !label.trim() ? t('yearPlan.needName') : !amount.trim() ? t('yearPlan.needAmount') : null
  const extraSelect = (value: number, onChange: (m: number) => void, name: string) => (
    <select aria-label={name} className={fieldClass} value={value} onChange={(e) => onChange(Number(e.target.value))}>
      {MONTHS.map((m) => (
        <option key={m} value={m}>
          {monthName(m, locale, 'long')}
        </option>
      ))}
    </select>
  )

  return (
    <>
      <Frame
        title={title}
        description={entry ? t('yearPlan.editHint') : undefined}
        onClose={onClose}
        onSubmit={submit}
        error={error}
        actions={
          <>
            {entry && (
              <Button type="button" variant="secondary" size="sm" className="mr-auto" onClick={() => setRemoving(true)}>
                {t('yearPlan.remove')}
              </Button>
            )}
            {missing && <span className="text-xs text-text-tertiary">{missing}</span>}
            <Button type="submit" size="sm" loading={busy} disabled={!!missing} title={missing ?? undefined}>
              {t('yearPlan.save')}
            </Button>
          </>
        }
      >
        <Field label={t('yearPlan.name')}>
          <input className={fieldClass} value={label} maxLength={200} onChange={(e) => setLabel(e.target.value)} placeholder={t(direction === 'in' ? 'yearPlan.nameInPh' : 'yearPlan.nameOutPh')} />
        </Field>
        <div className="grid grid-cols-2 gap-2">
          <Field label={t('yearPlan.netAmount', { currency: entry?.currency ?? plan.currency })}>
            <input inputMode="decimal" className={fieldClass} value={amount} onChange={(e) => setAmount(e.target.value)} />
          </Field>
          <Field label={t('yearPlan.taxRate')}>
            <input data-plain inputMode="decimal" className={fieldClass} value={rate} onChange={(e) => setRate(e.target.value)} />
          </Field>
        </div>
        <Field label={t('yearPlan.howOften')}>
          <select className={fieldClass} value={frequency} onChange={(e) => setFrequency(e.target.value as YearPlanFrequency)}>
            {FREQUENCIES.map((f) => (
              <option key={f.value} value={f.value}>
                {t(f.label)}
              </option>
            ))}
          </select>
        </Field>
        {frequency === 'salary14' && (
          <Field label={t('yearPlan.extraMonths')} group>
            <span className="flex gap-2">
              {extraSelect(extra1, setExtra1, t('yearPlan.extraFirst'))}
              {extraSelect(extra2, setExtra2, t('yearPlan.extraSecond'))}
            </span>
          </Field>
        )}
        <MonthYear label={t(frequency === 'once' ? 'yearPlan.when' : 'yearPlan.from')} value={first} onChange={setFirst} years={years} />
        {frequency !== 'once' && <MonthYear label={t('yearPlan.until')} value={last} onChange={setLast} years={years} none={t('yearPlan.noEnd')} />}
      </Frame>
      {entry && (
        <ConfirmDialog
          open={removing}
          onOpenChange={setRemoving}
          title={t('yearPlan.removeTitle', { name: entry.label })}
          description={t('yearPlan.removeText')}
          confirmLabel={t('yearPlan.remove')}
          cancelLabel={t('yearPlan.cancel')}
          variant="danger"
          onConfirm={() => save(() => api.delete(`/year-plan/entries/${entry.id}`))}
        />
      )}
    </>
  )
}

export function SettingsDialog({ plan, onClose, onSaved }: { plan: YearPlan; onClose: () => void; onSaved: () => void }) {
  const t = useT()
  const locale = useIntlLocale()
  const { busy, error, save } = useSave(onSaved, onClose)
  const [balance, setBalance] = React.useState(toField(plan.starting_balance, locale))
  const [rate, setRate] = React.useState(plan.project_tax_rate != null ? toField(plan.project_tax_rate, locale) : '')

  return (
    <Frame
      title={t('yearPlan.settingsTitle', { year: plan.year })}
      onClose={onClose}
      onSubmit={() =>
        void save(() =>
          api.put('/year-plan/settings', {
            year: plan.year,
            currency: plan.currency,
            starting_balance: typedAmount(balance) || '0',
            include_sent_quotes: plan.include_sent_quotes,
            project_tax_rate: rate.trim() ? typedAmount(rate) : null,
          }),
        )
      }
      error={error}
      actions={
        <Button type="submit" size="sm" loading={busy}>
          {t('yearPlan.save')}
        </Button>
      }
    >
      <Field label={t('yearPlan.balanceOn', { year: plan.year, currency: plan.currency })}>
        <input inputMode="decimal" className={fieldClass} value={balance} onChange={(e) => setBalance(e.target.value)} />
      </Field>
      <Field label={t('yearPlan.projectTax')} hint={t('yearPlan.projectTaxHint')}>
        <input data-plain inputMode="decimal" className={fieldClass} value={rate} onChange={(e) => setRate(e.target.value)} />
      </Field>
    </Frame>
  )
}
