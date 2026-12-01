/**
 * Rows pasted from a spreadsheet (C1): Excel, Numbers and Google Sheets all
 * put tab-separated lines on the clipboard. A cell is text; nothing here is
 * money or a calculation, so the browser may split it.
 */

/** Lines of cells; empty lines dropped, trailing empty cells kept. */
export function parseTsv(text: string): string[][] {
  return text
    .replace(/\r\n?/g, '\n')
    .split('\n')
    .filter((line) => line.trim() !== '')
    .map((line) => line.split('\t').map((cell) => cell.trim()))
}

const TIME = /^([01]?\d|2[0-3])[:.]([0-5]\d)$/

/** `7:30`, `07.30`, `07:30` → `07:30`; anything else (TBD, empty) → null. */
export function timeOrNull(cell: string | undefined): string | null {
  const match = TIME.exec((cell ?? '').trim())
  if (!match) return null
  return `${match[1].padStart(2, '0')}:${match[2]}`
}

export interface ScheduleRow {
  id: string
  time: string | null
  activity: string
  place: string
  notes: string
  location_id?: string | null
}

/** Schedule rows from pasted lines: time, activity, place, people/notes. A
 *  line with no time in its first cell keeps its whole text as the activity. */
export function scheduleRowsFromTsv(text: string, newId: (prefix?: string) => string): ScheduleRow[] {
  return parseTsv(text).map((cells) => {
    const time = timeOrNull(cells[0])
    const rest = time !== null || /^tbd$/i.test(cells[0] ?? '') ? cells.slice(1) : cells
    return {
      id: newId('s'),
      time,
      activity: rest[0] ?? '',
      place: rest[1] ?? '',
      notes: rest.slice(2).join(' ').trim(),
    }
  })
}
