import type {
  DashboardCatalogueEntry,
  DashboardSize,
  DashboardWidgetEntry,
} from '@/types'

/**
 * The edits a person makes in *Customize*, as pure functions over the list of
 * widgets. The page keeps a draft list while editing and sends it once, on
 * Done; nothing here talks to the server, and nothing here decides what a
 * person may add (the catalogue the server sent already says that).
 */

export const SIZES: DashboardSize[] = ['S', 'M', 'L']

/** Move the widget with `id` one place earlier (-1) or later (+1). A move off
 *  either end changes nothing. */
export function moveBy(widgets: DashboardWidgetEntry[], id: string, delta: -1 | 1): DashboardWidgetEntry[] {
  const from = widgets.findIndex((w) => w.id === id)
  const to = from + delta
  if (from < 0 || to < 0 || to >= widgets.length) return widgets
  return moveTo(widgets, from, to)
}

/** Take the widget at `from` and put it at `to` (what a drop does). */
export function moveTo(widgets: DashboardWidgetEntry[], from: number, to: number): DashboardWidgetEntry[] {
  if (from === to || from < 0 || to < 0 || from >= widgets.length || to >= widgets.length) return widgets
  const next = widgets.slice()
  const [moved] = next.splice(from, 1)
  next.splice(to, 0, moved)
  return next
}

export function resize(widgets: DashboardWidgetEntry[], id: string, size: DashboardSize): DashboardWidgetEntry[] {
  return widgets.map((w) => (w.id === id ? { ...w, size } : w))
}

export function changeSetting(
  widgets: DashboardWidgetEntry[],
  id: string,
  key: string,
  value: string | number,
): DashboardWidgetEntry[] {
  return widgets.map((w) => (w.id === id ? { ...w, settings: { ...w.settings, [key]: value } } : w))
}

export function remove(widgets: DashboardWidgetEntry[], id: string): DashboardWidgetEntry[] {
  return widgets.filter((w) => w.id !== id)
}

/** A new widget at the end, with the widget's own size and settings and an id
 *  no other widget on the page has (the same type may be added twice). */
export function add(widgets: DashboardWidgetEntry[], entry: DashboardCatalogueEntry): DashboardWidgetEntry[] {
  const taken = new Set(widgets.map((w) => w.id))
  let n = widgets.length + 1
  while (taken.has(`w${n}`)) n += 1
  return [
    ...widgets,
    {
      id: `w${n}`,
      type: entry.type,
      size: entry.default_size,
      settings: Object.fromEntries(entry.settings.map((s) => [s.key, s.default])),
    },
  ]
}

/** Tailwind classes are written out in full so the build can see them. The
 *  grid is one column on a phone and three from tablet width. */
export const SPAN: Record<DashboardSize, string> = {
  S: 'md:col-span-1',
  M: 'md:col-span-2',
  L: 'md:col-span-3',
}
