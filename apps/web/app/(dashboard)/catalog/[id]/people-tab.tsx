'use client'

import * as React from 'react'
import Link from 'next/link'
import { api, ApiError } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import type { ItemPeople } from '@/types'
import { useT } from '@/components/shared/i18n-provider'

/**
 * A crew role's People tab (CAT-1): every crew contact who holds the role,
 * by name — the Team chip, confirmed or self-reported, and the day rate that
 * applies (their own, else the role's typical one), with which it is. Read
 * only: roles are given and taken on the person's own page. Shown only with
 * the crew permission (D111); the rates only with `budgets.view`, and the
 * API says which (`rates_visible`). Nothing is worked out here.
 */
const FILTERS = [
  { value: '', label: 'Everyone', key: 'cpp.everyone' as const },
  { value: 'true', label: 'Confirmed', key: 'cpp.confirmed' as const },
  { value: 'false', label: 'Self-reported', key: 'cpp.selfReported' as const },
]

export function PeopleTab({ itemId, currency }: { itemId: string; currency: string }) {
  const t = useT()
  const [confirmed, setConfirmed] = React.useState('')
  const [data, setData] = React.useState<ItemPeople | null>(null)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    let gone = false
    const query = confirmed ? `?confirmed=${confirmed}` : ''
    api
      .get<ItemPeople>(`/catalog/items/${itemId}/people${query}`)
      .then((loaded) => {
        if (!gone) {
          setData(loaded)
          setError(null)
        }
      })
      .catch((err) => {
        if (!gone) setError(err instanceof ApiError ? err.detail : t('cpp.loadFailed'))
      })
    return () => {
      gone = true
    }
  }, [itemId, confirmed, t])

  return (
    <section data-testid="item-people" className="mt-5">
      <div role="group" aria-label={t('cpp.groupAria')} className="flex gap-1">
        {FILTERS.map((entry) => (
          <button
            key={entry.value || 'all'}
            type="button"
            data-testid={`people-filter-${entry.value || 'all'}`}
            aria-pressed={confirmed === entry.value}
            onClick={() => setConfirmed(entry.value)}
            className={
              confirmed === entry.value
                ? 'rounded-full bg-accent px-2.5 py-1 text-xs font-medium text-white'
                : 'rounded-full border border-border px-2.5 py-1 text-xs text-text-secondary hover:text-text-primary'
            }
          >
            {t(entry.key)}
          </button>
        ))}
      </div>
      {error && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {error}
        </p>
      )}
      {data && data.people.length === 0 && (
        <p data-testid="item-people-empty" className="mt-4 text-sm text-text-secondary">
          {confirmed ? t('cpp.noMatch') : t('cpp.none')}
        </p>
      )}
      {data && data.people.length > 0 && (
        <table className="mt-4 w-full border-collapse text-sm">
          <thead>
            <tr className="border-b border-border text-left text-xs uppercase tracking-wide text-text-tertiary">
              <th className="py-2 pr-3 font-medium">{t('cpp.name')}</th>
              <th className="py-2 pr-3 font-medium">{t('cpp.role')}</th>
              {data.rates_visible && <th className="py-2 pr-3 text-right font-medium">{t('cpp.rate')}</th>}
              <th className="py-2 pr-3 font-medium">
                <span className="sr-only">{t('cpp.availAria')}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {data.people.map((person) => (
              <tr key={person.party_id} data-testid="item-person" className="border-b border-border/60">
                <td className="py-2 pr-3">
                  <Link href={`/contacts/${person.party_id}`} className="font-medium text-text-primary hover:text-accent">
                    {person.name}
                  </Link>
                  {person.is_team_member && (
                    <span data-testid="item-person-team" className="ml-2 rounded bg-bg-tertiary px-1.5 py-0.5 text-xs text-text-secondary">
                      {t('cpp.team')}
                    </span>
                  )}
                </td>
                <td data-testid="item-person-confirmed" className="py-2 pr-3 text-text-secondary">
                  {person.confirmed ? t('cpp.conf') : t('cpp.self')}
                </td>
                {data.rates_visible && (
                  <td data-testid="item-person-rate" className="py-2 pr-3 text-right text-text-primary">
                    {person.effective_day_rate ? formatMoney(person.effective_day_rate, currency) : '—'}
                    <span className="ml-1 text-xs text-text-tertiary">
                      {person.rate_source === 'own' ? t('cpp.own') : person.rate_source === 'typical' ? t('cpp.typical') : t('cpp.noRate')}
                    </span>
                  </td>
                )}
                <td className="py-2 pr-3 text-right">
                  <Link
                    data-testid="item-person-availability"
                    href={`/catalog/crew?view=planner&role=${itemId}&person=${person.party_id}`}
                    className="text-xs text-accent hover:underline"
                  >
                    {t('cpp.avail')}
                  </Link>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}
