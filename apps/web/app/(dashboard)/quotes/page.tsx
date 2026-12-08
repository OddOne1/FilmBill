'use client'

import * as React from 'react'
import Link from 'next/link'
import { usePermissions } from '@/hooks/use-permissions'
import { NewQuoteButton, QuotesTable } from '@/components/quotes/quotes-list'

/**
 * Documents → Quotes (Q1): every quote of the company, newest first, each
 * chain once at its latest version. A quote is made from a project's budget,
 * or (Q2) from nothing with New quote.
 */
export default function QuotesPage() {
  const { can, loaded } = usePermissions()
  if (loaded && !can('quotes.view')) {
    return (
      <div className="p-8">
        <h1 className="text-lg font-semibold text-text-primary">Quotes</h1>
        <p className="mt-2 text-sm text-text-secondary">
          Quotes are for the people who see budget prices: owners, admins, accountants and producers. An owner or administrator can change your role under Settings → Company → Members.
        </p>
      </div>
    )
  }
  return (
    <div className="max-w-6xl space-y-4 p-8">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <h1 className="text-lg font-semibold text-text-primary">Quotes</h1>
          <p className="text-sm text-text-secondary">
            To quote a budget, open the project, then its Quotes tab or the budget, and choose Create quote. For a rough quote before any budget, choose New quote.
          </p>
        </div>
        {loaded && <NewQuoteButton canEdit={can('quotes.edit')} />}
      </div>
      {loaded && (
        <QuotesTable
          emptyText="No quotes yet. Choose New quote, or open a project's budget and choose Create quote."
        />
      )}
      <p className="text-xs text-text-tertiary">
        <Link href="/projects" className="text-accent hover:underline">
          Go to the projects
        </Link>
      </p>
    </div>
  )
}
