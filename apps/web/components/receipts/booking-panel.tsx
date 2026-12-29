'use client'

import * as React from 'react'
import { ApiError } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import { Button } from '@/components/ui/button'
import { placesOf, useSuppliers } from '@/app/(dashboard)/projects/[id]/budgets/[budgetId]/budget-costs'
import type { Budget, BudgetLedger, BudgetSheet, ProjectPage } from '@/types'
import { FIELD, Labelled } from './receipt-bits'
import { receiptsApi, toWireAmount, useCompanyGet, type Receipt, type ReceiptVat } from './receipts-api'

type Mode = 'new' | 'existing'

/**
 * Put a receipt into a budget: a new cost entry, or one that is already there.
 * The budget counts net (D84), the receipt shows the total. The person picks
 * the VAT rate and the server's net for it fills the field, or they type the
 * net themselves. Nothing is worked out here, and nothing is chosen for them.
 */
export function BookingPanel({ receipt, onDone }: { receipt: Receipt; onDone: (next: Receipt) => void }) {
  const t = useT()
  const intl = useIntlLocale()
  const [mode, setMode] = React.useState<Mode>('new')
  const [projectChoice, setProjectChoice] = React.useState('')
  const [budgetChoice, setBudgetChoice] = React.useState('')
  const [place, setPlace] = React.useState('')
  const [commitment, setCommitment] = React.useState('')
  const [party, setParty] = React.useState('')
  const [payee, setPayee] = React.useState('')
  const [typedNet, setTypedNet] = React.useState('')
  const [rate, setRate] = React.useState('')
  const [date, setDate] = React.useState(receipt.uploaded_at.slice(0, 10))
  const [paidOn, setPaidOn] = React.useState('')
  const [reference, setReference] = React.useState('')
  const [description, setDescription] = React.useState(receipt.note ?? '')
  const [actual, setActual] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const projectId = receipt.project_id ?? projectChoice
  const projects = useCompanyGet<ProjectPage>(receipt.project_id ? null : '/projects?limit=200')
  const budgets = useCompanyGet<Budget[]>(projectId ? `/projects/${projectId}/budgets` : null)
  const usable = (budgets.data ?? []).filter((b) => b.is_active && !b.is_closed)
  // The primary budget first; the person can pick another.
  const budgetId = usable.some((b) => b.id === budgetChoice)
    ? budgetChoice
    : (usable.find((b) => b.is_primary) ?? usable[0])?.id ?? ''
  const sheet = useCompanyGet<BudgetSheet>(budgetId && mode === 'new' ? `/budgets/${budgetId}` : null)
  const ledger = useCompanyGet<BudgetLedger>(budgetId ? `/budgets/${budgetId}/ledger` : null)
  const suppliers = useSuppliers(mode === 'new')
  // The amount is part of the key so that a corrected total is split again.
  const vat = useCompanyGet<ReceiptVat>(mode === 'new' ? `/receipts/${receipt.id}/vat?total=${receipt.amount}` : null)
  const rates = vat.data?.options ?? []
  const percent = new Intl.NumberFormat(intl, { maximumFractionDigits: 2 })
  const net = rate ? (rates.find((o) => o.rate === rate)?.net ?? '') : typedNet
  const places = sheet.data ? placesOf(sheet.data, t) : []
  const openOrders = (ledger.data?.commitments ?? []).filter((c) => !c.is_voided && c.status === 'open')
  const entries = (ledger.data?.actuals ?? []).filter((a) => !a.is_voided)

  function missing(): string | null {
    if (!projectId) return t('receipts.book.error.project')
    if (!budgetId) return t('receipts.book.error.budget')
    if (mode === 'existing') return actual ? null : t('receipts.book.error.entry')
    if (!place) return t('receipts.book.error.line')
    if (!net.trim()) return t('receipts.book.error.net')
    if (!date) return t('receipts.book.error.date')
    return null
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    const problem = missing()
    if (problem) return setError(problem)
    setBusy(true)
    setError(null)
    try {
      if (mode === 'existing') {
        onDone(await receiptsApi.attach(receipt.id, { budget_id: budgetId, actual_id: actual }))
      } else {
        const [section_id, line_id] = place.split('|')
        onDone(
          await receiptsApi.book(receipt.id, {
            budget_id: budgetId,
            section_id,
            line_id: line_id || null,
            commitment_id: commitment || null,
            party_id: party || null,
            payee_text: party ? null : payee.trim() || null,
            description: description.trim() || null,
            reference: reference.trim() || null,
            amount: toWireAmount(net),
            incurred_on: date,
            paid_on: paidOn || null,
          }),
        )
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : t('receipts.book.error.save'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} noValidate className="space-y-3 rounded-lg border border-border bg-bg-secondary p-4">
      <h2 className="text-sm font-semibold text-text-primary">{t('receipts.book.title')}</h2>
      <div role="group" aria-label={t('receipts.book.title')} className="flex flex-wrap gap-1">
        {(['new', 'existing'] as const).map((key) => (
          <Button key={key} type="button" size="sm" variant={mode === key ? 'secondary' : 'ghost'} aria-pressed={mode === key} onClick={() => setMode(key)}>
            {t(key === 'new' ? 'receipts.book.new' : 'receipts.book.existing')}
          </Button>
        ))}
      </div>

      {!receipt.project_id && (
        <Labelled label={t('receipts.field.project')} htmlFor="book-project">
          <select id="book-project" className={FIELD} value={projectChoice} onChange={(e) => setProjectChoice(e.target.value)}>
            <option value="">{t('receipts.chooseProject')}</option>
            {(projects.data?.projects ?? []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </Labelled>
      )}
      {projectId && budgets.data && usable.length === 0 ? (
        <p className="text-sm text-status-warning">{t('receipts.book.noBudget')}</p>
      ) : (
        <Labelled label={t('receipts.book.budget')} htmlFor="book-budget">
          <select id="book-budget" className={FIELD} value={budgetId} onChange={(e) => { setBudgetChoice(e.target.value); setPlace(''); setActual(''); setCommitment('') }}>
            {!budgetId && <option value="">{t('receipts.book.chooseBudget')}</option>}
            {usable.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </select>
        </Labelled>
      )}

      {mode === 'existing' ? (
        <Labelled label={t('receipts.book.entry')} htmlFor="book-entry">
          <select id="book-entry" className={FIELD} value={actual} onChange={(e) => setActual(e.target.value)}>
            <option value="">{budgetId && ledger.data && entries.length === 0 ? t('receipts.book.noEntries') : t('receipts.book.chooseEntry')}</option>
            {entries.map((a) => (
              <option key={a.id} value={a.id}>
                {[a.incurred_on, a.payee, formatMoney(a.amount, receipt.currency, intl), a.line_description ?? a.section_name].filter(Boolean).join(' · ')}
              </option>
            ))}
          </select>
        </Labelled>
      ) : (
        <>
          <Labelled label={t('receipts.book.line')} htmlFor="book-line">
            <select id="book-line" className={FIELD} value={place} onChange={(e) => setPlace(e.target.value)}>
              <option value="">{t('receipts.book.chooseLine')}</option>
              {places.map((p) => (
                <option key={p.value} value={p.value}>
                  {p.label}
                </option>
              ))}
            </select>
          </Labelled>
          <Labelled label={t('receipts.book.rate')} hint={vat.error ? t('receipts.book.ratesFailed') : undefined} htmlFor="book-rate">
            <select
              id="book-rate"
              className={FIELD}
              value={rate}
              onChange={(e) => {
                if (!e.target.value) setTypedNet(net)
                setRate(e.target.value)
              }}
            >
              <option value="">{t('receipts.book.typeNet')}</option>
              {rates.map((o) => (
                <option key={o.rate} value={o.rate}>
                  {t('receipts.book.rateOption', { rate: percent.format(Number(o.rate)), vat: formatMoney(o.vat, receipt.currency, intl) })}
                </option>
              ))}
            </select>
          </Labelled>
          <Labelled label={t('receipts.book.net')} hint={t('receipts.book.netHint', { total: formatMoney(receipt.amount, receipt.currency, intl) })} htmlFor="book-net">
            <input
              id="book-net"
              className={FIELD}
              inputMode="decimal"
              autoComplete="off"
              value={net}
              onChange={(e) => {
                setRate('')
                setTypedNet(e.target.value)
              }}
            />
          </Labelled>
          <Labelled label={t('receipts.book.supplier')} htmlFor="book-party">
            <select id="book-party" className={FIELD} value={party} onChange={(e) => setParty(e.target.value)}>
              <option value="">{t('receipts.book.typeName')}</option>
              {suppliers.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </Labelled>
          {!party && (
            <Labelled label={t('receipts.book.payee')} htmlFor="book-payee">
              <input id="book-payee" className={FIELD} value={payee} maxLength={255} onChange={(e) => setPayee(e.target.value)} />
            </Labelled>
          )}
          {openOrders.length > 0 && (
            <Labelled label={t('receipts.book.order')} htmlFor="book-order">
              <select id="book-order" className={FIELD} value={commitment} onChange={(e) => setCommitment(e.target.value)}>
                <option value="">{t('receipts.book.noOrder')}</option>
                {openOrders.map((c) => (
                  <option key={c.id} value={c.id}>
                    {[c.reference, c.payee, formatMoney(c.open_amount, receipt.currency, intl), c.description].filter(Boolean).join(' · ')}
                  </option>
                ))}
              </select>
            </Labelled>
          )}
          <div className="grid gap-3 sm:grid-cols-2">
            <Labelled label={t('receipts.book.date')} htmlFor="book-date">
              <input id="book-date" type="date" className={FIELD} value={date} onChange={(e) => setDate(e.target.value)} />
            </Labelled>
            <Labelled label={t('receipts.book.paidOn')} hint={t('receipts.book.paidOnHint')} htmlFor="book-paid">
              <input id="book-paid" type="date" className={FIELD} value={paidOn} onChange={(e) => setPaidOn(e.target.value)} />
            </Labelled>
          </div>
          <Labelled label={t('receipts.book.reference')} htmlFor="book-ref">
            <input id="book-ref" className={FIELD} value={reference} maxLength={128} onChange={(e) => setReference(e.target.value)} />
          </Labelled>
          <Labelled label={t('receipts.book.description')} htmlFor="book-desc">
            <input id="book-desc" className={FIELD} value={description} maxLength={500} onChange={(e) => setDescription(e.target.value)} />
          </Labelled>
        </>
      )}

      {error && (
        <p role="alert" className="text-sm text-status-error">
          {error}
        </p>
      )}
      <Button type="submit" className="w-full" disabled={busy} title={busy ? t('receipts.saving') : undefined}>
        {t(mode === 'new' ? 'receipts.book.submit' : 'receipts.book.attach')}
      </Button>
    </form>
  )
}
