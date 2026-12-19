'use client'

import * as React from 'react'
import { usePermissions } from '@/hooks/use-permissions'
import { InvoicesTable, NewInvoiceButton } from '@/components/invoices/invoices-list'
import { OverdueTab } from '@/components/invoices/overdue-tab'
import { RecurringTab } from '@/components/invoices/recurring'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'

/**
 * Documents → Invoices (I1): every invoice of the company, newest first, and
 * its credit notes on a second tab. An invoice is made from a finalized
 * quote (Create invoice on the quote) or from nothing with New invoice.
 */
export default function InvoicesPage() {
  const t = useT()
  const { can, loaded } = usePermissions()
  const [tab, setTab] = React.useState<'invoice' | 'credit_note' | 'overdue' | 'repeating'>('invoice')
  if (loaded && !can('invoices.view')) {
    return (
      <div className="p-4 md:p-8">
        <h1 className="text-lg font-semibold text-text-primary">{t('invoices.title')}</h1>
        <p className="mt-2 text-sm text-text-secondary">{t('invoices.noAccess')}</p>
      </div>
    )
  }
  return (
    <div className="max-w-6xl space-y-4 p-4 md:p-8">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <h1 className="text-lg font-semibold text-text-primary">{t('invoices.title')}</h1>
          <p className="text-sm text-text-secondary">{t('invoices.intro')}</p>
        </div>
        {loaded && <NewInvoiceButton canEdit={can('invoices.edit')} />}
      </div>
      <div role="tablist" aria-label={t('invoices.documentType')} className="flex gap-1 border-b border-border">
        {(
          [
            ['invoice', 'invoices.title'],
            ['credit_note', 'invoices.creditNotes'],
            ['overdue', 'invoices.overdue'],
            ['repeating', 'invoices.repeating'],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            onClick={() => setTab(key)}
            className={cn(
              '-mb-px border-b-2 px-3 py-1.5 text-sm',
              tab === key ? 'border-accent text-text-primary' : 'border-transparent text-text-secondary hover:text-text-primary',
            )}
          >
            {t(label)}
          </button>
        ))}
      </div>
      {loaded && tab === 'overdue' && <OverdueTab />}
      {loaded && tab === 'repeating' && <RecurringTab canEdit={can('invoices.edit')} />}
      {loaded && (tab === 'invoice' || tab === 'credit_note') && <InvoicesTable key={tab} kind={tab} />}
    </div>
  )
}
