'use client'

import * as React from 'react'
import { api } from '@/lib/api'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import { pageButton } from '@/components/shared/issued-page'
import { EmailComposer, type EmailApi } from '@/components/quotes/quote-email'
import type { components } from '@/types/api.gen'

/**
 * DD7: "Email" on an order confirmation, delivery note, equipment list or
 * letter, with what became of the last send. The same review window as a
 * quote's; the API keeps the history and the mail worker sends.
 */

type Sent = components['schemas']['EmailOut']

export type PageNoun = 'order confirmation' | 'delivery note' | 'equipment list' | 'letter' | 'document'

/** A queued send is normally done within seconds; past this the screen stops asking. */
const WATCH_MS = 2 * 60 * 1000

export function PageEmail({
  id,
  number = '',
  noun,
  base,
  query = '',
  pdfPath = '',
  fetchFile,
  viewFile,
  description,
  emails,
  canSend,
  onChanged,
}: {
  id: string
  number?: string
  noun: PageNoun
  /** The API path the two email calls hang on, e.g. `/letters/<id>`. */
  base: string
  query?: string
  /** Where the PDF is downloaded from; a page of FilmBill is always a PDF. */
  pdfPath?: string
  /** A stored document is any file: how to get it to download, and (if the browser can show it) to look at. */
  fetchFile?: () => Promise<Blob>
  viewFile?: () => Promise<Blob>
  description: string
  emails: Sent[]
  canSend: boolean
  onChanged: () => Promise<void> | void
}) {
  const t = useT()
  const intl = useIntlLocale()
  const [open, setOpen] = React.useState(false)

  const emailApi = React.useMemo<EmailApi<{ id: string; number?: string }>>(
    () => ({
      emailDraft: () => api.get<components['schemas']['EmailDraft']>(`${base}/email-draft${query}`),
      sendEmail: async (_id, body) => {
        await api.post(`${base}/send-email${query}`, body)
        return { id, number }
      },
      pdf: () => (fetchFile ? fetchFile() : api.download(pdfPath)),
      viewPdf: () => (viewFile ? viewFile() : fetchFile ? fetchFile() : api.download(pdfPath)),
    }),
    [base, query, pdfPath, fetchFile, viewFile, id, number],
  )

  const last = emails[0]
  React.useEffect(() => {
    if (last?.status !== 'queued' || Date.now() - new Date(last.at).getTime() > WATCH_MS) return
    const timer = window.setTimeout(() => void onChanged(), 3000)
    return () => window.clearTimeout(timer)
  }, [last, onChanged])

  const when = last ? new Date(last.at).toLocaleString(intl, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : ''

  return (
    <>
      {canSend && (
        <button type="button" data-testid="pm-email" onClick={() => setOpen(true)} className={pageButton}>
          {t('pm.email')}
        </button>
      )}
      {last && (
        <span data-testid="pm-status" className={`order-last w-full text-xs ${last.status === 'failed' ? 'text-status-error' : 'text-text-secondary'}`}>
          {last.status === 'sent'
            ? t('pm.sent', { to: last.to ?? '', when })
            : last.status === 'queued'
              ? t('pm.queued', { to: last.to ?? '' })
              : t('pm.failed', { detail: last.detail ?? '' })}
        </span>
      )}
      {open && (
        <EmailComposer
          quote={{ id, number }}
          open
          onOpenChange={setOpen}
          onQueued={() => void onChanged()}
          noun={noun}
          emailApi={emailApi}
          description={description}
        />
      )}
    </>
  )
}
