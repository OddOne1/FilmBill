'use client'

import * as React from 'react'
import { api, ApiError } from '@/lib/api'
import { Input } from '@/components/ui/input'
import { usePermissions } from '@/hooks/use-permissions'
import type { ItemCategory, ItemKind, Unit } from '@/types'
import { AMBIGUOUS_AMOUNT, amountForApi, amountIsAmbiguous } from './equipment/gear-chrome'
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
  const why = nameProblem({ nameEn, nameDe, germanRequired })
    ?? (ownable && owned && !/^\d+$/.test(quantity.trim())
      ? 'The quantity you own is a whole number — 0 is fine.'
      : ownable && owned && canSeePrice && amountIsAmbiguous(purchasePrice)
        ? AMBIGUOUS_AMOUNT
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
      setError(err instanceof ApiError ? err.detail : 'Could not save the item')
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
      <h2 className="text-sm font-semibold text-text-primary">New item</h2>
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
          SKU <span className="text-text-tertiary">(optional)</span>
          <Input
            value={sku}
            onChange={(event) => setSku(event.target.value)}
            className="mt-1"
          />
        </label>
        <label className="text-xs text-text-secondary">
          Kind
          <select
            value={kind}
            onChange={(event) => setKind(event.target.value as ItemKind)}
            className="mt-1 w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
          >
            {KINDS.map((value) => (
              <option key={value} value={value}>
                {KIND_LABELS[value]}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs text-text-secondary">
          Category
          <select
            value={categoryId}
            onChange={(event) => setCategoryId(event.target.value)}
            className="mt-1 w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
          >
            <option value="">None</option>
            {categories.map((category) => (
              <option key={category.id} value={category.id}>
                {category.path || category.name}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs text-text-secondary">
          Unit
          <select
            value={unitId}
            onChange={(event) => setUnitId(event.target.value)}
            className="mt-1 w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
          >
            <option value="">None</option>
            {units.map((unit) => (
              <option key={unit.id} value={unit.id}>
                {unit.label}
              </option>
            ))}
          </select>
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label className="text-xs text-text-secondary">
            Rate / day
            <Input
              value={billRate}
              onChange={(event) => setBillRate(event.target.value)}
              placeholder="1200.00"
              className="mt-1"
            />
          </label>
          <label className="text-xs text-text-secondary">
            Cost / day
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
            I own this
          </label>
          {owned ? (
            <div className="mt-3 grid gap-3 sm:grid-cols-3">
              <label className="text-xs text-text-secondary">
                Quantity owned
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
                  Purchase price (net, each)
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
                Purchased on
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
              Renting in: the item can be priced and used in budgets; nothing is recorded as owned.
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
          {saving ? 'Saving…' : 'Save item'}
        </button>
        <button
          type="button"
          onClick={onClose}
          className="rounded-md border border-border px-3 py-1.5 text-sm text-text-secondary"
        >
          Cancel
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
