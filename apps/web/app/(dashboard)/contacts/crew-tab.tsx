'use client'

import * as React from 'react'
import { useUrlParam } from '@/lib/use-url-state'
import Link from 'next/link'
import { Download, Plus, Upload } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { saveBlob } from '@/lib/save-file'
import { formatMoney } from '@/lib/money'
import { usePermissions } from '@/hooks/use-permissions'
import { TeamChip } from '@/components/shared/team-chip'
import { useCompanyStore } from '@/stores/company-store'
import { useT, type TranslateFn } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type { CrewMember, CrewPage, CrewRoleSuggestions } from '@/types'
import { QuickAdd } from './quick-add'
import { CrewImport } from './crew-import'
import { CrewAvailabilityView } from './crew-availability'
import { ROW, ROW_ABOVE, ROW_LINK } from '@/components/shared/row-link'

/**
 * Contacts → Crew: the people who can be booked on a production (UI-1
 * part 3, where the separate Crew page and menu item went away).
 *
 * Crew are people in the contacts list with the crew flag; their roles are
 * the contact's tags. Everything the old Crew page offered lives here, in
 * the tab's own toolbar: **Quick add crew**, **Import CSV**, **Export CSV**,
 * the role filter with the roles in use, and the sort. The search box and
 * the "Show archived" toggle are the Contacts page's own, passed in, and on
 * this tab the search also finds a role.
 *
 * The list is the crew endpoint's: search, role and sort are query
 * parameters, so a search finds people on pages that have not been loaded.
 *
 * R1: the role filter offers the catalog's labor items (`role_item_id`) and
 * the tags in use (`role`). With `budgets.view` there is a rate range and a
 * rate sort — both on the EFFECTIVE rate, own else typical, applied by the
 * API — and a Day rate column; without it none of the three is drawn.
 */

const SORTS = ['name', '-name', 'role', '-created', 'created']
const RATE_SORTS = ['rate', '-rate']
/** A role-filter value naming a labor item rather than a tag. */
const ITEM = 'item:'

export function CrewTab({ search, includeInactive }: { search: string; includeInactive: boolean }) {
  const t = useT()
  const activeCompanyId = useCompanyStore((state) => state.activeCompanyId)
  const { can, loaded, active } = usePermissions()
  const canView = can('parties.view')
  const canEdit = can('parties.edit')
  const canSeeRates = can('budgets.view')
  const currency = active?.default_currency ?? 'EUR'
  // B2c-1: the list, or the availability grid (needs projects.view too).
  const canSeeAvailability = can('projects.view')
  // UI-3 part 5: the view and the filters are held in the address.
  const [view, setView] = useUrlParam<'people' | 'availability'>('view', 'people', { allowed: ['people', 'availability'] })
  const [minRate, setMinRate] = React.useState('')
  const [maxRate, setMaxRate] = React.useState('')

  const [role, setRoleParam] = useUrlParam<string>('role', '')
  const setRole = (next: string) => setRoleParam(next)
  // R2. Team members (linked to a login) or freelancers; '' is everybody.
  const [kind, setKindParam] = useUrlParam<'' | 'team' | 'freelance'>('kind', '', { allowed: ['', 'team', 'freelance'] })
  const setKind = (next: '' | 'team' | 'freelance') => setKindParam(next)
  const [sort, setSortParam] = useUrlParam<string>('sort', 'name')
  const setSort = (next: string) => setSortParam(next)
  const [page, setPage] = React.useState<CrewPage | null>(null)
  const [roles, setRoles] = React.useState<CrewRoleSuggestions>({ used: [], catalog: [], labor_items: [] })
  const [error, setError] = React.useState<string | null>(null)
  const [panel, setPanel] = React.useState<'add' | 'import' | null>(null)

  const refresh = React.useCallback(async () => {
    const params = new URLSearchParams()
    if (search.trim()) params.set('search', search.trim())
    if (role.startsWith(ITEM)) params.set('role_item_id', role.slice(ITEM.length))
    else if (role) params.set('role', role)
    if (canSeeRates && minRate.trim()) params.set('min_rate', minRate.trim().replace(',', '.'))
    if (canSeeRates && maxRate.trim()) params.set('max_rate', maxRate.trim().replace(',', '.'))
    if (sort !== 'name' && (canSeeRates || !sort.endsWith('rate'))) params.set('sort', sort)
    if (kind) params.set('kind', kind)
    if (includeInactive) params.set('include_inactive', 'true')
    try {
      const query = params.toString()
      setPage(await api.get<CrewPage>(`/crew${query ? `?${query}` : ''}`))
      setError(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('ct.crew.loadFailed'))
    }
  }, [search, role, kind, sort, includeInactive, minRate, maxRate, canSeeRates, t])

  const refreshRoles = React.useCallback(async () => {
    try {
      setRoles(await api.get<CrewRoleSuggestions>('/crew/roles'))
    } catch {
      // Suggestions are a convenience; without them roles are typed in.
    }
  }, [])

  React.useEffect(() => {
    if (!loaded || !canView) return
    const handle = setTimeout(() => void refresh(), 200)
    return () => clearTimeout(handle)
  }, [loaded, activeCompanyId, refresh, canView])

  React.useEffect(() => {
    if (!loaded || !canView) return
    void refreshRoles()
  }, [loaded, activeCompanyId, refreshRoles, canView])

  const exportCsv = async () => {
    setError(null)
    try {
      const query = includeInactive ? '?include_inactive=true' : ''
      saveBlob(await api.download(`/crew/export.csv${query}`), 'crew.csv')
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('ct.crew.exportFailed'))
    }
  }

  const changed = () => {
    void refresh()
    void refreshRoles()
  }

  const suggestions = [...roles.used, ...roles.catalog]

  return (
    <div data-testid="crew-tab">
      {canSeeAvailability && (
        <div role="tablist" aria-label={t('ct.crew.viewAria')} className="mt-4 inline-flex rounded-md border border-border p-0.5 text-xs">
          {(['people', 'availability'] as const).map((entry) => (
            <button
              key={entry}
              type="button"
              role="tab"
              aria-selected={view === entry}
              data-testid={`crew-view-${entry}`}
              onClick={() => setView(entry)}
              className={view === entry ? 'rounded bg-bg-tertiary px-2 py-1 text-text-primary' : 'px-2 py-1 text-text-secondary'}
            >
              {entry === 'people' ? t('ct.crew.viewPeople') : t('ct.crew.viewAvailability')}
            </button>
          ))}
        </div>
      )}

      {view === 'availability' && canSeeAvailability ? (
        <CrewAvailabilityView laborItems={roles.labor_items ?? []} canSeeRates={canSeeRates} currency={currency} />
      ) : (
      <>
      <div role="toolbar" aria-label={t('ct.crew.toolbar')} className="mt-4 flex flex-wrap items-center gap-2">
        {canEdit && (
          <>
            <button
              type="button"
              data-testid="crew-add-open"
              aria-expanded={panel === 'add'}
              onClick={() => setPanel(panel === 'add' ? null : 'add')}
              className="inline-flex items-center gap-1 rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white"
            >
              <Plus className="h-3.5 w-3.5" /> {t('ct.crew.quickAdd')}
            </button>
            <button
              type="button"
              data-testid="crew-import-open"
              aria-expanded={panel === 'import'}
              onClick={() => setPanel(panel === 'import' ? null : 'import')}
              className="inline-flex items-center gap-1 rounded-md border border-border px-3 py-1.5 text-sm text-text-primary"
            >
              <Upload className="h-3.5 w-3.5" /> {t('ct.crew.import')}
            </button>
          </>
        )}
        <button
          type="button"
          data-testid="crew-export"
          onClick={() => void exportCsv()}
          className="inline-flex items-center gap-1 rounded-md border border-border px-3 py-1.5 text-sm text-text-primary"
        >
          <Download className="h-3.5 w-3.5" /> {t('ct.crew.export')}
        </button>
        <span className="flex-1" />
        <label className="text-xs text-text-secondary">
          {t('ct.crew.show')}{' '}
          <select
            data-testid="crew-kind-filter"
            value={kind}
            onChange={(event) => setKind(event.target.value as '' | 'team' | 'freelance')}
            className="ml-1 h-8 rounded-md border border-border bg-bg-secondary px-2 text-sm text-text-primary"
          >
            <option value="">{t('ct.crew.kindAll')}</option>
            <option value="team">{t('ct.crew.kindTeam')}</option>
            <option value="freelance">{t('ct.crew.kindFreelance')}</option>
          </select>
        </label>
        <label className="text-xs text-text-secondary">
          {t('ct.crew.role')}{' '}
          <select
            data-testid="crew-role-filter"
            value={role}
            onChange={(event) => setRole(event.target.value)}
            className="ml-1 h-8 rounded-md border border-border bg-bg-secondary px-2 text-sm text-text-primary"
          >
            <option value="">{t('ct.crew.allRoles')}</option>
            {(roles.labor_items ?? []).length > 0 && (
              <optgroup label={t('ct.crew.rolesCatalog')}>
                {(roles.labor_items ?? []).map((entry) => (
                  <option key={entry.item_id} value={`${ITEM}${entry.item_id}`}>
                    {entry.name}
                  </option>
                ))}
              </optgroup>
            )}
            {roles.used.length > 0 && (
              <optgroup label={t('ct.crew.tags')}>
                {roles.used.map((entry) => (
                  <option key={entry} value={entry}>
                    {entry}
                  </option>
                ))}
              </optgroup>
            )}
          </select>
        </label>
        {canSeeRates && (
          <>
            <label className="text-xs text-text-secondary">
              {t('ct.crew.rateFrom')}{' '}
              <input
                data-testid="crew-rate-min"
                inputMode="decimal"
                value={minRate}
                onChange={(event) => setMinRate(event.target.value)}
                className="ml-1 h-8 w-20 rounded-md border border-border bg-bg-secondary px-2 text-sm text-text-primary"
              />
            </label>
            <label className="text-xs text-text-secondary">
              {t('ct.crew.rateTo')}{' '}
              <input
                data-testid="crew-rate-max"
                inputMode="decimal"
                value={maxRate}
                onChange={(event) => setMaxRate(event.target.value)}
                className="ml-1 h-8 w-20 rounded-md border border-border bg-bg-secondary px-2 text-sm text-text-primary"
              />
            </label>
          </>
        )}
        <label className="text-xs text-text-secondary">
          {t('ct.crew.sort')}{' '}
          <select
            data-testid="crew-sort"
            value={sort}
            onChange={(event) => setSort(event.target.value)}
            className="ml-1 h-8 rounded-md border border-border bg-bg-secondary px-2 text-sm text-text-primary"
          >
            {[...SORTS, ...(canSeeRates ? RATE_SORTS : [])].map((entry) => (
              <option key={entry} value={entry}>
                {t(`ct.crew.sort.${entry}` as MessageKey)}
              </option>
            ))}
          </select>
        </label>
      </div>

      {canEdit && (
        <p className="mt-2 text-xs text-text-tertiary">
          {t('ct.crew.rolesHint')}{' '}
          <Link href="/catalog/crew" data-testid="crew-typical-rates-link" className="text-accent hover:underline">
            {t('ct.crew.editRates')}
          </Link>
        </p>
      )}

      {panel === 'add' && canEdit && (
        <QuickAdd suggestions={suggestions} onAdded={changed} onClose={() => setPanel(null)} />
      )}
      {panel === 'import' && canEdit && <CrewImport onApplied={changed} />}

      {error && (
        <p role="alert" className="mt-4 text-sm text-status-error">
          {error}
        </p>
      )}

      {page === null ? (
        !error && <p className="mt-6 text-sm text-text-secondary">{t('ct.crew.loading')}</p>
      ) : page.members.length === 0 ? (
        <p data-testid="crew-empty" className="mt-6 rounded-md border border-border px-3 py-4 text-sm text-text-secondary">
          {search.trim() || role || kind || minRate.trim() || maxRate.trim()
            ? t('ct.crew.noMatch')
            : canEdit
              ? t('ct.crew.emptyEdit')
              : t('ct.crew.empty')}
        </p>
      ) : (
        <>
          <table className="mt-4 w-full border-collapse text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs uppercase tracking-wide text-text-tertiary">
                <th className="py-2 pr-3 font-medium">{t('ct.crew.colName')}</th>
                <th className="py-2 pr-3 font-medium">{t('ct.crew.colRoles')}</th>
                {canSeeRates && <th className="py-2 pr-3 font-medium">{t('ct.crew.colRate')}</th>}
                <th className="py-2 pr-3 font-medium">{t('ct.crew.colPhone')}</th>
                <th className="py-2 pr-3 font-medium">{t('ct.crew.colEmail')}</th>
                <th className="py-2 pr-3 font-medium">{t('ct.crew.colNotes')}</th>
              </tr>
            </thead>
            <tbody>
              {page.members.map((member) => (
                <CrewRow
                  key={member.id}
                  member={member}
                  showRate={canSeeRates}
                  roleSelected={role.startsWith(ITEM)}
                  currency={currency}
                />
              ))}
            </tbody>
          </table>
          <p className="pt-2 text-xs text-text-tertiary" data-testid="crew-total">
            {t('ct.crew.total', { count: page.total })}
          </p>
        </>
      )}
      </>
      )}
    </div>
  )
}

/** The rate cell: the API's effective rate for the selected role with a
 *  marker for own/typical, or the person's lowest to highest. */
function rateCell(member: CrewMember, roleSelected: boolean, currency: string, t: TranslateFn): React.ReactNode {
  if (!member.rate_low) return '—'
  if (roleSelected) {
    return (
      <>
        {formatMoney(member.rate_low, currency)}
        {member.rate_source && member.rate_source !== 'none' && (
          <span data-testid="crew-rate-source" className="ml-1 rounded bg-bg-tertiary px-1 text-2xs text-text-secondary">
            {member.rate_source === 'own' ? t('ct.crew.rateOwn') : member.rate_source === 'typical' ? t('ct.crew.rateTypical') : member.rate_source}
          </span>
        )}
      </>
    )
  }
  return member.rate_high && member.rate_high !== member.rate_low
    ? `${formatMoney(member.rate_low, currency)} – ${formatMoney(member.rate_high, currency)}`
    : formatMoney(member.rate_low, currency)
}

function CrewRow({
  member,
  showRate,
  roleSelected,
  currency,
}: {
  member: CrewMember
  showRate: boolean
  roleSelected: boolean
  currency: string
}) {
  const t = useT()
  return (
    <tr data-testid="crew-row" className={`border-b border-border/60 align-top ${ROW}`}>
      <td className="py-2 pr-3">
        <Link href={`/contacts/${member.id}`} className={`font-medium text-text-primary hover:underline ${ROW_LINK}`}>
          {member.name}
        </Link>
        {member.is_team_member && <TeamChip />}
        {!member.is_active && (
          <span className="ml-2 rounded bg-bg-tertiary px-1.5 py-0.5 text-2xs text-text-secondary">
            {t('ct.crew.archived')}
          </span>
        )}
        {member.is_supplier && (
          <span className="ml-2 rounded bg-bg-tertiary px-1.5 py-0.5 text-2xs text-text-secondary">
            {t('ct.crew.alsoSupplier')}
          </span>
        )}
      </td>
      <td className="py-2 pr-3">
        <div className="flex flex-wrap gap-1">
          {(member.crew_roles ?? []).map((entry) => (
            <span key={entry.id} data-testid="crew-row-role" className="rounded bg-accent/10 px-1.5 py-0.5 text-xs text-text-primary">
              {entry.name}
            </span>
          ))}
          {(member.roles ?? []).map((entry) => (
            <span key={entry} className="rounded bg-bg-tertiary px-1.5 py-0.5 text-xs text-text-primary">
              {entry}
            </span>
          ))}
        </div>
      </td>
      {showRate && (
        <td data-testid="crew-row-rate" className="whitespace-nowrap py-2 pr-3 text-text-primary">
          {rateCell(member, roleSelected, currency, t)}
        </td>
      )}
      <td className="py-2 pr-3 text-text-secondary">
        {member.phone ? <a href={`tel:${member.phone}`} className={ROW_ABOVE}>{member.phone}</a> : '—'}
      </td>
      <td className="py-2 pr-3 text-text-secondary">
        {member.email ? <a href={`mailto:${member.email}`} className={ROW_ABOVE}>{member.email}</a> : '—'}
      </td>
      <td className="py-2 pr-3 text-xs text-text-secondary">{member.notes ?? ''}</td>
    </tr>
  )
}
