/**
 * The call sheet screens' API calls and the shapes they use (C1).
 *
 * Generated types (rule 10) for every response. The resolved data per block
 * is typed by the API as an open object (each block type defines its own
 * shape in `billing/documents/sheet_blocks.py`); the few fields the editor
 * reads are named below, read-only.
 */
import { api } from '@/lib/api'
import { resolveApiMediaUrl } from '@/lib/utils'
import type { EmailApi } from '@/components/quotes/quote-email'
import type { components } from '@/types/api.gen'
import type { LayoutResponse } from '@/components/design/design-api'
import type { Layout, Page, Row } from '@/components/design/layout-ops'
import type { PreviewSource } from '@/components/design/preview-pane'

type S = components['schemas']
export type CallSheet = S['CallSheetResponse']
export type CallSheetSummary = S['CallSheetSummary']
export type Resolved = S['ResolvedResponse']
export type ResolvedWarning = S['ResolvedWarning']
export type Changes = S['ChangesResponse']
export type Revision = S['RevisionSummary']
export type ApprovalSummary = S['ApprovalSummary']
export type ApprovalPreview = S['ApprovalPreview']
export type RevisionDetail = S['RevisionDetail']
export type CallSheetEvent = S['CallSheetEventResponse']
export type SentVia = S['MarkSentRequest']['via']
export type Language = NonNullable<S['CallSheetCreate']['language']>

/** One line of a block's data as the resolver returns it. */
export interface BoundLine {
  key: string
  name?: string
  overridden?: Record<string, boolean>
  bound?: Record<string, unknown>
  [field: string]: unknown
}

export type WeatherSettings = components['schemas']['WeatherSettings']
export type ProjectWeather = components['schemas']['ProjectWeatherResponse']
export type WeatherRefresh = components['schemas']['WeatherRefresh']

export const callSheetApi = {
  refreshWeather: (sheetId: string) => api.post<WeatherRefresh>(`/call-sheets/${sheetId}/weather/refresh`),
  projectWeather: (projectId: string) => api.get<ProjectWeather>(`/projects/${projectId}/weather-settings`),
  setProjectWeather: (projectId: string, settings: WeatherSettings | null) =>
    api.put<ProjectWeather>(`/projects/${projectId}/weather-settings`, { settings }),
  list: (projectId: string) => api.get<S['CallSheetList']>(`/projects/${projectId}/call-sheets`),
  create: (projectId: string, body: S['CallSheetCreate']) => api.post<CallSheet>(`/projects/${projectId}/call-sheets`, body),
  get: (id: string) => api.get<CallSheet>(`/call-sheets/${id}`),
  update: (id: string, body: S['CallSheetUpdate']) => api.patch<CallSheet>(`/call-sheets/${id}`, body),
  saveRows: (id: string, body: { page: Page; rows: Row[]; expected_version?: number }) => api.put<CallSheet>(`/call-sheets/${id}/rows`, body),
  duplicate: (id: string) => api.post<CallSheet>(`/call-sheets/${id}/duplicate`, {}),
  archive: (id: string) => api.post<CallSheet>(`/call-sheets/${id}/archive`),
  restore: (id: string) => api.post<CallSheet>(`/call-sheets/${id}/restore`),
  /** Delete a sheet that was never released. A released one answers 409: archive it. */
  discard: (id: string) => api.post<{ id: string; project_id: string }>(`/call-sheets/${id}/discard`, {}),
  override: (id: string, body: { block_id: string; key: string; field: string; value: unknown }) =>
    api.post<CallSheet>(`/call-sheets/${id}/overrides`, body),
  reset: (id: string, body: { block_id: string; key: string; field?: string | null }) =>
    api.post<CallSheet>(`/call-sheets/${id}/overrides/reset`, body),
  hide: (id: string, body: { block_id: string; key: string; what: 'row' | 'phone' | 'email'; hidden: boolean }) =>
    api.post<CallSheet>(`/call-sheets/${id}/hide`, body),
  resolved: (id: string) => api.get<Resolved>(`/call-sheets/${id}/resolved`),
  changes: (id: string) => api.get<Changes>(`/call-sheets/${id}/changes`),
  release: (id: string, note: string | null) => api.post<RevisionDetail>(`/call-sheets/${id}/release`, { note }),
  revisions: (id: string) => api.get<S['RevisionList']>(`/call-sheets/${id}/revisions`),
  pdfLink: (id: string, number: number) => api.get<S['PdfLink']>(`/call-sheets/${id}/revisions/${number}/pdf`),
  markSent: (id: string, number: number, body: S['MarkSentRequest']) =>
    api.post<CallSheetEvent>(`/call-sheets/${id}/revisions/${number}/mark-sent`, body),
  approvePreview: (id: string, number: number) => api.get<ApprovalPreview>(`/call-sheets/${id}/revisions/${number}/approve/preview`),
  approve: (id: string, number: number, body: S['ApprovalRequest']) =>
    api.post<ApprovalSummary>(`/call-sheets/${id}/revisions/${number}/approve`, body),
  approveStop: (id: string, number: number) => api.post<CallSheetEvent>(`/call-sheets/${id}/revisions/${number}/approve/stop`, {}),
  events: (id: string) => api.get<S['EventList']>(`/call-sheets/${id}/events`),
  calendar: (projectId: string) => api.get<S['ProjectCalendarResponse']>(`/projects/${projectId}/calendar`),
}

/** The call sheet's preview routes, as the D1 preview pane's source: the
 *  layout on screen, the production's real data, no sample size. */
export function previewSource(sheetId: string): PreviewSource {
  const body = (b: { page: Page; rows: Row[]; theme_id?: string | null }) => ({ page: b.page, rows: b.rows })
  return {
    preview: (b) => api.post<S['CallSheetPreviewResponse']>(`/call-sheets/${sheetId}/preview`, body(b)),
    previewPdf: (b) => api.postForBlob(`/call-sheets/${sheetId}/preview/pdf`, body(b)),
  }
}

/** The sheet's own layout as the D1 editor holds a saved layout. */
export function asLayout(sheet: CallSheet): LayoutResponse {
  return {
    id: sheet.id,
    name: sheet.name,
    kind: 'sheet',
    theme_id: sheet.theme_id ?? null,
    theme_name: null,
    version: sheet.draft_version,
    is_active: sheet.is_active,
    block_count: 0,
    updated_at: sheet.updated_at,
    created_at: sheet.created_at,
    page: sheet.page,
    rows: sheet.rows,
    schema_version: sheet.schema_version,
  } as unknown as LayoutResponse
}

export function layoutOfSheet(sheet: CallSheet): Layout {
  return { page: sheet.page as unknown as Page, rows: sheet.rows as unknown as Row[] }
}

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** `Tue 14 Jul` for an ISO date, without the browser's time zone moving it. */
export function shortDay(iso: string, locale = 'en'): string {
  const [y, m, d] = iso.split('-').map(Number)
  const day = new Date(Date.UTC(y, m - 1, d))
  // The screen's language; the sheet itself prints in its own language.
  if (locale.startsWith('de')) return day.toLocaleDateString('de-AT', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })
  return `${WEEKDAYS[day.getUTCDay()]} ${d} ${MONTHS[m - 1]}`
}

export const SENT_VIA: { value: SentVia; label: string }[] = [
  { value: 'email', label: 'Email' },
  { value: 'whatsapp', label: 'WhatsApp' },
  { value: 'print', label: 'Printed' },
  { value: 'in_person', label: 'In person' },
  { value: 'other', label: 'Other' },
]

/** What the review-and-send window needs to know about a released revision. */
export type SendableRevision = { id: string; number: string }

/** The stored PDF of a revision as a file: the API hands out a link, the link is fetched. */
async function revisionPdf(id: string, n: number, logged: boolean): Promise<Blob> {
  const link = await api.get<S['PdfLink']>(`/call-sheets/${id}/revisions/${n}/pdf${logged ? '' : '?log_download=false'}`)
  const response = await fetch(resolveApiMediaUrl(link.url) ?? link.url, { cache: 'no-store' })
  if (!response.ok) throw new Error('The PDF could not be loaded.')
  return response.blob()
}

/**
 * The review-and-send window's calls for one revision (the same window as
 * quotes and invoices). The "id" the window passes back is the sheet's id; the
 * revision number is fixed here.
 */
export function revisionEmailApi(revision: number): EmailApi<SendableRevision> {
  return {
    emailDraft: (id) => api.get<S['EmailDraft']>(`/call-sheets/${id}/revisions/${revision}/email-draft`),
    sendEmail: async (id, body) => {
      await api.post<S['EmailQueued']>(`/call-sheets/${id}/revisions/${revision}/send-email`, body)
      return { id, number: `revision ${revision}` }
    },
    pdf: (id) => revisionPdf(id, revision, true),
    viewPdf: (id) => revisionPdf(id, revision, false),
  }
}
