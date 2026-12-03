'use client'

import * as React from 'react'

/**
 * UI-3 part 5 (D202): a page keeps its place in the address.
 *
 * Tabs, List/Planner views, filter chips and the open strip are read from
 * and written to the query string, so a reload or a pasted link lands where
 * the person was. A click that moves somewhere (a tab, a view, a strip)
 * **pushes** a history entry, so Back steps back to it; typing in a filter
 * **replaces** the entry, so Back does not walk through every keystroke.
 *
 * The address is read with `useSyncExternalStore`: the server render (and
 * the hydrating client render) see no query, the client re-renders with the
 * real one straight after — no hydration mismatch, and no effect that reads
 * the query once and then forgets it. `popstate` (Back/Forward) and every
 * write here notify all readers.
 *
 * Writes go through `window.history`: Next.js (14.1+) patches both calls so
 * its router and `useSearchParams` follow, without a server round trip.
 */

export type UrlMode = 'push' | 'replace'

const listeners = new Set<() => void>()

function subscribe(listener: () => void) {
  listeners.add(listener)
  window.addEventListener('popstate', listener)
  return () => {
    listeners.delete(listener)
    window.removeEventListener('popstate', listener)
  }
}

const readSearch = () => window.location.search
const serverSearch = () => ''

/** The current query string, kept up to date. */
export function useUrlSearch(): URLSearchParams {
  const search = React.useSyncExternalStore(subscribe, readSearch, serverSearch)
  return React.useMemo(() => new URLSearchParams(search), [search])
}

/**
 * Set or clear several query keys at once (`null` or `''` clears a key).
 * One history entry for the lot.
 */
export function writeUrlParams(changes: Record<string, string | null | undefined>, mode: UrlMode = 'push') {
  const params = new URLSearchParams(window.location.search)
  for (const [key, value] of Object.entries(changes)) {
    if (value === null || value === undefined || value === '') params.delete(key)
    else params.set(key, value)
  }
  const query = params.toString()
  const next = `${window.location.pathname}${query ? `?${query}` : ''}${window.location.hash}`
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`
  if (next === current) return
  // `null`, not `history.state`: Next copies its own internal state into
  // the entry, and only does so when the state passed is not already its own.
  if (mode === 'replace') window.history.replaceState(null, '', next)
  else window.history.pushState(null, '', next)
  listeners.forEach((listener) => listener())
}

export interface UrlParamOptions<T extends string> {
  /** Only these values are accepted from the address; anything else is the fallback. */
  allowed?: readonly T[]
  /** Old values that still work (`?tab=days` → `calendar`). */
  aliases?: Readonly<Record<string, T>>
  /** How the setter writes by default. */
  mode?: UrlMode
}

/**
 * One query key as state. The fallback is never written to the address
 * (`?tab=overview` is just the page), so a clean URL stays clean.
 */
export function useUrlParam<T extends string>(
  key: string,
  fallback: T,
  options: UrlParamOptions<T> = {},
): [T, (next: T, mode?: UrlMode) => void] {
  const search = useUrlSearch()
  const { allowed, aliases, mode = 'push' } = options
  const raw = search.get(key)
  let value: T = fallback
  if (raw !== null) {
    const resolved = (aliases?.[raw] ?? raw) as T
    if (!allowed || allowed.includes(resolved)) value = resolved
  }
  const set = React.useCallback(
    (next: T, how?: UrlMode) => writeUrlParams({ [key]: next === fallback ? null : next }, how ?? mode),
    [key, fallback, mode],
  )
  return [value, set]
}
