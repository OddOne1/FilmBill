'use client'

import { useT } from '@/components/shared/i18n-provider'
import { useVaultGet } from './vault-api'
import type { components } from '@/types/api.gen'

type Status = components['schemas']['ScannerStatus']

/**
 * Settings → Documents (V4a): whether uploads are checked for viruses, and
 * whether the scanner answers right now. A scan that is off, or on but not
 * answering, must never look like a scan that works (D369).
 */
export function ScannerStatus() {
  const t = useT()
  const { data, error } = useVaultGet<Status>('/vault/scanner')
  if (!data && !error) {
    return (
      <section aria-labelledby="vault-scan" className="mb-6 rounded-lg border border-border p-4">
        <h2 id="vault-scan" className="text-sm font-semibold text-text-primary">{t('vault.scan.title')}</h2>
        <p role="status" data-testid="scan-status" className="mt-1 text-sm text-text-secondary">{t('vault.scan.checking')}</p>
      </section>
    )
  }
  const tone = !data ? 'text-text-secondary' : !data.enabled ? 'text-text-secondary' : data.reachable ? 'text-status-success' : 'text-status-error'
  const text = !data
    ? t('vault.scan.unknown')
    : !data.enabled
      ? t('vault.scan.off')
      : data.reachable
        ? t('vault.scan.on', { version: data.version ?? '' })
        : t('vault.scan.down')
  return (
    <section aria-labelledby="vault-scan" className="mb-6 rounded-lg border border-border p-4">
      <h2 id="vault-scan" className="text-sm font-semibold text-text-primary">{t('vault.scan.title')}</h2>
      <p role="status" data-testid="scan-status" className={`mt-1 text-sm ${tone}`}>{text}</p>
    </section>
  )
}
