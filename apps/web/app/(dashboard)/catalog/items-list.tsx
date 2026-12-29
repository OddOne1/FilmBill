'use client'

import * as React from 'react'
import { useUrlParam } from '@/lib/use-url-state'
import Link from 'next/link'
import { Loader2, Plus, Search } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { Input } from '@/components/ui/input'
import { useT } from '@/components/shared/i18n-provider'
import { maskAmount } from '@/lib/money'
import { kindLabel } from '@/lib/item-kinds'
import type { MessageKey } from '@/lib/i18n/keys'
import { useCompanyStore } from '@/stores/company-store'
import type { ItemCategory, ItemKind, ItemPage, Unit } from '@/types'
import {
  CATALOG_TABS,
  CatalogNoAccess,
  CatalogReadOnlyNotice,
  CatalogTabs,
  useCatalogAccess,
} from './catalog-chrome'
import { NewItemPanel } from './new-item-panel'
import { useItemNameLanguages } from '@/hooks/use-item-name-languages'
import { usePermissions } from '@/hooks/use-permissions'
import { deviceCountsSentence } from '@/lib/device-counts'
import { DeviceThumb } from './equipment/gear-chrome'
import { GearPlanner } from './equipment/gear-planner'
import { RolesPlanner } from './crew/roles-planner'
import { CrewPeopleList } from './crew/people-list'
import { CrewAvailabilityView } from '../contacts/crew-availability'
import { ROW, ROW_ABOVE, ROW_LINK } from '@/components/shared/row-link'

/**
 * One tab of the Catalog (CAT-1): the items of its kinds — Crew & roles,
 * Equipment, Spaces, or Other items with a kind filter. The price list
 * itself, as the single Items list was before.
 *
 * **Nothing on this screen adds a number up.** Rates are rendered exactly as
 * the API serialised them (`"1200.00"`, a string — rule 1), and the only
 * arithmetic anywhere in the catalog UI is on "Try the engine", which asks
 * `POST /calc/preview` for it.
 *
 * **The search and the filters are the server's.** A client-side filter
 * would only ever search the page it had already loaded, so every request
 * goes out as a query string and the list renders what comes back.
 */

/** `bill`/`day` out of an item's rate list, or an em dash.
 *
 *  Picked, never computed: an item billed per week and costed per day has
 *  two rates and no "the rate", and guessing one here would put a number on
 *  screen that the engine would never use. */
function rateOf(
  item: ItemPage['items'][number],
  rateType: 'bill' | 'cost',
): string | null {
  const found = item.rates?.find(
    (rate) => rate.rate_type === rateType && rate.period_unit === 'day',
  )
  return found ? found.amount : null
}

export type CatalogTab = 'crew' | 'equipment' | 'spaces' | 'other'

const TAB_COPY: Record<CatalogTab, { empty: MessageKey; add: MessageKey }> = {
  crew: { empty: 'cil.empty.crew', add: 'cil.add.crew' },
  equipment: { empty: 'cil.empty.equipment', add: 'cil.add.equipment' },
  spaces: { empty: 'cil.empty.spaces', add: 'cil.add.spaces' },
  other: { empty: 'cil.empty.other', add: 'cil.add.other' },
}

export function CatalogItemsList({ tab }: { tab: CatalogTab }) {
  const t = useT()
  const activeCompanyId = useCompanyStore((state) => state.activeCompanyId)
  const { loaded, canEdit, refused } = useCatalogAccess()
  const { can, active } = usePermissions()
  const currency = active?.default_currency ?? 'EUR'
  const href = `/catalog/${tab}`
  const tabKinds = (CATALOG_TABS.find((entry) => entry.href === href)?.kinds ?? []) as ItemKind[]
  // Rates are prices and costs: shown with `budgets.view` only, as on the
  // gear and crew screens (staff see the items, not what they cost).
  const canSeeRates = can('budgets.view')
  const canSeeOwnership = can('devices.view')
  // The crew planner shows people: the crew permission (D111). The gear
  // planner reads bookings: projects.view, as the old Gear → Planner.
  const canSeeCrew = can('parties.view') && can('projects.view')
  const canPlanGear = canSeeOwnership && can('projects.view')
  const hasPlanner = tab === 'equipment' || tab === 'crew'
  // UI-3 part 5 (D202): the view, the filter chips and the search are held
  // in the address, so a reload or a pasted link opens the same list.
  // Choosing pushes a history entry; typing in the search replaces it.
  const [view, setView] = useUrlParam<'list' | 'planner'>('view', 'list', { allowed: ['list', 'planner'] })
  const [owned, setOwnedParam] = useUrlParam<'' | 'true' | 'false'>('owned', '', { allowed: ['', 'true', 'false'] })
  const [sort, setSortParam] = useUrlParam<string>('sort', tab === 'other' ? 'kind' : 'name')
  // `?view=planner&role=…&person=…` — a role's People tab links here.
  const [plannerPerson, setPlannerPerson] = useUrlParam<string>('person', '')
  // Crew & Roles: the list and the planner both show role titles or the
  // people themselves. Unset, the list shows roles and the planner people,
  // as they always have; once chosen, the choice holds for both.
  const [byParam, setBy] = useUrlParam<'' | 'roles' | 'people'>('by', '', { allowed: ['', 'roles', 'people'] })
  const canSeePeople = tab === 'crew' && can('parties.view')
  const by: 'roles' | 'people' = !canSeePeople ? 'roles' : byParam || (view === 'planner' ? 'people' : 'roles')

  const [search, setSearchParam] = useUrlParam<string>('q', '', { mode: 'replace' })
  // Other items: one kind of the tab's, or all of them. `?kind=fee` opens
  // the tab filtered (an old `/catalog?kind=…` link lands here).
  const [kind, setKindParam] = useUrlParam<string>('kind', '', { allowed: ['', ...tabKinds] })
  const [categoryId, setCategoryParam] = useUrlParam<string>('category', '')
  const [inactiveParam, setInactiveParam] = useUrlParam<string>('inactive', '')
  const includeInactive = inactiveParam === 'true'
  // UI-2: items saved before the company switched German on.
  const [germanParam, setGermanParam] = useUrlParam<string>('german_missing', '')
  const germanMissing = germanParam === 'true'
  const setOwned = (next: '' | 'true' | 'false') => setOwnedParam(next)
  const setSort = (next: string) => setSortParam(next)
  const setSearch = (next: string) => setSearchParam(next)
  const setKind = (next: string) => setKindParam(next)
  const setCategoryId = (next: string) => setCategoryParam(next)
  const setIncludeInactive = (next: boolean) => setInactiveParam(next ? 'true' : '')
  const setGermanMissing = (next: boolean) => setGermanParam(next ? 'true' : '')
  const { germanRequired } = useItemNameLanguages()
  const [offset, setOffset] = React.useState(0)
  const [page, setPage] = React.useState<ItemPage | null>(null)
  const [categories, setCategories] = React.useState<ItemCategory[]>([])
  const [units, setUnits] = React.useState<Unit[]>([])
  const [error, setError] = React.useState<string | null>(null)
  const [loading, setLoading] = React.useState(true)
  const [adding, setAdding] = React.useState(false)

  const limit = 50

  const refresh = React.useCallback(
    async (spinner = false) => {
      if (spinner) setLoading(true)
      const params = new URLSearchParams()
      if (search.trim()) params.set('search', search.trim())
      // The tab's kinds, or the one chosen: the server filters, never this page.
      for (const value of kind ? [kind] : tabKinds) params.append('kind', value)
      if (categoryId) params.set('category_id', categoryId)
      if (owned) params.set('owned', owned)
      params.set('sort', sort)
      if (includeInactive) params.set('include_inactive', 'true')
      if (germanMissing) params.set('german_missing', 'true')
      params.set('limit', String(limit))
      params.set('offset', String(offset))
      try {
        setPage(await api.get<ItemPage>(`/catalog/items?${params.toString()}`))
        setError(null)
      } catch (err) {
        setError(err instanceof ApiError ? err.detail : t('cil.loadFailed'))
      } finally {
        setLoading(false)
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [search, kind, categoryId, owned, sort, includeInactive, germanMissing, offset, tab],
  )

  React.useEffect(() => {
    if (!loaded) return
    // Debounced, or the search is a request per keystroke.
    const handle = setTimeout(() => void refresh(page === null), 250)
    return () => clearTimeout(handle)
    // Keyed on the active company: switching must not leave another
    // company's prices on screen.
  }, [loaded, activeCompanyId, refresh])

  React.useEffect(() => {
    if (!loaded) return
    void (async () => {
      try {
        const [loadedCategories, loadedUnits] = await Promise.all([
          api.get<ItemCategory[]>('/catalog/categories'),
          api.get<Unit[]>('/catalog/units'),
        ])
        setCategories(loadedCategories)
        setUnits(loadedUnits)
      } catch {
        // The filters and the new-item form degrade to free text without
        // these; the list itself is what this screen is for.
      }
    })()
  }, [loaded, activeCompanyId])

  if (refused) return <CatalogNoAccess />

  const rows = page?.items ?? []
  const copy = TAB_COPY[tab]
  const tabCategories = categories.filter((category) => tabKinds.includes(category.kind as ItemKind))

  return (
    <div className="max-w-6xl p-4 md:p-8">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-lg font-semibold text-text-primary">{t('cat.title')}</h1>
          <p className="mt-1 text-sm text-text-secondary">{t('cil.intro')}</p>
        </div>
        {canEdit && (
          <button
            type="button"
            data-testid="catalog-new-item"
            onClick={() => setAdding(true)}
            className="inline-flex items-center gap-1 rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white"
          >
            <Plus className="h-3.5 w-3.5" /> {t(copy.add)}
          </button>
        )}
      </div>

      {loaded && !canEdit && <CatalogReadOnlyNotice />}

      <CatalogTabs current={href} />

      {hasPlanner && (
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <div role="tablist" aria-label={t('cil.viewAria')} className="inline-flex rounded-md border border-border p-0.5 text-xs">
            {(['list', 'planner'] as const).map((key) => {
              const blocked = key === 'planner' && !(tab === 'crew' ? canSeeCrew : canPlanGear)
              return (
                <button
                  key={key}
                  type="button"
                  role="tab"
                  data-testid={`catalog-view-${key}`}
                  aria-selected={view === key}
                  disabled={blocked}
                  onClick={() => setView(key)}
                  className={
                    view === key
                      ? 'rounded bg-bg-tertiary px-2 py-1 text-text-primary'
                      : 'px-2 py-1 text-text-secondary disabled:opacity-50'
                  }
                >
                  {key === 'list' ? t('cil.view.list') : t('cil.view.planner')}
                </button>
              )
            })}
          </div>
          {canSeePeople && (
            <div role="group" aria-label={t('cil.byAria')} className="inline-flex rounded-md border border-border p-0.5 text-xs">
              {(['roles', 'people'] as const).map((key) => (
                <button
                  key={key}
                  type="button"
                  data-testid={`catalog-by-${key}`}
                  aria-pressed={by === key}
                  onClick={() => setBy(key)}
                  className={by === key ? 'rounded bg-bg-tertiary px-2 py-1 text-text-primary' : 'px-2 py-1 text-text-secondary'}
                >
                  {key === 'roles' ? t('cil.by.roles') : t('cil.by.people')}
                </button>
              ))}
            </div>
          )}
          {tab === 'crew' && !canSeeCrew && (
            // 17c: the Planner is there and dead, so the screen says why.
            <span data-testid="catalog-planner-why" className="text-xs text-text-tertiary">
              {t('cil.whyCrew')}
            </span>
          )}
          {tab === 'equipment' && !canPlanGear && (
            <span data-testid="catalog-planner-why" className="text-xs text-text-tertiary">
              {t('cil.whyGear')}
            </span>
          )}
        </div>
      )}

      {view === 'planner' && tab === 'crew' && canSeeCrew && by === 'roles' ? (
        <RolesPlanner search={search} />
      ) : view === 'planner' && tab === 'crew' && canSeeCrew ? (
        <CrewAvailabilityView
          laborItems={rows.map((item) => ({ item_id: item.id, name: item.display_name }))}
          canSeeRates={canSeeRates}
          currency={currency}
          roleKey="role"
          partyId={plannerPerson || undefined}
          onClearPerson={() => setPlannerPerson('')}
        />
      ) : view === 'planner' && tab === 'equipment' && canPlanGear ? (
        <GearPlanner
          categories={tabCategories.map((category) => category.name)}
          initialCategory={tabCategories.find((category) => category.id === categoryId)?.name ?? ''}
          search={search}
        />
      ) : view === 'list' && tab === 'crew' && by === 'people' ? (
      <>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <div className="relative min-w-[16rem] flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-text-tertiary" />
          <Input
            aria-label={t('cil.searchPeopleAria')}
            value={search}
            placeholder={t('cil.searchPeoplePh')}
            onChange={(event) => setSearch(event.target.value)}
            className="pl-8"
          />
        </div>
      </div>
      <CrewPeopleList search={search} includeInactive={includeInactive} canSeeRates={canSeeRates} currency={currency} />
      </>
      ) : (
      <>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <div className="relative min-w-[16rem] flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-text-tertiary" />
          <Input
            aria-label={t('cil.searchAria')}
            value={search}
            placeholder={t('cil.searchPh')}
            onChange={(event) => {
              setOffset(0)
              setSearch(event.target.value)
            }}
            className="pl-8"
          />
        </div>
        <select
          aria-label={t('cil.catAria')}
          value={categoryId}
          onChange={(event) => {
            setOffset(0)
            setCategoryId(event.target.value)
          }}
          className="rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
        >
          <option value="">{t('cil.allCats')}</option>
          {tabCategories.map((category) => (
            <option key={category.id} value={category.id}>
              {category.path || category.name}
            </option>
          ))}
        </select>
        {tab === 'equipment' && canSeeOwnership && (
          <select
            aria-label={t('cil.ownedAria')}
            data-testid="catalog-owned-filter"
            value={owned}
            onChange={(event) => {
              setOffset(0)
              setOwned(event.target.value as '' | 'true' | 'false')
            }}
            className="rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
          >
            <option value="">{t('cil.ownedAll')}</option>
            <option value="true">{t('cil.owned')}</option>
            <option value="false">{t('cil.notOwned')}</option>
          </select>
        )}
        <select
          aria-label={t('cil.sortAria')}
          data-testid="catalog-sort"
          value={sort}
          onChange={(event) => {
            setOffset(0)
            setSort(event.target.value)
          }}
          className="rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
        >
          {tab === 'other' && <option value="kind">{t('cil.sort.kind')}</option>}
          <option value="name">{t('cil.sort.name')}</option>
          <option value="category">{t('cil.sort.category')}</option>
          {tab === 'equipment' && canSeeOwnership && <option value="owned">{t('cil.sort.owned')}</option>}
        </select>
        <label className="flex items-center gap-2 whitespace-nowrap text-xs text-text-secondary">
          <input
            type="checkbox"
            checked={includeInactive}
            onChange={(event) => {
              setOffset(0)
              setIncludeInactive(event.target.checked)
            }}
          />
          {tab === 'equipment' ? t('cil.showInactive') : t('cil.showRetired')}
        </label>
        {(germanRequired || germanMissing) && (
          <label className="flex items-center gap-2 whitespace-nowrap text-xs text-text-secondary">
            <input
              type="checkbox"
              data-testid="catalog-german-missing"
              checked={germanMissing}
              onChange={(event) => {
                setOffset(0)
                setGermanMissing(event.target.checked)
              }}
            />
            {t('cil.germanMissing')}
          </label>
        )}
      </div>

      {tabKinds.length > 1 && (
        <div role="group" aria-label={t('cil.kindAria')} className="mt-3 flex flex-wrap gap-1">
          {[{ value: '', label: t('cil.all') }, ...tabKinds.map((value) => ({ value, label: kindLabel(value, t) }))].map(
            (chip) => (
              <button
                key={chip.value || 'all'}
                type="button"
                data-testid={`catalog-kind-${chip.value || 'all'}`}
                aria-pressed={kind === chip.value}
                onClick={() => {
                  setOffset(0)
                  setKind(chip.value)
                }}
                className={
                  kind === chip.value
                    ? 'rounded-full bg-accent px-2.5 py-1 text-xs font-medium text-white'
                    : 'rounded-full border border-border px-2.5 py-1 text-xs text-text-secondary hover:text-text-primary'
                }
              >
                {chip.label}
              </button>
            ),
          )}
        </div>
      )}

      {adding && (
        <NewItemPanel
          defaultKind={(kind || tabKinds[0]) as ItemKind}
          categories={categories}
          units={units}
          onClose={() => setAdding(false)}
          onCreated={async () => {
            setAdding(false)
            await refresh()
          }}
        />
      )}

      {error && (
        <p role="alert" className="mt-4 text-sm text-danger">
          {error}
        </p>
      )}

      {loading ? (
        <div className="mt-8 flex items-center gap-2 text-sm text-text-secondary">
          <Loader2 className="h-4 w-4 animate-spin" /> {t('cil.loading')}
        </div>
      ) : rows.length === 0 ? (
        <p className="mt-8 text-sm text-text-secondary">
          {search || kind || categoryId
            ? t('cil.noMatch')
            : t(copy.empty)}
        </p>
      ) : (
        <>
          <table className="phone-cards mt-5 w-full border-collapse text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs uppercase tracking-wide text-text-tertiary">
                {tab === 'equipment' && <th className="w-10 py-2 pr-3 font-medium"><span className="sr-only">{t('cil.col.picture')}</span></th>}
                {tab !== 'equipment' && <th className="py-2 pr-3 font-medium">{t('cil.col.sku')}</th>}
                <th className="py-2 pr-3 font-medium">{t('cil.col.name')}</th>
                {tab === 'other' && <th className="py-2 pr-3 font-medium">{t('cil.col.kind')}</th>}
                <th className="py-2 pr-3 font-medium">{t('cil.col.category')}</th>
                {tab === 'equipment' && canSeeOwnership && (
                  <>
                    <th className="py-2 pr-3 font-medium">{t('cil.col.owned')}</th>
                    <th className="py-2 pr-3 text-right font-medium">{t('cil.col.available')}</th>
                  </>
                )}
                {tab !== 'equipment' && <th className="py-2 pr-3 font-medium">{t('cil.col.unit')}</th>}
                {canSeeRates && tab !== 'crew' && <th className="py-2 pr-3 text-right font-medium">{t('cil.col.rate')}</th>}
                {canSeeRates && tab !== 'equipment' && <th className="py-2 pr-3 text-right font-medium">{t('cil.col.cost')}</th>}
                {canSeeRates && tab === 'crew' && <th className="py-2 pr-3 text-right font-medium">{t('cil.col.rate')}</th>}
                {tab === 'crew' && can('parties.view') && <th className="py-2 pr-3 text-right font-medium">{t('cil.col.people')}</th>}
                {tab === 'equipment' && <th className="py-2 pr-3 font-medium">{t('cil.col.status')}</th>}
              </tr>
            </thead>
            <tbody>
              {rows.map((item) => {
                const summary = item.owned_summary ?? null
                const ownedNow = summary?.is_active === true
                return (
                <tr
                  key={item.id}
                  data-testid="catalog-row"
                  className={`border-b border-border/60 ${ROW}`}
                >
                  {tab === 'equipment' && (
                    <td data-phone-hide className="py-2 pr-3">
                      <DeviceThumb url={item.thumbnail_url} name={item.display_name} size={28} />
                    </td>
                  )}
                  {tab !== 'equipment' && (
                    <td data-label={t('cil.col.sku')} className="py-2 pr-3 font-mono text-xs text-text-secondary">
                      {item.sku ?? '—'}
                    </td>
                  )}
                  <td data-primary className="py-2 pr-3">
                    {tab !== 'equipment' && item.thumbnail_url && (
                      <span className="mr-2 inline-block align-middle">
                        <DeviceThumb url={item.thumbnail_url} name={item.display_name} size={20} />
                      </span>
                    )}
                    <Link
                      href={`/catalog/${item.id}`}
                      className={`font-medium text-text-primary hover:text-accent ${ROW_LINK}`}
                    >
                      {item.display_name}
                    </Link>
                    {item.name_de && item.name_de !== item.display_name && (
                      <span data-testid="catalog-row-other-name" className="ml-2 text-xs text-text-tertiary">
                        {item.name_de}
                      </span>
                    )}
                    {!item.is_active && (
                      <span className="ml-2 rounded bg-bg-secondary px-1.5 py-0.5 text-xs text-text-tertiary">
                        {t('cil.retired')}
                      </span>
                    )}
                    {tab === 'equipment' && ownedNow && summary && (
                      <span data-testid="catalog-row-counts" className="block text-xs text-text-tertiary">
                        {deviceCountsSentence(summary.counts, t)}
                      </span>
                    )}
                  </td>
                  {tab === 'other' && (
                    <td data-label={t('cil.col.kind')} className="py-2 pr-3 text-text-secondary">
                      {kindLabel(item.kind, t)}
                    </td>
                  )}
                  <td data-wide className="py-2 pr-3 text-text-secondary">
                    {item.category_path ?? '—'}
                  </td>
                  {tab === 'equipment' && canSeeOwnership && (
                    <>
                      <td data-label={t('cil.col.owned')} data-testid="catalog-row-owned" className="py-2 pr-3 text-text-secondary">
                        {ownedNow ? summary!.quantity_owned : t('cil.rentingIn')}
                      </td>
                      <td data-label={t('cil.col.available')} data-testid="catalog-row-available" className="py-2 pr-3 text-right text-text-secondary">
                        {ownedNow ? summary!.available_today : '—'}
                      </td>
                    </>
                  )}
                  {tab !== 'equipment' && (
                    <td data-label={t('cil.col.unit')} className="py-2 pr-3 text-text-secondary">
                      {item.unit_key ?? '—'}
                    </td>
                  )}
                  {/* Rendered as the API sent them. No currency arithmetic,
                      no re-rounding, no locale reformatting that could turn
                      "1200.00" into something a reader checks against an
                      invoice and finds different. */}
                  {canSeeRates && tab !== 'crew' && (
                    <td data-label={t('cil.col.rate')} className="py-2 pr-3 text-right font-mono text-xs text-text-primary">
                      {maskAmount(rateOf(item, 'bill')) ?? '—'}
                    </td>
                  )}
                  {canSeeRates && tab !== 'equipment' && (
                    <td data-label={t('cil.col.cost')} className="py-2 pr-3 text-right font-mono text-xs text-text-secondary">
                      {maskAmount(rateOf(item, 'cost')) ?? '—'}
                    </td>
                  )}
                  {canSeeRates && tab === 'crew' && (
                    <td data-label={t('cil.col.rate')} className="py-2 pr-3 text-right font-mono text-xs text-text-primary">
                      {maskAmount(rateOf(item, 'bill')) ?? '—'}
                    </td>
                  )}
                  {tab === 'crew' && can('parties.view') && (
                    <td data-label={t('cil.col.people')} data-testid="catalog-row-people" className="py-2 pr-3 text-right text-text-secondary">
                      <Link href={`/catalog/${item.id}?tab=people`} className={`hover:text-accent ${ROW_ABOVE}`}>
                        {item.people_count ?? 0}
                      </Link>
                    </td>
                  )}
                  {tab === 'equipment' && (
                    <td data-label={t('cil.col.status')} data-testid="catalog-row-status" className="py-2 pr-3 text-xs text-text-secondary">
                      {!item.is_active ? t('cil.retired') : summary && !summary.is_active ? t('cil.st.noLonger') : t('cil.st.active')}
                    </td>
                  )}
                </tr>
                )
              })}
            </tbody>
          </table>
          {tab === 'crew' && canEdit && (
            <p data-testid="catalog-crew-rates-help" className="mt-3 text-xs text-text-tertiary">
              {t('cil.crewHelp')}
            </p>
          )}

          <div className="mt-4 flex items-center justify-between text-xs text-text-secondary">
            <span data-testid="catalog-total">
              {t('cil.total', { count: page?.total ?? 0 })}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - limit))}
                className="rounded border border-border px-2 py-1 disabled:opacity-40"
              >
                {t('cil.prev')}
              </button>
              <button
                type="button"
                disabled={offset + limit >= (page?.total ?? 0)}
                onClick={() => setOffset(offset + limit)}
                className="rounded border border-border px-2 py-1 disabled:opacity-40"
              >
                {t('cil.next')}
              </button>
            </div>
          </div>
        </>
      )}
      {tab === 'spaces' && (
        <p data-testid="catalog-spaces-later" className="mt-6 text-sm text-text-secondary">
          {t('cil.spacesLater')}
        </p>
      )}
      </>
      )}
    </div>
  )
}

