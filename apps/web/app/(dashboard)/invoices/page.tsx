'use client'

import * as React from 'react'
import { usePermissions } from '@/hooks/use-permissions'
import { FinanceTabs } from '@/components/finance/finance-tabs'
import { TabStrip } from '@/components/shared/tab-strip'
import { InvoicesTable, NewInvoiceButton } from '@/components/invoices/invoices-list'
import { OverdueTab } from '@/components/invoices/overdue-tab'
import { RecurringTab } from '@/components/invoices/recurring'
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
        <FinanceTabs current="invoices" />
        <h1 className="text-lg font-semibold text-text-primary">{t('invoices.title')}</h1>
        <p className="mt-2 text-sm text-text-secondary">{t('invoices.noAccess')}</p>
      </div>
    )
  }
  return (
    <div className="max-w-6xl space-y-4 p-4 md:p-8">
      <FinanceTabs current="invoices" />
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <h1 className="text-lg font-semibold text-text-primary">{t('invoices.title')}</h1>
          <p className="text-sm text-text-secondary">{t('invoices.intro')}</p>
        </div>
        {loaded && <NewInvoiceButton canEdit={can('invoices.edit')} />}
      </div>
      {/* The quieter second row (pills), under the Finance section's tabs. */}
      <TabStrip
        variant="sub"
        label={t('invoices.documentType')}
        value={tab}
        onChange={setTab}
        items={[
          { key: 'invoice', label: t('invoices.all') },
          { key: 'credit_note', label: t('invoices.creditNotes') },
          { key: 'overdue', label: t('invoices.overdue') },
          { key: 'repeating', label: t('invoices.repeating') },
        ]}
      />
      {loaded && tab === 'overdue' && <OverdueTab />}
      {loaded && tab === 'repeating' && <RecurringTab canEdit={can('invoices.edit')} />}
      {loaded && (tab === 'invoice' || tab === 'credit_note') && <InvoicesTable key={tab} kind={tab} />}
    </div>
  )
}
