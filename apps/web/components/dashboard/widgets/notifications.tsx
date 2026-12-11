'use client'

import * as React from 'react'
import Link from 'next/link'
import useSWR from 'swr'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import type { Notification } from '@/types'
import { WidgetError, WidgetLoading } from '../widget-states'

/** The latest notifications of the signed-in person. Notifications belong to
 *  the person, not to a company, so the key has no company in it. */
export function NotificationsWidget({ settings }: { settings: Record<string, string | number> }) {
  const t = useT()
  const locale = useIntlLocale()
  const rows = typeof settings.rows === 'number' ? settings.rows : 5
  const { data, error, mutate } = useSWR<Notification[]>('/me/notifications', (key: string) =>
    api.get<Notification[]>(key),
  )

  if (error) return <WidgetError onRetry={() => mutate()} />
  if (!data) return <WidgetLoading />
  if (data.length === 0) return <p className="text-sm text-text-tertiary">{t('dashboard.notificationsEmpty')}</p>

  const formatter = new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'short' })
  return (
    <div className="space-y-2">
      <ul className="divide-y divide-border">
        {data.slice(0, rows).map((n) => {
          const body = (
            <>
              <span className={cn('block text-sm', n.read ? 'text-text-secondary' : 'font-medium text-text-primary')}>
                {n.title}
              </span>
              <span className="block text-xs text-text-tertiary">{formatter.format(new Date(n.created_at))}</span>
            </>
          )
          return (
            <li key={n.id} className="py-2">
              {n.link ? (
                <Link href={n.link} className="block hover:text-accent">
                  {body}
                </Link>
              ) : (
                body
              )}
            </li>
          )
        })}
      </ul>
      <Link href="/notifications" className="text-xs text-accent hover:underline">
        {t('dashboard.notificationsAll')}
      </Link>
    </div>
  )
}
