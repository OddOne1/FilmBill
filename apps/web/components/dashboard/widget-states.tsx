'use client'

import * as React from 'react'
import { Skeleton } from '@/components/shared/skeleton'
import { useT } from '@/components/shared/i18n-provider'

export function WidgetLoading() {
  const t = useT()
  return (
    <div className="space-y-2" role="status" aria-label={t('common.loading')}>
      <Skeleton className="h-4 w-3/4" />
      <Skeleton className="h-4 w-1/2" />
      <Skeleton className="h-4 w-2/3" />
    </div>
  )
}

/** A widget that could not load says so itself and offers a retry; it never
 *  stops the other widgets. */
export function WidgetError({ onRetry }: { onRetry: () => void }) {
  const t = useT()
  return (
    <div className="space-y-2" role="alert">
      <p className="text-sm text-text-secondary">{t('dashboard.widgetFailed')}</p>
      <button type="button" onClick={onRetry} className="text-xs text-accent hover:underline">
        {t('dashboard.retry')}
      </button>
    </div>
  )
}
