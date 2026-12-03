'use client'

import useSWR from 'swr'
import { api } from '@/lib/api'
import type {
  EmailSettingsResponse,
  EmailSettingsUpdate,
  MailConfigInEffect,
  MailLogPage,
  MailStatus,
  TestEmailResponse,
} from '@/types'

const KEY = '/email-settings'
export const EFFECTIVE_KEY = '/email-settings/effective'
export const MAIL_STATUS_KEY = '/health/mail'

/**
 * Mail configuration, superadmin-only on both read and write.
 *
 * Unlike `useSiteSettings`, this must never be called from a public page —
 * the endpoint 403s for anyone who isn't a superadmin, and the data it
 * carries is deliberately not part of the public branding payload.
 */
export function useEmailSettings() {
  const { data, isLoading, mutate } = useSWR<EmailSettingsResponse>(
    KEY,
    (key: string) => api.get<EmailSettingsResponse>(key),
  )
  const effective = useSWR<MailConfigInEffect>(EFFECTIVE_KEY, (key: string) =>
    api.get<MailConfigInEffect>(key),
  )

  async function update(patch: EmailSettingsUpdate): Promise<void> {
    const updated = await api.patch<EmailSettingsResponse>(KEY, patch)
    await mutate(updated, false)
    await effective.mutate()
  }

  async function sendTest(toEmail: string): Promise<TestEmailResponse> {
    return api.post<TestEmailResponse>(`${KEY}/test`, { to_email: toEmail })
  }

  /** Clear every saved mail setting so the server's own applies (M1). */
  async function resetToServerDefaults(): Promise<void> {
    const result = await api.post<MailConfigInEffect>(`${KEY}/use-server-defaults`, {})
    await effective.mutate(result, false)
    await mutate()
  }

  return {
    settings: data,
    isLoading,
    effective: effective.data,
    effectiveError: effective.error as Error | undefined,
    update,
    sendTest,
    resetToServerDefaults,
    mutate,
  }
}

export interface MailLogFilters {
  status?: string
  kind?: string
}

/** The admin's Recent mail list (M1). Newest first. */
export function useMailLog(filters: MailLogFilters) {
  const params = new URLSearchParams()
  if (filters.status) params.set('status', filters.status)
  if (filters.kind) params.set('kind', filters.kind)
  params.set('limit', '50')
  const key = `/mail-log?${params.toString()}`
  const { data, error, isLoading, mutate } = useSWR<MailLogPage>(key, (k: string) =>
    api.get<MailLogPage>(k),
  )
  return { page: data, error: error as Error | undefined, isLoading, refresh: () => mutate() }
}

/** Is mail working: the worker, the last mail, the last failure (M1). */
export function useMailStatus() {
  const { data, error, isLoading, mutate } = useSWR<MailStatus>(MAIL_STATUS_KEY, (k: string) =>
    api.get<MailStatus>(k),
  )
  return { status: data, error: error as Error | undefined, isLoading, refresh: () => mutate() }
}
