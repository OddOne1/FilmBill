'use client'

import * as React from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { ApiError } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { resolveApiMediaUrl } from '@/lib/utils'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import { useToast } from '@/components/shared/toast'
import { Button } from '@/components/ui/button'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import type { ProjectPage } from '@/types'
import { BookingPanel } from './booking-panel'
import { FIELD, Labelled, PAID_BY_LABEL, StatusChips } from './receipt-bits'
import { PAID_BY, receiptsApi, toWireAmount, useCompanyGet, type PaidBy, type Receipt, type ReceiptList } from './receipts-api'

function Preview({ receipt }: { receipt: Receipt }) {
  const t = useT()
  const link = useCompanyGet<{ url: string; inline: boolean }>(`/receipts/${receipt.id}/link`)
  const url = link.data ? resolveApiMediaUrl(link.data.url) : null
  const image = receipt.content_type.startsWith('image/')

  async function download() {
    const made = await receiptsApi.link(receipt.id, true)
    window.location.assign(resolveApiMediaUrl(made.url) ?? made.url)
  }

  return (
    <div className="space-y-2">
      <div className="flex min-h-48 items-center justify-center overflow-hidden rounded-lg border border-border bg-bg-tertiary">
        {link.error ? (
          <p role="alert" className="p-4 text-sm text-status-error">{t('receipts.previewFailed')}</p>
        ) : !url ? (
          <p className="p-4 text-sm text-text-tertiary">{t('common.loading')}</p>
        ) : link.data?.inline && image ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={url} alt={t('receipts.preview')} data-document className="max-h-[70vh] w-full object-contain" />
        ) : link.data?.inline ? (
          <iframe src={url} title={t('receipts.preview')} data-document className="h-[70vh] w-full bg-white" />
        ) : (
          <p className="p-4 text-sm text-text-secondary">{t('receipts.noPreview')}</p>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        {url && link.data?.inline && (
          <Button asChild variant="secondary" size="sm">
            <a href={url} target="_blank" rel="noreferrer">{t('receipts.openOriginal')}</a>
          </Button>
        )}
        <Button type="button" variant="ghost" size="sm" onClick={() => void download()}>{t('receipts.download')}</Button>
      </div>
    </div>
  )
}

/** One receipt: the file beside what was typed, and what can be done with it. */
export function ReceiptDetail({ receiptId }: { receiptId: string }) {
  const t = useT()
  const intl = useIntlLocale()
  const router = useRouter()
  const { toast } = useToast()
  const record = useCompanyGet<Receipt>(`/receipts/${receiptId}`)
  const meta = useCompanyGet<ReceiptList>('/receipts?limit=1')
  const receipt = record.data
  const [draft, setDraft] = React.useState<{ amount: string; project: string; note: string; paidBy: PaidBy | '' } | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [deleting, setDeleting] = React.useState(false)
  const projects = useCompanyGet<ProjectPage>(receipt?.can_change ? '/projects?limit=200' : null)

  if (record.error) {
    return (
      <p role="alert" className="text-sm text-status-error">
        {record.error instanceof ApiError ? record.error.detail : t('receipts.loadFailed')}
      </p>
    )
  }
  if (!receipt) return <p className="text-sm text-text-tertiary">{t('common.loading')}</p>

  const canBook = !!meta.data?.can_book
  const canSetPaid = receipt.can_change || canBook
  const paidDay = receipt.paid_back_at ? new Intl.DateTimeFormat(intl, { dateStyle: 'medium' }).format(new Date(receipt.paid_back_at)) : null
  const form = draft ?? {
    amount: receipt.amount,
    project: receipt.project_id ?? 'none',
    note: receipt.note ?? '',
    paidBy: receipt.paid_by ?? '',
  }
  const set = (patch: Partial<NonNullable<typeof draft>>) => setDraft({ ...form, ...patch })

  async function run(action: () => Promise<Receipt | void>, done: string) {
    setBusy(true)
    setError(null)
    try {
      const next = await action()
      if (next) await record.mutate(next, { revalidate: false })
      setDraft(null)
      toast(done, 'success')
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : t('receipts.error.save'))
    } finally {
      setBusy(false)
    }
  }

  function save(event: React.FormEvent) {
    event.preventDefault()
    // Once paid back, only the note can still be changed (the server refuses the rest).
    const body = receipt!.paid_back
      ? { note: form.note }
      : receipt!.can_change
      ? {
          amount: toWireAmount(form.amount),
          project_id: form.project === 'none' ? null : form.project,
          note: form.note,
          paid_by: form.paidBy || null,
        }
      : { note: form.note, paid_by: form.paidBy || null }
    void run(() => receiptsApi.update(receipt!.id, body), t('receipts.updated'))
  }

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Preview receipt={receipt} />
      <div className="space-y-4">
        <div className="space-y-1">
          <p className="text-2xl font-semibold text-text-primary">{formatMoney(receipt.amount, receipt.currency, intl)}</p>
          <p className="text-sm text-text-secondary">
            {[
              receipt.project_name ?? t('receipts.noProject'),
              receipt.uploaded_by_name,
              new Intl.DateTimeFormat(intl, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(receipt.uploaded_at)),
            ].filter(Boolean).join(' · ')}
          </p>
          <div className="flex flex-wrap gap-1">
            <StatusChips receipt={receipt} />
          </div>
        </div>

        <form onSubmit={save} noValidate className="space-y-3 rounded-lg border border-border bg-bg-secondary p-4">
          {receipt.can_change && (
            <>
              <Labelled label={t('receipts.field.project')} htmlFor="edit-project">
                <select id="edit-project" className={FIELD} value={form.project} onChange={(e) => set({ project: e.target.value })}>
                  <option value="none">{t('receipts.noProject')}</option>
                  {receipt.project_id && !(projects.data?.projects ?? []).some((p) => p.id === receipt.project_id) && (
                    <option value={receipt.project_id}>{receipt.project_name}</option>
                  )}
                  {(projects.data?.projects ?? []).map((p) => (
                    <option key={p.id} value={p.id}>{p.name}</option>
                  ))}
                </select>
              </Labelled>
              <Labelled label={t('receipts.field.total')} htmlFor="edit-amount">
                <input id="edit-amount" className={FIELD} inputMode="decimal" value={form.amount} onChange={(e) => set({ amount: e.target.value })} />
              </Labelled>
            </>
          )}
          {canSetPaid ? (
            <>
              <Labelled label={t('receipts.field.note')} htmlFor="edit-note">
                <input id="edit-note" className={FIELD} value={form.note} maxLength={2000} onChange={(e) => set({ note: e.target.value })} />
              </Labelled>
              <Labelled label={t('receipts.field.paidBy')} hint={receipt.paid_back ? t('receipts.paidBack.locked') : undefined} htmlFor="edit-paid">
                <select
                  id="edit-paid"
                  className={FIELD}
                  value={form.paidBy}
                  disabled={receipt.paid_back}
                  title={receipt.paid_back ? t('receipts.paidBack.locked') : undefined}
                  onChange={(e) => set({ paidBy: e.target.value as PaidBy | '' })}
                >
                  <option value="" disabled>{t('receipts.paid.choose')}</option>
                  {PAID_BY.map((key) => (
                    <option key={key} value={key}>{t(PAID_BY_LABEL[key])}</option>
                  ))}
                </select>
              </Labelled>
              <Button type="submit" variant="secondary" disabled={busy} title={busy ? t('receipts.saving') : undefined}>
                {t('receipts.saveChanges')}
              </Button>
            </>
          ) : (
            <p className="text-sm text-text-secondary">{receipt.note || t('receipts.closedHint')}</p>
          )}
        </form>

        {receipt.paid_by === 'own_pocket' && (receipt.can_mark_paid_back || paidDay) && (
          <div className="rounded-lg border border-border bg-bg-secondary p-4">
            {receipt.can_mark_paid_back ? (
              <label className="flex min-h-[44px] items-center gap-2 text-sm text-text-primary">
                <input
                  type="checkbox"
                  className="h-4 w-4"
                  checked={!!receipt.paid_back}
                  disabled={busy}
                  title={busy ? t('receipts.saving') : undefined}
                  onChange={(e) => void run(() => receiptsApi.paidBack(receipt.id, e.target.checked), t('receipts.updated'))}
                />
                {t('receipts.paidBack.tick')}
              </label>
            ) : null}
            {paidDay && <p className="text-xs text-text-tertiary">{t('receipts.paidBack.on', { date: paidDay })}</p>}
          </div>
        )}

        {error && <p role="alert" className="text-sm text-status-error">{error}</p>}

        {receipt.cost && (
          <div className="rounded-lg border border-border bg-bg-secondary p-4 text-sm">
            <p className="text-text-primary">
              {t('receipts.cost', {
                budget: receipt.cost.budget_name,
                amount: formatMoney(receipt.cost.amount, receipt.currency, intl),
              })}
            </p>
            {receipt.cost.voided && <p className="text-status-warning">{t('receipts.costVoided')}</p>}
            {receipt.project_id && (
              <Link className="text-accent hover:underline" href={`/projects/${receipt.project_id}/budgets/${receipt.cost.budget_id}`}>
                {t('receipts.openBudget')}
              </Link>
            )}
          </div>
        )}

        {canBook && receipt.status === 'open' && (
          <>
            <BookingPanel
              receipt={receipt}
              onDone={(next) => {
                void record.mutate(next, { revalidate: false })
                toast(t('receipts.booked'), 'success')
              }}
            />
            <div className="space-y-1">
              <Button type="button" variant="secondary" disabled={busy} title={busy ? t('receipts.saving') : undefined} onClick={() => void run(() => receiptsApi.done(receipt.id), t('receipts.markedDone'))}>
                {t('receipts.markDone')}
              </Button>
              <p className="text-xs text-text-tertiary">{t('receipts.markDoneHint')}</p>
            </div>
          </>
        )}
        {canBook && receipt.status !== 'open' && (
          <div className="space-y-1">
            <Button type="button" variant="secondary" disabled={busy} title={busy ? t('receipts.saving') : undefined} onClick={() => void run(() => receiptsApi.reopen(receipt.id), t('receipts.reopened'))}>
              {t('receipts.reopen')}
            </Button>
            {receipt.status === 'filed' && <p className="text-xs text-text-tertiary">{t('receipts.reopenHint')}</p>}
          </div>
        )}
        {receipt.can_delete && (
          <Button type="button" variant="destructive" onClick={() => setDeleting(true)}>
            {t('receipts.delete')}
          </Button>
        )}
      </div>
      <ConfirmDialog
        open={deleting}
        onOpenChange={setDeleting}
        title={t('receipts.deleteTitle')}
        description={t('receipts.deleteBody')}
        confirmLabel={t('receipts.delete')}
        cancelLabel={t('common.cancel')}
        variant="danger"
        onConfirm={async () => {
          try {
            await receiptsApi.remove(receipt.id)
            router.push('/receipts')
          } catch (e) {
            setDeleting(false)
            setError(e instanceof ApiError ? e.detail : t('receipts.error.save'))
          }
        }}
      />
    </div>
  )
}
