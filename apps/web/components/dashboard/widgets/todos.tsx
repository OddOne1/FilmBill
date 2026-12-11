'use client'

import * as React from 'react'
import Link from 'next/link'
import useSWR from 'swr'
import { EyeOff } from 'lucide-react'
import { api } from '@/lib/api'
import { useCompanyStore } from '@/stores/company-store'
import { useT, type TranslateFn } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type { DashboardTodoItem, DashboardTodoList } from '@/types'
import { WidgetError, WidgetLoading } from '../widget-states'

const NOUN: Record<string, MessageKey> = {
  quote: 'dashboard.todoNounQuote',
  invoice: 'dashboard.todoNounInvoice',
  credit_note: 'dashboard.todoNounCreditNote',
}

/** The sentence for one item, written from its kind and facts in the
 *  person's language. A day count of 0 has its own wording ("today"). */
export function todoSentence(t: TranslateFn, item: DashboardTodoItem): string {
  const days = item.days ?? 0
  const params = { subject: item.subject ?? '', days, count: days }
  switch (item.kind) {
    case 'invoice_overdue':
      return t('dashboard.todoInvoiceOverdue', params)
    case 'invoice_due_soon':
      return days === 0 ? t('dashboard.todoInvoiceDueToday', params) : t('dashboard.todoInvoiceDueSoon', params)
    case 'quote_expiring':
      return days === 0 ? t('dashboard.todoQuoteExpiresToday', params) : t('dashboard.todoQuoteExpiring', params)
    case 'quote_unanswered':
      return t('dashboard.todoQuoteUnanswered', params)
    case 'draft_stale':
      return t('dashboard.todoDraftStale', { ...params, noun: t(NOUN[item.doc_type ?? 'quote']) })
    case 'crew_unconfirmed':
      return days === 0 ? t('dashboard.todoCrewUnconfirmedToday', params) : t('dashboard.todoCrewUnconfirmed', params)
    case 'crew_declined':
      return days === 0 ? t('dashboard.todoCrewDeclinedToday', params) : t('dashboard.todoCrewDeclined', params)
  }
}

/** Things that need a person, worked out by the server from the documents and
 *  bookings this person may see. Nothing is typed in; an item goes away when
 *  its cause is fixed, or is hidden for a week by the person. */
export function TodosWidget({ settings }: { settings: Record<string, string | number> }) {
  const t = useT()
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const rows = typeof settings.rows === 'number' ? settings.rows : 5
  const project = typeof settings.project === 'string' && settings.project !== 'all' ? settings.project : null
  const { data, error, mutate } = useSWR<DashboardTodoList>(
    companyId ? ['/dashboard/todos', companyId, project] : null,
    ([path, , projectId]: [string, string, string | null]) =>
      api.get<DashboardTodoList>(projectId ? `${path}?project_id=${projectId}` : path),
  )
  const [failed, setFailed] = React.useState(false)

  if (error) return <WidgetError onRetry={() => mutate()} />
  if (!data) return <WidgetLoading />

  async function hide(item: DashboardTodoItem) {
    setFailed(false)
    try {
      await api.post('/dashboard/todos/hide', { key: item.key })
      await mutate()
    } catch {
      setFailed(true)
    }
  }
  async function showAgain() {
    setFailed(false)
    try {
      await api.post('/dashboard/todos/show-hidden')
      await mutate()
    } catch {
      setFailed(true)
    }
  }

  return (
    <div className="space-y-2">
      {data.items.length === 0 ? (
        <p className="text-sm text-text-tertiary">{t('dashboard.todosEmpty')}</p>
      ) : (
        <ul className="divide-y divide-border">
          {data.items.slice(0, rows).map((item) => {
            const sentence = todoSentence(t, item)
            const where = [item.detail, project ? null : item.project_name].filter(Boolean).join(' · ')
            return (
              <li key={item.key} className="flex items-start gap-2 py-2">
                <Link href={item.link} className="min-w-0 flex-1 hover:text-accent">
                  <span className="block text-sm text-text-primary">{sentence}</span>
                  {where && <span className="block text-xs text-text-tertiary truncate">{where}</span>}
                </Link>
                <button
                  type="button"
                  onClick={() => hide(item)}
                  aria-label={t('dashboard.todoHideNamed', { item: item.subject ?? sentence })}
                  title={t('dashboard.todoHide')}
                  className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded text-text-tertiary hover:bg-bg-hover hover:text-text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/50"
                >
                  <EyeOff className="h-3.5 w-3.5" />
                </button>
              </li>
            )
          })}
        </ul>
      )}
      {data.items.length > rows && (
        <p className="text-xs text-text-tertiary">{t('dashboard.todosMore', { count: data.items.length - rows })}</p>
      )}
      {data.hidden > 0 && (
        <p className="text-xs text-text-tertiary">
          {t('dashboard.todosHidden', { count: data.hidden })}{' '}
          <button type="button" onClick={showAgain} className="text-accent hover:underline">
            {t('dashboard.todosShowAgain')}
          </button>
        </p>
      )}
      {failed && (
        <p role="alert" className="text-xs text-status-error">
          {t('dashboard.todoActionFailed')}
        </p>
      )}
    </div>
  )
}
