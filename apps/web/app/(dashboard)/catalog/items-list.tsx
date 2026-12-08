'use client'

import * as React from 'react'
import { useUrlParam } from '@/lib/use-url-state'
import Link from 'next/link'
import { Loader2, Plus, Search } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { Input } from '@/components/ui/input'
import { useCompanyStore } from '@/stores/company-store'
import type { ItemCategory, ItemKind, ItemPage, Unit } from '@/types'
import {
  CATALOG_TABS,
  CatalogNoAccess,
  CatalogReadOnlyNotice,
  CatalogTabs,
  useCatalogAccess,
} from './catalog-chrome'
import { KIND_LABELS, NewItemPanel } from './new-item-panel'
import { useItemNameLanguages } from '@/hooks/use-item-name-languages'
import { usePermissions } from '@/hooks/use-permissions'
import { deviceCountsSentence } from '@/lib/device-counts'
import { DeviceThumb } from './equipment/gear-chrome'
import { GearPlanner } from './equipment/gear-planner'
import { CrewAvailabilityView } from '../contacts/crew-availability'
import { ROW, ROW_ABOVE, ROW_LINK } from '@/components/shared/row-link'

/**
 * One tab of the Catalog (CAT-1): the items of its kinds — Crew & labour,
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

const TAB_COPY: Record<CatalogTab, { empty: string; add: string }> = {
  crew: { empty: 'No crew roles yet. Add one — "Producer", "Gaffer" — with its typical rates.', add: 'New role' },
  equipment: { empty: 'No equipment yet. Add an item, with "I own this" for gear you own.', add: 'New equipment' },
  spaces: { empty: 'No spaces yet. Add a studio, an office or a location you rent.', add: 'New space' },
  other: { empty: 'Nothing here yet: travel, per diem, storage, products, licences and fees go on this tab.', add: 'New item' },
}

export function CatalogItemsList({ tab }: { tab: CatalogTab }) {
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
        setError(err instanceof ApiError ? err.detail : 'Could not load the catalog')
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
    <div className="max-w-6xl p-8">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-lg font-semibold text-text-primary">Catalog</h1>
          <p className="mt-1 text-sm text-text-secondary">
            What you sell and what it costs you — crew, equipment, space,
            travel, fees — and the gear you own.
          </p>
        </div>
        {canEdit && (
          <button
            type="button"
            data-testid="catalog-new-item"
            onClick={() => setAdding(true)}
            className="inline-flex items-center gap-1 rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white"
          >
            <Plus className="h-3.5 w-3.5" /> {copy.add}
          </button>
        )}
      </div>

      {loaded && !canEdit && <CatalogReadOnlyNotice />}

      <CatalogTabs current={href} />

      {hasPlanner && (
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <div role="tablist" aria-label="View" className="inline-flex rounded-md border border-border p-0.5 text-xs">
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
                  {key === 'list' ? 'List' : 'Planner'}
                </button>
              )
            })}
          </div>
          {tab === 'crew' && !canSeeCrew && (
            // 17c: the Planner is there and dead, so the screen says why.
            <span data-testid="catalog-planner-why" className="text-xs text-text-tertiary">
              The planner shows the crew&rsquo;s days, which your role cannot see. An owner or administrator can
              change that under Settings → Company → Members.
            </span>
          )}
          {tab === 'equipment' && !canPlanGear && (
            <span data-testid="catalog-planner-why" className="text-xs text-text-tertiary">
              The planner shows bookings on projects, which your role cannot see.
            </span>
          )}
        </div>
      )}

      {view === 'planner' && tab === 'crew' && canSeeCrew ? (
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
      ) : (
      <>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <div className="relative min-w-[16rem] flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-text-tertiary" />
          <Input
            aria-label="Search the catalog"
            value={search}
            placeholder="SKU, German or English name"
            onChange={(event) => {
              setOffset(0)
              setSearch(event.target.value)
            }}
            className="pl-8"
          />
        </div>
        <select
          aria-label="Filter by category"
          value={categoryId}
          onChange={(event) => {
            setOffset(0)
            setCategoryId(event.target.value)
          }}
          className="rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
        >
          <option value="">All categories</option>
          {tabCategories.map((category) => (
            <option key={category.id} value={category.id}>
              {category.path || category.name}
            </option>
          ))}
        </select>
        {tab === 'equipment' && canSeeOwnership && (
          <select
            aria-label="Owned or not"
            data-testid="catalog-owned-filter"
            value={owned}
            onChange={(event) => {
              setOffset(0)
              setOwned(event.target.value as '' | 'true' | 'false')
            }}
            className="rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
          >
            <option value="">Owned and not owned</option>
            <option value="true">Owned</option>
            <option value="false">Not owned (renting in)</option>
          </select>
        )}
        <select
          aria-label="Sort"
          data-testid="catalog-sort"
          value={sort}
          onChange={(event) => {
            setOffset(0)
            setSort(event.target.value)
          }}
          className="rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
        >
          {tab === 'other' && <option value="kind">By kind</option>}
          <option value="name">By name</option>
          <option value="category">By category</option>
          {tab === 'equipment' && canSeeOwnership && <option value="owned">Most owned first</option>}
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
          {tab === 'equipment' ? 'Show inactive' : 'Show retired'}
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
            German name missing
          </label>
        )}
      </div>

      {tabKinds.length > 1 && (
        <div role="group" aria-label="Kind" className="mt-3 flex flex-wrap gap-1">
          {[{ value: '', label: 'All' }, ...tabKinds.map((value) => ({ value, label: KIND_LABELS[value] }))].map(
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
          <Loader2 className="h-4 w-4 animate-spin" /> Loading the price
          list&hellip;
        </div>
      ) : rows.length === 0 ? (
        <p className="mt-8 text-sm text-text-secondary">
          {search || kind || categoryId
            ? 'Nothing on this tab matches that. Clear the search or the filters to see everything.'
            : copy.empty}
        </p>
      ) : (
        <>
          <table className="mt-5 w-full border-collapse text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs uppercase tracking-wide text-text-tertiary">
                {tab === 'equipment' && <th className="w-10 py-2 pr-3 font-medium"><span className="sr-only">Picture</span></th>}
                {tab !== 'equipment' && <th className="py-2 pr-3 font-medium">SKU</th>}
                <th className="py-2 pr-3 font-medium">Name</th>
                {tab === 'other' && <th className="py-2 pr-3 font-medium">Kind</th>}
                <th className="py-2 pr-3 font-medium">Category</th>
                {tab === 'equipment' && canSeeOwnership && (
                  <>
                    <th className="py-2 pr-3 font-medium">Owned</th>
                    <th className="py-2 pr-3 text-right font-medium">Available today</th>
                  </>
                )}
                {tab !== 'equipment' && <th className="py-2 pr-3 font-medium">Unit</th>}
                {canSeeRates && tab !== 'crew' && <th className="py-2 pr-3 text-right font-medium">Rate / day</th>}
                {canSeeRates && tab !== 'equipment' && <th className="py-2 pr-3 text-right font-medium">Cost / day</th>}
                {canSeeRates && tab === 'crew' && <th className="py-2 pr-3 text-right font-medium">Rate / day</th>}
                {tab === 'crew' && can('parties.view') && <th className="py-2 pr-3 text-right font-medium">People</th>}
                {tab === 'equipment' && <th className="py-2 pr-3 font-medium">Status</th>}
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
                    <td className="py-2 pr-3">
                      <DeviceThumb url={item.thumbnail_url} name={item.display_name} size={28} />
                    </td>
                  )}
                  {tab !== 'equipment' && (
                    <td className="py-2 pr-3 font-mono text-xs text-text-secondary">
                      {item.sku ?? '—'}
                    </td>
                  )}
                  <td className="py-2 pr-3">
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
                        retired
                      </span>
                    )}
                    {tab === 'equipment' && ownedNow && summary && (
                      <span data-testid="catalog-row-counts" className="block text-xs text-text-tertiary">
                        {deviceCountsSentence(summary.counts)}
                      </span>
                    )}
                  </td>
                  {tab === 'other' && (
                    <td className="py-2 pr-3 text-text-secondary">
                      {KIND_LABELS[item.kind] ?? item.kind}
                    </td>
                  )}
                  <td className="py-2 pr-3 text-text-secondary">
                    {item.category_path ?? '—'}
                  </td>
                  {tab === 'equipment' && canSeeOwnership && (
                    <>
                      <td data-testid="catalog-row-owned" className="py-2 pr-3 text-text-secondary">
                        {ownedNow ? summary!.quantity_owned : 'renting in'}
                      </td>
                      <td data-testid="catalog-row-available" className="py-2 pr-3 text-right text-text-secondary">
                        {ownedNow ? summary!.available_today : '—'}
                      </td>
                    </>
                  )}
                  {tab !== 'equipment' && (
                    <td className="py-2 pr-3 text-text-secondary">
                      {item.unit_key ?? '—'}
                    </td>
                  )}
                  {/* Rendered as the API sent them. No currency arithmetic,
                      no re-rounding, no locale reformatting that could turn
                      "1200.00" into something a reader checks against an
                      invoice and finds different. */}
                  {canSeeRates && tab !== 'crew' && (
                    <td className="py-2 pr-3 text-right font-mono text-xs text-text-primary">
                      {rateOf(item, 'bill') ?? '—'}
                    </td>
                  )}
                  {canSeeRates && tab !== 'equipment' && (
                    <td className="py-2 pr-3 text-right font-mono text-xs text-text-secondary">
                      {rateOf(item, 'cost') ?? '—'}
                    </td>
                  )}
                  {canSeeRates && tab === 'crew' && (
                    <td className="py-2 pr-3 text-right font-mono text-xs text-text-primary">
                      {rateOf(item, 'bill') ?? '—'}
                    </td>
                  )}
                  {tab === 'crew' && can('parties.view') && (
                    <td data-testid="catalog-row-people" className="py-2 pr-3 text-right text-text-secondary">
                      <Link href={`/catalog/${item.id}?tab=people`} className={`hover:text-accent ${ROW_ABOVE}`}>
                        {item.people_count ?? 0}
                      </Link>
                    </td>
                  )}
                  {tab === 'equipment' && (
                    <td data-testid="catalog-row-status" className="py-2 pr-3 text-xs text-text-secondary">
                      {!item.is_active ? 'retired' : summary && !summary.is_active ? 'no longer owned' : 'active'}
                    </td>
                  )}
                </tr>
                )
              })}
            </tbody>
          </table>
          {tab === 'crew' && canEdit && (
            <p data-testid="catalog-crew-rates-help" className="mt-3 text-xs text-text-tertiary">
              A role&rsquo;s cost per day is the typical rate its people cost unless they have their own. Open a
              role and change it on its Rates tab.
            </p>
          )}

          <div className="mt-4 flex items-center justify-between text-xs text-text-secondary">
            <span data-testid="catalog-total">
              {page?.total} item{page?.total === 1 ? '' : 's'}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - limit))}
                className="rounded border border-border px-2 py-1 disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={offset + limit >= (page?.total ?? 0)}
                onClick={() => setOffset(offset + limit)}
                className="rounded border border-border px-2 py-1 disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        </>
      )}
      {tab === 'spaces' && (
        <p data-testid="catalog-spaces-later" className="mt-6 text-sm text-text-secondary">
          A planner for spaces comes later.
        </p>
      )}
      </>
      )}
    </div>
  )
}

