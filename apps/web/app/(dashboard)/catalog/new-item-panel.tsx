'use client'

import * as React from 'react'
import { api, ApiError } from '@/lib/api'
import { Input } from '@/components/ui/input'
import { useT } from '@/components/shared/i18n-provider'
import { kindLabel } from '@/lib/item-kinds'
import { usePermissions } from '@/hooks/use-permissions'
import type { ItemCategory, ItemKind, Unit } from '@/types'
import { ambiguousAmountText, amountForApi, amountIsAmbiguous } from './equipment/gear-chrome'
import { useItemNameLanguages } from '@/hooks/use-item-name-languages'
import { ItemNameFields, nameProblem } from './item-name-fields'

export const KIND_LABELS: Record<string, string> = {
  labor: 'Crew & labour',
  equipment_rental: 'Equipment rental',
  space_rental: 'Space rental',
  travel: 'Travel',
  per_diem: 'Per diem',
  storage: 'Storage',
  product: 'Product',
  software_license: 'Software licence',
  fee: 'Fee',
  other: 'Other',
}

export const KINDS = Object.keys(KIND_LABELS) as ItemKind[]

/**
 * A new item (CAT-1): the kind starts as the tab's. On equipment, "I own
 * this" (on by default) creates the ownership in the same call — quantity,
 * and the purchase price and date — shown only to whoever may write gear
 * (`devices.edit`), the price only with `budgets.view`. Off, the item is
 * rented in: priced and used in budgets, nothing owned.
 */
export function NewItemPanel({
  defaultKind = 'equipment_rental',
  categories,
  units,
  onClose,
  onCreated,
}: {
  defaultKind?: ItemKind
  categories: ItemCategory[]
  units: Unit[]
  onClose: () => void
  onCreated: () => Promise<void>
}) {
  const t = useT()
  const [nameEn, setNameEn] = React.useState('')
  const [nameDe, setNameDe] = React.useState('')
  const { germanRequired } = useItemNameLanguages()
  const [sku, setSku] = React.useState('')
  const { can } = usePermissions()
  const canOwn = can('devices.edit')
  const canSeePrice = can('budgets.view')
  const [kind, setKind] = React.useState<ItemKind>(defaultKind)
  const [owned, setOwned] = React.useState(true)
  const [quantity, setQuantity] = React.useState('1')
  const [purchasePrice, setPurchasePrice] = React.useState('')
  const [purchaseDate, setPurchaseDate] = React.useState('')
  const [categoryId, setCategoryId] = React.useState('')
  const [unitId, setUnitId] = React.useState('')
  const [billRate, setBillRate] = React.useState('')
  const [costRate, setCostRate] = React.useState('')
  const [error, setError] = React.useState<string | null>(null)
  const [saving, setSaving] = React.useState(false)

  const ownable = kind === 'equipment_rental' && canOwn
  const why = nameProblem({ nameEn, nameDe, germanRequired, t })
    ?? (ownable && owned && !/^\d+$/.test(quantity.trim())
      ? t('cnp.qtyWhole')
      : ownable && owned && canSeePrice && amountIsAmbiguous(purchasePrice)
        ? ambiguousAmountText(t)
        : null)

  const submit = async (event: React.FormEvent) => {
    event.preventDefault()
    if (why) return
    setSaving(true)
    const rates: { rate_type: 'bill' | 'cost'; period_unit: 'day'; amount: string }[] = []
    // Sent as the strings they were typed as. Parsing them here would be
    // this app deciding what "1.200,00" means, and the one place that
    // decision belongs is the server (rule 1, rule 2).
    if (billRate.trim()) {
      rates.push({ rate_type: 'bill', period_unit: 'day', amount: billRate.trim() })
    }
    if (costRate.trim()) {
      rates.push({ rate_type: 'cost', period_unit: 'day', amount: costRate.trim() })
    }
    const owning = ownable && owned
    try {
      await api.post('/catalog/items', {
        name_en: nameEn.trim(),
        name_de: nameDe.trim() || null,
        sku: sku.trim() || null,
        kind,
        category_id: categoryId || null,
        unit_id: unitId || null,
        rates: rates.length ? rates : null,
        ...(owning
          ? {
              owned: true,
              ownership: {
                quantity_owned: Number.parseInt(quantity.trim(), 10),
                purchase_price: canSeePrice ? amountForApi(purchasePrice) : null,
                purchase_date: purchaseDate || null,
              },
            }
          : {}),
      })
      await onCreated()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cnp.saveFailed'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <form
      onSubmit={submit}
      data-testid="catalog-new-item-form"
      className="mt-5 rounded-md border border-border bg-bg-secondary p-4"
    >
      <h2 className="text-sm font-semibold text-text-primary">{t('cnp.title')}</h2>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <ItemNameFields
          nameEn={nameEn}
          nameDe={nameDe}
          onNameEn={setNameEn}
          onNameDe={setNameDe}
          germanRequired={germanRequired}
          testIdPrefix="catalog-new-item-name"
        />
        <label className="text-xs text-text-secondary">
          {t('cnp.sku')} <span className="text-text-tertiary">{t('cnp.optional')}</span>
          <Input
            value={sku}
            onChange={(event) => setSku(event.target.value)}
            className="mt-1"
          />
        </label>
        <label className="text-xs text-text-secondary">
          {t('cnp.kind')}
          <select
            value={kind}
            onChange={(event) => setKind(event.target.value as ItemKind)}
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
          {t('cnp.category')}
          <select
            value={categoryId}
            onChange={(event) => setCategoryId(event.target.value)}
            className="mt-1 w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
          >
            <option value="">{t('cnp.none')}</option>
            {categories.map((category) => (
              <option key={category.id} value={category.id}>
                {category.path || category.name}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs text-text-secondary">
          {t('cnp.unit')}
          <select
            value={unitId}
            onChange={(event) => setUnitId(event.target.value)}
            className="mt-1 w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
          >
            <option value="">{t('cnp.none')}</option>
            {units.map((unit) => (
              <option key={unit.id} value={unit.id}>
                {unit.label}
              </option>
            ))}
          </select>
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label className="text-xs text-text-secondary">
            {t('cnp.rate')}
            <Input
              value={billRate}
              onChange={(event) => setBillRate(event.target.value)}
              placeholder="1200.00"
              className="mt-1"
            />
          </label>
          <label className="text-xs text-text-secondary">
            {t('cnp.cost')}
            <Input
              value={costRate}
              onChange={(event) => setCostRate(event.target.value)}
              placeholder="600.00"
              className="mt-1"
            />
          </label>
        </div>
      </div>

      {kind === 'equipment_rental' && canOwn && (
        <fieldset data-testid="catalog-new-item-ownership" className="mt-4 rounded-md border border-border p-3">
          <label className="flex items-center gap-2 text-sm text-text-primary">
            <input
              type="checkbox"
              data-testid="catalog-new-item-owned"
              checked={owned}
              onChange={(event) => setOwned(event.target.checked)}
            />
            {t('cnp.own')}
          </label>
          {owned ? (
            <div className="mt-3 grid gap-3 sm:grid-cols-3">
              <label className="text-xs text-text-secondary">
                {t('cnp.qty')}
                <Input
                  data-testid="catalog-new-item-quantity"
                  inputMode="numeric"
                  value={quantity}
                  onChange={(event) => setQuantity(event.target.value)}
                  className="mt-1"
                />
              </label>
              {canSeePrice && (
                <label className="text-xs text-text-secondary">
                  {t('cnp.price')}
                  <Input
                    data-testid="catalog-new-item-purchase-price"
                    inputMode="decimal"
                    value={purchasePrice}
                    onChange={(event) => setPurchasePrice(event.target.value)}
                    className="mt-1"
                  />
                </label>
              )}
              <label className="text-xs text-text-secondary">
                {t('cnp.date')}
                <Input
                  type="date"
                  data-testid="catalog-new-item-purchase-date"
                  value={purchaseDate}
                  onChange={(event) => setPurchaseDate(event.target.value)}
                  className="mt-1"
                />
              </label>
            </div>
          ) : (
            <p data-testid="catalog-new-item-renting-in" className="mt-2 text-xs text-text-tertiary">
              {t('cnp.rentingIn')}
            </p>
          )}
        </fieldset>
      )}

      {error && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {error}
        </p>
      )}

      <div className="mt-4 flex gap-2">
        <button
          type="submit"
          data-testid="catalog-new-item-save"
          disabled={saving || why !== null}
          className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
        >
          {saving ? t('cnp.saving') : t('cnp.save')}
        </button>
        <button
          type="button"
          onClick={onClose}
          className="rounded-md border border-border px-3 py-1.5 text-sm text-text-secondary"
        >
          {t('cnp.cancel')}
        </button>
      </div>
      {why && (
        // 17c: the button is disabled and the screen says what for.
        <p data-testid="catalog-new-item-why" className="mt-2 text-xs text-text-tertiary">
          {why}
        </p>
      )}
    </form>
  )
}
