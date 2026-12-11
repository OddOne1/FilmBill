'use client'

import { useT } from '@/components/shared/i18n-provider'

/**
 * R2. "Team": this contact is linked to a login of the company — a team
 * member who also works as crew. Only a mark: rates, roles, availability
 * and booking are the same as for any freelancer.
 */
export function TeamChip({ title }: { title?: string }) {
  const t = useT()
  return (
    <span
      data-testid="team-chip"
      title={title ?? t('ct.teamTip')}
      className="ml-2 rounded bg-accent/15 px-1.5 py-0.5 text-2xs font-medium text-accent"
    >
      {t('ct.team')}
    </span>
  )
}
