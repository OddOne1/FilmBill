/**
 * A stand-in for `@/lib/api` that answers the call sheet routes with the
 * API's REAL answers (`fixtures/api.json`, recorded from the live routes by
 * `apps/api/tests/test_callsheet_web_fixtures.py`, which fails when they go
 * stale) and the Design catalog the D1 editor needs, and records every
 * request.
 *
 * It decides two things itself, both stated: whether the sheet has been
 * released yet (`released`), and the preview HTML — a page of its own with a
 * marker and a counter, so a test can tell the server's page from anything
 * the browser could draw, and a fresh render from a stale one.
 */
import { vi } from 'vitest'
import api from './fixtures/api.json'
import design from '../../design/__tests__/fixtures/api.json'

export const fixtures = api as any
type Json = any

export const SHEET_ID: string = fixtures.created.id
export const PROJECT_ID: string = fixtures.created.project_id

export function serverHtml(n: number, extra = ''): string {
  return `<!doctype html><html><body><p data-marker="from-the-server">server page ${n}</p>${extra}</body></html>`
}

export function clone<T>(value: T): T {
  // A POST with no body (archive, restore) records `undefined`, which JSON cannot copy.
  return value === undefined ? value : (JSON.parse(JSON.stringify(value)) as T)
}

export interface Calls {
  gets: string[]
  posts: { path: string; body: Json }[]
  patches: { path: string; body: Json }[]
  puts: { path: string; body: Json }[]
  previews: Json[]
}

const WEATHER_DEFAULT = { detail: '3h', show: ['sky', 'temp', 'rain', 'wind', 'sun'], outlook_days: 0 }

export function makeStub(options: { released?: boolean; previewExtra?: (n: number) => string; weather?: Json } = {}) {
  const calls: Calls = { gets: [], posts: [], patches: [], puts: [], previews: [] }
  const state = {
    released: !!options.released,
    sheet: clone(options.released ? fixtures.sheet : fixtures.created),
    resolved: clone(options.released ? fixtures.resolved_overridden : fixtures.resolved),
    previews: 0,
  }
  const events = () =>
    state.released ? clone(fixtures.events) : { events: clone(fixtures.events.events).filter((e: Json) => e.kind === 'created') }

  const get = vi.fn(async (path: string) => {
    calls.gets.push(path)
    if (path === `/projects/${PROJECT_ID}/weather-settings`) return { own: null, effective: clone(WEATHER_DEFAULT), configured: true }
    if (path === '/documents/catalog') return clone(design.catalog)
    if (path.startsWith('/documents/themes')) return { themes: [] }
    if (path.startsWith('/documents/layouts')) return { layouts: [] }
    if (path === '/documents/assets') return { assets: [] }
    if (path === `/projects/${PROJECT_ID}/call-sheets`) return clone(fixtures.list)
    if (path === `/projects/${PROJECT_ID}/calendar`) return clone(fixtures.calendar)
    if (path === `/call-sheets/${SHEET_ID}`) return clone(state.sheet)
    if (path === `/call-sheets/${SHEET_ID}/resolved`) return clone(state.resolved)
    if (path === `/call-sheets/${SHEET_ID}/changes`) return clone(state.released ? fixtures.changes : fixtures.changes_none)
    if (path === `/call-sheets/${SHEET_ID}/revisions`) return state.released ? clone(fixtures.revisions) : { revisions: [] }
    if (path === `/call-sheets/${SHEET_ID}/events`) return events()
    if (path.startsWith(`/call-sheets/${SHEET_ID}/revisions/`) && /\/pdf(\?|$)/.test(path)) return { url: '/files/object/r1-abc.pdf?token=t' }
    if (path.startsWith(`/call-sheets/${SHEET_ID}/revisions/`) && path.endsWith('/email-draft')) {
      return {
        subject: 'Call sheet revision 1',
        body: 'Hello, the call sheet is attached.',
        to: [],
        from_name: 'YON Studio OG',
        reply_to: 'office@example.com',
        attachment_name: 'call-sheet-r1.pdf',
        attachment_bytes: 1200,
        earlier: [],
        warnings: [],
        suggestions: [
          { address: 'anna@example.com', label: 'Anna, Director' },
          { address: 'ben@example.com', label: 'Ben, Camera' },
        ],
      }
    }
    throw new Error(`unexpected GET ${path}`)
  })

  const bump = (change: Json = {}) => {
    state.sheet = { ...state.sheet, ...change, draft_version: state.sheet.draft_version + 1 }
    return clone(state.sheet)
  }

  const post = vi.fn(async (path: string, body?: Json) => {
    calls.posts.push({ path, body: clone(body) })
    if (path === '/documents/layouts/check') {
      return { ok: true, problems: [], content_width_mm: 186, widths_mm: {}, flowing: {}, levels: {} }
    }
    if (path === `/call-sheets/${SHEET_ID}/preview`) {
      calls.previews.push(clone(body))
      state.previews += 1
      return { html: serverHtml(state.previews, options.previewExtra?.(state.previews) ?? ''), warnings: [] }
    }
    if (path === `/projects/${PROJECT_ID}/call-sheets`) return clone(fixtures.created)
    if (path === `/call-sheets/${SHEET_ID}/overrides`) {
      // The API's answer to Anna's call typed over: the recorded sheet's overrides.
      state.resolved = clone(fixtures.resolved_overridden)
      return bump({ overrides: clone(fixtures.sheet.overrides) })
    }
    if (path === `/call-sheets/${SHEET_ID}/overrides/reset`) {
      state.resolved = clone(fixtures.resolved)
      return bump({ overrides: {} })
    }
    if (path === `/call-sheets/${SHEET_ID}/hide`) {
      const overrides = clone(state.sheet.overrides ?? {})
      const flag = { row: 'hidden', phone: 'hide_phone', email: 'hide_email' }[body.what as 'row' | 'phone' | 'email']
      overrides[body.block_id] = overrides[body.block_id] ?? {}
      overrides[body.block_id][body.key] = { ...(overrides[body.block_id][body.key] ?? {}), [flag]: body.hidden }
      return bump({ overrides })
    }
    if (path === `/call-sheets/${SHEET_ID}/weather/refresh`) return options.weather ?? { configured: true, updated: false, failed: false }
    if (path === `/call-sheets/${SHEET_ID}/discard`) return { id: SHEET_ID, project_id: PROJECT_ID }
    if (path === `/call-sheets/${SHEET_ID}/archive`) return bump({ is_active: false })
    if (path === `/call-sheets/${SHEET_ID}/restore`) return bump({ is_active: true })
    if (path === `/call-sheets/${SHEET_ID}/release`) {
      state.released = true
      return { ...clone(fixtures.released), snapshot: {} }
    }
    if (path.startsWith(`/call-sheets/${SHEET_ID}/revisions/`) && path.endsWith('/mark-sent')) {
      return clone(fixtures.events.events.find((e: Json) => e.kind === 'marked_sent'))
    }
    if (path.startsWith(`/call-sheets/${SHEET_ID}/revisions/`) && path.endsWith('/send-email')) return { queued: 1 }
    throw new Error(`unexpected POST ${path}`)
  })
  const patch = vi.fn(async (path: string, body?: Json) => {
    calls.patches.push({ path, body: clone(body) })
    const { expected_version: _v, ...change } = body ?? {}
    // As the API does: what applies is the sheet's own, else the project's.
    if ('weather_settings' in change) change.weather_effective = change.weather_settings ?? clone(WEATHER_DEFAULT)
    return bump(change)
  })
  const put = vi.fn(async (path: string, body?: Json) => {
    calls.puts.push({ path, body: clone(body) })
    if (path === `/projects/${PROJECT_ID}/weather-settings`) {
      return { own: body.settings, effective: body.settings ?? clone(WEATHER_DEFAULT), configured: true }
    }
    return bump({ page: body.page, rows: body.rows })
  })
  const postForBlob = vi.fn(async () => new Blob(['%PDF-1.7'], { type: 'application/pdf' }))
  return { calls, state, api: { get, post, patch, put, delete: vi.fn(), upload: vi.fn(), postForBlob } }
}
