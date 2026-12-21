/**
 * The crew confirm page's calls to the API (CL1).
 *
 * Plain `fetch`, not the app's `api` client. That client attaches a login
 * token when one exists and tries to refresh it on a 401; this page is for a
 * person with no account, and a producer who opens a link while logged in must
 * not send their own session along with it.
 */
import type { components } from '@/types/api.gen'
import type { Lang } from './copy'

export type CrewLinkPage = components['schemas']['CrewLinkPage']

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

export class ConfirmError extends Error {
  constructor(
    public readonly status: number,
    public readonly detail: string,
  ) {
    super(detail)
  }
}

function url(token: string, path: string, lang?: Lang): string {
  const query = lang ? `?lang=${lang}` : ''
  return `${API_URL}/confirm/${encodeURIComponent(token)}${path}${query}`
}

async function call(token: string, path: string, init: RequestInit, lang?: Lang): Promise<CrewLinkPage> {
  let response: Response
  try {
    response = await fetch(url(token, path, lang), {
      ...init,
      cache: 'no-store',
      credentials: 'omit',
      referrerPolicy: 'no-referrer',
      headers: { 'Content-Type': 'application/json' },
    })
  } catch {
    throw new ConfirmError(0, 'network')
  }
  if (!response.ok) {
    let detail = response.statusText
    try {
      const body = await response.json()
      if (typeof body?.detail === 'string') detail = body.detail
    } catch {
      // keep the status text
    }
    throw new ConfirmError(response.status, detail)
  }
  return (await response.json()) as CrewLinkPage
}

export const loadPage = (token: string, lang?: Lang) => call(token, '', { method: 'GET' }, lang)

export const sendAnswer = (token: string, body: { answer: 'yes' | 'no'; terms_hash: string; reason?: string }, lang?: Lang) =>
  call(token, '/answer', { method: 'POST', body: JSON.stringify(body) }, lang)

export const sendChangeRequest = (token: string, note: string | undefined, lang?: Lang) =>
  call(token, '/change-request', { method: 'POST', body: JSON.stringify({ note: note || null }) }, lang)

export const sendUpdates = (token: string, on: boolean, lang?: Lang) =>
  call(token, '/updates', { method: 'POST', body: JSON.stringify({ on }) }, lang)

export const sendGotIt = (token: string, sheetId: string, revision: number, lang?: Lang) =>
  call(token, `/call-sheets/${encodeURIComponent(sheetId)}/${revision}/got-it`, { method: 'POST', body: '{}' }, lang)

/** The approved call sheet's PDF, behind the link: opened by the browser, so a plain address. */
export const sheetPdfUrl = (token: string, sheetId: string, revision: number) =>
  `${API_URL}/confirm/${encodeURIComponent(token)}/call-sheets/${encodeURIComponent(sheetId)}/${revision}.pdf`

/** A plain link: the browser downloads or opens it, so no fetch is involved. */
export const icsUrl = (token: string, lang?: Lang) => url(token, '/job.ics', lang)
