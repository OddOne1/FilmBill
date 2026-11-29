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
