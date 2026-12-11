'use client'

import * as React from 'react'
import { api, ApiError } from '@/lib/api'
import type { CrewImportPreview, CrewImportResult, CrewImportRow } from '@/types'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'

/**
 * Import the crew list from a CSV file: preview, tick, apply.
 *
 * **The preview is the API's.** This screen does not decide which line is a
 * duplicate; it shows the verdict and lets the person tick the duplicates
 * they want created anyway. Apply sends the same file, the preview's digest
 * and the ticked line numbers — so a file that changed in between is refused
 * instead of imported.
 *
 * An import only creates: nobody already on file is changed.
 */

const ACTIONS = ['create', 'duplicate', 'error', 'created', 'skipped']
const ACTION_KEYS: Record<string, MessageKey> = {
  create: 'ct.imp.new',
  duplicate: 'ct.imp.duplicate',
  error: 'ct.imp.error',
  created: 'ct.imp.created',
  skipped: 'ct.imp.skipped',
}

function actionClass(action: string): string {
  if (action === 'error') return 'text-danger'
  if (action === 'create' || action === 'created') return 'text-success'
  if (action === 'duplicate') return 'text-warning'
  return 'text-text-secondary'
}

export function CrewImport({ onApplied }: { onApplied: () => void }) {
  const t = useT()
  const [file, setFile] = React.useState<File | null>(null)
  const [preview, setPreview] = React.useState<CrewImportPreview | null>(null)
  const [applied, setApplied] = React.useState<CrewImportResult | null>(null)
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
      setPreview(await api.upload<CrewImportPreview>('/crew/import/preview', form))
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('ct.imp.unreadable'))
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
      setApplied(await api.upload<CrewImportResult>('/crew/import', form))
      onApplied()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('ct.imp.refused'))
    } finally {
      setBusy(false)
    }
  }

  const toCreate = preview ? preview.created + ticked.size : 0
  const rows: CrewImportRow[] = applied?.rows ?? preview?.rows ?? []

  return (
    <div data-testid="crew-import" className="mt-5 rounded-md border border-border bg-bg-secondary p-4">
      <label className="block text-xs text-text-secondary">
        {t('ct.imp.choose')}
        <input
          type="file"
          accept=".csv,text/csv,text/plain"
          data-testid="crew-import-file"
          onChange={(event) => {
            const chosen = event.target.files?.[0] ?? null
            setFile(chosen)
            if (chosen) void runPreview(chosen)
          }}
          className="mt-2 block text-sm text-text-primary"
        />
      </label>
      <p className="mt-2 text-xs text-text-tertiary">
        {t('ct.imp.h1')}<code>first_name;middle_name;last_name;roles;email;phone;notes;day_rate</code>
        {t('ct.imp.h2')}<code>name</code>
        {t('ct.imp.h3')}<code>|</code>
        {t('ct.imp.h4')}<code>DoP|Camera operator</code>
        {t('ct.imp.h5')}<code>day_rate</code>
        {t('ct.imp.h6')}
      </p>

      {busy && <p className="mt-3 text-sm text-text-secondary">{t('ct.imp.working')}</p>}
      {error && (
        <p role="alert" data-testid="crew-import-error" className="mt-3 text-sm text-danger">
          {error}
        </p>
      )}

      {preview && (
        <>
          <p data-testid="crew-import-counts" className="mt-4 text-sm text-text-primary">
            {applied
              ? t('ct.imp.countsDone', { created: applied.created, skipped: applied.skipped, errors: applied.errors })
              : t('ct.imp.countsPreview', { created: preview.created, duplicates: preview.duplicates, errors: preview.errors })}
          </p>

          {!applied && (
            <div className="mt-3">
              <button
                type="button"
                data-testid="crew-import-apply"
                disabled={busy || toCreate === 0}
                onClick={() => void apply()}
                className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
              >
                {t('ct.imp.apply', { count: toCreate })}
              </button>
              {toCreate === 0 && (
                // 17c: why the button does nothing.
                <p data-testid="crew-import-why" className="mt-2 text-xs text-text-tertiary">
                  {preview.duplicates > 0
                    ? t('ct.imp.whyDuplicates')
                    : t('ct.imp.whyNone')}
                </p>
              )}
            </div>
          )}

          <table className="mt-4 w-full border-collapse text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs uppercase tracking-wide text-text-tertiary">
                <th className="py-2 pr-3 font-medium">{t('ct.imp.colAdd')}</th>
                <th className="py-2 pr-3 font-medium">{t('ct.imp.colLine')}</th>
                <th className="py-2 pr-3 font-medium">{t('ct.imp.colName')}</th>
                <th className="py-2 pr-3 font-medium">{t('ct.imp.colRoles')}</th>
                <th className="py-2 pr-3 font-medium">{t('ct.imp.colEmail')}</th>
                <th className="py-2 pr-3 font-medium">{t('ct.imp.colPhone')}</th>
                <th className="py-2 pr-3 font-medium">{t('ct.imp.colWhat')}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr
                  key={row.line_number}
                  data-testid="crew-import-row"
                  data-action={row.action}
                  className="border-b border-border/60 align-top"
                >
                  <td className="py-2 pr-3">
                    {!applied && row.action === 'duplicate' ? (
                      <input
                        type="checkbox"
                        aria-label={t('ct.imp.tick', { n: row.line_number })}
                        data-testid="crew-import-tick"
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
                  <td className="py-2 pr-3 text-xs text-text-secondary">
                    {(row.matched_roles ?? []).length > 0 || (row.unknown_roles ?? []).length > 0 ? (
                      <>
                        {(row.matched_roles ?? []).join(', ')}
                        {(row.unknown_roles ?? []).length > 0 && (
                          <span data-testid="crew-import-unknown-roles" className="block text-warning">
                            {t('ct.imp.tagOnly', { roles: (row.unknown_roles ?? []).join(', ') })}
                          </span>
                        )}
                      </>
                    ) : (
                      (row.roles ?? []).join(', ')
                    )}
                    {row.day_rate && <span className="block text-text-tertiary">{t('ct.imp.dayRate', { rate: row.day_rate })}</span>}
                  </td>
                  <td className="py-2 pr-3 text-xs text-text-secondary">{row.email ?? ''}</td>
                  <td className="py-2 pr-3 text-xs text-text-secondary">{row.phone ?? ''}</td>
                  <td className={`py-2 pr-3 text-xs ${actionClass(row.action)}`}>
                    <span className="font-medium">{ACTIONS.includes(row.action) ? t(ACTION_KEYS[row.action]) : row.action}</span>
                    {row.message ? <span className="block text-text-secondary">{row.message}</span> : null}
                    {(row.role_notes ?? []).map((note) => (
                      <span key={note} className="block text-text-secondary">
                        {note}
                      </span>
                    ))}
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
