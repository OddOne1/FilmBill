/**
 * Hours as people write them, and nothing else. **No money and no hours
 * arithmetic that matters lives here**: the API turns start and end into
 * worked minutes and overtime (rule 2); this file only writes minutes as
 * h:mm and reads a typed time back.
 */

/** 630 → "10:30". */
export function hm(minutes: number): string {
  const whole = Math.max(0, Math.round(minutes))
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`
}

/** "08:00:00" → "08:00" (the API's time as the input shows it). */
export function shortTime(value: string | null | undefined): string {
  return value ? value.slice(0, 5) : ''
}

/**
 * What a person typed into a time box → "HH:MM:SS" for the API, or null when
 * it is not a time. Accepts 8:30, 08:30, 830, 0830 and 8.30; nothing is guessed
 * beyond that (a lone "8" is not a time).
 */
export function parseTime(text: string): string | null {
  const raw = text.trim().replace('.', ':')
  let hours: string
  let minutes: string
  const colon = /^(\d{1,2}):(\d{2})$/.exec(raw)
  const packed = /^(\d{1,2})(\d{2})$/.exec(raw)
  if (colon) {
    ;[, hours, minutes] = colon
  } else if (packed) {
    ;[, hours, minutes] = packed
  } else {
    return null
  }
  const h = Number(hours)
  const m = Number(minutes)
  if (h > 23 || m > 59) return null
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:00`
}

/** Local calendar day as YYYY-MM-DD (not UTC: 00:30 in Vienna is still "today"). */
export function isoDay(date: Date): string {
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}

export function shiftDay(iso: string, days: number): string {
  const [y, m, d] = iso.split('-').map(Number)
  return isoDay(new Date(y, m - 1, d + days))
}
