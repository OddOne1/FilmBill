'use client'

import * as React from 'react'
import { api, ApiError } from '@/lib/api'
import {
  CompanySection,
  Field,
  SaveRow,
} from '@/components/settings/company-section'
import { usePermissions } from '@/hooks/use-permissions'
import { useCompanyStore } from '@/stores/company-store'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type { ArchiveDateBasis, BookkeepingMode, Company, VatTiming } from '@/types'

/**
 * Settings → Company → Accounting.
 *
 * **Every selector here is stored and read by nothing.** No calculation
 * consults them, no export looks at them, no document renders differently.
 * SCOPE §10 (D13) puts the behaviour in P6; the answers are collected now
 * because they are settled once, with a tax advisor, long before P6 needs them
 * — and a company that has already recorded "Ist-Versteuerung,
 * Kleinunternehmer" is a company whose first invoice can be right rather than
 * migrated.
 *
 * The screen says so, in the banner at the top. A settings page whose controls
 * secretly do nothing is the same bug as a notification category that gates
 * nothing (see Settings → Notifications): it is a false statement to the user,
 * and the fix is to say what is true rather than to hide the control.
 *
 * The option lists for the two placeholder selectors come from region packs
 * (CLAUDE.md rule 7), which do not exist yet — hence `PLACEHOLDER_*` below,
 * and hence those two being free strings server-side while the other three are
 * `Literal`s the API enforces.
 */

// The two Austrian terms keep their own names in both languages; the help
// sentences are messages.
const BOOKKEEPING: { value: BookkeepingMode; label: string; help: MessageKey }[] = [
  { value: 'ear', label: 'Einnahmen-Ausgaben-Rechnung', help: 'ac.ear' },
  { value: 'double_entry', label: 'Doppelte Buchführung', help: 'ac.double' },
]

const VAT: { value: VatTiming; label: string; help: MessageKey }[] = [
  { value: 'soll', label: 'Soll-Versteuerung', help: 'ac.soll' },
  { value: 'ist', label: 'Ist-Versteuerung', help: 'ac.ist' },
]

const ARCHIVE_BASIS: { value: ArchiveDateBasis; label: MessageKey; help: MessageKey }[] = [
  { value: 'invoice_date', label: 'ac.invoiceDate', help: 'ac.invoiceDateHelp' },
  { value: 'payment_date', label: 'ac.paymentDate', help: 'ac.paymentDateHelp' },
]

//: Stand-ins. The real lists arrive with the region packs (SCOPE §16), which is
//: also why these two are free strings in the API and not `Literal`s — pinning
//: today's options into the schema would make a region pack a migration.
const PLACEHOLDER_CHARTS: { value: string; label: MessageKey }[] = [
  { value: '', label: 'ac.notChosen' },
  { value: 'at_eakr', label: 'ac.chartEakr' },
  { value: 'at_skr03', label: 'ac.chartSkr' },
]

const PLACEHOLDER_EXPORTS: { value: string; label: MessageKey }[] = [
  { value: '', label: 'ac.notChosen' },
  { value: 'bmd_csv', label: 'ac.exportBmd' },
  { value: 'rzl_csv', label: 'ac.exportRzl' },
  { value: 'datev_csv', label: 'ac.exportDatev' },
]

export default function AccountingPage() {
  const t = useT()
  const ADVISOR_HINT = t('ac.advisor')
  const { can, loaded } = usePermissions()
  const activeCompanyId = useCompanyStore((state) => state.activeCompanyId)

  const [company, setCompany] = React.useState<Company | null>(null)
  const [saving, setSaving] = React.useState(false)
  const [saved, setSaved] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const allowed = loaded && can('company.settings.edit')

  React.useEffect(() => {
    if (!allowed) return
    let cancelled = false
    void (async () => {
      try {
        const loadedCompany = await api.get<Company>('/company')
        if (!cancelled) setCompany(loadedCompany)
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.detail : t('ac.loadFailed'))
        }
      }
    })()
    return () => {
      cancelled = true
    }
  }, [allowed, activeCompanyId, t])

  function set<K extends keyof Company>(key: K, value: Company[K]) {
    setCompany((prev) => (prev ? { ...prev, [key]: value } : prev))
    setSaved(false)
  }

  async function save(event: React.FormEvent) {
    event.preventDefault()
    if (!company) return
    setSaving(true)
    setSaved(false)
    setError(null)
    try {
      const updated = await api.patch<Company>('/company', {
        bookkeeping_mode: company.bookkeeping_mode,
        vat_timing: company.vat_timing,
        kleinunternehmer: company.kleinunternehmer,
        // Empty select means "not chosen", which is NULL — distinct from
        // "chose the first option", because the real option lists do not
        // exist yet and a stand-in must not look like a decision.
        chart_of_accounts_template: company.chart_of_accounts_template || null,
        export_format: company.export_format || null,
        archive_date_basis: company.archive_date_basis,
        month_approval_enabled: company.month_approval_enabled,
      })
      setCompany(updated)
      setSaved(true)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('ac.saveFailed'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <CompanySection
      title={t('ac.title')}
      group="accounting-tax"
      tab="/settings/company/accounting"
      description={t('ac.desc')}
    >
      <p className="mb-6 rounded-md border border-border bg-bg-secondary px-3 py-2 text-xs text-text-secondary">
        {t('ac.banner1')} <strong>{t('ac.banner2')}</strong>
        {t('ac.banner3')}
      </p>

      {!company ? (
        <p className="text-sm text-text-tertiary">
          {error ?? t('ac.loading')}
        </p>
      ) : (
        <form onSubmit={save} className="space-y-5">
          <Field label={t('ac.bookkeeping')} hint={ADVISOR_HINT}>
            <select
              value={company.bookkeeping_mode}
              onChange={(e) => set('bookkeeping_mode', e.target.value as BookkeepingMode)}
              className="h-9 rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary"
            >
              {BOOKKEEPING.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <span className="text-[11px] text-text-tertiary">
              {t(BOOKKEEPING.find((o) => o.value === company.bookkeeping_mode)?.help ?? 'ac.ear')}
            </span>
          </Field>

          <Field label={t('ac.vatTiming')} hint={ADVISOR_HINT}>
            <select
              value={company.vat_timing}
              onChange={(e) => set('vat_timing', e.target.value as VatTiming)}
              className="h-9 rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary"
            >
              {VAT.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <span className="text-[11px] text-text-tertiary">
              {t(VAT.find((o) => o.value === company.vat_timing)?.help ?? 'ac.soll')}
            </span>
          </Field>

          <label className="flex items-start gap-2">
            <input
              type="checkbox"
              checked={company.kleinunternehmer}
              onChange={(e) => set('kleinunternehmer', e.target.checked)}
              className="mt-0.5"
            />
            <span className="flex flex-col">
              <span className="text-xs font-medium text-text-secondary">
                Kleinunternehmer (§6 UStG 1994)
              </span>
              <span className="text-[11px] text-text-tertiary">
                {t('ac.klein')} {ADVISOR_HINT}
              </span>
            </span>
          </label>

          <Field label={t('ac.chart')} hint={ADVISOR_HINT}>
            <select
              value={company.chart_of_accounts_template ?? ''}
              onChange={(e) => set('chart_of_accounts_template', e.target.value || null)}
              className="h-9 rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary"
            >
              {PLACEHOLDER_CHARTS.map((option) => (
                <option key={option.value} value={option.value}>
                  {t(option.label)}
                </option>
              ))}
            </select>
            <span className="text-[11px] text-text-tertiary">
              {t('ac.chartHint')}
            </span>
          </Field>

          <Field label={t('ac.export')} hint={ADVISOR_HINT}>
            <select
              value={company.export_format ?? ''}
              onChange={(e) => set('export_format', e.target.value || null)}
              className="h-9 rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary"
            >
              {PLACEHOLDER_EXPORTS.map((option) => (
                <option key={option.value} value={option.value}>
                  {t(option.label)}
                </option>
              ))}
            </select>
            <span className="text-[11px] text-text-tertiary">
              {t('ac.exportHint')}
            </span>
          </Field>

          <Field label={t('ac.archive')} hint={ADVISOR_HINT}>
            <select
              value={company.archive_date_basis}
              onChange={(e) => set('archive_date_basis', e.target.value as ArchiveDateBasis)}
              className="h-9 rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary"
            >
              {ARCHIVE_BASIS.map((option) => (
                <option key={option.value} value={option.value}>
                  {t(option.label)}
                </option>
              ))}
            </select>
            <span className="text-[11px] text-text-tertiary">
              {t(ARCHIVE_BASIS.find((o) => o.value === company.archive_date_basis)?.help ?? 'ac.invoiceDateHelp')}
            </span>
          </Field>

          <label className="flex items-start gap-2">
            <input
              type="checkbox"
              checked={company.month_approval_enabled}
              onChange={(e) => set('month_approval_enabled', e.target.checked)}
              className="mt-0.5"
            />
            <span className="flex flex-col">
              <span className="text-xs font-medium text-text-secondary">
                {t('ac.approval')}
              </span>
              <span className="text-[11px] text-text-tertiary">
                {t('ac.approvalHint')} {ADVISOR_HINT}
              </span>
            </span>
          </label>

          <SaveRow saving={saving} saved={saved} error={error} />
        </form>
      )}
    </CompanySection>
  )
}
