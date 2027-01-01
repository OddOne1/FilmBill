'use client'

import * as React from 'react'
import { ApiError } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'
import { Button } from '@/components/ui/button'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { useVaultGet, vaultApi, type KindList, type VaultKind } from './vault-api'
import { kindName } from './vault-bits'

const FIELD = 'h-10 w-full rounded-md border border-border bg-bg-primary px-3 text-sm text-text-primary'

/** "60, 30, 7, 0" as the person types it, and the numbers it stands for. */
export function parseDays(text: string): number[] | null {
  const parts = text.split(/[\s,;]+/).filter(Boolean)
  const days = parts.map((p) => (/^\d{1,3}$/.test(p) ? Number(p) : NaN))
  return days.some((d) => Number.isNaN(d)) ? null : days
}

function KindCard({ kind, onChanged, defaultDays }: { kind: VaultKind; onChanged: () => void; defaultDays: number[] }) {
  const t = useT()
  const [days, setDays] = React.useState(kind.reminder_days.join(', '))
  const [name, setName] = React.useState(kind.name ?? '')
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [confirmDelete, setConfirmDelete] = React.useState(false)
  React.useEffect(() => {
    setDays(kind.reminder_days.join(', '))
    setName(kind.name ?? '')
  }, [kind])

  async function patch(body: Parameters<typeof vaultApi.updateKind>[1]) {
    setBusy(true)
    setError(null)
    try {
      await vaultApi.updateKind(kind.id, body)
      onChanged()
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : t('vault.error.generic'))
    } finally {
      setBusy(false)
    }
  }

  /** What the person is told before a kind goes: how many documents lose it, and what becomes of their reminders. */
  const deleteText = () => {
    // A built-in kind: the app files some things under it by itself; say what happens to those once it is gone.
    const builtIn = kind.is_system ? [t('vault.kinds.deleteBuiltInText')] : []
    if (kind.in_use === 0) return [t('vault.kinds.deleteNoneText'), ...builtIn].join(' ')
    const parts = [t('vault.kinds.deleteUsedText', { count: kind.in_use })]
    if ((kind.in_use_dated ?? 0) > 0) {
      parts.push(t('vault.kinds.deleteDatedText', { count: kind.in_use_dated ?? 0, days: defaultDays.join(', ') }))
      if (kind.notify_admins) parts.push(t('vault.kinds.deleteAdminsText'))
    }
    return [...parts, ...builtIn].join(' ')
  }

  async function remove() {
    setError(null)
    try {
      await vaultApi.deleteKind(kind.id, kind.in_use > 0)
      onChanged()
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : t('vault.error.generic'))
      onChanged() // the count may have moved since this screen was drawn
      throw e
    }
  }

  function saveDays() {
    const parsed = parseDays(days)
    if (parsed === null) {
      setError(t('vault.kinds.daysInvalid'))
      return
    }
    // The server tidies the list (no repeats, largest first); only ask when it differs from what is stored.
    if (parsed.join(',') !== kind.reminder_days.join(',')) void patch({ reminder_days: parsed })
  }

  return (
    <li className={`rounded-xl border border-border bg-bg-secondary p-4 ${kind.is_active ? '' : 'opacity-70'}`} data-testid="kind-card">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h3 className="text-base font-semibold text-text-primary">{kindName(t, kind)}</h3>
        {kind.is_system && <span className="rounded-full bg-bg-tertiary px-2 py-0.5 text-xs text-text-secondary">{t('vault.kinds.standard')}</span>}
        {!kind.is_active && <span className="rounded-full bg-bg-tertiary px-2 py-0.5 text-xs text-text-secondary">{t('vault.kinds.putAway')}</span>}
        <span className="text-xs text-text-tertiary">{t('vault.kinds.inUse', { count: kind.in_use })}</span>
      </div>
      <fieldset disabled={busy} className="space-y-3">
        {!kind.is_system && (
          <label className="block text-sm text-text-secondary">
            {t('vault.field.name')}
            <input
              className={`${FIELD} mt-1`}
              value={name}
              onChange={(e) => setName(e.target.value)}
              onBlur={() => name.trim() !== (kind.name ?? '') && name.trim() !== '' && void patch({ name })}
            />
          </label>
        )}
        <label className="flex min-h-[44px] items-center gap-3 text-sm text-text-primary">
          <input type="checkbox" className="h-5 w-5" checked={kind.has_expiry} onChange={(e) => void patch({ has_expiry: e.target.checked })} />
          {t('vault.kinds.hasExpiry')}
        </label>
        <label className="block text-sm text-text-secondary">
          {t('vault.kinds.reminderDays')}
          <input
            className={`${FIELD} mt-1`}
            inputMode="numeric"
            value={days}
            onChange={(e) => setDays(e.target.value)}
            onBlur={saveDays}
            onKeyDown={(e) => e.key === 'Enter' && saveDays()}
            aria-describedby={`days-${kind.id}`}
          />
          <span id={`days-${kind.id}`} className="mt-1 block text-xs text-text-tertiary">
            {t('vault.kinds.reminderDaysHint')}
          </span>
        </label>
        <label className="flex min-h-[44px] items-center gap-3 text-sm text-text-primary">
          <input type="checkbox" className="h-5 w-5" checked={kind.remind_after} onChange={(e) => void patch({ remind_after: e.target.checked })} />
          {t('vault.kinds.remindAfter')}
        </label>
        <label className="flex min-h-[44px] items-center gap-3 text-sm text-text-primary">
          <input type="checkbox" className="h-5 w-5" checked={kind.notify_admins} onChange={(e) => void patch({ notify_admins: e.target.checked })} />
          {t('vault.kinds.notifyAdmins')}
        </label>
        {!kind.is_system && (
          <Button variant="secondary" onClick={() => void patch({ is_active: !kind.is_active })}>
            {kind.is_active ? t('vault.kinds.putAwayButton') : t('vault.kinds.bringBack')}
          </Button>
        )}
        <Button variant="ghost" onClick={() => setConfirmDelete(true)} data-testid="kind-delete">
          {t('vault.kinds.deleteButton')}
        </Button>
      </fieldset>
      {error && (
        <p role="alert" className="mt-2 text-sm text-status-error">
          {error}
        </p>
      )}
      <ConfirmDialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title={t('vault.kinds.deleteTitle', { name: kindName(t, kind) })}
        description={deleteText()}
        confirmLabel={t('vault.kinds.deleteConfirm')}
        cancelLabel={t('vault.cancel')}
        variant="danger"
        onConfirm={remove}
      />
    </li>
  )
}

/** Settings → Documents: how each kind of document is watched, and kinds of the company's own. */
export function KindsSettings() {
  const t = useT()
  const list = useVaultGet<KindList>('/vault/kinds?all=true')
  const [name, setName] = React.useState('')
  const [error, setError] = React.useState<string | null>(null)
  const [saving, setSaving] = React.useState(false)

  async function create(e: React.FormEvent) {
    e.preventDefault()
    setSaving(true)
    setError(null)
    try {
      await vaultApi.createKind({ name: name.trim(), has_expiry: true, reminder_days: [60, 30, 14, 7], remind_after: true, notify_admins: false })
      setName('')
      await list.mutate()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('vault.error.generic'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="max-w-2xl space-y-6">
      <p className="text-sm text-text-secondary">{t('vault.kinds.intro')}</p>
      {list.error && (
        <p role="alert" className="text-sm text-status-error">
          {t('vault.error.load')}
        </p>
      )}
      {!list.data && !list.error && (
        <p role="status" className="text-sm text-text-secondary">
          {t('vault.loading')}
        </p>
      )}
      <ul className="space-y-3">
        {(list.data?.kinds ?? []).map((kind) => (
          <KindCard key={kind.id} kind={kind} onChanged={() => void list.mutate()} defaultDays={list.data?.default_reminder_days ?? []} />
        ))}
      </ul>
      <form onSubmit={create} className="rounded-xl border border-dashed border-border p-4">
        <h3 className="mb-2 text-base font-semibold text-text-primary">{t('vault.kinds.new')}</h3>
        <label className="block text-sm text-text-secondary">
          {t('vault.field.name')}
          <input className={`${FIELD} mt-1`} value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        {name.trim() === '' && <p className="mt-2 text-xs text-text-tertiary">{t('vault.kinds.newNeedsName')}</p>}
        {error && (
          <p role="alert" className="mt-2 text-sm text-status-error">
            {error}
          </p>
        )}
        <Button type="submit" className="mt-3" loading={saving} disabled={name.trim() === ''}>
          {t('vault.create')}
        </Button>
      </form>
    </div>
  )
}
