/**
 * Settings pages that share ONE sidebar entry and switch between each other
 * with a tab bar.
 *
 * Each tab is still its own route, so every old address keeps working and a
 * tab can be linked to. A tab appears only for somebody who holds the
 * permission its own endpoints enforce, and the sidebar entry appears when at
 * least one tab does — a tax advisor holds `company.view` and nothing else, so
 * "Accounting & tax" shows them the Tax tab alone.
 */
export type SettingsGroupId = 'company' | 'accounting-tax'

import type { MessageKey } from '@/lib/i18n/keys'

export interface SettingsGroupTab {
  href: string
  /** Catalogue key (messages/en.json). */
  label: MessageKey
  permission: string
}

export interface SettingsGroup {
  id: SettingsGroupId
  /** Catalogue key (messages/en.json). */
  title: MessageKey
  tabs: SettingsGroupTab[]
}

export const SETTINGS_GROUPS: Record<SettingsGroupId, SettingsGroup> = {
  company: {
    id: 'company',
    title: 'settings.nav.company',
    tabs: [
      { href: '/settings/company', label: 'settings.tab.general', permission: 'company.settings.edit' },
      {
        href: '/settings/company/bank-accounts',
        label: 'settings.tab.bankAccounts',
        permission: 'company.settings.edit',
      },
    ],
  },
  'accounting-tax': {
    id: 'accounting-tax',
    title: 'settings.nav.accountingTax',
    tabs: [
      {
        href: '/settings/company/accounting',
        label: 'settings.tab.accounting',
        permission: 'company.settings.edit',
      },
      // `company.view`, not `company.settings.edit`: see the Tax screen.
      { href: '/settings/company/tax', label: 'settings.tab.tax', permission: 'company.view' },
    ],
  },
}
