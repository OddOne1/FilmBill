/**
 * "Hide amounts": a switch in the top bar for showing a screen to somebody who
 * must not see the money (on set, at a client's).
 *
 * The choice is this browser's, kept in `localStorage`, so it survives a reload
 * and stays on until it is switched off. Nothing about it reaches the server,
 * and it is **not** a permission: anybody can switch it back.
 *
 * The formatters in `lib/money.ts` do the hiding; `I18nProvider` subscribes
 * here so that every screen that formats a number draws again on a change,
 * without losing what is on it.
 */

export const HIDE_AMOUNTS_KEY = 'filmbill.hideAmounts'

/** Set while this tab cannot use storage, so the switch still works. */
let unsaved: boolean | null = null
const listeners = new Set<() => void>()

export function readHideAmounts(): boolean {
  if (unsaved !== null) return unsaved
  try {
    return window.localStorage.getItem(HIDE_AMOUNTS_KEY) === '1'
  } catch {
    return false
  }
}

export function writeHideAmounts(hidden: boolean): void {
  try {
    window.localStorage.setItem(HIDE_AMOUNTS_KEY, hidden ? '1' : '0')
    unsaved = null
  } catch {
    unsaved = hidden
  }
  listeners.forEach((listener) => listener())
}

export function subscribeHideAmounts(listener: () => void): () => void {
  listeners.add(listener)
  // The same switch in another tab: a second window left open must not go on
  // showing what was just hidden in this one.
  window.addEventListener('storage', listener)
  return () => {
    listeners.delete(listener)
    window.removeEventListener('storage', listener)
  }
}
