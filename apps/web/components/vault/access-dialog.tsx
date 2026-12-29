'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { Lock, Unlock, X } from 'lucide-react'
import { ApiError } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'
import { Button } from '@/components/ui/button'
import type { MessageKey } from '@/lib/i18n/keys'
import { useVaultGet, vaultApi, type FolderDetail, type People } from './vault-api'

type Level = 'view' | 'edit'
interface Entry {
  key: string
  user_id: string | null
  role: string | null
  label: string
  level: Level
}

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  detail: FolderDetail
  onSaved: (next: FolderDetail) => void
}

/**
 * Who may open a folder. Open (the company's usual roles) or restricted to a
 * list of people and roles, each able to view or to edit. Owner and admin
 * always open everything; the dialog says so rather than listing them.
 */
export function AccessDialog({ open, onOpenChange, detail, onSaved }: Props) {
  const t = useT()
  const people = useVaultGet<People>(open ? '/vault/people' : null)
  const [restricted, setRestricted] = React.useState(detail.folder.restricted)
  const [entries, setEntries] = React.useState<Entry[]>([])
  const [error, setError] = React.useState<string | null>(null)
  const [saving, setSaving] = React.useState(false)
  const roleLabel = React.useCallback((role: string) => t(`vault.role.${role}` as MessageKey), [t])

  React.useEffect(() => {
    if (!open) return
    setRestricted(detail.folder.restricted)
    setError(null)
    setEntries(
      (detail.access ?? []).map((e) => ({
        key: e.id,
        user_id: e.user_id ?? null,
        role: e.role ?? null,
        label: e.user_name ?? (e.role ? roleLabel(e.role) : '?'),
        level: e.level,
      })),
    )
  }, [open, detail, roleLabel])

  const addable = (people.data?.people ?? []).filter((p) => !entries.some((e) => e.user_id === p.user_id))
  // Owner and admin open everything, so they are never put on a list.
  const addableRoles = (people.data?.roles ?? []).filter((r) => r !== 'owner' && r !== 'admin' && !entries.some((e) => e.role === r))

  function add(value: string) {
    if (!value) return
    const [kind, id] = value.split(':')
    if (kind === 'u') {
      const person = people.data?.people.find((p) => p.user_id === id)
      if (person) setEntries((all) => [...all, { key: value, user_id: person.user_id, role: null, label: person.name, level: 'view' }])
    } else {
      setEntries((all) => [...all, { key: value, user_id: null, role: id, label: roleLabel(id), level: 'view' }])
    }
  }

  async function save() {
    setSaving(true)
    setError(null)
    try {
      const next = await vaultApi.setAccess(detail.folder.id, {
        restricted,
        entries: restricted ? entries.map((e) => ({ user_id: e.user_id, role: e.role, level: e.level })) : [],
      })
      onSaved(next)
      onOpenChange(false)
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : t('vault.error.generic'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 max-h-[90vh] w-full max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-xl border border-border bg-bg-secondary p-6 shadow-xl">
          <div className="mb-4 flex items-start justify-between gap-3">
            <Dialog.Title className="text-lg font-semibold text-text-primary">{t('vault.access.title')}</Dialog.Title>
            <Dialog.Close className="rounded p-1 text-text-tertiary hover:bg-bg-hover" aria-label={t('vault.close')}>
              <X className="h-5 w-5" />
            </Dialog.Close>
          </div>
          <Dialog.Description className="mb-4 text-sm text-text-secondary">{t('vault.access.intro')}</Dialog.Description>

          <div className="mb-4 grid grid-cols-2 gap-2" role="radiogroup" aria-label={t('vault.access.title')}>
            <button
              type="button"
              role="radio"
              aria-checked={!restricted}
              onClick={() => setRestricted(false)}
              className={`flex items-center gap-2 rounded-lg border p-3 text-left text-sm ${!restricted ? 'border-accent bg-accent-muted' : 'border-border'}`}
            >
              <Unlock className="h-4 w-4 shrink-0" aria-hidden /> {t('vault.access.open')}
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={restricted}
              onClick={() => setRestricted(true)}
              className={`flex items-center gap-2 rounded-lg border p-3 text-left text-sm ${restricted ? 'border-accent bg-accent-muted' : 'border-border'}`}
            >
              <Lock className="h-4 w-4 shrink-0" aria-hidden /> {t('vault.access.restricted')}
            </button>
          </div>

          {!restricted ? (
            <p className="mb-4 text-sm text-text-secondary">{t('vault.access.openHint')}</p>
          ) : (
            <div className="mb-4 space-y-3">
              <p className="text-sm text-text-secondary">{t('vault.access.restrictedHint')}</p>
              <ul className="space-y-2">
                {entries.map((entry) => (
                  <li key={entry.key} className="flex items-center gap-2 rounded-lg border border-border p-2">
                    <span className="min-w-0 flex-1 truncate text-sm text-text-primary">
                      {entry.label}
                      {entry.role && <span className="ml-1 text-xs text-text-tertiary">({t('vault.access.roleTag')})</span>}
                    </span>
                    <select
                      aria-label={t('vault.access.levelFor', { name: entry.label })}
                      value={entry.level}
                      onChange={(e) => setEntries((all) => all.map((x) => (x.key === entry.key ? { ...x, level: e.target.value as Level } : x)))}
                      className="h-9 rounded-md border border-border bg-bg-primary px-2 text-sm"
                    >
                      <option value="view">{t('vault.access.view')}</option>
                      <option value="edit">{t('vault.access.edit')}</option>
                    </select>
                    <button
                      type="button"
                      onClick={() => setEntries((all) => all.filter((x) => x.key !== entry.key))}
                      aria-label={t('vault.access.remove', { name: entry.label })}
                      className="rounded p-2 text-text-tertiary hover:bg-bg-hover"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </li>
                ))}
                {entries.length === 0 && <li className="text-sm text-text-tertiary">{t('vault.access.nobody')}</li>}
              </ul>
              <label className="block text-sm text-text-secondary">
                {t('vault.access.add')}
                <select
                  value=""
                  onChange={(e) => add(e.target.value)}
                  disabled={people.isLoading}
                  className="mt-1 h-10 w-full rounded-md border border-border bg-bg-primary px-2 text-sm"
                >
                  <option value="">{people.isLoading ? t('vault.loading') : t('vault.access.choose')}</option>
                  {addableRoles.length > 0 && (
                    <optgroup label={t('vault.access.roles')}>
                      {addableRoles.map((r) => (
                        <option key={r} value={`r:${r}`}>
                          {roleLabel(r)}
                        </option>
                      ))}
                    </optgroup>
                  )}
                  {addable.length > 0 && (
                    <optgroup label={t('vault.access.people')}>
                      {addable.map((p) => (
                        <option key={p.user_id} value={`u:${p.user_id}`}>
                          {p.name}
                        </option>
                      ))}
                    </optgroup>
                  )}
                </select>
              </label>
              <p className="text-xs text-text-tertiary">{t('vault.access.always')}</p>
            </div>
          )}

          <p className="mb-4 text-sm font-medium text-text-primary">{t('vault.access.audience', { count: detail.audience })}</p>
          {error && (
            <p role="alert" className="mb-3 text-sm text-status-error">
              {error}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => onOpenChange(false)}>
              {t('vault.cancel')}
            </Button>
            <Button onClick={save} loading={saving}>
              {t('vault.save')}
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
