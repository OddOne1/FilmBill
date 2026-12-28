'use client'

import * as React from 'react'
import { api, ApiError } from '@/lib/api'
import { saveBlob } from '@/lib/save-file'
import { useT } from '@/components/shared/i18n-provider'
import { CancelForm, PageTextBoxes, pageButton as button, pageField as field, type PageTexts } from '@/components/shared/issued-page'
import { PageEmail } from '@/components/shared/page-email'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import type { MessageKey } from '@/lib/i18n/keys'
import type { OrderConfirmation, OrderConfirmationList } from '@/types'
import type { TextOption } from './quote-api'

/**
 * An accepted quote's order confirmation (DD6).
 *
 * The page is the quote's own lines and prices under an `AB-` number. The API
 * numbers and stores it and it never changes: a wrong one is cancelled and a
 * new one made.
 */

function today(): string {
  const now = new Date()
  const two = (n: number) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`
}

function shortDate(iso: string): string {
  const [y, m, d] = iso.slice(0, 10).split('-')
  return `${d}.${m}.${y}`
}

export function OrderConfirmationPanel({ quoteId, canEdit }: { quoteId: string; canEdit: boolean }) {
  const t = useT()
  const [list, setList] = React.useState<OrderConfirmationList | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [writing, setWriting] = React.useState(false)
  const [cancelling, setCancelling] = React.useState<string | null>(null)

  const load = React.useCallback(async () => {
    try {
      const next = await api.get<OrderConfirmationList>(`/quotes/${quoteId}/order-confirmations`)
      setList(Array.isArray(next?.order_confirmations) ? next : null)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('oc.loadFailed'))
    }
  }, [quoteId, t])

  React.useEffect(() => {
    void load()
  }, [load])

  const download = async (id: string, number: string) => {
    setBusy(true)
    setError(null)
    try {
      saveBlob(await api.download(`/order-confirmations/${id}/pdf`), `${number}.pdf`)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('oc.pdfFailed'))
    } finally {
      setBusy(false)
    }
  }

  if (!list) {
    return error ? (
      <p role="alert" className="text-xs text-status-error">
        {error}
      </p>
    ) : null
  }

  const rows = list.order_confirmations

  return (
    <section data-testid="order-confirmations" className="space-y-2 rounded-md border border-border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-semibold text-text-primary">{t('oc.title')}</h2>
        {list.can_create && canEdit && !writing && (
          <button type="button" data-testid="oc-new" onClick={() => setWriting(true)} className={button}>
            {t('oc.new')}
          </button>
        )}
        {list.can_create && !canEdit && <span className="text-xs text-text-secondary">{t('oc.readOnly')}</span>}
      </div>
      {rows.length === 0 && !writing && (
        <p data-testid="oc-empty" className="text-xs text-text-secondary">
          {t('oc.none')}
        </p>
      )}
      {error && (
        <p role="alert" className="text-xs text-status-error">
          {error}
        </p>
      )}
      {writing && (
        <ConfirmationForm
          quoteId={quoteId}
          options={(list.texts ?? []) as TextOption[]}
          onClose={() => setWriting(false)}
          onMade={async () => {
            setWriting(false)
            await load()
          }}
        />
      )}
      <ul className="space-y-1">
        {rows.map((row) => (
          <li key={row.id} data-testid="oc-row" data-status={row.status} className="space-y-1 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{row.number}</span>
              <span className="text-text-secondary">{shortDate(row.document_date)}</span>
              {row.status === 'cancelled' && <span className="rounded-full border border-border px-2 py-0.5">{t('oc.cancelled')}</span>}
              <button type="button" data-testid="oc-pdf" disabled={busy} onClick={() => void download(row.id, row.number)} className={`${button} ml-auto`}>
                {t('oc.pdf')}
              </button>
              <PageEmail
                id={row.id}
                number={row.number}
                noun="order confirmation"
                base={`/order-confirmations/${row.id}`}
                pdfPath={`/order-confirmations/${row.id}/pdf`}
                description={t('pm.d.stored')}
                emails={row.emails ?? []}
                canSend={canEdit && row.status === 'issued'}
                onChanged={load}
              />
              {canEdit && row.status === 'issued' && (
                <button type="button" data-testid="oc-cancel" onClick={() => setCancelling(row.id)} className={button}>
                  {t('oc.cancel')}
                </button>
              )}
            </div>
            {row.status === 'cancelled' && row.cancel_reason && (
              <p className="text-text-secondary">{t('oc.cancelledBecause', { reason: row.cancel_reason })}</p>
            )}
            {cancelling === row.id && (
              <CancelForm
                path={`/order-confirmations/${row.id}/cancel`}
                testId="oc-cancel-form"
                words={{ why: t('oc.why'), confirm: t('oc.cancelConfirm'), back: t('oc.back'), needsReason: t('oc.needsReason'), failed: t('oc.saveFailed') }}
                onClose={() => setCancelling(null)}
                onDone={async () => {
                  setCancelling(null)
                  await load()
                }}
              />
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}

function ConfirmationForm({
  quoteId,
  options,
  onClose,
  onMade,
}: {
  quoteId: string
  options: TextOption[]
  onClose: () => void
  onMade: () => Promise<void>
}) {
  const t = useT()
  const [date, setDate] = React.useState(today())
  const [own, setOwn] = React.useState<PageTexts>({ intro: null, closing: null })
  const [busy, setBusy] = React.useState(false)
  const [confirming, setConfirming] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const body = () => ({ document_date: date, intro_text: own.intro, closing_text: own.closing })

  const run = async (call: () => Promise<void>) => {
    setBusy(true)
    setError(null)
    try {
      await call()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('oc.saveFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div data-testid="oc-form" className="space-y-3 rounded-md border border-border bg-bg-secondary p-3 text-sm">
      <p className="text-xs text-text-secondary">{t('oc.sameAsQuote')}</p>
      <input type="date" aria-label={t('oc.date')} value={date} onChange={(e) => setDate(e.target.value)} className={field} />
      <PageTextBoxes
        options={options}
        own={own}
        onChange={(kind, value) => setOwn((all) => ({ ...all, [kind]: value }))}
        words={{
          label: (kind) => t(`oc.text.${kind}` as MessageKey),
          saved: (what) => t('oc.savedText', { what }),
          ownText: t('oc.ownText'),
          standard: t('oc.standard'),
          reset: t('oc.reset'),
        }}
      />
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          data-testid="oc-preview"
          disabled={busy || !date}
          onClick={() => void run(async () => saveBlob(await api.postForBlob(`/quotes/${quoteId}/order-confirmations/preview`, body()), `${t('oc.previewFile')}.pdf`))}
          className={button}
        >
          {t('oc.preview')}
        </button>
        <button type="button" data-testid="oc-make" disabled={busy || !date} onClick={() => setConfirming(true)} className="rounded bg-accent px-3 py-1.5 text-xs text-white disabled:opacity-50">
          {t('oc.make')}
        </button>
        <button type="button" onClick={onClose} className="rounded px-3 py-1.5 text-xs text-text-secondary">
          {t('oc.back')}
        </button>
        {!date && <span className="text-xs text-text-secondary">{t('oc.needsDate')}</span>}
      </div>
      {error && (
        <p role="alert" className="text-xs text-status-error">
          {error}
        </p>
      )}
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={t('oc.confirmTitle')}
        description={t('oc.confirmText')}
        confirmLabel={t('oc.make')}
        cancelLabel={t('oc.back')}
        onConfirm={() =>
          run(async () => {
            await api.post(`/quotes/${quoteId}/order-confirmations`, body())
            await onMade()
          })
        }
      />
    </div>
  )
}
