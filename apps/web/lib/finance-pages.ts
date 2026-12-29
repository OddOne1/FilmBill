import type { MessageKey } from '@/lib/i18n/keys'

/**
 * The pages of the Finance section (Mathias, 2026-12-23): Overview, Year plan,
 * Quotes, Invoices and Receipts. One sidebar entry, one tab
 * strip, one list: the sidebar, the tabs and the breadcrumb read this.
 *
 * The addresses did not move, so every old link and bookmark still works.
 * Each page keeps its own permission: somebody who may see quotes but not the
 * finance figures still reaches Quotes. This only decides what to draw; the
 * API enforces the same keys.
 */
export interface FinancePage {
  key: 'overview' | 'year-plan' | 'quotes' | 'invoices' | 'receipts'
  href: string
  label: MessageKey
  /** Any one of these opens the page. */
  anyOf: string[]
  /** Address prefixes that belong to this page. */
  paths: string[]
}

export const FINANCE_PAGES: readonly FinancePage[] = [
  { key: 'overview', href: '/finance', label: 'finance.tab.overview', anyOf: ['reports.view', 'finance.view'], paths: ['/finance'] },
  { key: 'year-plan', href: '/finance/year-plan', label: 'yearPlan.tab', anyOf: ['yearplan.manage'], paths: ['/finance/year-plan'] },
  { key: 'quotes', href: '/quotes', label: 'nav.quotes', anyOf: ['quotes.view'], paths: ['/quotes'] },
  { key: 'invoices', href: '/invoices', label: 'nav.invoices', anyOf: ['invoices.view'], paths: ['/invoices', '/credit-notes'] },
  { key: 'receipts', href: '/receipts', label: 'nav.receipts', anyOf: ['costs.capture'], paths: ['/receipts'] },
]

/** The pages this person may open, in order. The first is where "Finance" leads. */
export function financePagesFor(can: (permission: string) => boolean): FinancePage[] {
  return FINANCE_PAGES.filter((page) => page.anyOf.some((key) => can(key)))
}

export function financePageAt(pathname: string): FinancePage | undefined {
  // The longest match: the year plan's address lies under the overview's.
  let found: { page: FinancePage; length: number } | undefined
  for (const page of FINANCE_PAGES) {
    for (const path of page.paths) {
      if ((pathname === path || pathname.startsWith(`${path}/`)) && path.length > (found?.length ?? 0)) {
        found = { page, length: path.length }
      }
    }
  }
  return found?.page
}
