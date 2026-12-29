'use client'

import * as React from 'react'
import { fillFrom } from '@/lib/date-fields'
import { Download, Upload } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { formatAmount } from '@/lib/money'
import { useT, type TranslateFn } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type {
  ActualImportPreview,
  ActualImportResult,
  BudgetActualCreated,
  BudgetCommitment,
  BudgetCommitmentCreated,
  BudgetLedger,
  BudgetSheet,
  CostEntryDuplicate,
  Party,
  PartyPage,
} from '@/types'
import { EntryList, toApiAmount } from './budget-tracking'

/**
 * The Costs tab (slice B1): one ledger of orders and invoices, the Add
 * dialogs, close / cancel / void, and the actuals CSV.
 *
 * **Nothing here computes money.** An entry's open amount is the API's
 * `open_amount`; the totals live on the sheet and the top sheet, from
 * `GET /tracking`. The one transformation is reading a German decimal comma
 * back into the API's form — string handling, not arithmetic.
 *
 * **A duplicate is a warning, never a refusal.** Before saving, the form asks
 * `GET /budgets/{id}/duplicates` — the same comparison the server runs on
 * create — and if anything comes back it shows the matches and offers "Save
 * anyway". A supplier really can invoice the same amount twice in a month.
 */

export type EntryKind = 'commitment' | 'actual'

export const today = () => new Date().toISOString().slice(0, 10)

interface Place {
  value: string
  label: string
  section_id: string
  line_id: string | null
}

/** Every place a cost can be booked: each section on its own, and each line
 *  inside it. The section-only choice is the unbudgeted cost. */
export function placesOf(sheet: BudgetSheet, t: TranslateFn): Place[] {
  const sections = [...sheet.sections].sort((a, b) => a.position - b.position)
  const ordered = [
    ...sections.filter((section) => !section.parent_id).flatMap((parent) => [
      parent,
      ...sections.filter((section) => section.parent_id === parent.id),
    ]),
  ]
  const places: Place[] = []
  for (const section of ordered) {
    const prefix = `${section.code ? `${section.code} ` : ''}${section.name}`
    places.push({
      value: `${section.id}|`,
      label: t('cost.sectionOnly', { prefix }),
      section_id: section.id,
      line_id: null,
    })
    for (const line of sheet.lines
      .filter((row) => row.section_id === section.id)
      .sort((a, b) => a.position - b.position)) {
      places.push({
        value: `${section.id}|${line.id}`,
        label: `${prefix} › ${line.description}`,
        section_id: section.id,
        line_id: line.id,
      })
    }
  }
  return places
}

export function useSuppliers(enabled: boolean) {
  const [suppliers, setSuppliers] = React.useState<Party[]>([])
  React.useEffect(() => {
    if (!enabled) return
    let cancelled = false
    api
      .get<PartyPage>('/parties?role=supplier&limit=200')
      .then((page) => {
        if (!cancelled && page && Array.isArray(page.parties)) setSuppliers(page.parties)
      })
      .catch(() => {
        // The picker falls back to typed text; a failed lookup must not
        // block recording a cost (rule 17c — an unknown value never blocks).
      })
    return () => {
      cancelled = true
    }
  }, [enabled])
  return suppliers
}

export function EntryForm({
  kind,
  sheet,
  defaults,
  openCommitments,
  canPickParty = true,
  onSaved,
  onCancel,
}: {
  kind: EntryKind
  sheet: BudgetSheet
  defaults?: { section_id?: string; line_id?: string | null }
  openCommitments: BudgetCommitment[]
  canPickParty?: boolean
  onSaved: (duplicates: CostEntryDuplicate[]) => Promise<void> | void
  onCancel: () => void
}) {
  const t = useT()
  const budgetId = sheet.budget.id
  const places = React.useMemo(() => placesOf(sheet, t), [sheet, t])
  const suppliers = useSuppliers(canPickParty)
  const initialPlace = defaults?.section_id ? `${defaults.section_id}|${defaults.line_id ?? ''}` : places[0]?.value ?? ''
  const [place, setPlace] = React.useState(initialPlace)
  const [search, setSearch] = React.useState('')
  const [partyId, setPartyId] = React.useState('')
  const [payeeText, setPayeeText] = React.useState('')
  const [description, setDescription] = React.useState('')
  const [reference, setReference] = React.useState('')
  const [amount, setAmount] = React.useState('')
  const [date, setDate] = React.useState(today())
  const [paidOn, setPaidOn] = React.useState('')
  const [commitmentId, setCommitmentId] = React.useState('')
  const [warnings, setWarnings] = React.useState<CostEntryDuplicate[] | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)

  const shown = search.trim()
    ? places.filter((row) => row.label.toLowerCase().includes(search.trim().toLowerCase()) || row.value === place)
    : places
  const chosen = places.find((row) => row.value === place)
  const linkable = openCommitments.filter((row) => !chosen || row.section_id === chosen.section_id)

  // Why Save is not available, said in a sentence (rule 17c).
  const missing: string[] = []
  if (!chosen) missing.push(t('cost.m.where'))
  if (!amount.trim()) missing.push(t('cost.m.amount'))
  if (!date) missing.push(t(kind === 'commitment' ? 'cost.m.orderDate' : 'cost.m.invoiceDate'))

  const body = () => ({
    section_id: chosen!.section_id,
    line_id: chosen!.line_id,
    party_id: partyId || null,
    payee_text: partyId ? null : payeeText.trim() || null,
    description: description.trim() || null,
    reference: reference.trim() || null,
    amount: toApiAmount(amount),
    ...(kind === 'commitment'
      ? { commitment_date: date }
      : { incurred_on: date, paid_on: paidOn || null, commitment_id: commitmentId || null }),
  })

  const create = async () => {
    const path = `/budgets/${budgetId}/${kind === 'commitment' ? 'commitments' : 'actuals'}`
    const created = await api.post<BudgetCommitmentCreated | BudgetActualCreated>(path, body())
    await onSaved(created.duplicates ?? [])
  }

  const submit = async (anyway: boolean) => {
    if (missing.length) return
    setBusy(true)
    setError(null)
    try {
      if (!anyway) {
        const query = new URLSearchParams({ amount: toApiAmount(amount) })
        if (partyId) query.set('party_id', partyId)
        else if (payeeText.trim()) query.set('payee_text', payeeText.trim())
        if (reference.trim()) query.set('reference', reference.trim())
        const found = await api.get<CostEntryDuplicate[]>(`/budgets/${budgetId}/duplicates?${query.toString()}`)
        if (Array.isArray(found) && found.length > 0) {
          setWarnings(found)
          return
        }
      }
      await create()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cost.saveFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form
      data-testid={`entry-form-${kind}`}
      onSubmit={(event) => {
        event.preventDefault()
        void submit(false)
      }}
      className="space-y-2 rounded-md border border-border bg-bg-secondary p-3 text-sm"
    >
      <p className="text-xs font-medium text-text-primary">
        {t(kind === 'commitment' ? 'cost.f.newCommitment' : 'cost.f.newActual')}
      </p>
      <div>
        <input
          aria-label={t('cost.f.searchAria')}
          placeholder={t('cost.f.searchPh')}
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          className="w-full rounded border border-border bg-transparent px-2 py-1 text-xs"
        />
        <select
          aria-label={t('cost.f.whereAria')}
          value={place}
          onChange={(event) => setPlace(event.target.value)}
          className="mt-1 w-full rounded border border-border bg-transparent px-2 py-1 text-xs"
        >
          {shown.map((row) => (
            <option key={row.value} value={row.value}>
              {row.label}
            </option>
          ))}
        </select>
      </div>
      <div className="grid grid-cols-2 gap-2">
        {canPickParty && suppliers.length > 0 && (
          <select
            aria-label={t('cost.f.supplierAria')}
            value={partyId}
            onChange={(event) => {
              setPartyId(event.target.value)
              if (event.target.value) setPayeeText('')
            }}
            className="rounded border border-border bg-transparent px-2 py-1 text-xs"
          >
            <option value="">{t('cost.f.supplierPick')}</option>
            {suppliers.map((party) => (
              <option key={party.id} value={party.id}>
                {party.name}
              </option>
            ))}
          </select>
        )}
        <input
          aria-label={t('cost.f.payeeAria')}
          placeholder={partyId ? t('cost.f.payeeUsing') : t('cost.f.payeePh')}
          disabled={!!partyId}
          title={partyId ? t('cost.f.payeeTip') : undefined}
          value={payeeText}
          onChange={(event) => setPayeeText(event.target.value)}
          className="rounded border border-border bg-transparent px-2 py-1 text-xs disabled:opacity-50"
        />
        <input
          aria-label={t('cost.f.description')}
          placeholder={t('cost.f.description')}
          value={description}
          onChange={(event) => setDescription(event.target.value)}
          className="rounded border border-border bg-transparent px-2 py-1 text-xs"
        />
        <input
          aria-label={t('cost.f.reference')}
          placeholder={t(kind === 'commitment' ? 'cost.f.refPoPh' : 'cost.f.refInvPh')}
          value={reference}
          onChange={(event) => setReference(event.target.value)}
          className="rounded border border-border bg-transparent px-2 py-1 text-xs"
        />
        <input
          aria-label={t('cost.f.amountAria')}
          data-money
          placeholder={t('cost.f.amountPh')}
          value={amount}
          onChange={(event) => setAmount(event.target.value)}
          className="rounded border border-border bg-transparent px-2 py-1 text-right text-xs tabular-nums"
        />
        <input
          aria-label={t(kind === 'commitment' ? 'cost.f.orderDate' : 'cost.f.invoiceDate')}
          type="date"
          value={date}
          onChange={(event) => setDate(event.target.value)}
          className="rounded border border-border bg-transparent px-2 py-1 text-xs"
        />
        {kind === 'actual' && (
          <>
            <input
              aria-label={t('cost.f.paidOn')}
              type="date"
              value={paidOn}
              onFocus={fillFrom(paidOn, date, setPaidOn)}
              onChange={(event) => setPaidOn(event.target.value)}
              className="rounded border border-border bg-transparent px-2 py-1 text-xs"
            />
            <select
              aria-label={t('cost.f.settles')}
              value={commitmentId}
              onChange={(event) => setCommitmentId(event.target.value)}
              className="rounded border border-border bg-transparent px-2 py-1 text-xs"
            >
              <option value="">{t('cost.f.noLink')}</option>
              {linkable.map((row) => (
                <option key={row.id} value={row.id}>
                  {(row.reference || row.description || row.payee || t('cost.f.orderFallback')) +
                    t('cost.f.open', { amount: formatAmount(row.open_amount) })}
                </option>
              ))}
            </select>
          </>
        )}
      </div>
      <p className="text-[11px] text-text-tertiary">{t('cost.f.note')}</p>

      {warnings && warnings.length > 0 && (
        <div data-testid="duplicate-warning" role="alert" className="rounded border border-status-warning/50 p-2 text-xs">
          <p className="font-medium text-status-warning">
            {t('cost.dup', { count: warnings.length })}
          </p>
          <ul className="mt-1 list-disc pl-4 text-text-secondary">
            {warnings.map((row) => (
              <li key={row.id}>
                {t(row.kind === 'commitment' ? 'cost.dupOrder' : 'cost.dupInvoice')} {row.date} · {row.payee ?? t('cost.noPayee')}
                {row.reference ? ` · ${row.reference}` : ''} · {formatAmount(row.amount)}
              </li>
            ))}
          </ul>
          <div className="mt-2 flex gap-2">
            <button
              type="button"
              data-testid="save-anyway"
              disabled={busy}
              onClick={() => void submit(true)}
              className="rounded-md bg-accent px-2 py-1 font-medium text-white disabled:opacity-50"
            >
              {t('cost.saveAnyway')}
            </button>
            <button type="button" onClick={() => setWarnings(null)} className="rounded-md border border-border px-2 py-1">
              {t('cost.changeIt')}
            </button>
          </div>
        </div>
      )}

      {error && (
        <p role="alert" className="text-xs text-danger">
          {error}
        </p>
      )}

      {!warnings && (
        <div className="flex items-center gap-2">
          <button
            type="submit"
            data-testid={`save-${kind}`}
            disabled={busy || missing.length > 0}
            className="rounded-md bg-accent px-3 py-1 text-xs font-medium text-white disabled:opacity-50"
          >
            {t(`cost.save.${kind}` as MessageKey)}
          </button>
          <button type="button" onClick={onCancel} className="text-xs text-text-secondary">
            {t('cost.cancel')}
          </button>
          {missing.length > 0 && (
            <span data-testid="entry-missing" className="text-[11px] text-text-tertiary">
              {t('cost.needs', { list: missing.join(', ') })}
            </span>
          )}
        </div>
      )}
    </form>
  )
}

export function CostsTab({
  sheet,
  canEdit,
  closed = false,
  canPickParty,
  onChange,
}: {
  sheet: BudgetSheet
  canEdit: boolean
  closed?: boolean
  canPickParty: boolean
  onChange: () => Promise<void> | void
}) {
  const t = useT()
  const budgetId = sheet.budget.id
  const [ledger, setLedger] = React.useState<BudgetLedger | null>(null)
  const [filters, setFilters] = React.useState({
    section_id: '',
    line_id: '',
    payee: '',
    status: '',
    date_from: '',
    date_to: '',
    include_voided: false,
  })
  const [adding, setAdding] = React.useState<EntryKind | null>(null)
  const [importing, setImporting] = React.useState(false)
  const [notice, setNotice] = React.useState<string | null>(null)
  const [error, setError] = React.useState<string | null>(null)

  const load = React.useCallback(async () => {
    const query = new URLSearchParams()
    for (const [key, value] of Object.entries(filters)) {
      if (key === 'include_voided') {
        if (value) query.set(key, 'true')
      } else if (value) {
        query.set(key, String(value))
      }
    }
    try {
      setLedger(await api.get<BudgetLedger>(`/budgets/${budgetId}/ledger?${query.toString()}`))
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cost.loadFailed'))
    }
  }, [budgetId, filters, t])

  React.useEffect(() => {
    void load()
  }, [load])

  const refresh = async () => {
    await onChange()
    await load()
  }

  const act = async (call: () => Promise<unknown>, failure: string) => {
    setError(null)
    try {
      await call()
      await refresh()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : failure)
    }
  }

  const ask = (question: string) => {
    const answer = window.prompt(question)
    return answer && answer.trim() ? answer.trim() : null
  }

  const exportCsv = async () => {
    setError(null)
    try {
      const blob = await api.download(`/budgets/${budgetId}/actuals/export.csv`)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `actuals-${sheet.budget.name}.csv`
      link.click()
      URL.revokeObjectURL(url)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cost.exportFailed'))
    }
  }

  const sections = [...sheet.sections].sort((a, b) => a.position - b.position)
  const lines = sheet.lines.filter((line) => !filters.section_id || line.section_id === filters.section_id)

  return (
    <div data-testid="costs-tab" className="mt-4">
      <div className="flex flex-wrap items-center gap-2">
        {canEdit && (
          <>
            <button
              type="button"
              data-testid="add-commitment"
              onClick={() => setAdding('commitment')}
              className="rounded-md border border-border px-3 py-1.5 text-sm"
            >
              {t('cost.addCommitment')}
            </button>
            <button
              type="button"
              data-testid="add-actual"
              onClick={() => setAdding('actual')}
              className="rounded-md border border-border px-3 py-1.5 text-sm"
            >
              {t('cost.addActual')}
            </button>
            <button
              type="button"
              data-testid="import-actuals"
              onClick={() => setImporting(!importing)}
              className="inline-flex items-center gap-1 rounded-md border border-border px-3 py-1.5 text-sm"
            >
              <Upload className="h-3.5 w-3.5" /> {t('cost.importCsv')}
            </button>
          </>
        )}
        <button
          type="button"
          data-testid="export-actuals"
          onClick={() => void exportCsv()}
          className="inline-flex items-center gap-1 rounded-md border border-border px-3 py-1.5 text-sm"
        >
          <Download className="h-3.5 w-3.5" /> {t('cost.exportCsv')}
        </button>
      </div>
      {!canEdit &&
        (closed ? (
          <p data-testid="costs-closed" className="mt-2 text-xs text-text-secondary">
            {t('cost.closed')}
          </p>
        ) : (
          <p data-testid="costs-read-only" className="mt-2 text-xs text-text-secondary">
            {t('cost.readOnly')}
          </p>
        ))}

      {adding && (
        <div className="mt-3 max-w-2xl">
          <EntryForm
            kind={adding}
            sheet={sheet}
            canPickParty={canPickParty}
            openCommitments={(ledger?.commitments ?? []).filter((row) => row.status === 'open' && !row.is_voided)}
            onSaved={async (duplicates) => {
              setAdding(null)
              setNotice(duplicates.length ? t('cost.savedDup', { count: duplicates.length }) : t('cost.saved'))
              await refresh()
            }}
            onCancel={() => setAdding(null)}
          />
        </div>
      )}
      {importing && canEdit && (
        <ActualsImport budgetId={budgetId} onApplied={refresh} onClose={() => setImporting(false)} />
      )}

      <div className="mt-4 flex flex-wrap items-end gap-2 text-xs">
        <select
          aria-label={t('cost.fl.section')}
          value={filters.section_id}
          onChange={(event) => setFilters({ ...filters, section_id: event.target.value, line_id: '' })}
          className="rounded border border-border bg-transparent px-2 py-1"
        >
          <option value="">{t('cost.fl.allSections')}</option>
          {sections.map((section) => (
            <option key={section.id} value={section.id}>
              {section.code ? `${section.code} ` : ''}
              {section.name}
            </option>
          ))}
        </select>
        <select
          aria-label={t('cost.fl.line')}
          value={filters.line_id}
          onChange={(event) => setFilters({ ...filters, line_id: event.target.value })}
          className="rounded border border-border bg-transparent px-2 py-1"
        >
          <option value="">{t('cost.fl.allLines')}</option>
          {lines.map((line) => (
            <option key={line.id} value={line.id}>
              {line.description}
            </option>
          ))}
        </select>
        <input
          aria-label={t('cost.fl.payeeAria')}
          placeholder={t('cost.fl.payee')}
          value={filters.payee}
          onChange={(event) => setFilters({ ...filters, payee: event.target.value })}
          className="rounded border border-border bg-transparent px-2 py-1"
        />
        <select
          aria-label={t('cost.fl.statusAria')}
          value={filters.status}
          onChange={(event) => setFilters({ ...filters, status: event.target.value })}
          className="rounded border border-border bg-transparent px-2 py-1"
        >
          <option value="">{t('cost.fl.anyStatus')}</option>
          <option value="open">{t('cost.fl.open')}</option>
          <option value="closed">{t('cost.fl.closed')}</option>
          <option value="cancelled">{t('cost.fl.cancelled')}</option>
        </select>
        <input
          aria-label={t('cost.fl.from')}
          type="date"
          value={filters.date_from}
          onChange={(event) => setFilters({ ...filters, date_from: event.target.value })}
          className="rounded border border-border bg-transparent px-2 py-1"
        />
        <input
          aria-label={t('cost.fl.to')}
          type="date"
          value={filters.date_to}
          min={filters.date_from || undefined}
          onFocus={fillFrom(filters.date_to, filters.date_from, (next) => setFilters({ ...filters, date_to: next }))}
          onChange={(event) => setFilters({ ...filters, date_to: event.target.value })}
          className="rounded border border-border bg-transparent px-2 py-1"
        />
        <label className="flex items-center gap-1 text-text-secondary">
          <input
            type="checkbox"
            data-testid="show-voided"
            checked={filters.include_voided}
            onChange={(event) => setFilters({ ...filters, include_voided: event.target.checked })}
          />
          {t('cost.fl.voided')}
        </label>
      </div>

      {notice && (
        <p data-testid="costs-notice" className="mt-3 text-xs text-text-secondary">
          {notice}
        </p>
      )}
      {error && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {error}
        </p>
      )}

      <EntryList
        ledger={ledger}
        canEdit={canEdit}
        onVoid={(kind, id) => {
          const reason = ask(t('cost.ask.void'))
          if (!reason) return
          void act(
            () => api.post(`/budgets/${budgetId}/${kind === 'commitment' ? 'commitments' : 'actuals'}/${id}/void`, { reason }),
            t('cost.voidFailed'),
          )
        }}
        onClose={(row) => {
          const reason = ask(t('cost.ask.close'))
          if (!reason) return
          void act(() => api.post(`/budgets/${budgetId}/commitments/${row.id}/close`, { reason }), t('cost.closeFailed'))
        }}
        onCancel={(row) => {
          const reason = ask(t('cost.ask.cancel'))
          if (!reason) return
          void act(() => api.post(`/budgets/${budgetId}/commitments/${row.id}/cancel`, { reason }), t('cost.cancelFailed'))
        }}
      />
    </div>
  )
}

const IMPORT_LABELS: Record<string, MessageKey> = {
  create: 'cost.i.new',
  duplicate: 'cost.i.duplicate',
  error: 'cost.i.error',
}

/** Preview, tick any duplicates to import anyway, then apply with the digest. */
export function ActualsImport({
  budgetId,
  onApplied,
  onClose,
}: {
  budgetId: string
  onApplied: () => Promise<void> | void
  onClose: () => void
}) {
  const t = useT()
  const [file, setFile] = React.useState<File | null>(null)
  const [preview, setPreview] = React.useState<ActualImportPreview | null>(null)
  const [applied, setApplied] = React.useState<ActualImportResult | null>(null)
  const [ticked, setTicked] = React.useState<Set<number>>(new Set())
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)

  const runPreview = async (chosen: File) => {
    setBusy(true)
    setPreview(null)
    setApplied(null)
    setTicked(new Set())
    setError(null)
    const form = new FormData()
    form.append('file', chosen)
    try {
      setPreview(await api.upload<ActualImportPreview>(`/budgets/${budgetId}/actuals/import/preview`, form))
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cost.i.readFailed'))
    } finally {
      setBusy(false)
    }
  }

  const apply = async () => {
    if (!file || !preview) return
    setBusy(true)
    setError(null)
    const form = new FormData()
    form.append('file', file)
    const query = new URLSearchParams({ expected_digest: preview.digest })
    ticked.forEach((line) => query.append('include_duplicates', String(line)))
    try {
      setApplied(await api.upload<ActualImportResult>(`/budgets/${budgetId}/actuals/import?${query.toString()}`, form))
      await onApplied()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cost.i.refused'))
    } finally {
      setBusy(false)
    }
  }

  const result = applied ?? preview
  const actionable = preview ? preview.creates + ticked.size : 0

  return (
    <section data-testid="actuals-import" className="mt-4 rounded-md border border-border bg-bg-secondary p-4">
      <div className="flex items-start justify-between gap-3">
        <label className="text-xs text-text-secondary">
          {t('cost.i.label')}
          <input
            type="file"
            accept=".csv,text/csv,text/plain"
            data-testid="actuals-import-file"
            onChange={(event) => {
              const chosen = event.target.files?.[0] ?? null
              setFile(chosen)
              if (chosen) void runPreview(chosen)
            }}
            className="mt-2 block text-sm text-text-primary"
          />
        </label>
        <button type="button" onClick={onClose} className="text-xs text-text-secondary">
          {t('cost.i.close')}
        </button>
      </div>
      <p className="mt-2 text-xs text-text-tertiary">
        {t('cost.i.cols')} <code>date;description;payee;reference;amount;section_code;line_description;paid_on</code>.
        {t('cost.i.help1')}<code>10.000</code>{t('cost.i.help2')}
      </p>
      {error && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {error}
        </p>
      )}
      {result && (
        <>
          <p data-testid="actuals-import-summary" className="mt-3 text-sm text-text-primary">
            {applied
              ? t('cost.i.applied', { count: applied.created })
              : t('cost.i.preview', { creates: result.creates, duplicates: result.duplicates, errors: result.errors })}
          </p>
          <table className="mt-2 w-full text-xs">
            <thead>
              <tr className="border-b border-border text-left text-text-tertiary">
                <th className="py-1 pr-2 font-medium">{t('cost.i.row')}</th>
                <th className="py-1 pr-2 font-medium">{t('cost.i.section')}</th>
                <th className="py-1 pr-2 font-medium">{t('cost.i.description')}</th>
                <th className="py-1 pr-2 font-medium">{t('cost.i.what')}</th>
                <th className="py-1 font-medium">{t('cost.i.detail')}</th>
              </tr>
            </thead>
            <tbody>
              {result.rows.map((row) => (
                <tr key={row.line_number} data-testid="actuals-import-row" className="border-b border-border/60">
                  <td className="py-1 pr-2">{row.line_number}</td>
                  <td className="py-1 pr-2 font-mono">{row.section_code}</td>
                  <td className="py-1 pr-2">{row.description}</td>
                  <td className={`py-1 pr-2 ${row.action === 'error' ? 'text-danger' : ''}`}>
                    {row.action === 'duplicate' && !applied ? (
                      <label className="flex items-center gap-1">
                        <input
                          type="checkbox"
                          aria-label={t('cost.i.anywayAria', { n: row.line_number })}
                          checked={ticked.has(row.line_number)}
                          onChange={(event) =>
                            setTicked((previous) => {
                              const next = new Set(previous)
                              if (event.target.checked) next.add(row.line_number)
                              else next.delete(row.line_number)
                              return next
                            })
                          }
                        />
                        {t('cost.i.anyway')}
                      </label>
                    ) : (
                      IMPORT_LABELS[row.action] ? t(IMPORT_LABELS[row.action]) : row.action
                    )}
                  </td>
                  <td className="py-1 text-text-secondary">{row.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!applied && (
            <div className="mt-3 flex items-center gap-3">
              <button
                type="button"
                data-testid="actuals-import-apply"
                disabled={busy || actionable === 0}
                onClick={() => void apply()}
                className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
              >
                {t('cost.i.add', { count: actionable })}
              </button>
              {actionable === 0 && (
                <span className="text-xs text-text-tertiary">
                  {t('cost.i.nothing')}
                </span>
              )}
            </div>
          )}
        </>
      )}
    </section>
  )
}
