'use client'

import * as React from 'react'
import { Loader2 } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { Input } from '@/components/ui/input'
import { useT } from '@/components/shared/i18n-provider'
import type { NumberResetResponse, NumberSeries } from '@/types'

/**
 * Reset the numbering of the quote or invoice series, for going live after a
 * test period (D286). This screen never works out a number: the server's
 * dry run says which numbers would be released and what the next one is, and
 * the real call only runs after the person types the confirmation word.
 */
export function ResetNumbering({ series, onDone }: { series: NumberSeries; onDone: () => Promise<void> }) {
  const t = useT()
  const [open, setOpen] = React.useState(false)
  const [plan, setPlan] = React.useState<NumberResetResponse | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [word, setWord] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [done, setDone] = React.useState<NumberResetResponse | null>(null)
  const confirmWord = t('nsr.word')

  const look = async () => {
    setOpen(true)
    setDone(null)
    setWord('')
    setPlan(null)
    setError(null)
    try {
      setPlan(await api.post<NumberResetResponse>(`/company/number-series/${series.id}/reset`, { dry_run: true }))
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : t('nsr.loadFailed'))
    }
  }

  const run = async () => {
    setBusy(true)
    setError(null)
    try {
      const result = await api.post<NumberResetResponse>(`/company/number-series/${series.id}/reset`, { confirm: true })
      setDone(result)
      setPlan(null)
      setOpen(false)
      await onDone()
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : t('nsr.failed'))
    } finally {
      setBusy(false)
    }
  }

  const typed = word.trim().toLowerCase() === confirmWord.toLowerCase()
  const why = !typed ? t('nsr.whyWord', { word: confirmWord }) : null

  return (
    <div className="rounded-md border border-border p-3" data-testid="reset-numbering">
      <p className="text-xs font-medium text-text-secondary">{t('nsr.title')}</p>
      <p className="mt-1 text-[11px] text-text-tertiary">{t('nsr.help')}</p>
      {done && (
        <p role="status" className="mt-2 text-xs text-text-primary" data-testid="reset-done">
          {t('nsr.done', { count: done.released_count, next: done.next_number })}
        </p>
      )}
      {!open ? (
        <button
          type="button"
          onClick={() => void look()}
          className="mt-2 inline-flex h-8 items-center rounded-md border border-border px-3 text-xs text-text-primary hover:bg-bg-hover"
          data-testid="reset-open"
        >
          {t('nsr.open')}
        </button>
      ) : (
        <div className="mt-2 space-y-2">
          {!plan && !error && (
            <span className="flex items-center gap-2 text-xs text-text-tertiary">
              <Loader2 className="h-3.5 w-3.5 animate-spin" /> {t('nsr.loading')}
            </span>
          )}
          {plan && (
            <>
              <p className="text-xs text-text-primary" data-testid="reset-plan">
                {plan.released_count === 0
                  ? t('nsr.nothing', { next: plan.next_number })
                  : t('nsr.plan', { count: plan.released_count, numbers: plan.released.slice(0, 8).join(', ') + (plan.released_count > 8 ? ' …' : ''), next: plan.next_number })}
              </p>
              <p className="text-[11px] text-text-tertiary">{t('nsr.warn')}</p>
              <label className="block text-xs text-text-secondary">
                {t('nsr.typeWord', { word: confirmWord })}
                <Input aria-label={t('nsr.typeWord', { word: confirmWord })} value={word} onChange={(e) => setWord(e.target.value)} className="mt-1 max-w-xs" />
              </label>
            </>
          )}
          {error && (
            <p role="alert" className="text-xs text-status-error">
              {error}
            </p>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={!plan || !typed || busy}
              title={why ?? undefined}
              onClick={() => void run()}
              className="inline-flex h-8 items-center gap-2 rounded-md bg-status-error px-3 text-xs font-medium text-white disabled:opacity-50"
              data-testid="reset-confirm"
            >
              {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              {t('nsr.confirm')}
            </button>
            <button type="button" onClick={() => setOpen(false)} className="h-8 rounded-md px-3 text-xs text-text-secondary hover:bg-bg-hover">
              {t('common.cancel')}
            </button>
            {plan && why && <span className="text-[11px] text-text-tertiary">{why}</span>}
          </div>
        </div>
      )}
    </div>
  )
}
