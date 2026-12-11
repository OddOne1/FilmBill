import type { DeviceCounts } from '@/types'
import type { TranslateFn } from '@/components/shared/i18n-provider'

/**
 * A device's two numbers in words: "3 owned · 2 serial numbers recorded ·
 * 1 not yet recorded".
 *
 * Words and never an error, because the two numbers are allowed to disagree
 * (a unit bought but not yet entered, a unit destroyed but its serial kept
 * on file). The counts are the API's; this only phrases them — nothing here
 * adds, subtracts or corrects.
 */
export function deviceCountsSentence(counts: DeviceCounts, t: TranslateFn): string {
  const parts = [t('dc.owned', { count: counts.owned })]
  parts.push(counts.recorded === 0 ? t('dc.none') : t('dc.recorded', { count: counts.recorded }))
  if (counts.needs_check) parts.push(t('dc.check', { count: counts.needs_check }))
  if (counts.in_repair) parts.push(t('dc.repair', { count: counts.in_repair }))
  if (counts.lost) parts.push(t('dc.lost', { count: counts.lost }))
  if (counts.retired) parts.push(t('dc.retired', { count: counts.retired }))
  if (counts.sold) parts.push(t('dc.sold', { count: counts.sold }))
  if (counts.not_yet_recorded) parts.push(t('dc.notYet', { count: counts.not_yet_recorded }))
  if (counts.beyond_quantity) parts.push(t('dc.beyond', { count: counts.beyond_quantity }))
  return parts.join(' · ')
}

export const UNIT_STATUS_LABELS: Record<string, string> = {
  active: 'Active',
  needs_check: 'Needs check',
  in_repair: 'In repair',
  lost: 'Lost',
  retired: 'Retired',
  sold: 'Sold',
}

/** Gone from the company's hands; coming back asks about the quantity. */
export const REMOVED_STATUSES = ['retired', 'lost', 'sold'] as const

export function isRemoved(status: string): boolean {
  return (REMOVED_STATUSES as readonly string[]).includes(status)
}
