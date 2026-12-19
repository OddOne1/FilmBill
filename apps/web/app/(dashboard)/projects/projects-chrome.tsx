'use client'

import * as React from 'react'
import { usePermissions } from '@/hooks/use-permissions'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'

/**
 * What every project and budget screen shares: the access answers and the
 * sentences that explain a missing button.
 *
 * Rule 17c — a disabled control must always say why. The shape that rule
 * keeps catching is a screen where somebody without the edit permission sees
 * buttons that do nothing and no explanation, so here the buttons are simply
 * not drawn and one of these notices is, always together.
 */

export const STATUS_LABELS: Record<string, string> = {
  planning: 'Planning',
  active: 'Active',
  wrapped: 'Wrapped',
  archived: 'Archived',
}

export const DAY_TYPE_LABELS: Record<string, string> = {
  prep: 'Prep',
  shoot: 'Shoot',
  travel: 'Travel',
  wrap: 'Wrap',
  post: 'Post',
  office: 'Office',
  off: 'Off',
}

export const DAY_TYPES = Object.keys(DAY_TYPE_LABELS)

/** The status and day-type words in the reader's language. The English maps
 *  above stay for code that has no screen; screens use these. */
export function useProjectLabels() {
  const t = useT()
  return {
    status: (status: string) =>
      status in STATUS_LABELS ? t(`projects.status.${status}` as MessageKey) : status,
    dayType: (type: string) =>
      type in DAY_TYPE_LABELS ? t(`projects.day.${type}` as MessageKey) : type,
    /** Lower case in English ("5 shoot"); German nouns keep their capital. */
    dayTypeInline: (type: string) =>
      type in DAY_TYPE_LABELS ? t(`projects.dayLc.${type}` as MessageKey) : type,
  }
}

/** `loaded && !can(...)` in one place, so no screen renders the refusal
 *  while the permissions are still loading. */
export function useProjectAccess() {
  const { can, loaded } = usePermissions()
  return {
    loaded,
    canView: can('projects.view'),
    canEdit: can('projects.edit'),
    canViewBudgets: can('budgets.view'),
    canEditBudgets: can('budgets.edit'),
    canViewParties: can('parties.view'),
    canViewDevices: can('devices.view'),
    refused: loaded && !can('projects.view'),
    budgetsRefused: loaded && !can('budgets.view'),
  }
}

function Notice({ testId, children }: { testId: string; children: React.ReactNode }) {
  return (
    <p
      data-testid={testId}
      className="mt-4 rounded-md border border-border bg-bg-secondary px-3 py-2 text-xs text-text-secondary"
    >
      {children}
    </p>
  )
}

export function ProjectsReadOnlyNotice() {
  const t = useT()
  return (
    <Notice testId="projects-read-only">{t('projects.readOnly')}</Notice>
  )
}

export function BudgetsReadOnlyNotice() {
  const t = useT()
  return (
    <Notice testId="budgets-read-only">{t('budgets.readOnly')}</Notice>
  )
}

/** Why a budget cannot be edited although the person may: it is locked. */
export function BudgetLockedNotice({ lockedAt }: { lockedAt?: string | null }) {
  const t = useT()
  const since = lockedAt ? t('budgets.lockedSince', { date: lockedAt.slice(0, 10) }) : ''
  return (
    <Notice testId="budget-locked">{t('budgets.locked', { since })}</Notice>
  )
}

/** Budgets carry cost rates and margins, so they are closed to roles without
 *  `budgets.view` (staff, the tax advisor) — said in a sentence rather than
 *  by an empty tab. */
export function BudgetsNoAccess() {
  const t = useT()
  return (
    <Notice testId="budgets-no-access">{t('budgets.noAccess')}</Notice>
  )
}

export function ProjectsNoAccess({ title }: { title?: string }) {
  const t = useT()
  return (
    <div className="p-4 md:p-8">
      <h1 className="text-lg font-semibold text-text-primary">{title ?? t('projects.title')}</h1>
      <p className="mt-2 text-sm text-text-secondary">{t('projects.noAccess')}</p>
    </div>
  )
}
