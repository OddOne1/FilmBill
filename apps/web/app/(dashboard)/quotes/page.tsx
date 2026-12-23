'use client'

import * as React from 'react'
import Link from 'next/link'
import { usePermissions } from '@/hooks/use-permissions'
import { FinanceTabs } from '@/components/finance/finance-tabs'
import { NewQuoteButton, QuotesTable } from '@/components/quotes/quotes-list'
import { useT } from '@/components/shared/i18n-provider'

/**
 * Documents → Quotes (Q1): every quote of the company, newest first, each
 * chain once at its latest version. A quote is made from a project's budget,
 * or (Q2) from nothing with New quote.
 */
export default function QuotesPage() {
  const t = useT()
  const { can, loaded } = usePermissions()
  if (loaded && !can('quotes.view')) {
    return (
      <div className="p-4 md:p-8">
        <FinanceTabs current="quotes" />
        <h1 className="text-lg font-semibold text-text-primary">{t('quotes.title')}</h1>
        <p className="mt-2 text-sm text-text-secondary">{t('quotes.noAccess')}</p>
      </div>
    )
  }
  return (
    <div className="max-w-6xl space-y-4 p-4 md:p-8">
      <FinanceTabs current="quotes" />
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <h1 className="text-lg font-semibold text-text-primary">{t('quotes.title')}</h1>
          <p className="text-sm text-text-secondary">{t('quotes.intro')}</p>
        </div>
        {loaded && <NewQuoteButton canEdit={can('quotes.edit')} />}
      </div>
      {loaded && (
        <QuotesTable emptyText={t('quotes.emptyAll')} />
      )}
      <p className="text-xs text-text-tertiary">
        <Link href="/projects" className="text-accent hover:underline">
          {t('quotes.goProjects')}
        </Link>
      </p>
    </div>
  )
}
