'use client'

import * as React from 'react'
import Link from 'next/link'
import { api, ApiError } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { useT } from '@/components/shared/i18n-provider'
import { TeamChip } from '@/components/shared/team-chip'
import type { CrewPage } from '@/types'

/**
 * Crew & roles → List → People (Crew & Roles rework, slice 5): the same
 * crew as the role list, by name — each person with the roles they hold and,
 * with `budgets.view`, what they cost per day (the API's lowest to highest
 * effective rate). Read only: people are added and changed under Contacts.
 * It reads `GET /crew`, the list Contacts → Crew has always used.
 */
export function CrewPeopleList({
  search,
  includeInactive,
  canSeeRates,
  currency,
}: {
  search: string
  includeInactive: boolean
  canSeeRates: boolean
  currency: string
}) {
  const t = useT()
  const [page, setPage] = React.useState<CrewPage | null>(null)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    let gone = false
    const params = new URLSearchParams()
    if (search.trim()) params.set('search', search.trim())
    if (includeInactive) params.set('include_inactive', 'true')
    const handle = setTimeout(() => {
      api
        .get<CrewPage>(`/crew${params.toString() ? `?${params.toString()}` : ''}`)
        .then((loaded) => {
          if (!gone) {
            setPage(loaded)
            setError(null)
          }
        })
        .catch((err) => {
          if (!gone) setError(err instanceof ApiError ? err.detail : t('ct.crew.loadFailed'))
        })
    }, 250)
    return () => {
      gone = true
      clearTimeout(handle)
    }
  }, [search, includeInactive, t])

  if (error) {
    return (
      <p role="alert" className="mt-4 text-sm text-status-error">
        {error}
      </p>
    )
  }
  if (!page) return <p className="mt-6 text-sm text-text-secondary">{t('ct.crew.loading')}</p>
  if (page.members.length === 0) {
    return (
      <p data-testid="crew-people-empty" className="mt-6 rounded-md border border-border px-3 py-4 text-sm text-text-secondary">
        {search.trim() ? t('ct.crew.noMatch') : t('ct.crew.empty')}
      </p>
    )
  }
  return (
    <>
      <table data-testid="crew-people-list" className="phone-cards mt-4 w-full border-collapse text-sm">
        <thead>
          <tr className="border-b border-border text-left text-xs uppercase tracking-wide text-text-tertiary">
            <th className="py-2 pr-3 font-medium">{t('ct.crew.colName')}</th>
            <th className="py-2 pr-3 font-medium">{t('ct.crew.colRoles')}</th>
            {canSeeRates && <th className="py-2 pr-3 text-right font-medium">{t('ct.crew.colRate')}</th>}
          </tr>
        </thead>
        <tbody>
          {page.members.map((member) => (
            <tr key={member.id} data-testid="crew-people-row" className="border-b border-border/60 align-top">
              <td data-primary className="py-2 pr-3">
                <Link href={`/contacts/${member.id}`} className="font-medium text-text-primary hover:underline">
                  {member.name}
                </Link>
                {member.is_team_member && <TeamChip />}
                {!member.is_active && (
                  <span className="ml-2 rounded bg-bg-tertiary px-1.5 py-0.5 text-2xs text-text-secondary">{t('ct.crew.archived')}</span>
                )}
              </td>
              <td data-wide className="py-2 pr-3">
                <div className="flex flex-wrap gap-1">
                  {(member.crew_roles ?? []).map((role) => (
                    <Link
                      key={role.id}
                      href={`/catalog/${role.item_id}?tab=bookings`}
                      data-testid="crew-people-role"
                      className="rounded bg-accent/10 px-1.5 py-0.5 text-xs text-text-primary hover:underline"
                    >
                      {role.name}
                    </Link>
                  ))}
                </div>
              </td>
              {canSeeRates && (
                <td data-label={t('ct.crew.colRate')} data-testid="crew-people-rate" className="whitespace-nowrap py-2 pr-3 text-right text-text-primary">
                  {!member.rate_low
                    ? '—'
                    : member.rate_high && member.rate_high !== member.rate_low
                      ? `${formatMoney(member.rate_low, currency)} – ${formatMoney(member.rate_high, currency)}`
                      : formatMoney(member.rate_low, currency)}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="pt-2 text-xs text-text-tertiary" data-testid="crew-people-total">
        {t('ct.crew.total', { count: page.total })}
      </p>
    </>
  )
}
