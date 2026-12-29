'use client'

import * as React from 'react'
import { useUrlParam } from '@/lib/use-url-state'
import Link from 'next/link'
import { useParams } from 'next/navigation'
import { ArrowLeft, Loader2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { Input } from '@/components/ui/input'
import type {
  Item,
  ItemCategory,
  ItemKind,
  ItemRate,
  PeriodUnit,
  RateType,
  RentalFactorGroup,
  TaxClass,
  Unit,
} from '@/types'
import {
  CatalogNoAccess,
  CatalogReadOnlyNotice,
  CatalogTabs,
  tabForKind,
  useCatalogAccess,
} from '../catalog-chrome'
import { usePermissions } from '@/hooks/use-permissions'
import { DeviceThumb } from '../equipment/gear-chrome'
import { OwnedGear, type OwnedGearTab } from './gear/owned-gear'
import { PeopleTab } from './people-tab'
import { RoleBookingsTab } from './role-bookings-tab'
import { useItemNameLanguages } from '@/hooks/use-item-name-languages'
import { ItemPicture } from '../item-picture'
import { ItemNameFields, nameProblem } from '../item-name-fields'
import { useT } from '@/components/shared/i18n-provider'
import { kindLabel, ITEM_KINDS } from '@/lib/item-kinds'
import type { MessageKey } from '@/lib/i18n/keys'

/**
 * One catalog item: what it is, and what it costs — and, for equipment, what
 * the company owns of it (CAT-1). Tabs by kind: every item has Details and
 * Rates; equipment adds Ownership, and when owned Units, Dependencies,
 * Alternatives and Bookings — the old gear page's tabs, moved.
 *
 * The rate table is a `PUT` of the whole set, because that is what the
 * endpoint is — `PUT /catalog/items/{id}/rates` replaces the lot and writes
 * one `catalog.item.rates_changed` audit event with the before and after on
 * it. Patching one row at a time would produce an audit trail of four
 * events for one correction and no record of what the set looked like.
 *
 * Amounts are typed as text and sent as text. This screen never parses a
 * money string (rule 1) — "1.200,00" and "1200.00" are a server decision.
 */

const KINDS = ITEM_KINDS as ItemKind[]
const RATE_TYPES: RateType[] = ['bill', 'cost']
const PERIOD_UNITS: PeriodUnit[] = [
  'hour',
  'day',
  'week',
  'month',
  'piece',
  'flat',
]

interface RateDraft {
  rate_type: RateType
  period_unit: PeriodUnit
  amount: string
}

type ItemTab = 'details' | 'rates' | 'people' | OwnedGearTab

const GEAR_TABS: { key: OwnedGearTab; label: string }[] = [
  { key: 'ownership', label: 'Ownership' },
  { key: 'units', label: 'Units' },
  { key: 'dependencies', label: 'Dependencies' },
  { key: 'alternatives', label: 'Alternatives' },
  { key: 'bookings', label: 'Bookings' },
]

export default function ItemDetailPage() {
  const t = useT()
  const params = useParams<{ id: string }>()
  const itemId = params?.id
  const { loaded, canEdit, refused } = useCatalogAccess()
  const { can, active } = usePermissions()
  // UI-3 part 5: the tab is held in the address (`?tab=bookings`); a tab
  // this item does not have falls back to Details where it is drawn.
  const [tab, setTab] = useUrlParam<ItemTab>('tab', 'details')

  const [item, setItem] = React.useState<Item | null>(null)
  const [categories, setCategories] = React.useState<ItemCategory[]>([])
  const [units, setUnits] = React.useState<Unit[]>([])
  const [groups, setGroups] = React.useState<RentalFactorGroup[]>([])
  const [taxClasses, setTaxClasses] = React.useState<string[]>([])
  const [error, setError] = React.useState<string | null>(null)
  const [saved, setSaved] = React.useState<string | null>(null)
  const [loading, setLoading] = React.useState(true)

  const load = React.useCallback(async () => {
    if (!itemId) return
    try {
      setItem(await api.get<Item>(`/catalog/items/${itemId}`))
      setError(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cit.loadFailed'))
    } finally {
      setLoading(false)
    }
  }, [itemId, t])

  React.useEffect(() => {
    if (!loaded) return
    void load()
  }, [loaded, load])

  React.useEffect(() => {
    if (!loaded) return
    void (async () => {
      const results = await Promise.allSettled([
        api.get<ItemCategory[]>('/catalog/categories'),
        api.get<Unit[]>('/catalog/units'),
        api.get<RentalFactorGroup[]>('/catalog/rental-factor-groups'),
        api.get<TaxClass[]>('/company/tax/classes'),
      ])
      if (results[0].status === 'fulfilled') setCategories(results[0].value)
      if (results[1].status === 'fulfilled') setUnits(results[1].value)
      if (results[2].status === 'fulfilled') setGroups(results[2].value)
      if (results[3].status === 'fulfilled') {
        // Only the active ones: `_resolve_item_references` refuses a
        // `default_tax_class` whose class is switched off, and offering it
        // in the picker would be offering a 409.
        setTaxClasses(
          results[3].value
            .filter((entry) => entry.is_active)
            .map((entry) => entry.key),
        )
      }
    })()
  }, [loaded])

  if (refused) return <CatalogNoAccess title={t('cit.item')} />

  if (loading) {
    return (
      <div className="flex items-center gap-2 p-4 md:p-8 text-sm text-text-secondary">
        <Loader2 className="h-4 w-4 animate-spin" /> {t('cit.loading')}
      </div>
    )
  }

  if (!item) {
    return (
      <div className="p-4 md:p-8">
        <Link
          href="/catalog"
          className="inline-flex items-center gap-1 text-sm text-text-secondary hover:text-accent"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> {t('cit.back')}
        </Link>
        <p role="alert" className="mt-4 text-sm text-danger">
          {error ?? t('cit.notFound')}
        </p>
      </div>
    )
  }

  const announce = (message: string) => {
    setSaved(message)
    setError(null)
    setTimeout(() => setSaved(null), 2500)
  }

  const home = tabForKind(item.kind)
  const ownership = item.ownership ?? null
  const isEquipment = item.kind === 'equipment_rental'
  const tabs: { key: ItemTab; label: string }[] = [
    { key: 'details', label: t('cit.tab.details') },
    { key: 'rates', label: t('cit.tab.rates') },
    ...(isEquipment && item.ownership_visible
      ? GEAR_TABS.map((entry) => ({ ...entry, label: t(`cit.tab.${entry.key}` as MessageKey) })).filter(
          (entry) =>
            entry.key === 'ownership' ||
            (ownership !== null && (entry.key !== 'bookings' || can('projects.view'))),
        )
      : []),
    // A crew role: who has it. Only with the crew permission (D111) — the
    // API answers 404 without it, so the tab is not there to be dead.
    ...(item.kind === 'labor' && can('parties.view')
      ? [{ key: 'people' as ItemTab, label: item.people_count != null ? t('cit.tab.peopleN', { count: item.people_count }) : t('cit.tab.people') }]
      : []),
    // Crew & Roles rework: who holding the role is booked when (and who is
    // free). Needs the projects too, like the equipment's Bookings tab.
    ...(item.kind === 'labor' && can('parties.view') && can('projects.view')
      ? [{ key: 'bookings' as ItemTab, label: t('cit.tab.bookings') }]
      : []),
  ]
  const shown = tabs.some((entry) => entry.key === tab) ? tab : 'details'

  return (
    <div className="max-w-5xl p-4 md:p-8">
      <Link
        href={home.href}
        data-testid="item-back"
        className="inline-flex items-center gap-1 text-sm text-text-secondary hover:text-accent"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> {t(home.key)}
      </Link>

      {/* UI-2: the Catalog's own tabs come first, so they read as the
          catalog's and not as this item's; then the item, then its tabs. */}
      <CatalogTabs current={home.href} />

      <div data-testid="item-header" className="mt-5 flex items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <DeviceThumb url={item.thumbnail_url} name={item.display_name} size={48} />
          <div>
            <h1 data-testid="item-name" className="text-lg font-semibold text-text-primary">
              {item.display_name}
            </h1>
            <p className="mt-1 text-sm text-text-secondary">
              {kindLabel(item.kind, t)}
              {item.sku ? ` · ${item.sku}` : ''}
              {item.category_path ? ` · ${item.category_path}` : ''}
              {item.is_active ? '' : t('cit.retiredTag')}
              {isEquipment && item.ownership_visible
                ? ownership?.is_active
                  ? t('cit.ownedTag', { count: ownership.quantity_owned })
                  : t('cit.rentingTag')
                : ''}
            </p>
          </div>
        </div>
        {canEdit && (
          <button
            type="button"
            data-testid="item-toggle-active"
            onClick={async () => {
              const action = item.is_active ? 'deactivate' : 'reactivate'
              try {
                setItem(
                  await api.post<Item>(`/catalog/items/${item.id}/${action}`),
                )
                announce(
                  item.is_active ? t('cit.retiredMsg') : t('cit.reactivatedMsg'),
                )
              } catch (err) {
                setError(
                  err instanceof ApiError ? err.detail : t('cit.changeFailed'),
                )
              }
            }}
            className="rounded-md border border-border px-3 py-1.5 text-sm text-text-secondary"
          >
            {item.is_active ? t('cit.retire') : t('cit.reactivate')}
          </button>
        )}
      </div>

      {loaded && !canEdit && <CatalogReadOnlyNotice />}

      {error && (
        <p role="alert" className="mt-4 text-sm text-danger">
          {error}
        </p>
      )}
      {saved && (
        <p role="status" className="mt-4 text-sm text-success">
          {saved}
        </p>
      )}

      <nav aria-label={t('cit.nav')} role="tablist" className="mt-5 flex flex-wrap gap-1 border-b border-border">
        {tabs.map((entry) => (
          <button
            key={entry.key}
            type="button"
            role="tab"
            data-testid={`item-tab-${entry.key}`}
            aria-selected={shown === entry.key}
            onClick={() => setTab(entry.key)}
            className={
              shown === entry.key
                ? 'border-b-2 border-accent px-3 py-2 text-sm font-medium text-text-primary'
                : 'border-b-2 border-transparent px-3 py-2 text-sm text-text-secondary hover:text-text-primary'
            }
          >
            {entry.label}
          </button>
        ))}
      </nav>

      {shown === 'people' && <PeopleTab itemId={item.id} currency={active?.default_currency ?? 'EUR'} />}

      {shown === 'bookings' && item.kind === 'labor' && (
        <RoleBookingsTab itemId={item.id} roleName={item.name_en || item.name_de || ''} />
      )}

      {shown !== 'details' && shown !== 'rates' && shown !== 'people' && item.kind !== 'labor' && (
        ownership ? (
          <OwnedGear
            deviceId={ownership.device_id}
            itemId={item.id}
            tab={shown}
            onItem={(next) => setItem(next)}
          />
        ) : (
          <NotOwned item={item} canOwn={can('devices.edit')} onOwned={(next) => {
            setItem(next)
            announce(t('cit.nowOwn'))
          }} onError={setError} />
        )
      )}

      {shown === 'details' && (
      <div className="mt-6 flex flex-col gap-6 sm:flex-row sm:items-start">
        {/* UI-2: the picture is the item's, any kind, owned or not. */}
        <ItemPicture
          item={item}
          canEdit={canEdit}
          onChanged={(next, message) => {
            setItem(next)
            announce(message)
          }}
        />
        <div className="min-w-0 flex-1">
          <ItemFields
            item={item}
            canEdit={canEdit}
            categories={categories}
            units={units}
            groups={groups}
            taxClasses={taxClasses}
            onSaved={(next) => {
              setItem(next)
              announce(t('cit.saved'))
            }}
            onError={setError}
          />
        </div>
      </div>
      )}

      {shown === 'rates' && (
      <RateTable
        item={item}
        canEdit={canEdit}
        onSaved={(rates) => {
          setItem({ ...item, rates })
          announce(t('cit.ratesSaved'))
        }}
        onError={setError}
      />
      )}
    </div>
  )
}

/** The Ownership tab of an equipment item nobody owns: renting in. "I own
 *  this" makes it owned (quantity 0 to start; set it on the tab after). */
function NotOwned({
  item,
  canOwn,
  onOwned,
  onError,
}: {
  item: Item
  canOwn: boolean
  onOwned: (next: Item) => void
  onError: (message: string) => void
}) {
  const t = useT()
  const [quantity, setQuantity] = React.useState('1')
  const [busy, setBusy] = React.useState(false)
  const valid = /^\d+$/.test(quantity.trim())
  return (
    <section data-testid="item-not-owned" className="mt-5 rounded-md border border-border p-4 text-sm">
      <p className="text-text-primary">{t('cit.no.title')}</p>
      <p className="mt-1 text-text-secondary">{t('cit.no.body')}</p>
      {canOwn ? (
        <div className="mt-3 flex flex-wrap items-end gap-2">
          <label className="text-xs text-text-secondary">
            {t('cit.no.qty')}
            <Input
              data-testid="item-own-quantity"
              inputMode="numeric"
              value={quantity}
              onChange={(event) => setQuantity(event.target.value)}
              className="mt-1 w-24"
            />
          </label>
          <button
            type="button"
            data-testid="item-own"
            disabled={busy || !valid}
            onClick={async () => {
              setBusy(true)
              try {
                onOwned(
                  await api.post<Item>(`/catalog/items/${item.id}/ownership`, {
                    quantity_owned: Number.parseInt(quantity.trim(), 10),
                  }),
                )
              } catch (err) {
                onError(err instanceof ApiError ? err.detail : t('cit.no.retry'))
              } finally {
                setBusy(false)
              }
            }}
            className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
          >
            {t('cit.no.own')}
          </button>
          {!valid && (
            <span data-testid="item-own-why" className="text-xs text-text-tertiary">
              {t('cit.no.whole')}
            </span>
          )}
        </div>
      ) : (
        <p data-testid="item-own-not-allowed" className="mt-3 text-xs text-text-tertiary">
          {t('cit.no.notAllowed')}
        </p>
      )}
    </section>
  )
}

function ItemFields({
  item,
  canEdit,
  categories,
  units,
  groups,
  taxClasses,
  onSaved,
  onError,
}: {
  item: Item
  canEdit: boolean
  categories: ItemCategory[]
  units: Unit[]
  groups: RentalFactorGroup[]
  taxClasses: string[]
  onSaved: (item: Item) => void
  onError: (message: string) => void
}) {
  const t = useT()
  const [draft, setDraft] = React.useState({
    sku: item.sku ?? '',
    name_en: item.name_en,
    name_de: item.name_de ?? '',
    kind: item.kind as ItemKind,
    category_id: item.category_id ?? '',
    unit_id: item.unit_id ?? '',
    rental_factor_group_id: item.rental_factor_group_id ?? '',
    default_tax_class: item.default_tax_class ?? '',
    revenue_account: item.revenue_account ?? '',
    expense_account: item.expense_account ?? '',
    rebilled_cost: item.rebilled_cost,
    description_customer: item.description_customer ?? '',
    notes: item.notes ?? '',
  })
  const [saving, setSaving] = React.useState(false)
  const { germanRequired } = useItemNameLanguages()
  // The server's rule: an item saved before German was switched on stays
  // valid without a German name; one that has a German name keeps it.
  const why = nameProblem({
    nameEn: draft.name_en,
    nameDe: draft.name_de,
    germanRequired: germanRequired && !!(item.name_de ?? '').trim(),
    t,
  })

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    setSaving(true)
    try {
      onSaved(
        await api.patch<Item>(`/catalog/items/${item.id}`, {
          sku: draft.sku.trim() || null,
          name_en: draft.name_en.trim(),
          name_de: draft.name_de.trim() || null,
          kind: draft.kind,
          category_id: draft.category_id || null,
          unit_id: draft.unit_id || null,
          rental_factor_group_id: draft.rental_factor_group_id || null,
          default_tax_class: draft.default_tax_class || null,
          revenue_account: draft.revenue_account.trim() || null,
          expense_account: draft.expense_account.trim() || null,
          rebilled_cost: draft.rebilled_cost,
          description_customer: draft.description_customer.trim() || null,
          notes: draft.notes.trim() || null,
        }),
      )
    } catch (err) {
      onError(err instanceof ApiError ? err.detail : t('cit.f.saveFailed'))
    } finally {
      setSaving(false)
    }
  }

  const set = <K extends keyof typeof draft>(
    key: K,
    value: (typeof draft)[K],
  ) => setDraft((current) => ({ ...current, [key]: value }))

  return (
    <form onSubmit={submit} data-testid="item-fields" className="mt-6">
      <h2 className="text-sm font-semibold text-text-primary">{t('cit.f.title')}</h2>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <ItemNameFields
          nameEn={draft.name_en}
          nameDe={draft.name_de}
          onNameEn={(value) => set('name_en', value)}
          onNameDe={(value) => set('name_de', value)}
          germanRequired={germanRequired && !!(item.name_de ?? '').trim()}
          disabled={!canEdit}
        />
        <label className="text-xs text-text-secondary">
          {t('cit.f.sku')}
          <Input
            value={draft.sku}
            disabled={!canEdit}
            onChange={(event) => set('sku', event.target.value)}
            className="mt-1"
          />
        </label>
        <label className="text-xs text-text-secondary">
          {t('cit.f.kind')}
          <select
            value={draft.kind}
            disabled={!canEdit}
            onChange={(event) => set('kind', event.target.value as ItemKind)}
            className="mt-1 w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
          >
            {KINDS.map((value) => (
              <option key={value} value={value}>
                {kindLabel(value, t)}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs text-text-secondary">
          {t('cit.f.category')}
          <select
            value={draft.category_id}
            disabled={!canEdit}
            onChange={(event) => set('category_id', event.target.value)}
            className="mt-1 w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
          >
            <option value="">{t('cit.f.none')}</option>
            {categories.map((category) => (
              <option key={category.id} value={category.id}>
                {category.path || category.name}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs text-text-secondary">
          {t('cit.f.unit')}
          <select
            value={draft.unit_id}
            disabled={!canEdit}
            onChange={(event) => set('unit_id', event.target.value)}
            className="mt-1 w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
          >
            <option value="">{t('cit.f.none')}</option>
            {units.map((unit) => (
              <option key={unit.id} value={unit.id}>
                {unit.label}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs text-text-secondary">
          {t('cit.f.factor')}
          <select
            value={draft.rental_factor_group_id}
            disabled={!canEdit}
            onChange={(event) =>
              set('rental_factor_group_id', event.target.value)
            }
            className="mt-1 w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
          >
            <option value="">{t('cit.f.factorNone')}</option>
            {groups.map((group) => (
              <option key={group.id} value={group.id}>
                {group.name}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs text-text-secondary">
          {t('cit.f.tax')}
          <select
            value={draft.default_tax_class}
            disabled={!canEdit}
            onChange={(event) => set('default_tax_class', event.target.value)}
            className="mt-1 w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
          >
            <option value="">{t('cit.f.taxNone')}</option>
            {taxClasses.map((key) => (
              <option key={key} value={key}>
                {key}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs text-text-secondary">
          {t('cit.f.revenue')}
          <Input
            value={draft.revenue_account}
            disabled={!canEdit}
            onChange={(event) => set('revenue_account', event.target.value)}
            className="mt-1"
          />
        </label>
        <label className="text-xs text-text-secondary">
          {t('cit.f.expense')}
          <Input
            value={draft.expense_account}
            disabled={!canEdit}
            onChange={(event) => set('expense_account', event.target.value)}
            className="mt-1"
          />
        </label>
      </div>

      {draft.kind === 'travel' && (
        <label className="mt-3 flex items-center gap-2 text-xs text-text-secondary">
          <input
            type="checkbox"
            checked={draft.rebilled_cost}
            disabled={!canEdit}
            onChange={(event) => set('rebilled_cost', event.target.checked)}
          />
          {t('cit.f.rebilled')}
        </label>
      )}

      <label className="mt-3 block text-xs text-text-secondary">
        {t('cit.f.docText')}
        <textarea
          value={draft.description_customer}
          disabled={!canEdit}
          rows={2}
          onChange={(event) => set('description_customer', event.target.value)}
          className="mt-1 w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
        />
      </label>
      <label className="mt-3 block text-xs text-text-secondary">
        {t('cit.f.notes')}
        <textarea
          value={draft.notes}
          disabled={!canEdit}
          rows={2}
          onChange={(event) => set('notes', event.target.value)}
          className="mt-1 w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
        />
      </label>

      {canEdit && (
        <button
          type="submit"
          data-testid="item-save"
          disabled={saving || why !== null}
          className="mt-4 rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
        >
          {saving ? t('cit.f.saving') : t('cit.f.save')}
        </button>
      )}
      {canEdit && why && (
        // 17c again: never a dead button with nothing said.
        <p data-testid="item-save-why" className="mt-2 text-xs text-text-tertiary">
          {why}
        </p>
      )}
    </form>
  )
}

function RateTable({
  item,
  canEdit,
  onSaved,
  onError,
}: {
  item: Item
  canEdit: boolean
  onSaved: (rates: ItemRate[]) => void
  onError: (message: string) => void
}) {
  const t = useT()
  const [rows, setRows] = React.useState<RateDraft[]>(
    (item.rates ?? []).map((rate) => ({
      rate_type: rate.rate_type as RateType,
      period_unit: rate.period_unit as PeriodUnit,
      amount: rate.amount,
    })),
  )
  const [saving, setSaving] = React.useState(false)

  const save = async () => {
    setSaving(true)
    try {
      // Sent whole: this is a replacement, and the server audits it as one.
      onSaved(
        await api.put<ItemRate[]>(
          `/catalog/items/${item.id}/rates`,
          rows.map((row) => ({
            rate_type: row.rate_type,
            period_unit: row.period_unit,
            amount: row.amount.trim(),
          })),
        ),
      )
    } catch (err) {
      onError(err instanceof ApiError ? err.detail : t('cit.r.saveFailed'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <section data-testid="item-rates" className="mt-8">
      <h2 className="text-sm font-semibold text-text-primary">{t('cit.r.title')}</h2>
      <p className="mt-1 text-xs text-text-secondary">{t('cit.r.intro')}</p>

      {rows.length === 0 ? (
        <p className="mt-3 text-sm text-text-secondary">
          {t('cit.r.none')}
        </p>
      ) : (
        <table className="mt-3 w-full border-collapse text-sm">
          <thead>
            <tr className="border-b border-border text-left text-xs uppercase tracking-wide text-text-tertiary">
              <th className="py-2 pr-3 font-medium">{t('cit.r.type')}</th>
              <th className="py-2 pr-3 font-medium">{t('cit.r.per')}</th>
              <th className="py-2 pr-3 font-medium">{t('cit.r.amount')}</th>
              <th className="py-2 pr-3 font-medium">{t('cit.r.currency')}</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index} data-testid="rate-row" className="border-b border-border/60">
                <td className="py-2 pr-3">
                  <select
                    aria-label={t('cit.r.typeAria')}
                    value={row.rate_type}
                    disabled={!canEdit}
                    onChange={(event) =>
                      setRows(
                        rows.map((current, i) =>
                          i === index
                            ? {
                                ...current,
                                rate_type: event.target.value as RateType,
                              }
                            : current,
                        ),
                      )
                    }
                    className="rounded-md border border-border bg-bg-primary px-2 py-1 text-sm text-text-primary"
                  >
                    {RATE_TYPES.map((value) => (
                      <option key={value} value={value}>
                        {value === 'bill' ? t('cit.r.bill') : t('cit.r.cost')}
                      </option>
                    ))}
                  </select>
                </td>
                <td className="py-2 pr-3">
                  <select
                    aria-label={t('cit.r.periodAria')}
                    value={row.period_unit}
                    disabled={!canEdit}
                    onChange={(event) =>
                      setRows(
                        rows.map((current, i) =>
                          i === index
                            ? {
                                ...current,
                                period_unit: event.target.value as PeriodUnit,
                              }
                            : current,
                        ),
                      )
                    }
                    className="rounded-md border border-border bg-bg-primary px-2 py-1 text-sm text-text-primary"
                  >
                    {PERIOD_UNITS.map((value) => (
                      <option key={value} value={value}>
                        {t(`ql.unit.${value}` as MessageKey)}
                      </option>
                    ))}
                  </select>
                </td>
                <td className="py-2 pr-3">
                  <Input
                    aria-label={t('cit.r.amount')}
                    data-money
                    value={row.amount}
                    disabled={!canEdit}
                    onChange={(event) =>
                      setRows(
                        rows.map((current, i) =>
                          i === index
                            ? { ...current, amount: event.target.value }
                            : current,
                        ),
                      )
                    }
                    className="w-28 font-mono"
                  />
                </td>
                <td className="py-2 pr-3 text-xs text-text-tertiary">
                  {item.rates?.[index]?.currency ?? ''}
                </td>
                <td className="py-2 text-right">
                  {canEdit && (
                    <button
                      type="button"
                      aria-label={t('cit.r.removeAria')}
                      onClick={() =>
                        setRows(rows.filter((_, i) => i !== index))
                      }
                      className="text-xs text-text-secondary hover:text-danger"
                    >
                      {t('cit.r.remove')}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {canEdit && (
        <div className="mt-3 flex gap-2">
          <button
            type="button"
            data-testid="rate-add"
            onClick={() =>
              setRows([
                ...rows,
                { rate_type: 'bill', period_unit: 'day', amount: '' },
              ])
            }
            className="rounded-md border border-border px-3 py-1.5 text-sm text-text-secondary"
          >
            {t('cit.r.add')}
          </button>
          <button
            type="button"
            data-testid="rates-save"
            disabled={saving}
            onClick={() => void save()}
            className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
          >
            {saving ? t('cit.r.saving') : t('cit.r.save')}
          </button>
        </div>
      )}
    </section>
  )
}
