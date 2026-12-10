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

export interface SettingsGroupTab {
  href: string
  label: string
  permission: string
}

export interface SettingsGroup {
  id: SettingsGroupId
  title: string
  tabs: SettingsGroupTab[]
}

export const SETTINGS_GROUPS: Record<SettingsGroupId, SettingsGroup> = {
  company: {
    id: 'company',
    title: 'Company',
    tabs: [
      { href: '/settings/company', label: 'General', permission: 'company.settings.edit' },
      {
        href: '/settings/company/bank-accounts',
        label: 'Bank accounts',
        permission: 'company.settings.edit',
      },
    ],
  },
  'accounting-tax': {
    id: 'accounting-tax',
    title: 'Accounting & tax',
    tabs: [
      {
        href: '/settings/company/accounting',
        label: 'Accounting',
        permission: 'company.settings.edit',
      },
      // `company.view`, not `company.settings.edit`: see the Tax screen.
      { href: '/settings/company/tax', label: 'Tax', permission: 'company.view' },
    ],
  },
}
