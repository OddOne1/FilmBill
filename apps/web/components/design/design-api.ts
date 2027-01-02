/**
 * The Design screens' API calls and the shapes they use (D1).
 *
 * Generated types (rule 10) for every response; the layout itself is typed
 * by `layout-ops.ts`, because the generated `LayoutBlock` types a block's
 * `settings` as an empty record and its recursion twice (Input/Output).
 */
import { api } from '@/lib/api'
import type { components } from '@/types/api.gen'
import type { Block, Layout, Page, Row } from './layout-ops'

export type Catalog = components['schemas']['DesignCatalog']
export type ThemeResponse = components['schemas']['ThemeResponse']
export type ThemeContent = components['schemas']['ThemeContent']
export type TextStyle = components['schemas']['TextStyle']
export type LayoutSummary = components['schemas']['LayoutSummary']
export type LayoutResponse = components['schemas']['LayoutResponse']
export type LayoutCheck = components['schemas']['LayoutCheck']
export type AssetResponse = components['schemas']['AssetResponse']
export type PreviewResponse = components['schemas']['PreviewResponse']
export type LetterCatalog = components['schemas']['LetterCatalog']
export type LetterLayout = components['schemas']['LetterLayoutResponse']
export type LetterBlock = components['schemas']['LetterBlockContent']
export type LetterPlace = components['schemas']['LetterPlace']
export type LetterAssignment = components['schemas']['LetterAssignment']
export type DocType = components['schemas']['LetterAssignment']['doc_type']
export type ThemeDocType = components['schemas']['ThemeFavourite']['doc_type']
export type LetterLanguage = 'de' | 'en'
export type MailCatalog = components['schemas']['MailCatalog']
export type MailLayout = components['schemas']['MailLayoutResponse']
export type MailBlock = components['schemas']['MailBlockContent']
export type MailBlockSettings = components['schemas']['MailBlockSettings']
export type MailAssignment = components['schemas']['MailAssignment']
/** The mails that can have a layout: the documents, and payment reminders. */
export type MailDocType = MailAssignment['doc_type']
export type MailPreview = components['schemas']['MailPreviewResponse']
export const THEME_DOC_TYPES: ThemeDocType[] = [
  'quote', 'invoice', 'credit_note', 'call_sheet', 'purchase_order', 'delivery_note', 'equipment_list',
  'order_confirmation', 'dunning_letter',
  'overtime_sheet', 'letter',
]

export interface LetterPreviewBody {
  doc_type: DocType
  language: LetterLanguage
  theme_id: string | null
  page: LetterLayout['page']
  head_style: 'letter' | 'compact'
  blocks: LetterBlock[]
}

export interface MailPreviewBody {
  doc_type: MailDocType
  language: LetterLanguage
  theme_id: string | null
  blocks: MailBlock[]
}

export const SAMPLE_SIZES = [5, 10, 25, 40] as const
export type SampleSize = (typeof SAMPLE_SIZES)[number]

/** What both preview routes take: the layout ON SCREEN, unsaved. */
export interface PreviewBody {
  page: Page
  rows: Row[]
  theme_id?: string | null
  theme?: ThemeContent | null
  sample_size: SampleSize
}

export function layoutOf(response: LayoutResponse): Layout {
  return { page: response.page as Page, rows: response.rows as unknown as Row[] }
}

export const designApi = {
  catalog: () => api.get<Catalog>('/documents/catalog'),

  themes: (includeArchived = false) =>
    api.get<{ themes: ThemeResponse[] }>(`/documents/themes${includeArchived ? '?include_archived=true' : ''}`),
  createTheme: (body: ThemeContent & { name: string }) => api.post<ThemeResponse>('/documents/themes', body),
  updateTheme: (id: string, body: Partial<ThemeContent> & { name?: string }) =>
    api.patch<ThemeResponse>(`/documents/themes/${id}`, body),
  duplicateTheme: (id: string) => api.post<ThemeResponse>(`/documents/themes/${id}/duplicate`, {}),
  defaultTheme: (id: string) => api.post<ThemeResponse>(`/documents/themes/${id}/default`),
  archiveTheme: (id: string) => api.post<ThemeResponse>(`/documents/themes/${id}/archive`),
  restoreTheme: (id: string) => api.post<ThemeResponse>(`/documents/themes/${id}/restore`),
  favouriteTheme: (id: string, docType: ThemeDocType) =>
    api.post<ThemeResponse>(`/documents/themes/${id}/favourite`, { doc_type: docType }),
  clearFavourite: (docType: ThemeDocType) =>
    api.post<{ themes: ThemeResponse[] }>('/documents/theme-favourites/clear', { doc_type: docType }),

  letterCatalog: () => api.get<LetterCatalog>('/documents/letter/catalog'),
  letterLayouts: (includeArchived = false) =>
    api.get<{ layouts: LetterLayout[] }>(`/documents/letter/layouts${includeArchived ? '?include_archived=true' : ''}`),
  createLetterLayout: (body: { name: string }) => api.post<LetterLayout>('/documents/letter/layouts', body),
  updateLetterLayout: (
    id: string,
    body: { name?: string; theme_id?: string | null; blocks?: LetterBlock[]; expected_version?: number },
  ) => api.patch<LetterLayout>(`/documents/letter/layouts/${id}`, body),
  duplicateLetterLayout: (id: string) => api.post<LetterLayout>(`/documents/letter/layouts/${id}/duplicate`, {}),
  archiveLetterLayout: (id: string) => api.post<LetterLayout>(`/documents/letter/layouts/${id}/archive`),
  restoreLetterLayout: (id: string) => api.post<LetterLayout>(`/documents/letter/layouts/${id}/restore`),
  useLetterLayout: (id: string, docType: DocType, language: LetterLanguage | null) =>
    api.post<LetterLayout>(`/documents/letter/layouts/${id}/use`, { doc_type: docType, language }),
  letterAssignments: () => api.get<{ assignments: LetterAssignment[] }>('/documents/letter/assignments'),
  useStandardLetterLayout: (docType: DocType, language: LetterLanguage | null) =>
    api.post<{ assignments: LetterAssignment[] }>('/documents/letter/assignments/standard', {
      doc_type: docType,
      language,
    }),
  letterPreview: (body: LetterPreviewBody) => api.post<PreviewResponse>('/documents/letter/preview', body),
  letterPreviewPdf: (body: LetterPreviewBody) => api.postForBlob('/documents/letter/preview/pdf', body),

  mailCatalog: () => api.get<MailCatalog>('/documents/mail/catalog'),
  mailLayouts: (includeArchived = false) =>
    api.get<{ layouts: MailLayout[] }>(`/documents/mail/layouts${includeArchived ? '?include_archived=true' : ''}`),
  createMailLayout: (body: { name: string }) => api.post<MailLayout>('/documents/mail/layouts', body),
  updateMailLayout: (
    id: string,
    body: { name?: string; theme_id?: string | null; blocks?: MailBlock[]; expected_version?: number },
  ) => api.patch<MailLayout>(`/documents/mail/layouts/${id}`, body),
  duplicateMailLayout: (id: string) => api.post<MailLayout>(`/documents/mail/layouts/${id}/duplicate`, {}),
  archiveMailLayout: (id: string) => api.post<MailLayout>(`/documents/mail/layouts/${id}/archive`),
  restoreMailLayout: (id: string) => api.post<MailLayout>(`/documents/mail/layouts/${id}/restore`),
  useMailLayout: (id: string, docType: MailDocType, language: LetterLanguage | null) =>
    api.post<MailLayout>(`/documents/mail/layouts/${id}/use`, { doc_type: docType, language }),
  mailAssignments: () => api.get<{ assignments: MailAssignment[] }>('/documents/mail/assignments'),
  usePlainMail: (docType: MailDocType, language: LetterLanguage | null) =>
    api.post<{ assignments: MailAssignment[] }>('/documents/mail/assignments/standard', { doc_type: docType, language }),
  mailPreview: (body: MailPreviewBody) => api.post<MailPreview>('/documents/mail/preview', body),

  layouts: (includeArchived = false) =>
    api.get<{ layouts: LayoutSummary[] }>(`/documents/layouts${includeArchived ? '?include_archived=true' : ''}`),
  layout: (id: string) => api.get<LayoutResponse>(`/documents/layouts/${id}`),
  createLayout: (body: { name: string; kind: 'sheet'; theme_id?: string | null; page?: Page; rows?: Row[] }) =>
    api.post<LayoutResponse>('/documents/layouts', body),
  updateLayout: (
    id: string,
    body: { name?: string; theme_id?: string | null; page?: Page; rows?: Row[]; expected_version?: number },
  ) => api.patch<LayoutResponse>(`/documents/layouts/${id}`, body),
  duplicateLayout: (id: string) => api.post<LayoutResponse>(`/documents/layouts/${id}/duplicate`, {}),
  archiveLayout: (id: string) => api.post<LayoutResponse>(`/documents/layouts/${id}/archive`),
  restoreLayout: (id: string) => api.post<LayoutResponse>(`/documents/layouts/${id}/restore`),
  check: (layout: Layout) => api.post<LayoutCheck>('/documents/layouts/check', { page: layout.page, rows: layout.rows }),

  assets: () => api.get<{ assets: AssetResponse[] }>('/documents/assets'),
  companyLogo: () => api.get<components['schemas']['CompanyLogoResponse']>('/documents/assets/company-logo'),
  uploadAsset: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return api.upload<AssetResponse>('/documents/assets', form)
  },
  removeAsset: (id: string) => api.post<AssetResponse>(`/documents/assets/${id}/remove`),

  preview: (body: PreviewBody) => api.post<PreviewResponse>('/documents/preview', body),
  previewPdf: (body: PreviewBody) => api.postForBlob('/documents/preview/pdf', body),
}

/** The block a palette entry adds, with a fresh id (the catalog's is "new"). */
export function freshBlock(catalog: Catalog, type: string, newId: (p?: string) => string, mode?: 'flow' | 'free'): Block {
  const entry = catalog.blocks.find((b) => b.type === type)
  if (!entry) throw new Error(`Unknown block type ${type}`)
  const block = JSON.parse(JSON.stringify(entry.default_block)) as Block
  block.id = newId()
  if (type === 'container' && mode) {
    block.settings = { ...block.settings, mode }
    if (mode === 'free') {
      block.width = { unit: 'mm', value: 80 }
      block.items = []
      delete block.rows
    } else {
      block.rows = []
      delete block.items
    }
  }
  return block
}

/** The automatic title a block of this type has (D1: from the sample data). */
export function automaticTitle(catalog: Catalog | null, type: string): string {
  return catalog?.blocks.find((b) => b.type === type)?.default_block.title?.text ?? ''
}

export function errorText(error: unknown, fallback: string): string {
  if (error && typeof error === 'object' && 'detail' in error && typeof (error as { detail: unknown }).detail === 'string') {
    const detail = (error as { detail: string }).detail
    // A pydantic 422 arrives as JSON text; it is not a sentence for a person.
    if (detail && !detail.startsWith('[') && !detail.startsWith('{')) return detail
  }
  return fallback
}
