/**
 * Quotes (Q1): the API calls and their types, in one place.
 *
 * The types come from the generated schema (rule 10). Every amount is a
 * string the server computed; nothing here or in the screens adds anything
 * up (rule 2).
 */

import { api } from '@/lib/api'
import type { components } from '@/types/api.gen'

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
export type Language = 'de' | 'en'

export const quoteApi = {
  list: (params: { q?: string; status?: string; project_id?: string; budget_id?: string } = {}) => {
    const query = new URLSearchParams()
    for (const [key, value] of Object.entries(params)) if (value) query.set(key, value)
    const text = query.toString()
    return api.get<S['QuoteList']>(`/quotes${text ? `?${text}` : ''}`)
  },
  options: (projectId: string) => api.get<QuoteOptions>(`/projects/${projectId}/quote-options`),
  create: (body: S['QuoteCreate']) => api.post<QuoteDetail>('/quotes', body),
  get: (id: string) => api.get<QuoteDetail>(`/quotes/${id}`),
  update: (id: string, body: QuoteUpdate) => api.patch<QuoteDetail>(`/quotes/${id}`, body),
  addLine: (id: string, body: LineCreate) => api.post<QuoteDetail>(`/quotes/${id}/lines`, body),
  updateLine: (id: string, lineId: string, body: LineUpdate) =>
    api.patch<QuoteDetail>(`/quotes/${id}/lines/${lineId}`, body),
  removeLine: (id: string, lineId: string) => api.post<QuoteDetail>(`/quotes/${id}/lines/${lineId}/remove`, {}),
  updateGroup: (id: string, groupId: string, body: S['GroupUpdate']) =>
    api.patch<QuoteDetail>(`/quotes/${id}/groups/${groupId}`, body),
  addAdjustment: (id: string, body: S['AdjustmentIn']) => api.post<QuoteDetail>(`/quotes/${id}/adjustments`, body),
  removeAdjustment: (id: string, adjustmentId: string) =>
    api.post<QuoteDetail>(`/quotes/${id}/adjustments/${adjustmentId}/remove`, {}),
  refreshCheck: (id: string) => api.get<RefreshCheck>(`/quotes/${id}/refresh-check`),
  refresh: (id: string) => api.post<QuoteDetail>(`/quotes/${id}/refresh`, { confirm: true }),
  preview: (id: string) => api.get<S['PreviewResponse']>(`/quotes/${id}/preview`),
  draftPdf: (id: string) => api.download(`/quotes/${id}/draft.pdf`),
  pdf: (id: string) => api.download(`/quotes/${id}/pdf`),
  finalizeCheck: (id: string, documentDate?: string) =>
    api.get<FinalizeCheck>(`/quotes/${id}/finalize-check${documentDate ? `?document_date=${documentDate}` : ''}`),
  finalize: (id: string, body: S['FinalizeRequest']) => api.post<QuoteDetail>(`/quotes/${id}/finalize`, body),
  markSent: (id: string, note: string | null) => api.post<QuoteDetail>(`/quotes/${id}/mark-sent`, { note }),
  accept: (id: string, body: S['DecisionRequest']) => api.post<DecisionResponse>(`/quotes/${id}/accept`, body),
  decline: (id: string, body: S['DecisionRequest']) => api.post<DecisionResponse>(`/quotes/${id}/decline`, body),
  withdraw: (id: string, reason: string) => api.post<QuoteDetail>(`/quotes/${id}/withdraw`, { reason }),
  newVersion: (id: string) => api.post<QuoteDetail>(`/quotes/${id}/new-version`, {}),
  texts: () => api.get<DocumentTextList>('/company/document-texts'),
  setText: (language: Language, kind: 'intro' | 'closing', body: string) =>
    api.put<DocumentText>(`/company/document-texts/quote/${language}/${kind}`, { body }),
  previewText: (language: Language, body: string) =>
    api.post<S['DocumentTextPreview']>('/company/document-texts/preview', { language, body }),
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

/** Why "Send via email" is switched off in this version (17c). */
export const EMAIL_REASON = 'Sending quotes by email comes with the next update. Download the PDF and send it yourself, then use Mark as sent.'

/** Why a reader cannot change a quote (17c). */
export const EDIT_REASON = 'Changing quotes needs the quote editing permission (owner, admin or producer).'

export function quoteNumber(q: Pick<QuoteSummary, 'number' | 'version'>): string {
  if (!q.number) return 'Draft'
  return q.version > 1 ? `${q.number} · Version ${q.version}` : q.number
}
