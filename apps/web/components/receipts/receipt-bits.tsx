'use client'

import * as React from 'react'
import { useT } from '@/components/shared/i18n-provider'
import { cn } from '@/lib/utils'
import type { MessageKey } from '@/lib/i18n/keys'
import type { Receipt } from './receipts-api'

export const PAID_BY_LABEL: Record<NonNullable<Receipt['paid_by']>, MessageKey> = {
  company_card: 'receipts.paid.companyCard',
  cash: 'receipts.paid.cash',
  own_pocket: 'receipts.paid.ownPocket',
}

export const STATUS_LABEL: Record<Receipt['status'], MessageKey> = {
  open: 'receipts.status.open',
  filed: 'receipts.status.filed',
  done: 'receipts.status.done',
}

export const FIELD =
  'h-10 w-full rounded-lg border border-border bg-bg-secondary px-3 text-sm text-text-primary focus:border-border-focus focus:outline-none'

export function Labelled({ label, hint, htmlFor, children }: { label: string; hint?: string; htmlFor: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={htmlFor} className="text-sm font-medium text-text-secondary">
        {label}
      </label>
      {children}
      {hint && <p className="text-xs text-text-tertiary">{hint}</p>}
    </div>
  )
}

export function Chip({ tone, children }: { tone: 'plain' | 'warn' | 'good'; children: React.ReactNode }) {
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-full px-2 py-0.5 text-xs',
        tone === 'plain' && 'bg-bg-tertiary text-text-secondary',
        tone === 'warn' && 'bg-status-warning/10 text-status-warning',
        tone === 'good' && 'bg-status-success/10 text-status-success',
      )}
    >
      {children}
    </span>
  )
}

export function StatusChips({ receipt }: { receipt: Receipt }) {
  const t = useT()
  return (
    <>
      <Chip tone={receipt.status === 'open' ? 'warn' : 'good'}>{t(STATUS_LABEL[receipt.status])}</Chip>
      {receipt.paid_by && <Chip tone="plain">{t(PAID_BY_LABEL[receipt.paid_by])}</Chip>}
      {receipt.paid_by === 'own_pocket' && (
        <Chip tone={receipt.paid_back ? 'good' : 'warn'}>{t(receipt.paid_back ? 'receipts.paidBack.yes' : 'receipts.paidBack.no')}</Chip>
      )}
      {receipt.same_file_count > 1 && <Chip tone="warn">{t('receipts.sameFile')}</Chip>}
    </>
  )
}
