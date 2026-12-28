/**
 * Quotes (Q1): the API calls and their types, in one place.
 *
 * The types come from the generated schema (rule 10). Every amount is a
 * string the server computed; nothing here or in the screens adds anything
 * up (rule 2).
 */

import { api } from '@/lib/api'
import type { components } from '@/types/api.gen'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'

type S = components['schemas']

export type QuoteSummary = S['QuoteSummary']
export type QuoteDetail = S['QuoteDetail']
export type QuoteLine = S['LineOut']
export type QuoteGroup = S['GroupOut']
export type QuoteAdjustment = S['AdjustmentOut']
export type QuoteTotals = S['Totals']
export type QuoteOptions = S['QuoteOptions']
export type BudgetOption = S['BudgetOption']
export type FinalizeCheck = S['FinalizeCheck']
export type RefreshCheck = S['RefreshCheck']
export type DecisionResponse = S['DecisionResponse']
export type QuoteUpdate = S['QuoteUpdate']
export type LineUpdate = S['LineUpdate']
export type LineCreate = S['LineCreate']
export type DocumentText = S['DocumentTextOut']
export type DocumentTextList = S['DocumentTextList']
export type PickOption = S['PickOption']
export type EmailDraft = S['EmailDraft']
export type EmailOut = S['EmailOut']
export type TextKind = S['DocumentTextOut']['kind']
export type TextOption = S['TextOption']
/** The three kinds of document whose wording a company can set (I2 added the last two). */
export type TextDocumentType = 'quote' | 'invoice' | 'credit_note' | 'purchase_order' | 'delivery_note' | 'equipment_list' | 'order_confirmation' | 'dunning_letter' | 'overtime_sheet' | 'letter'
export type TreeNode = S['TreeNode']
export type LinkedBudget = S['LinkedBudget']
export type PaymentTermsChoice = QuoteDetail['payment_terms_choice']
export type Language = 'de' | 'en'

/**
 * The calls every document type shares (I1): quotes, invoices and credit notes
 * are one editor on three URL prefixes, so the lines editor takes this and
 * does not care which it was given. `D` is what the prefix answers with.
 */
export function documentApi<D extends QuoteDetail = QuoteDetail>(prefix: string) {
  return {
    get: (id: string) => api.get<D>(`${prefix}/${id}`),
    update: (id: string, body: Record<string, unknown>) => api.patch<D>(`${prefix}/${id}`, body),
    addLine: (id: string, body: LineCreate) => api.post<D>(`${prefix}/${id}/lines`, body),
    updateLine: (id: string, lineId: string, body: LineUpdate) => api.patch<D>(`${prefix}/${id}/lines/${lineId}`, body),
    removeLine: (id: string, lineId: string) => api.post<D>(`${prefix}/${id}/lines/${lineId}/remove`, {}),
    updateGroup: (id: string, groupId: string, body: S['GroupUpdate']) => api.patch<D>(`${prefix}/${id}/groups/${groupId}`, body),
    /** A group (or a sub-group, with `parent_id`) at the end of its container. */
    addGroup: (id: string, body: S['GroupCreate']) => api.post<D>(`${prefix}/${id}/groups`, body),
    /** Remove a group; `lines` is needed when it holds lines. */
    removeGroup: (id: string, groupId: string, lines?: 'with_lines' | 'keep_lines') =>
      api.post<D>(`${prefix}/${id}/groups/${groupId}/remove`, lines ? { lines } : {}),
    /** One move, one request; the answer is the whole document in its new order. */
    move: (id: string, body: S['MoveRequest']) => api.post<D>(`${prefix}/${id}/move`, body),
    pickOptions: (id: string, q: string) =>
      api.get<S['PickOptions']>(`${prefix}/${id}/pick-options${q ? `?q=${encodeURIComponent(q)}` : ''}`),
    pick: (id: string, body: S['PickRequest']) => api.post<D>(`${prefix}/${id}/lines/pick`, body),
    addAdjustment: (id: string, body: S['AdjustmentIn']) => api.post<D>(`${prefix}/${id}/adjustments`, body),
    removeAdjustment: (id: string, adjustmentId: string) => api.post<D>(`${prefix}/${id}/adjustments/${adjustmentId}/remove`, {}),
    textOptions: (id: string) => api.get<S['TextOptions']>(`${prefix}/${id}/text-options`),
    preview: (id: string) => api.get<S['PreviewResponse']>(`${prefix}/${id}/preview`),
    draftPdf: (id: string) => api.download(`${prefix}/${id}/draft.pdf`),
    pdf: (id: string) => api.download(`${prefix}/${id}/pdf`),
    /** The same stored PDF, fetched to look at it in the review window: not logged as a download. */
    viewPdf: (id: string) => api.download(`${prefix}/${id}/pdf?log_download=false`),
    markSent: (id: string, note: string | null) => api.post<D>(`${prefix}/${id}/mark-sent`, { note }),
  }
}

/** What the lines editor needs, whichever document type it is editing. */
export type DocumentApi = ReturnType<typeof documentApi>

export const quoteApi = {
  ...documentApi<QuoteDetail>('/quotes'),
  update: (id: string, body: QuoteUpdate) => api.patch<QuoteDetail>(`/quotes/${id}`, body),
  list: (params: { q?: string; status?: string; project_id?: string; budget_id?: string; without_budget?: boolean } = {}) => {
    const query = new URLSearchParams()
    for (const [key, value] of Object.entries(params)) if (value) query.set(key, String(value))
    const text = query.toString()
    return api.get<S['QuoteList']>(`/quotes${text ? `?${text}` : ''}`)
  },
  options: (projectId: string, partyId?: string) =>
    api.get<QuoteOptions>(`/projects/${projectId}/quote-options${partyId ? `?party_id=${partyId}` : ''}`),
  /** Q2: the New quote dialog's defaults when no project is chosen. */
  optionsWithoutProject: (partyId?: string) =>
    api.get<QuoteOptions>(`/quote-options${partyId ? `?party_id=${partyId}` : ''}`),
  create: (body: S['QuoteCreate']) => api.post<QuoteDetail>('/quotes', body),
  createBudget: (id: string) => api.post<QuoteDetail>(`/quotes/${id}/create-budget`, {}),
  refreshCheck: (id: string) => api.get<RefreshCheck>(`/quotes/${id}/refresh-check`),
  refresh: (id: string) => api.post<QuoteDetail>(`/quotes/${id}/refresh`, { confirm: true }),
  finalizeCheck: (id: string, documentDate?: string) =>
    api.get<FinalizeCheck>(`/quotes/${id}/finalize-check${documentDate ? `?document_date=${documentDate}` : ''}`),
  finalize: (id: string, body: S['FinalizeRequest']) => api.post<QuoteDetail>(`/quotes/${id}/finalize`, body),
  accept: (id: string, body: S['DecisionRequest']) => api.post<DecisionResponse>(`/quotes/${id}/accept`, body),
  decline: (id: string, body: S['DecisionRequest']) => api.post<DecisionResponse>(`/quotes/${id}/decline`, body),
  withdraw: (id: string, reason: string) => api.post<QuoteDetail>(`/quotes/${id}/withdraw`, { reason }),
  /** Delete a draft. A finalized quote answers 409 and is withdrawn instead. */
  discard: (id: string) => api.post<{ id: string; project_id: string | null }>(`/quotes/${id}/discard`, {}),
  /** D266: a draft revision under the same number; the reason goes in the history. */
  revise: (id: string, reason: string) => api.post<QuoteDetail>(`/quotes/${id}/revise`, { reason }),
  newVersion: (id: string) => api.post<QuoteDetail>(`/quotes/${id}/new-version`, {}),
  texts: () => api.get<DocumentTextList>('/company/document-texts'),
  setText: (language: Language, kind: TextKind, body: string, documentType: TextDocumentType = 'quote') =>
    api.put<DocumentText>(`/company/document-texts/${documentType}/${language}/${kind}`, { body }),
  addText: (body: S['DocumentTextCreate']) => api.post<DocumentText>('/company/document-texts', body),
  changeText: (id: string, body: S['DocumentTextUpdate']) => api.patch<DocumentText>(`/company/document-texts/${id}`, body),
  removeText: (id: string) => api.delete<void>(`/company/document-texts/${id}`),
  previewText: (language: Language, body: string, kind: TextKind = 'intro', documentType: TextDocumentType = 'quote') =>
    api.post<S['DocumentTextPreview']>('/company/document-texts/preview', { language, body, kind, document_type: documentType }),
  /** Q3: the composer's starting point. Sends nothing. */
  emailDraft: (id: string) => api.get<EmailDraft>(`/quotes/${id}/email-draft`),
  /** Q3: queue the stored PDF for sending. Answers at once with the quote; its `emails` say what happened. */
  sendEmail: (id: string, body: S['SendEmailRequest']) => api.post<QuoteDetail>(`/quotes/${id}/send-email`, body),
}

/** What the list and the badge call each status. */
export const STATUS_LABELS: Record<string, string> = {
  draft: 'Draft',
  finalized: 'Finalized',
  sent: 'Sent',
  accepted: 'Accepted',
  declined: 'Declined',
  superseded: 'Superseded',
  expired: 'Expired',
}

/** The same words in the reader's language (screens use these; the English
 *  constants stay for code and tests that have no screen). */
export function useQuoteWords() {
  const t = useT()
  return {
    status: (status: string) =>
      status in STATUS_LABELS ? t(`quotes.status.${status}` as MessageKey) : status,
    editReason: t('quotes.editReason'),
    finalizedReason: t('quotes.finalizedReason'),
    emailClosedReason: t('quotes.emailClosedReason'),
    emailAcceptedNote: t('quotes.emailAcceptedNote'),
  }
}

/** Why "Send via email" is switched off on a quote that is no longer the live one (17c). */
export const EMAIL_CLOSED_REASON =
  'This quote was withdrawn or a later version exists. Open the newest version to email it.'

/** What the mail log's word means for a person: the server took it; nothing more is known. */
export const EMAIL_ACCEPTED_NOTE =
  'Accepted means the mail server took the message. It does not show that it reached the inbox.'

/** Why a reader cannot change a quote (17c). */
export const EDIT_REASON = 'Changing quotes needs the quote editing permission (owner, admin or producer).'

/** Q2 Part 1: why nothing on a finalized quote can be deleted or moved (17c). */
export const FINALIZED_REASON = 'This quote is finalized. Revise it to change it, or make a new version.'

/** Q2 Part 7: the payment-terms choices, as the dropdown says them. */
export const PAYMENT_TERMS_LABELS: Record<PaymentTermsChoice, string> = {
  net14: '14 days net',
  net30: '30 days net',
  blank: '– blank –',
}

export function quoteNumber(q: Pick<QuoteSummary, 'number' | 'version'>): string {
  if (!q.number) return 'Draft'
  return q.version > 1 ? `${q.number} · Version ${q.version}` : q.number
}
