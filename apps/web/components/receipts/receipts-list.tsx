'use client'

import * as React from 'react'
import Link from 'next/link'
import { FileText, Plus, Receipt as ReceiptIcon } from 'lucide-react'
import { ApiError } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { resolveApiMediaUrl } from '@/lib/utils'
import { useUrlParam } from '@/lib/use-url-state'
import { usePermissions } from '@/hooks/use-permissions'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import { EmptyState } from '@/components/shared/empty-state'
import { Button } from '@/components/ui/button'
import type { ProjectPage } from '@/types'
import { FIELD, StatusChips } from './receipt-bits'
import { useCompanyGet, type Receipt, type ReceiptList } from './receipts-api'

const PAGE = 50
const STATES = ['open', 'closed', 'unpaid', 'all'] as const
const STATE_LABEL = {
  open: 'receipts.filter.open',
  closed: 'receipts.filter.closed',
  unpaid: 'receipts.filter.unpaid',
  all: 'receipts.filter.all',
} as const

function Row({ receipt, showUploader }: { receipt: Receipt; showUploader: boolean }) {
  const t = useT()
  const intl = useIntlLocale()
  const day = new Intl.DateTimeFormat(intl, { dateStyle: 'medium' }).format(new Date(receipt.uploaded_at))
  return (
    <li>
      <Link
        href={`/receipts/${receipt.id}`}
        className="flex min-h-[64px] items-center gap-3 rounded-lg border border-border bg-bg-secondary px-3 py-2 hover:bg-bg-hover"
      >
        {receipt.thumb_url ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={resolveApiMediaUrl(receipt.thumb_url) ?? undefined} alt="" loading="lazy" className="h-12 w-12 shrink-0 rounded object-cover" />
        ) : (
          <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded bg-bg-tertiary text-text-tertiary">
            <FileText className="h-6 w-6" />
          </span>
        )}
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-baseline gap-x-2">
            <span className="text-sm font-semibold text-text-primary">{formatMoney(receipt.amount, receipt.currency, intl)}</span>
            <span className="min-w-0 truncate text-sm text-text-secondary">{receipt.project_name ?? t('receipts.noProject')}</span>
          </span>
          <span className="block truncate text-xs text-text-tertiary">
            {[day, showUploader ? receipt.uploaded_by_name : null, receipt.note].filter(Boolean).join(' · ')}
          </span>
          <span className="mt-1 flex flex-wrap gap-1">
            <StatusChips receipt={receipt} />
          </span>
        </span>
      </Link>
    </li>
  )
}

/**
 * The receipts a person may see, newest first: the company's on Finance →
 * Receipts, one project's on the project's Documents tab.
 */
export function ReceiptsList({ projectId }: { projectId?: string }) {
  const t = useT()
  const [state, setState] = useUrlParam<(typeof STATES)[number]>('show', 'open', { allowed: STATES })
  const [project, setProject] = useUrlParam<string>('project', '')
  const [limit, setLimit] = React.useState(PAGE)

  const params = new URLSearchParams({ limit: String(limit) })
  // "Still to pay back" is about money, not about booking: open and closed receipts alike.
  if (state === 'unpaid') params.set('unpaid', 'true')
  else if (state !== 'all') params.set('status', state)
  if (projectId) params.set('project_id', projectId)
  else if (project === 'none') params.set('no_project', 'true')
  else if (project) params.set('project_id', project)

  const list = useCompanyGet<ReceiptList>(`/receipts?${params.toString()}`)
  const { can } = usePermissions()
  // The tax advisor reads receipts but not projects, and adds nothing.
  const projectFilter = !projectId && can('projects.view')
  const projects = useCompanyGet<ProjectPage>(projectFilter ? '/projects?limit=200' : null)
  const data = list.data
  const items = data?.items ?? []
  const addHref = projectId ? `/receipts/new?project=${projectId}` : '/receipts/new'

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <div role="group" aria-label={t('receipts.filter.label')} className="flex flex-wrap gap-1">
          {STATES.map((key) => (
            <Button key={key} size="sm" variant={state === key ? 'secondary' : 'ghost'} aria-pressed={state === key} onClick={() => setState(key)}>
              {t(STATE_LABEL[key])}
            </Button>
          ))}
        </div>
        {projectFilter && (
          <select aria-label={t('receipts.field.project')} className={`${FIELD} max-w-xs`} value={project} onChange={(e) => setProject(e.target.value)}>
            <option value="">{t('receipts.filter.allProjects')}</option>
            <option value="none">{t('receipts.noProject')}</option>
            {(projects.data?.projects ?? []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        )}
        {can('costs.capture') && (
          <Button asChild className="ml-auto">
            <Link href={addHref}>
              <Plus className="h-4 w-4" />
              {t('receipts.add')}
            </Link>
          </Button>
        )}
      </div>

      {list.error ? (
        <p role="alert" className="text-sm text-status-error">
          {list.error instanceof ApiError ? list.error.detail : t('receipts.loadFailed')}
        </p>
      ) : !data ? (
        <p className="text-sm text-text-tertiary">{t('common.loading')}</p>
      ) : items.length === 0 ? (
        <EmptyState icon={ReceiptIcon} title={t('receipts.empty')} description={data.sees_all ? t('receipts.emptyAll') : t('receipts.emptyOwn')} />
      ) : (
        <>
          <ul className="space-y-2">
            {items.map((receipt) => (
              <Row key={receipt.id} receipt={receipt} showUploader={data.sees_all} />
            ))}
          </ul>
          {data.total > items.length && (
            <Button variant="secondary" onClick={() => setLimit((n) => n + PAGE)} disabled={limit >= 200} title={limit >= 200 ? t('receipts.tooMany') : undefined}>
              {t('receipts.more')}
            </Button>
          )}
          {data.total > items.length && limit >= 200 && <p className="text-xs text-text-tertiary">{t('receipts.tooMany')}</p>}
        </>
      )}
    </div>
  )
}
