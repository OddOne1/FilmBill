'use client'

import * as React from 'react'
import useSWR from 'swr'
import { Loader2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { useCompanyStore } from '@/stores/company-store'
import { usePermissions } from '@/hooks/use-permissions'
import { useT } from '@/components/shared/i18n-provider'
import type { FinanceAccess } from '@/types'

/**
 * Project → Settings: which producers may see this project's finances. Owner,
 * admin and accountant see every project's finances; a producer sees only the
 * projects ticked here (Mathias, 2026-12-16: access per project and per
 * producer). Drawn only for people who may change it; the API answers a
 * producer 404, so a producer cannot tick themselves.
 */
export function FinanceAccessSection({ projectId }: { projectId: string }) {
  const t = useT()
  const { can } = usePermissions()
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const allowed = can('reports.view')
  const { data, error, mutate } = useSWR<FinanceAccess>(
    allowed && companyId ? ['/finance-access', companyId, projectId] : null,
    () => api.get<FinanceAccess>(`/projects/${projectId}/finance-access`),
  )
  const [chosen, setChosen] = React.useState<Set<string> | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [message, setMessage] = React.useState<string | null>(null)
  const [failed, setFailed] = React.useState<string | null>(null)

  React.useEffect(() => {
    if (data) setChosen(new Set(data.producers.filter((p) => p.shared).map((p) => p.user_id)))
  }, [data])

  if (!allowed) return null
  const saved = new Set((data?.producers ?? []).filter((p) => p.shared).map((p) => p.user_id))
  const unchanged = chosen !== null && chosen.size === saved.size && Array.from(chosen).every((id) => saved.has(id))

  const save = async () => {
    if (!chosen) return
    setBusy(true)
    setFailed(null)
    setMessage(null)
    try {
      await mutate(
        await api.put<FinanceAccess>(`/projects/${projectId}/finance-access`, { user_ids: Array.from(chosen) }),
        { revalidate: false },
      )
      setMessage(t('fa.saved'))
    } catch (err) {
      setFailed(err instanceof ApiError ? err.detail : t('fa.saveFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section data-testid="finance-access" aria-label={t('fa.title')} className="max-w-2xl space-y-3">
      <h2 className="text-sm font-semibold text-text-primary">{t('fa.title')}</h2>
      <p className="text-xs text-text-secondary">{t('fa.help')}</p>
      {error && <p className="text-sm text-status-error">{t('fa.loadFailed')}</p>}
      {data && data.producers.length === 0 && <p className="text-sm text-text-secondary">{t('fa.noProducers')}</p>}
      {data && chosen && data.producers.length > 0 && (
        <>
          <ul className="space-y-1">
            {data.producers.map((producer) => (
              <li key={producer.user_id}>
                <label className="flex items-center gap-2 text-sm text-text-primary">
                  <input
                    type="checkbox"
                    checked={chosen.has(producer.user_id)}
                    onChange={(event) => {
                      const next = new Set(chosen)
                      if (event.target.checked) next.add(producer.user_id)
                      else next.delete(producer.user_id)
                      setChosen(next)
                      setMessage(null)
                    }}
                  />
                  <span>{producer.name}</span>
                  {producer.name !== producer.email && <span className="text-xs text-text-tertiary">{producer.email}</span>}
                </label>
              </li>
            ))}
          </ul>
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              data-testid="fa-save"
              disabled={busy || unchanged}
              title={unchanged ? t('fa.nothingChanged') : undefined}
              onClick={() => void save()}
              className="inline-flex items-center gap-2 rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
            >
              {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              {t('fa.save')}
            </button>
            {unchanged && !message && <span className="text-xs text-text-secondary">{t('fa.nothingChanged')}</span>}
            {message && <span role="status" className="text-xs text-text-secondary">{message}</span>}
            {failed && <span role="alert" className="text-xs text-status-error">{failed}</span>}
          </div>
        </>
      )}
    </section>
  )
}
