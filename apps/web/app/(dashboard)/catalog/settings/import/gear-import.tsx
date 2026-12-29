'use client'

import * as React from 'react'
import { api, ApiError } from '@/lib/api'
import { CodeText } from '@/components/shared/code-text'
import { useT } from '@/components/shared/i18n-provider'
import { maskAmount } from '@/lib/money'
import type { MessageKey } from '@/lib/i18n/keys'
import type { DeviceImportPreview, DeviceImportResult, DeviceImportRow } from '@/types'

/**
 * Import what you own from a CSV file: preview, tick, apply (CAT-1: the
 * gear import, under Catalog → Settings → Import / Export).
 *
 * The verdict per line is the API's. **"name" is the equipment item's
 * name**: a line naming an item in the catalog that you do not own yet
 * records that you own it (its rates stay as they are); a new name creates
 * the item and what you own of it. A line naming an item you already own is
 * held back; when you no longer own it the line can be ticked to add a new
 * item beside it, and otherwise it cannot — the sentence says to rename the
 * line in the file. An import never changes what is already on file.
 */

const ACTIONS = ['create', 'attach', 'duplicate', 'error', 'created', 'attached', 'skipped']

function actionClass(action: string): string {
  if (action === 'error') return 'text-danger'
  if (action === 'create' || action === 'created' || action === 'attach' || action === 'attached') return 'text-success'
  if (action === 'duplicate') return 'text-warning'
  return 'text-text-secondary'
}

export function GearImport({ onApplied }: { onApplied: () => void }) {
  const t = useT()
  const [file, setFile] = React.useState<File | null>(null)
  const [preview, setPreview] = React.useState<DeviceImportPreview | null>(null)
  const [applied, setApplied] = React.useState<DeviceImportResult | null>(null)
  const [ticked, setTicked] = React.useState<Set<number>>(new Set())
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)

  const runPreview = async (chosen: File) => {
    setBusy(true)
    setApplied(null)
    setPreview(null)
    setTicked(new Set())
    setError(null)
    const form = new FormData()
    form.append('file', chosen)
    try {
      setPreview(await api.upload<DeviceImportPreview>('/devices/import/preview', form))
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('gim.readFailed'))
    } finally {
      setBusy(false)
    }
  }

  const apply = async () => {
    if (!file || !preview) return
    setBusy(true)
    setError(null)
    const form = new FormData()
    form.append('file', file)
    form.append('digest', preview.digest)
    if (ticked.size) form.append('include_lines', Array.from(ticked).sort((a, b) => a - b).join(','))
    try {
      setApplied(await api.upload<DeviceImportResult>('/devices/import', form))
      onApplied()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('gim.refused'))
    } finally {
      setBusy(false)
    }
  }

  const toCreate = preview ? preview.created + (preview.attached ?? 0) + ticked.size : 0
  const rows: DeviceImportRow[] = applied?.rows ?? preview?.rows ?? []
  const showPrice = rows.some((row) => row.price != null)

  return (
    <div data-testid="gear-import" className="mt-5 rounded-md border border-border bg-bg-secondary p-4">
      <label className="block text-xs text-text-secondary">
        {t('gim.choose')}
        <input
          type="file"
          accept=".csv,text/csv,text/plain"
          data-testid="gear-import-file"
          onChange={(event) => {
            const chosen = event.target.files?.[0] ?? null
            setFile(chosen)
            if (chosen) void runPreview(chosen)
          }}
          className="mt-2 block text-sm text-text-primary"
        />
      </label>
      <p className="mt-2 text-xs text-text-tertiary">
        <CodeText text={t('gim.columns')} />
      </p>

      {busy && <p className="mt-3 text-sm text-text-secondary">{t('cim.working')}</p>}
      {error && (
        <p role="alert" data-testid="gear-import-error" className="mt-3 text-sm text-danger">
          {error}
        </p>
      )}

      {preview && (
        <>
          <p data-testid="gear-import-counts" className="mt-4 text-sm text-text-primary">
            {applied
              ? t('gim.appliedCounts', {
                  created: applied.created,
                  attached: applied.attached ?? 0,
                  units: applied.units_created,
                  skipped: applied.skipped,
                  errors: applied.errors,
                })
              : t('gim.previewCounts', {
                  created: preview.created,
                  attached: preview.attached ?? 0,
                  duplicates: preview.duplicates,
                  errors: preview.errors,
                })}
          </p>

          {!applied && (
            <div className="mt-3">
              <button
                type="button"
                data-testid="gear-import-apply"
                disabled={busy || toCreate === 0}
                onClick={() => void apply()}
                className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
              >
                {t('gim.apply', { count: toCreate })}
              </button>
              {toCreate === 0 && (
                <p data-testid="gear-import-why" className="mt-2 text-xs text-text-tertiary">
                  {t('gim.why')}
                </p>
              )}
            </div>
          )}

          <table className="mt-4 w-full border-collapse text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs uppercase tracking-wide text-text-tertiary">
                <th className="py-2 pr-3 font-medium">{t('gim.h.add')}</th>
                <th className="py-2 pr-3 font-medium">{t('gim.h.line')}</th>
                <th className="py-2 pr-3 font-medium">{t('gim.h.name')}</th>
                <th className="py-2 pr-3 font-medium">{t('gim.h.category')}</th>
                <th className="py-2 pr-3 text-right font-medium">{t('gim.h.qty')}</th>
                {showPrice && <th className="py-2 pr-3 text-right font-medium">{t('gim.h.price')}</th>}
                <th className="py-2 pr-3 font-medium">{t('gim.h.serials')}</th>
                <th className="py-2 pr-3 font-medium">{t('gim.h.what')}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr
                  key={row.line_number}
                  data-testid="gear-import-row"
                  data-action={row.action}
                  className="border-b border-border/60 align-top"
                >
                  <td className="py-2 pr-3">
                    {!applied && row.action === 'duplicate' && row.can_include ? (
                      <input
                        type="checkbox"
                        aria-label={t('gim.tickAria', { line: row.line_number })}
                        data-testid="gear-import-tick"
                        checked={ticked.has(row.line_number)}
                        onChange={(event) => {
                          const next = new Set(ticked)
                          if (event.target.checked) next.add(row.line_number)
                          else next.delete(row.line_number)
                          setTicked(next)
                        }}
                      />
                    ) : null}
                  </td>
                  <td className="py-2 pr-3 font-mono text-xs text-text-tertiary">{row.line_number}</td>
                  <td className="py-2 pr-3 text-text-primary">{row.name ?? '—'}</td>
                  <td className="py-2 pr-3 text-xs text-text-secondary">{row.category ?? ''}</td>
                  <td className="py-2 pr-3 text-right font-mono text-xs">{row.quantity ?? ''}</td>
                  {showPrice && <td className="py-2 pr-3 text-right font-mono text-xs">{maskAmount(row.price) ?? ''}</td>}
                  <td className="py-2 pr-3 text-xs text-text-secondary">{(row.serials ?? []).join(', ')}</td>
                  <td className={`py-2 pr-3 text-xs ${actionClass(row.action)}`}>
                    <span className="font-medium">{ACTIONS.includes(row.action) ? t(`gim.action.${row.action}` as MessageKey) : row.action}</span>
                    {row.message ? <span className="block text-text-secondary">{row.message}</span> : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  )
}
