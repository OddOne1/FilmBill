'use client'

import * as React from 'react'
import { api } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'

/**
 * E-fixes part 1. The outside services this server uses, as the API last
 * found them: `GET /health/services` reports the last REAL hospital search
 * (nothing is sent to fill this line). Three states — reachable, not
 * reachable, not tried yet — and the API's sentence when there is one.
 */

interface ServiceLine {
  key: string
  name: string
  state: 'reachable' | 'not_reachable' | 'not_tried'
  detail: string | null
  checked_at: string | null
  hosts: string[]
}

export function ServicesSection() {
  const t = useT()
  const [lines, setLines] = React.useState<ServiceLine[] | null>(null)
  const [failed, setFailed] = React.useState(false)

  React.useEffect(() => {
    let cancelled = false
    api
      .get<{ services: ServiceLine[] }>('/health/services')
      .then((answer) => !cancelled && setLines(answer.services))
      .catch(() => !cancelled && setFailed(true))
    return () => {
      cancelled = true
    }
  }, [])

  return (
    <section data-testid="admin-services" className="rounded-lg border border-border bg-bg-secondary p-4 space-y-2">
      <h2 className="text-sm font-semibold text-text-primary">{t('adm.svc.title')}</h2>
      {failed && <p className="text-xs text-text-secondary">{t('adm.svc.loadFailed')}</p>}
      {lines?.map((line) => (
        <div key={line.key} data-testid="admin-service" data-state={line.state} className="text-xs">
          <p className="text-text-primary">
            {line.name}:{' '}
            <span
              className={
                line.state === 'reachable'
                  ? 'text-status-success'
                  : line.state === 'not_reachable'
                    ? 'text-status-error'
                    : 'text-text-tertiary'
              }
            >
              {t(`adm.svc.${line.state}` as MessageKey)}
            </span>
            {line.checked_at && <span className="text-text-tertiary"> · {t('adm.svc.lastSearch', { when: line.checked_at })}</span>}
          </p>
          {line.detail && <p className="text-text-secondary">{line.detail}</p>}
          <p className="text-2xs text-text-tertiary">
            {t('adm.svc.note', { hosts: line.hosts.join(', ') || t('adm.svc.none') })}
            {line.state === 'not_reachable' && ` ${t('adm.svc.runbook')}`}
          </p>
        </div>
      ))}
    </section>
  )
}
