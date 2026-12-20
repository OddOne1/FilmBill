'use client'

import { TeamChip } from '@/components/shared/team-chip'
import * as React from 'react'
import Link from 'next/link'
import { ChevronLeft, ChevronRight, Columns3 } from 'lucide-react'
import {
  DndContext,
  KeyboardSensor,
  PointerSensor,
  closestCenter,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core'
import {
  SortableContext,
  arrayMove,
  horizontalListSortingStrategy,
  sortableKeyboardCoordinates,
  useSortable,
} from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'
import { useAuthStore } from '@/stores/auth-store'
import { api } from '@/lib/api'
import type { User } from '@/types'
import { countryLabel } from '@/lib/countries'
import type { Party } from '@/types'
import { ROW, ROW_LINK } from '@/components/shared/row-link'
import { useT, useIntlLocale, type TranslateFn } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'

/**
 * The Contacts list as a table that uses the whole window (P1b-4 part 4).
 *
 * **Columns drop as the window narrows, in a fixed order**: tags and city
 * first, then phone, then email (and the number, country and the internal
 * columns with them). Name, type and the role chips never drop. The drop is
 * CSS breakpoints on each column (`DROP`), so it needs no measuring.
 *
 * **Role chips have a fixed height, never wrap and never balloon.** At most
 * `MAX_CHIPS` show; the rest become "+N", with every role in its tooltip.
 *
 * **Internal columns** — VAT check state, payment terms, tax status, last
 * check date — exist only for somebody holding `parties.edit` [Guessing,
 * SCOPE]. The API withholds those values from a list served to anybody else,
 * so this is not the only thing keeping them off the screen.
 */

export type ColumnKey =
  | 'number'
  | 'name'
  | 'type'
  | 'roles'
  | 'country'
  | 'city'
  | 'email'
  | 'phone'
  | 'tags'
  | 'created_at'
  | 'vat'
  | 'payment'
  | 'tax_status'
  | 'last_check'

export interface Column {
  key: ColumnKey
  label: string
  /** Always shown, and not in the picker. */
  fixed?: boolean
  /** Only for `parties.edit`. */
  restricted?: boolean
}

export const COLUMNS: Column[] = [
  { key: 'number', label: 'Number' },
  { key: 'name', label: 'Name', fixed: true },
  { key: 'type', label: 'Type', fixed: true },
  { key: 'roles', label: 'Roles', fixed: true },
  { key: 'country', label: 'Country' },
  { key: 'city', label: 'City' },
  { key: 'email', label: 'Email' },
  { key: 'phone', label: 'Phone' },
  { key: 'tags', label: 'Tags' },
  { key: 'created_at', label: 'Date added' },
  { key: 'vat', label: 'VAT status', restricted: true },
  { key: 'payment', label: 'Payment terms', restricted: true },
  { key: 'tax_status', label: 'Tax status', restricted: true },
  { key: 'last_check', label: 'Last check', restricted: true },
]

/** The breakpoint below which a column is dropped. Tags and city go first
 *  (below 2xl), then phone (below xl), then email (below lg). */
export const DROP: Record<ColumnKey, string> = {
  name: '',
  type: '',
  roles: '',
  number: 'hidden md:table-cell',
  country: 'hidden lg:table-cell',
  email: 'hidden lg:table-cell',
  phone: 'hidden xl:table-cell',
  city: 'hidden 2xl:table-cell',
  tags: 'hidden 2xl:table-cell',
  created_at: 'hidden xl:table-cell',
  vat: 'hidden md:table-cell',
  payment: 'hidden xl:table-cell',
  tax_status: 'hidden xl:table-cell',
  last_check: 'hidden 2xl:table-cell',
}

export const MAX_CHIPS = 2

/** On a phone the list is cards (`phone-cards`, see globals.css), and a card
 *  has room for the name, the type and roles, and a way to reach the person.
 *  Everything else the column picker offers stays on the desktop table. The
 *  attributes are read by CSS only. */
const PHONE: Record<ColumnKey, 'primary' | 'wide' | 'label' | 'hide'> = {
  name: 'primary',
  roles: 'wide',
  type: 'label',
  email: 'label',
  phone: 'label',
  city: 'hide',
  country: 'hide',
  number: 'hide',
  tags: 'hide',
  created_at: 'hide',
  vat: 'hide',
  payment: 'hide',
  tax_status: 'hide',
  last_check: 'hide',
}

function phoneCell(key: ColumnKey, label: string): Record<string, string> {
  switch (PHONE[key]) {
    case 'primary':
      return { 'data-primary': '' }
    case 'wide':
      return { 'data-wide': '' }
    case 'label':
      return { 'data-label': label }
    default:
      return { 'data-phone-hide': '' }
  }
}

const STORAGE_KEY = 'filmbill.contacts.hidden-columns'
const ORDER_STORAGE_KEY = 'filmbill.contacts.column-order'
/** Where the choice lives inside the signed-in user's `preferences`. */
export const COLUMNS_PREFERENCE_KEY = 'contacts.columns'

/** A person's choice: the order of every column, and the ones they hid. */
export interface ColumnPrefs {
  order: ColumnKey[]
  hidden: ColumnKey[]
}

const KNOWN_KEYS = new Set<string>(COLUMNS.map((column) => column.key))

function cleanKeys(value: unknown): ColumnKey[] {
  if (!Array.isArray(value)) return []
  const seen = new Set<string>()
  const out: ColumnKey[] = []
  for (const key of value) {
    if (typeof key === 'string' && KNOWN_KEYS.has(key) && !seen.has(key)) {
      seen.add(key)
      out.push(key as ColumnKey)
    }
  }
  return out
}

/** What the browser remembered. A cache and the fallback for somebody who is
 *  not signed in: storage that is full, disabled or private-mode-blocked must
 *  never break the list, so every access is wrapped. */
export function loadColumnPrefs(): ColumnPrefs {
  try {
    const hidden = window.localStorage.getItem(STORAGE_KEY)
    const order = window.localStorage.getItem(ORDER_STORAGE_KEY)
    return {
      hidden: cleanKeys(hidden ? JSON.parse(hidden) : []),
      order: cleanKeys(order ? JSON.parse(order) : []),
    }
  } catch {
    return { hidden: [], order: [] }
  }
}

/** Kept for callers that only want the hidden list. */
export function loadHiddenColumns(): ColumnKey[] {
  return loadColumnPrefs().hidden
}

function saveColumnPrefs(prefs: ColumnPrefs) {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs.hidden))
    window.localStorage.setItem(ORDER_STORAGE_KEY, JSON.stringify(prefs.order))
  } catch {
    // Not remembered here; the choice still applies until the page is left.
  }
}

/** The stored choice on the user's profile, if there is one. */
function profilePrefs(user: User | null): ColumnPrefs | null {
  const raw = user?.preferences?.[COLUMNS_PREFERENCE_KEY] as
    | { order?: unknown; hidden?: unknown }
    | undefined
  if (!raw || typeof raw !== 'object') return null
  return { order: cleanKeys(raw.order), hidden: cleanKeys(raw.hidden) }
}

/** The columns in the person's order: what they ordered first, then any
 *  column they have not placed yet (a new one) in its default place after
 *  the last one before it. A column they may not see is dropped. */
export function orderColumns(allowed: Column[], order: ColumnKey[]): Column[] {
  const byKey = new Map(allowed.map((column) => [column.key, column]))
  const placed = order.filter((key) => byKey.has(key))
  const result: ColumnKey[] = [...placed]
  allowed.forEach((column, index) => {
    if (result.includes(column.key)) return
    // Insert after the nearest default predecessor already in the result.
    let at = 0
    for (let back = index - 1; back >= 0; back -= 1) {
      const found = result.indexOf(allowed[back].key)
      if (found >= 0) {
        at = found + 1
        break
      }
    }
    result.splice(at, 0, column.key)
  })
  return result.map((key) => byKey.get(key) as Column)
}

/**
 * The column choice, per user: order and hidden columns live on the signed-in
 * user's `preferences` (so they follow the person to another browser) and are
 * mirrored in this browser's storage (so they also hold when signed out, and
 * show instantly). The profile wins where both exist.
 */
export function useContactColumns(canEdit: boolean) {
  const user = useAuthStore((state) => state.user)
  const setUser = useAuthStore((state) => state.setUser)
  const [local, setLocal] = React.useState<ColumnPrefs>({ order: [], hidden: [] })
  // Read after mount: `localStorage` does not exist during the server render.
  React.useEffect(() => setLocal(loadColumnPrefs()), [])

  const stored = profilePrefs(user) ?? local
  const allowed = availableColumns(canEdit)
  const ordered = orderColumns(allowed, stored.order)
  const visible = ordered.filter((column) => column.fixed || !stored.hidden.includes(column.key))

  const change = React.useCallback(
    (next: ColumnPrefs) => {
      setLocal(next)
      saveColumnPrefs(next)
      const current = useAuthStore.getState().user
      if (!current) return
      setUser({
        ...current,
        preferences: { ...(current.preferences ?? {}), [COLUMNS_PREFERENCE_KEY]: next },
      })
      void api
        .patch<User>('/auth/me/preferences', { [COLUMNS_PREFERENCE_KEY]: next })
        .catch(() => {
          // Still applies in this browser; it just did not reach the profile.
        })
    },
    [setUser],
  )

  /** A header was dragged: `shown` is the new order of the visible columns.
   *  Hidden ones keep their own slots, so unhiding one puts it back where it was. */
  const reorderVisible = React.useCallback(
    (shown: ColumnKey[]) => {
      const shownSet = new Set(shown)
      const queue = [...shown]
      const full = ordered.map((column) => (shownSet.has(column.key) ? (queue.shift() as ColumnKey) : column.key))
      change({ order: full, hidden: stored.hidden })
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [ordered.map((column) => column.key).join(','), stored.hidden, change],
  )

  return {
    reorderVisible,
    /** Every column this viewer may see, in their order (for the picker). */
    ordered,
    /** The ones on the table, in their order. */
    visible,
    hidden: stored.hidden,
    order: ordered.map((column) => column.key),
    change,
  }
}

const TONES = {
  neutral: 'border-border text-text-tertiary',
  success: 'border-status-success/40 text-status-success',
  warning: 'border-status-warning/40 text-status-warning',
  error: 'border-status-error/40 text-status-error',
}

/** Fixed height, one line, never shrinks into a taller shape. */
export const CHIP_CLASS =
  'inline-flex h-5 shrink-0 items-center whitespace-nowrap rounded-full border px-2 text-[11px] leading-none'

export function Chip({
  children,
  tone = 'neutral',
  testId,
  title,
}: {
  children: React.ReactNode
  tone?: keyof typeof TONES
  testId?: string
  title?: string
}) {
  return (
    <span data-testid={testId} title={title} className={`${CHIP_CLASS} ${TONES[tone]}`}>
      {children}
    </span>
  )
}

function roleNames(party: Party, t: TranslateFn): string[] {
  return [
    party.is_customer && t('ct.role.customer'),
    party.is_supplier && t('ct.role.supplier'),
    party.is_partner && t('ct.role.partner'),
    party.is_crew && t('ct.role.crew'),
  ].filter(Boolean) as string[]
}

/** The role chips: at most `MAX_CHIPS`, then "+N" with the full list. */
export function RoleChips({ party }: { party: Party }) {
  const t = useT()
  const roles = roleNames(party, t)
  const shown = roles.slice(0, MAX_CHIPS)
  const rest = roles.length - shown.length
  return (
    <span
      data-testid={`party-roles-${party.id}`}
      className="flex flex-nowrap items-center gap-1 overflow-hidden"
    >
      {shown.map((role) => (
        <Chip key={role}>{role}</Chip>
      ))}
      {rest > 0 && (
        <Chip testId={`party-roles-more-${party.id}`} title={roles.join(', ')}>
          +{rest}
        </Chip>
      )}
    </span>
  )
}

const TYPES = ['organisation', 'department', 'person']

const CHECK_TONES: Record<string, keyof typeof TONES> = {
  valid: 'success',
  invalid: 'error',
  unavailable: 'warning',
  not_configured: 'neutral',
  not_checkable: 'neutral',
}

const TAX_STATUSES = ['business', 'private']

function cell(party: Party, key: ColumnKey, t: TranslateFn, intl: string): React.ReactNode {
  switch (key) {
    case 'number':
      return <span className="font-mono text-xs text-text-tertiary">{party.party_number ?? '—'}</span>
    case 'name':
      return (
        <div className="min-w-0">
          <div className="flex min-w-0 items-center gap-2">
            <Link
              href={`/contacts/${party.id}`}
              data-testid={`party-row-${party.id}`}
              className={`truncate text-sm font-medium text-text-primary hover:underline ${ROW_LINK}`}
            >
              {party.name}
            </Link>
            {party.is_team_member && <TeamChip />}
            {party.trading_name && (
              <span className="truncate text-xs text-text-tertiary">({party.trading_name})</span>
            )}
            {!party.is_active && (
              <Chip tone="warning" testId={`party-chip-archived-${party.id}`}>
                {t('ct.archived')}
              </Chip>
            )}
            {/* A reason somebody should look — a registry's answer changed,
                or a name was never split. Shown on every tab, not only the
                worklist. */}
            {(party.needs_attention_reasons ?? []).length > 0 && (
              <Chip tone="warning" testId={`party-chip-attention-${party.id}`}>
                {party.name_not_split && (party.needs_attention_reasons ?? []).length === 1
                  ? t('ct.nameNotSplit')
                  : t('ct.needsAttention')}
              </Chip>
            )}
          </div>
          {party.name_addition && (
            <div
              data-testid={`party-name-addition-${party.id}`}
              className="truncate text-xs text-text-tertiary"
            >
              {party.name_addition}
            </div>
          )}
        </div>
      )
    case 'type':
      return <span className="whitespace-nowrap text-xs text-text-tertiary">{TYPES.includes(party.type) ? t(`ct.type.${party.type}` as MessageKey) : party.type}</span>
    case 'roles':
      return <RoleChips party={party} />
    case 'country':
      return <span className="whitespace-nowrap text-xs">{party.country ? countryLabel(party.country) : '—'}</span>
    case 'city':
      return <span className="text-xs">{party.city ?? '—'}</span>
    case 'email':
      return <span className="block max-w-[16rem] truncate text-xs">{party.primary_email ?? '—'}</span>
    case 'phone':
      return <span className="whitespace-nowrap text-xs">{party.primary_phone ?? '—'}</span>
    case 'tags':
      return (
        <span className="block max-w-[12rem] truncate text-xs text-text-tertiary" title={(party.tags ?? []).join(', ')}>
          {(party.tags ?? []).join(', ') || '—'}
        </span>
      )
    case 'created_at':
      return (
        <span className="whitespace-nowrap text-xs">
          {party.created_at ? new Date(party.created_at).toLocaleDateString(intl) : '—'}
        </span>
      )
    case 'vat': {
      if (party.vat_verified) {
        return (
          <Chip tone="success" testId={`party-chip-verified-${party.id}`}>
            {t('ct.vatChecked')}
          </Chip>
        )
      }
      const status = party.latest_vat_check?.status
      if (!status) return <span className="text-xs text-text-tertiary">—</span>
      const label = status in CHECK_TONES ? t(`ct.check.${status}` as MessageKey) : status
      return <Chip tone={CHECK_TONES[status] ?? 'neutral'}>{label}</Chip>
    }
    case 'payment':
      return (
        <span className="whitespace-nowrap text-xs">
          {party.payment_terms_days != null ? t('ct.days', { count: party.payment_terms_days }) : '—'}
        </span>
      )
    case 'tax_status':
      return <span className="text-xs">{TAX_STATUSES.includes(party.buyer_type ?? '') ? t(`ct.taxStatus.${party.buyer_type}` as MessageKey) : '—'}</span>
    case 'last_check':
      return (
        <span className="whitespace-nowrap text-xs">
          {party.last_check_at ? new Date(party.last_check_at).toLocaleDateString(intl) : '—'}
        </span>
      )
  }
}

/** The columns a viewer may see at all, before their own choice. */
export function availableColumns(canEdit: boolean): Column[] {
  return COLUMNS.filter((column) => canEdit || !column.restricted)
}

export function ColumnPicker({
  columns,
  hidden,
  onChange,
}: {
  /** Every column the viewer may see, in their order. */
  columns: Column[]
  hidden: ColumnKey[]
  onChange: (next: ColumnPrefs) => void
}) {
  const t = useT()
  const [open, setOpen] = React.useState(false)
  const order = columns.map((column) => column.key)
  const move = (key: ColumnKey, by: -1 | 1) => {
    const from = order.indexOf(key)
    const to = from + by
    if (from < 0 || to < 0 || to >= order.length) return
    onChange({ order: arrayMove(order, from, to), hidden })
  }
  return (
    <div className="relative max-md:hidden">
      <button
        type="button"
        data-testid="contacts-columns"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
        className="inline-flex items-center gap-1 rounded-md border border-border px-2.5 py-1.5 text-xs text-text-secondary hover:bg-bg-hover"
      >
        <Columns3 className="h-3.5 w-3.5" /> {t('ct.columns')}
      </button>
      {open && (
        <div
          role="dialog"
          aria-label={t('ct.columns')}
          data-testid="contacts-columns-panel"
          className="absolute right-0 z-20 mt-1 w-64 rounded-md border border-border bg-bg-primary p-2 shadow-lg"
        >
          <p className="px-1 pb-1 text-[11px] text-text-tertiary">{t('ct.columnsHint')}</p>
          {columns.map((column, index) => {
            const label = t(`ct.col.${column.key}` as MessageKey)
            return (
              <div
                key={column.key}
                data-testid={`contacts-column-row-${column.key}`}
                className="flex items-center gap-1 rounded px-1 py-0.5 text-sm text-text-secondary hover:bg-bg-hover"
              >
                {column.fixed ? (
                  // Cannot be hidden; the row still says so (17c).
                  <span className="flex-1 truncate pl-5" title={t('ct.columnFixed')}>
                    {label}
                  </span>
                ) : (
                  <label className="flex flex-1 items-center gap-2 truncate">
                    <input
                      type="checkbox"
                      data-testid={`contacts-column-${column.key}`}
                      checked={!hidden.includes(column.key)}
                      onChange={(event) =>
                        onChange({
                          order,
                          hidden: event.target.checked
                            ? hidden.filter((key) => key !== column.key)
                            : [...hidden, column.key],
                        })
                      }
                    />
                    {label}
                  </label>
                )}
                <button
                  type="button"
                  data-testid={`contacts-column-left-${column.key}`}
                  aria-label={t('ct.columnLeft', { name: label })}
                  title={t('ct.columnLeft', { name: label })}
                  disabled={index === 0}
                  onClick={() => move(column.key, -1)}
                  className="rounded p-0.5 hover:bg-bg-secondary disabled:opacity-30"
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  data-testid={`contacts-column-right-${column.key}`}
                  aria-label={t('ct.columnRight', { name: label })}
                  title={t('ct.columnRight', { name: label })}
                  disabled={index === columns.length - 1}
                  onClick={() => move(column.key, 1)}
                  className="rounded p-0.5 hover:bg-bg-secondary disabled:opacity-30"
                >
                  <ChevronRight className="h-3.5 w-3.5" />
                </button>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}

/** A header cell that can be dragged left or right. Drag only on the header
 *  text; the rest of the row is untouched. */
function SortableTh({ column }: { column: Column }) {
  const t = useT()
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({
    id: column.key,
  })
  return (
    <th
      ref={setNodeRef}
      scope="col"
      data-testid={`contacts-th-${column.key}`}
      style={{ transform: CSS.Translate.toString(transform), transition }}
      className={`whitespace-nowrap px-3 py-2 font-medium ${DROP[column.key]} ${
        isDragging ? 'relative z-10 bg-bg-hover' : ''
      }`}
    >
      <span
        {...attributes}
        {...listeners}
        title={t('ct.columnDrag')}
        className="cursor-grab select-none active:cursor-grabbing"
      >
        {t(`ct.col.${column.key}` as MessageKey)}
      </span>
    </th>
  )
}

export function ContactsTable({
  parties,
  columns,
  onReorder,
}: {
  parties: Party[]
  columns: Column[]
  /** Called with the new order of the SHOWN columns when one is dragged. */
  onReorder?: (order: ColumnKey[]) => void
}) {
  const t = useT()
  const intl = useIntlLocale()
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  )
  const keys = columns.map((column) => column.key)
  const onDragEnd = (event: DragEndEvent) => {
    const { active, over } = event
    if (!over || active.id === over.id) return
    const from = keys.indexOf(active.id as ColumnKey)
    const to = keys.indexOf(over.id as ColumnKey)
    if (from < 0 || to < 0) return
    onReorder?.(arrayMove(keys, from, to))
  }
  return (
    <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
    <div className="overflow-x-auto rounded-md border border-border">
      <table data-testid="contacts-table" className="phone-cards w-full table-auto text-left text-sm">
        <thead className="bg-bg-secondary text-xs text-text-tertiary">
          <SortableContext items={keys} strategy={horizontalListSortingStrategy}>
            <tr>
              {columns.map((column) => (
                <SortableTh key={column.key} column={column} />
              ))}
            </tr>
          </SortableContext>
        </thead>
        <tbody>
          {parties.map((party) => (
            <tr
              key={party.id}
              data-testid={`contacts-tr-${party.id}`}
              className={`border-t border-border align-middle ${ROW}`}
            >
              {columns.map((column) => (
                <td
                  key={column.key}
                  data-testid={`contacts-td-${column.key}-${party.id}`}
                  {...phoneCell(column.key, t(`ct.col.${column.key}` as MessageKey))}
                  className={`px-3 py-2 ${column.key === 'name' ? 'max-w-[28rem]' : ''} ${DROP[column.key]}`}
                >
                  {cell(party, column.key, t, intl)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    </DndContext>
  )
}
