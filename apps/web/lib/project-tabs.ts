import type { MessageKey } from '@/lib/i18n/keys'

/**
 * The project page's tabs (PH5, Mathias 2026-12-18).
 *
 * Twelve tabs in one row was too many for any screen, and a phone has room
 * for about three. Quotes, invoices and call sheets are documents, and crew
 * and gear are what the project books, so they now share a tab each with a
 * second row of sub tabs under it:
 *
 *   Overview · Calendar · Crew & gear (Crew | Gear) · Time · Locations ·
 *   Budgets · Documents (Call sheets | Quotes | Invoices | Receipts | Notes | Files) · Deliverables ·
 *   Settings
 *
 * The address keeps both levels: `?tab=documents&sub=quotes`. Every address
 * the app has ever produced still works (`?tab=quotes`, `?tab=gear&strip=…`,
 * `?tab=days`): `resolveProjectTab` maps an old one to its new place, and
 * the code that links into the project writes the new form.
 *
 * More sub tabs are added by their own features (the document vault, notes):
 * a sub tab is one line in `SUB_TABS`, nothing else changes.
 */

export type TopTab =
  | 'overview'
  | 'calendar'
  | 'resources'
  | 'time'
  | 'locations'
  | 'budgets'
  | 'documents'
  | 'deliverables'
  | 'settings'

export type SubTab = 'crew' | 'gear' | 'callsheets' | 'quotes' | 'invoices' | 'receipts' | 'notes' | 'files'

export const TOP_TABS: readonly TopTab[] = [
  'overview',
  'calendar',
  'resources',
  'time',
  'locations',
  'budgets',
  'documents',
  'deliverables',
  'settings',
]

/** Which sub tabs a top tab holds, in order. A top tab not listed has none. */
export const SUB_TABS: Partial<Record<TopTab, readonly SubTab[]>> = {
  resources: ['crew', 'gear'],
  documents: ['callsheets', 'quotes', 'invoices', 'receipts', 'notes', 'files'],
}

export const TOP_TAB_LABEL: Record<TopTab, MessageKey> = {
  overview: 'projects.tab.overview',
  calendar: 'projects.tab.calendar',
  resources: 'projects.tab.resources',
  time: 'projects.tab.time',
  locations: 'projects.tab.locations',
  budgets: 'projects.tab.budgets',
  documents: 'projects.tab.documents',
  deliverables: 'projects.tab.deliverables',
  settings: 'projects.tab.settings',
}

export const SUB_TAB_LABEL: Record<SubTab, MessageKey> = {
  crew: 'projects.tab.crew',
  gear: 'projects.tab.gear',
  callsheets: 'projects.tab.callsheets',
  quotes: 'projects.tab.quotes',
  invoices: 'projects.tab.invoices',
  receipts: 'projects.tab.receipts',
  notes: 'projects.tab.notes',
  files: 'projects.tab.files',
}

/** Old `?tab=` values, and where they live now. */
const LEGACY: Readonly<Record<string, { tab: TopTab; sub?: SubTab }>> = {
  days: { tab: 'calendar' },
  crew: { tab: 'resources', sub: 'crew' },
  gear: { tab: 'resources', sub: 'gear' },
  callsheets: { tab: 'documents', sub: 'callsheets' },
  quotes: { tab: 'documents', sub: 'quotes' },
  invoices: { tab: 'documents', sub: 'invoices' },
}

/**
 * What the address asks for. An unknown tab is the overview; an unknown or
 * missing sub tab is left `null` (the page then opens the first sub tab the
 * person may see).
 */
export function resolveProjectTab(
  tabParam: string | null,
  subParam: string | null,
): { tab: TopTab; sub: SubTab | null } {
  let tab: TopTab = 'overview'
  let sub: SubTab | null = null
  if (tabParam && (TOP_TABS as readonly string[]).includes(tabParam)) {
    tab = tabParam as TopTab
  } else if (tabParam && LEGACY[tabParam]) {
    tab = LEGACY[tabParam].tab
    sub = LEGACY[tabParam].sub ?? null
  }
  if (subParam && (SUB_TABS[tab] as readonly string[] | undefined)?.includes(subParam)) {
    sub = subParam as SubTab
  }
  return { tab, sub }
}

/** The address of a project tab (and sub tab), for a link from elsewhere. */
export function projectTabHref(projectId: string, tab: TopTab, sub?: SubTab): string {
  const params = new URLSearchParams()
  if (tab !== 'overview') params.set('tab', tab)
  if (sub) params.set('sub', sub)
  const query = params.toString()
  return `/projects/${projectId}${query ? `?${query}` : ''}`
}
