'use client'

import * as React from 'react'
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
  const href = `/catalog/${tab}`
  const tabKinds = (CATALOG_TABS.find((entry) => entry.href === href)?.kinds ?? []) as ItemKind[]

  const [search, setSearch] = React.useState('')
  // Other items: one kind of the tab's, or all of them. `?kind=fee` opens
  // the tab filtered (an old `/catalog?kind=…` link lands here).
  const [kind, setKind] = React.useState('')
  React.useEffect(() => {
    const wanted = new URLSearchParams(window.location.search).get('kind')
    if (wanted && tabKinds.includes(wanted as ItemKind)) setKind(wanted)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const [categoryId, setCategoryId] = React.useState('')
  const [includeInactive, setIncludeInactive] = React.useState(false)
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
      if (includeInactive) params.set('include_inactive', 'true')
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
    [search, kind, categoryId, includeInactive, offset, tab],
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
        <label className="flex items-center gap-2 whitespace-nowrap text-xs text-text-secondary">
          <input
            type="checkbox"
            checked={includeInactive}
            onChange={(event) => {
              setOffset(0)
              setIncludeInactive(event.target.checked)
            }}
          />
          Show retired
        </label>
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
                <th className="py-2 pr-3 font-medium">SKU</th>
                <th className="py-2 pr-3 font-medium">Name</th>
                <th className="py-2 pr-3 font-medium">Kind</th>
                <th className="py-2 pr-3 font-medium">Category</th>
                <th className="py-2 pr-3 font-medium">Unit</th>
                <th className="py-2 pr-3 text-right font-medium">Rate / day</th>
                <th className="py-2 pr-3 text-right font-medium">Cost / day</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((item) => (
                <tr
                  key={item.id}
                  data-testid="catalog-row"
                  className="border-b border-border/60"
                >
                  <td className="py-2 pr-3 font-mono text-xs text-text-secondary">
                    {item.sku ?? '—'}
                  </td>
                  <td className="py-2 pr-3">
                    <Link
                      href={`/catalog/${item.id}`}
                      className="font-medium text-text-primary hover:text-accent"
                    >
                      {item.name_de}
                    </Link>
                    {item.name_en && item.name_en !== item.name_de && (
                      <span className="ml-2 text-xs text-text-tertiary">
                        {item.name_en}
                      </span>
                    )}
                    {!item.is_active && (
                      <span className="ml-2 rounded bg-bg-secondary px-1.5 py-0.5 text-xs text-text-tertiary">
                        retired
                      </span>
                    )}
                  </td>
                  <td className="py-2 pr-3 text-text-secondary">
                    {KIND_LABELS[item.kind] ?? item.kind}
                  </td>
                  <td className="py-2 pr-3 text-text-secondary">
                    {item.category_path ?? '—'}
                  </td>
                  <td className="py-2 pr-3 text-text-secondary">
                    {item.unit_key ?? '—'}
                  </td>
                  {/* Rendered as the API sent them. No currency arithmetic,
                      no re-rounding, no locale reformatting that could turn
                      "1200.00" into something a reader checks against an
                      invoice and finds different. */}
                  <td className="py-2 pr-3 text-right font-mono text-xs text-text-primary">
                    {rateOf(item, 'bill') ?? '—'}
                  </td>
                  <td className="py-2 pr-3 text-right font-mono text-xs text-text-secondary">
                    {rateOf(item, 'cost') ?? '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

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
    </div>
  )
}

