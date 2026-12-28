/**
 * Invoices and credit notes (I1): the API calls and their types.
 *
 * One editor serves quotes, invoices and credit notes, so the line, group and
 * adjustment calls come from `documentApi` (../quotes/quote-api); what is
 * added here is what only an invoice has: payments, credit notes, the due
 * date. Every amount is a string the server computed (rule 2).
 */

import { api } from '@/lib/api'
import type { components } from '@/types/api.gen'
import { documentApi } from '../quotes/quote-api'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type { EmailApi } from '../quotes/quote-email'

type S = components['schemas']

export type InvoiceDetail = S['InvoiceDetail']
export type InvoiceSummary = S['InvoiceSummary']
export type InvoiceFinalizeCheck = S['InvoiceFinalizeCheck']
export type Payment = S['PaymentOut']
export type DocumentRef = S['DocumentRef']
export type PaymentMethod = S['PaymentIn']['method']
export type DocKind = 'invoice' | 'credit_note'

const prefixes: Record<DocKind, string> = { invoice: '/invoices', credit_note: '/credit-notes' }

/** The calls one document type answers, whichever of the two it is. */
export function invoiceApiFor(kind: DocKind) {
  const prefix = prefixes[kind]
  return {
    ...documentApi<InvoiceDetail>(prefix),
    update: (id: string, body: S['InvoiceUpdate']) => api.patch<InvoiceDetail>(`${prefix}/${id}`, body),
    finalizeCheck: (id: string, documentDate?: string) =>
      api.get<InvoiceFinalizeCheck>(`${prefix}/${id}/finalize-check${documentDate ? `?document_date=${documentDate}` : ''}`),
    finalize: (id: string, body: S['InvoiceFinalizeRequest']) => api.post<InvoiceDetail>(`${prefix}/${id}/finalize`, body),
    copy: (id: string) => api.post<InvoiceDetail>(`${prefix}/${id}/copy`, {}),
    /** P5: the structured invoice stored with the PDF (Factur-X, EN 16931), exactly the bytes inside it. */
    eInvoiceXml: (id: string) => api.download(`${prefix}/${id}/e-invoice.xml`),
    /** P5: the separate XRechnung file, only for a customer with a Leitweg-ID. */
    xrechnungXml: (id: string) => api.download(`${prefix}/${id}/xrechnung.xml`),
    /** Delete a draft. A finalized one answers 409: an invoice is cancelled with a credit note. */
    discard: (id: string) => api.post<InvoiceDetail>(`${prefix}/${id}/discard`, {}),
    /** I2: the composer's starting point. Sends nothing. */
    emailDraft: (id: string) => api.get<S['EmailDraft']>(`${prefix}/${id}/email-draft`),
    /** I2: queue the stored PDF for sending; the answer's `emails` say what happened. */
    sendEmail: (id: string, body: S['SendEmailRequest']) => api.post<InvoiceDetail>(`${prefix}/${id}/send-email`, body),
  }
}

export const invoiceApi = {
  ...invoiceApiFor('invoice'),
  list: (params: { q?: string; status?: string; project_id?: string; party_id?: string } = {}) => {
    const query = new URLSearchParams()
    for (const [key, value] of Object.entries(params)) if (value) query.set(key, String(value))
    const text = query.toString()
    return api.get<S['InvoiceList']>(`/invoices${text ? `?${text}` : ''}`)
  },
  create: (body: S['InvoiceCreate']) => api.post<InvoiceDetail>('/invoices', body),
  fromQuote: (quoteId: string, body: S['InvoiceFromQuote'] = {}) => api.post<InvoiceDetail>(`/quotes/${quoteId}/invoice`, body),
  /** P3b: open "Changes and additions" on a draft final invoice of a plan (idempotent). */
  startAdditions: (id: string) => api.post<InvoiceDetail>(`/invoices/${id}/additions`, {}),
  creditNote: (id: string, reason: string | null) => api.post<InvoiceDetail>(`/invoices/${id}/credit-note`, { reason }),
  pay: (id: string, body: S['PaymentIn']) => api.post<InvoiceDetail>(`/invoices/${id}/payments`, body),
  voidPayment: (id: string, paymentId: string, reason: string | null) =>
    api.post<InvoiceDetail>(`/invoices/${id}/payments/${paymentId}/void`, { reason }),
}

export const creditNoteApi = {
  ...invoiceApiFor('credit_note'),
  list: (params: { q?: string; status?: string; project_id?: string; party_id?: string } = {}) => {
    const query = new URLSearchParams()
    for (const [key, value] of Object.entries(params)) if (value) query.set(key, String(value))
    const text = query.toString()
    return api.get<S['InvoiceList']>(`/credit-notes${text ? `?${text}` : ''}`)
  },
}

/** What the list and the badge call each status (the payment state is derived by the server). */
export const INVOICE_STATUS_LABELS: Record<string, string> = {
  draft: 'Draft',
  finalized: 'Open',
  sent: 'Sent',
  partially_paid: 'Part paid',
  paid: 'Paid',
  overdue: 'Overdue',
  cancelled: 'Cancelled',
  superseded: 'Superseded',
}

export const INVOICE_FILTERS = ['', 'draft', 'finalized', 'sent', 'partially_paid', 'overdue', 'paid', 'cancelled'] as const

export const PAYMENT_METHOD_LABELS: Record<PaymentMethod, string> = {
  bank_transfer: 'Bank transfer',
  cash: 'Cash',
  card: 'Card',
  other: 'Other',
}

/** Why a reader cannot change an invoice (17c). */
export const INVOICE_EDIT_REASON = 'Changing invoices needs the invoice editing permission (owner, admin or producer).'
export const INVOICE_FINALIZED_REASON = 'This document is finalized and cannot be changed. To correct an invoice, make a credit note.'
export const PAYMENT_REASON = 'Recording payments needs the payment permission (owner, admin, accountant or producer).'
export const INVOICE_FINALIZE_REASON = 'Finalizing needs the permission to finalize documents (owner, admin or producer).'

/** The same words in the reader's language (screens use these). */
export function useInvoiceWords() {
  const t = useT()
  return {
    status: (status: string) =>
      status in INVOICE_STATUS_LABELS ? t(`invoices.status.${status}` as MessageKey) : status,
    editReason: t('invoices.editReason'),
    finalizedReason: t('invoices.finalizedReason'),
    paymentReason: t('invoices.paymentReason'),
    finalizeReason: t('invoices.finalizeReason'),
    method: (method: string) =>
      method in PAYMENT_METHOD_LABELS ? t(`inv.method.${method}` as MessageKey) : method,
  }
}

export function documentNumber(d: { number?: string | null }, kind: DocKind): string {
  return d.number ?? (kind === 'credit_note' ? 'Draft credit note' : 'Draft invoice')
}

export function today(): string {
  const d = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

export function shortDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const [y, m, d] = iso.slice(0, 10).split('-')
  return `${d}.${m}.${y}`
}

// ─── Payment reminders (D276) ───────────────────────────────────────────────

export type OverdueInvoice = S['OverdueInvoice']
export type DunningSettings = S['DunningSettingsOut']

export const dunningApi = {
  letterDraft: (id: string, level: number) => api.get<S['ReminderLetterDraft']>(`/invoices/${id}/reminder-letter?level=${level}`),
  letterPreview: (id: string, level: number, letter: S['ReminderLetterIn']) =>
    api.postForBlob(`/invoices/${id}/reminder-letter/preview`, { ...letter, level }),
  sentLetter: (noticeId: string) => api.download(`/dunning/notices/${noticeId}/letter`),
  overdue: () => api.get<S['OverdueList']>('/dunning/overdue'),
  settings: () => api.get<DunningSettings>('/dunning/settings'),
  saveSettings: (body: S['DunningSettingsIn']) => api.put<DunningSettings>('/dunning/settings', body),
}

/** What the review-and-send window needs to know about the invoice a reminder is for. */
export type ReminderTarget = { id: string; number?: string | null }

/**
 * The review-and-send window's calls for one reminder level: the same window
 * as an invoice's own email, with the reminder's words, and the invoice's
 * stored PDF attached.
 */
export function reminderEmailApi(level: number, letter?: () => S['ReminderLetterIn'] | null): EmailApi<ReminderTarget> {
  return {
    emailDraft: (id) => api.get<S['EmailDraft']>(`/invoices/${id}/reminder-draft?level=${level}`),
    sendEmail: async (id, body) => {
      const attached = letter?.() ?? null
      await api.post<S['ReminderQueued']>(`/invoices/${id}/send-reminder`, { ...body, level, ...(attached ? { letter: attached } : {}) })
      return { id }
    },
    pdf: (id) => invoiceApi.pdf(id),
    viewPdf: (id) => invoiceApi.viewPdf(id),
  }
}

// ─── Recurring invoices (D277) ──────────────────────────────────────────────

export type RecurringSchedule = S['RecurringOut']

export const recurringApi = {
  list: (sourceId?: string) => api.get<S['RecurringList']>(`/recurring-invoices${sourceId ? `?source_id=${sourceId}` : ''}`),
  create: (invoiceId: string, body: S['RecurringCreate']) => api.post<RecurringSchedule>(`/invoices/${invoiceId}/recurring`, body),
  update: (id: string, body: S['RecurringUpdate']) => api.patch<RecurringSchedule>(`/recurring-invoices/${id}`, body),
}
