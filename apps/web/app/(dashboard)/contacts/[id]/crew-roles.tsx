'use client'

import * as React from 'react'
import Link from 'next/link'
import { api, ApiError } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { usePermissions } from '@/hooks/use-permissions'
import type { CrewRole, Item, ItemPage, PartyCrewRoles } from '@/types'
import { useT, type TranslateFn } from '@/components/shared/i18n-provider'

/**
 * Roles & rates on a crew person's page (R1).
 *
 * A role is one of the catalog's labor items; the typical day rate is that
 * item's cost rate and is edited in the catalog ("Edit typical rates"), not
 * here. The person may have an own rate per role. Every number on this
 * section is the API's — `effective_day_rate`, `rate_source` and
 * `difference_to_typical` are never worked out on the page — and there are
 * none at all for somebody without `budgets.view` (`rates_visible: false`).
 *
 * A tag that matches a labor item is OFFERED as a role ("Use 'Gaffer' as a
 * role"), one click per tag; nothing is converted by itself.
 */
/** The API's page size for `/catalog/items` (`le=200`). */
const LABOR_PAGE = 200
/** A stop against a runaway loop; no company has this many roles. */
const LABOR_MAX = 2000

export function CrewRolesSection({
  partyId,
  partyName,
  canEdit,
  onChanged,
}: {
  partyId: string
  partyName: string
  canEdit: boolean
  /** The party's tags may change (a tag became a role). */
  onChanged: () => void
}) {
  const t = useT()
  const { active } = usePermissions()
  const currency = active?.default_currency ?? 'EUR'
  const [data, setData] = React.useState<PartyCrewRoles | null>(null)
  const [items, setItems] = React.useState<Item[]>([])
  const [error, setError] = React.useState<string | null>(null)
  const [search, setSearch] = React.useState('')
  const [itemId, setItemId] = React.useState('')
  const [ownRate, setOwnRate] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [itemsError, setItemsError] = React.useState<string | null>(null)

  const load = React.useCallback(async () => {
    try {
      setData(await api.get<PartyCrewRoles>(`/parties/${partyId}/crew-roles`))
      setError(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('ct.cr.loadFailed'))
    }
  }, [partyId, t])

  React.useEffect(() => {
    void load()
  }, [load])

  React.useEffect(() => {
    if (!canEdit) return
    // The API serves at most `LABOR_PAGE` items a call (`limit` above that is
    // a 422, which once left this list silently empty), so page until done.
    let cancelled = false
    void (async () => {
      const all: Item[] = []
      try {
        for (let offset = 0; offset < LABOR_MAX; offset += LABOR_PAGE) {
          const page = await api.get<ItemPage>(
            `/catalog/items?kind=labor&limit=${LABOR_PAGE}&offset=${offset}`,
          )
          all.push(...page.items)
          if (page.items.length < LABOR_PAGE || all.length >= page.total) break
        }
        if (!cancelled) setItems(all)
      } catch (err) {
        if (cancelled) return
        setItems([])
        // 17c: say so, instead of claiming the catalog is empty.
        setItemsError(err instanceof ApiError ? err.detail : t('ct.cr.itemsFailed'))
      }
    })()
    return () => {
      cancelled = true
    }
  }, [canEdit, t])

  const act = async (call: () => Promise<PartyCrewRoles>, failure: string, tagsChanged = false) => {
    setBusy(true)
    setError(null)
    try {
      setData(await call())
      if (tagsChanged) onChanged()
      return true
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : failure)
      return false
    } finally {
      setBusy(false)
    }
  }

  if (data === null) {
    return error ? (
      <p role="alert" className="mt-6 text-sm text-status-error">
        {error}
      </p>
    ) : null
  }

  const held = new Set(data.roles.map((role) => role.item_id))
  const needle = search.trim().toLowerCase()
  const choices = items.filter(
    (item) => item.is_active && !held.has(item.id) && (!needle || (item.display_name.toLowerCase().includes(needle) || (item.name_de ?? '').toLowerCase().includes(needle))),
  )
  const visible = data.rates_visible

  const add = async () => {
    if (!itemId) return
    const ok = await act(
      () =>
        api.post<PartyCrewRoles>(`/parties/${partyId}/crew-roles`, {
          item_id: itemId,
          ...(visible && ownRate.trim() ? { own_day_rate: ownRate.trim().replace(',', '.') } : {}),
        }),
      t('ct.cr.addFailed'),
    )
    if (ok) {
      setItemId('')
      setOwnRate('')
      setSearch('')
    }
  }

  return (
    <section data-testid="crew-roles" aria-label={t('ct.cr.title')} className="mt-8 border-t border-border pt-5">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-sm font-medium text-text-primary">{t('ct.cr.title')}</h2>
        <Link href="/catalog/crew" data-testid="crew-roles-typical-link" className="text-xs text-accent hover:underline">
          {t('ct.cr.editRates')}
        </Link>
      </div>
      <p className="mt-1 text-xs text-text-tertiary">
        {t('ct.cr.help')}
        {visible ? t('ct.cr.helpOwn') : ''}
      </p>
      {!visible && (
        <p data-testid="crew-roles-no-rates" className="mt-2 text-xs text-text-secondary">
          {t('ct.cr.hidden')}
        </p>
      )}
      {!canEdit && (
        <p className="mt-2 text-xs text-text-secondary">
          {t('ct.cr.readOnly')}
        </p>
      )}

      {data.roles.length === 0 ? (
        <p data-testid="crew-roles-empty" className="mt-3 text-sm text-text-secondary">
          {t('ct.cr.empty', { name: partyName })}
        </p>
      ) : (
        <ul className="mt-3 divide-y divide-border/60">
          {data.roles.map((role) => (
            <RoleRow
              key={role.id}
              role={role}
              visible={visible}
              currency={currency}
              canEdit={canEdit}
              busy={busy}
              onRate={(value) =>
                act(
                  () =>
                    api.patch<PartyCrewRoles>(`/parties/${partyId}/crew-roles/${role.id}`, {
                      own_day_rate: value === '' ? null : value.replace(',', '.'),
                    }),
                  t('ct.cr.rateFailed'),
                )
              }
              onRemove={() =>
                act(
                  () => api.post<PartyCrewRoles>(`/parties/${partyId}/crew-roles/${role.id}/remove`, {}),
                  t('ct.cr.removeFailed'),
                )
              }
            />
          ))}
        </ul>
      )}

      {canEdit && data.tag_suggestions.length > 0 && (
        <div data-testid="crew-roles-tag-suggestions" className="mt-3 flex flex-wrap gap-2">
          {data.tag_suggestions.map((entry) => (
            <button
              key={entry.tag}
              type="button"
              disabled={busy}
              onClick={() =>
                void act(
                  () => api.post<PartyCrewRoles>(`/parties/${partyId}/crew-roles/from-tag`, { tag: entry.tag }),
                  t('ct.cr.tagFailed'),
                  true,
                )
              }
              className="rounded-md border border-border px-2 py-1 text-xs text-text-primary hover:bg-bg-secondary"
            >
              {t('ct.cr.useTag', { tag: entry.tag })}
            </button>
          ))}
        </div>
      )}

      {canEdit && (
        <div className="mt-4 flex flex-wrap items-end gap-2">
          <label className="text-xs text-text-secondary">
            {t('ct.cr.find')}
            <input
              data-testid="crew-roles-search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder={t('ct.cr.findHint')}
              className="mt-1 block h-8 w-60 max-w-full rounded-md border border-border bg-bg-secondary px-2 text-sm text-text-primary"
            />
          </label>
          <label className="text-xs text-text-secondary">
            {t('ct.cr.role')}
            <select
              data-testid="crew-roles-item"
              value={itemId}
              onChange={(event) => setItemId(event.target.value)}
              className="mt-1 block h-8 w-48 rounded-md border border-border bg-bg-secondary px-2 text-sm text-text-primary"
            >
              <option value="">{t('ct.cr.chooseItem')}</option>
              {choices.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.display_name}
                </option>
              ))}
            </select>
          </label>
          {visible && (
            <label className="text-xs text-text-secondary">
              {t('ct.cr.ownRate')}
              <input
                data-testid="crew-roles-own-rate"
                inputMode="decimal"
                value={ownRate}
                onChange={(event) => setOwnRate(event.target.value)}
                className="mt-1 block h-8 w-28 rounded-md border border-border bg-bg-secondary px-2 text-sm text-text-primary"
              />
            </label>
          )}
          <button
            type="button"
            data-testid="crew-roles-add"
            disabled={busy || !itemId}
            onClick={() => void add()}
            className="h-8 rounded-md bg-accent px-3 text-sm font-medium text-white disabled:opacity-50"
          >
            {t('ct.cr.add')}
          </button>
          {!itemId && (
            // 17c: why the button is dead.
            <span className="text-xs text-text-tertiary">
              {itemsError
                ? itemsError
                : items.length === 0
                ? t('ct.cr.noItems')
                : t('ct.cr.choose')}
            </span>
          )}
        </div>
      )}

      {error && (
        <p role="alert" className="mt-3 text-sm text-status-error">
          {error}
        </p>
      )}
    </section>
  )
}

/** "own, +50.00 above typical" — the words for the API's numbers. */
export function rateSourceText(role: CrewRole, currency: string, t: TranslateFn): string {
  if (role.rate_source === 'own') {
    const diff = role.difference_to_typical
    if (diff === null || diff === undefined) return t('ct.cr.srcNoTypical')
    if (diff.startsWith('-')) return t('ct.cr.srcBelow', { amount: formatMoney(diff.slice(1), currency) })
    if (/^0+(\.0+)?$/.test(diff)) return t('ct.cr.srcSame')
    return t('ct.cr.srcAbove', { amount: formatMoney(diff, currency) })
  }
  if (role.rate_source === 'typical') return t('ct.cr.srcTypical')
  if (role.rate_source === 'none') return t('ct.cr.srcNone')
  return ''
}

function RoleRow({
  role,
  visible,
  currency,
  canEdit,
  busy,
  onRate,
  onRemove,
}: {
  role: CrewRole
  visible: boolean
  currency: string
  canEdit: boolean
  busy: boolean
  onRate: (value: string) => Promise<boolean>
  onRemove: () => void
}) {
  const t = useT()
  const [draft, setDraft] = React.useState(role.own_day_rate ?? '')
  React.useEffect(() => setDraft(role.own_day_rate ?? ''), [role.own_day_rate])
  const dirty = draft.trim() !== (role.own_day_rate ?? '')

  return (
    <li data-testid="crew-role" className="flex flex-wrap items-center gap-3 py-2 text-sm">
      <span className="min-w-[8rem] font-medium text-text-primary">{role.name}</span>
      {visible && (
        <>
          <span data-testid="crew-role-effective" className="text-text-primary">
            {role.effective_day_rate ? t('ct.cr.perDay', { amount: formatMoney(role.effective_day_rate, currency) }) : '—'}
          </span>
          <span data-testid="crew-role-source" className="text-xs text-text-secondary">
            {rateSourceText(role, currency, t)}
          </span>
          {canEdit && (
            <span className="flex items-center gap-1">
              <input
                aria-label={t('ct.cr.ownAria', { name: role.name })}
                data-testid="crew-role-own-rate"
                inputMode="decimal"
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                placeholder={t('ct.cr.ownPlaceholder')}
                className="h-7 w-24 rounded-md border border-border bg-bg-secondary px-2 text-sm"
              />
              <span data-testid="crew-role-typical" className="text-xs text-text-tertiary">
                {t('ct.cr.typical', { amount: role.typical_day_rate ? formatMoney(role.typical_day_rate, currency) : t('ct.cr.none') })}
              </span>
              {dirty && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void onRate(draft.trim())}
                  className="rounded border border-border px-2 py-0.5 text-xs"
                >
                  {t('common.save')}
                </button>
              )}
            </span>
          )}
        </>
      )}
      {canEdit && (
        <button
          type="button"
          disabled={busy}
          onClick={onRemove}
          className="ml-auto text-xs text-text-tertiary hover:text-status-error"
        >
          {t('ct.un.remove')}
        </button>
      )}
    </li>
  )
}
