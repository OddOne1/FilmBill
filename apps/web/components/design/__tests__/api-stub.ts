/**
 * A stand-in for `@/lib/api` that answers the Design routes with the API's
 * REAL answers (`fixtures/api.json`, checked against the live routes by
 * `apps/api/tests/test_design_web_fixtures.py`), and records every request.
 *
 * The one thing it decides itself is which recorded check answers a layout:
 * a layout that puts the contacts table ("crew") in a row with anything else
 * gets the engine's R1 refusal, anything else the clean answer with widths
 * for the blocks present.
 */
import { vi } from 'vitest'
import api from './fixtures/api.json'

export const fixtures = api

export const SERVER_HTML = '<!doctype html><html><body><p data-marker="from-the-server">server page</p></body></html>'

type Json = any

export interface Calls {
  previews: Json[]
  checks: Json[]
  pdfs: Json[]
  patches: { path: string; body: Json }[]
  favourites: { path: string; body: Json }[]
}

export function makeStub(options: { layout?: Json; themes?: Json[]; previewHtml?: (body: Json) => string } = {}) {
  const calls: Calls = { previews: [], checks: [], pdfs: [], patches: [], favourites: [] }
  const layout = options.layout ?? savedLayout()
  const themes = options.themes ?? [theme()]

  const checkFor = (body: Json) => {
    const rows: Json[] = body.rows ?? []
    const crewShares = rows.some((r) => r.blocks.length > 1 && r.blocks.some((b: Json) => b.id === 'crew'))
    if (crewShares) return clone(api.checks.r1)
    const good: Json = clone(api.checks.good)
    const widths: Record<string, number> = {}
    const flowing: Record<string, boolean> = {}
    const walk = (list: Json[]) =>
      list.forEach((r) =>
        r.blocks.forEach((b: Json) => {
          widths[b.id] = good.widths_mm[b.id] ?? (b.width?.unit === 'mm' ? b.width.value : good.content_width_mm)
          flowing[b.id] = good.flowing[b.id] ?? b.type !== 'header'
          if (b.rows) walk(b.rows)
        }),
      )
    walk(rows)
    return { ...good, widths_mm: widths, flowing }
  }

  const get = vi.fn(async (path: string) => {
    if (path === '/documents/catalog') return clone(api.catalog)
    if (path.startsWith('/documents/themes')) return { themes: clone(themes) }
    if (path.startsWith('/documents/layouts/')) return clone(layout)
    if (path.startsWith('/documents/layouts')) return { layouts: [summary(layout)] }
    if (path === '/documents/assets') return { assets: [] }
    throw new Error(`unexpected GET ${path}`)
  })
  const post = vi.fn(async (path: string, body?: Json) => {
    if (path === '/documents/layouts/check') {
      calls.checks.push(clone(body))
      return checkFor(body)
    }
    if (path.endsWith('/favourite')) {
      calls.favourites.push({ path, body: clone(body) })
      themes[0] = { ...themes[0], favourite_for: [body.doc_type] }
      return clone(themes[0])
    }
    if (path === '/documents/theme-favourites/clear') {
      calls.favourites.push({ path, body: clone(body) })
      themes[0] = { ...themes[0], favourite_for: [] }
      return { themes: clone(themes) }
    }
    if (path === '/documents/preview') {
      calls.previews.push(clone(body))
      return { html: options.previewHtml ? options.previewHtml(body) : SERVER_HTML, warnings: [] }
    }
    throw new Error(`unexpected POST ${path}`)
  })
  const patch = vi.fn(async (path: string, body?: Json) => {
    calls.patches.push({ path, body: clone(body) })
    if (path.startsWith('/documents/themes/')) return { ...clone(themes[0]), ...clone(body) }
    return { ...clone(layout), ...clone(body), version: layout.version + 1 }
  })
  const postForBlob = vi.fn(async (_path: string, body: Json) => {
    calls.pdfs.push(clone(body))
    return new Blob(['%PDF-1.7'], { type: 'application/pdf' })
  })
  return {
    calls,
    api: { get, post, patch, put: vi.fn(), delete: vi.fn(), upload: vi.fn(), download: vi.fn(), postForBlob },
  }
}

export function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

export function savedLayout(): Json {
  return {
    id: '11111111-1111-4111-8111-111111111111',
    name: 'Call sheet',
    kind: 'sheet',
    theme_id: null,
    theme_name: null,
    version: 3,
    is_active: true,
    block_count: 3,
    schema_version: 1,
    created_at: '2026-11-28T10:00:00Z',
    updated_at: '2026-11-28T10:00:00Z',
    ...clone(api.layouts.good),
  }
}

function summary(layout: Json): Json {
  const { page: _page, rows: _rows, schema_version: _s, created_at: _c, ...rest } = layout
  return rest
}

export function theme(): Json {
  return {
    id: '22222222-2222-4222-8222-222222222222',
    name: 'House style',
    is_default: true,
    is_active: true,
    schema_version: 1,
    used_by: [],
    favourite_for: [],
    created_at: '2026-11-28T10:00:00Z',
    updated_at: '2026-11-28T10:00:00Z',
    ...clone(api.catalog.default_theme),
  }
}

/** The last request a list of calls holds. */
export function last<T>(list: T[]): T {
  return list[list.length - 1]
}
