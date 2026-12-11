'use client'

import * as React from 'react'
import { useUrlParam } from '@/lib/use-url-state'
import { AlertTriangle, Check, Loader2, Plus, ShieldQuestion } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { Input } from '@/components/ui/input'
import { CountrySelect } from '@/components/ui/country-select'
import { countryLabel } from '@/lib/countries'
import { CompanyCountryLink } from '@/components/settings/company-country-link'
import Link from 'next/link'
import { CompanySection, Field } from '@/components/settings/company-section'
import { usePermissions } from '@/hooks/use-permissions'
import { useCompanyStore } from '@/stores/company-store'
import { CodeText } from '@/components/shared/code-text'
import { useLocale, useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type {
  NoTaxCategoryOption,
  TaxIdCheckPolicy,
  Party,
  PartyPage,
  ResolvedRecipient,
  TaxClass,
  TaxCode,
  TaxOverrideKind,
  TaxProposal,
  TaxRule,
} from '@/types'
import { TAX_WARNING_NOTE_NOT_REVIEWED } from '@/types'

/**
 * Settings → Company → Tax.
 *
 * **This screen decides no tax.** Not the rate, not the treatment, not which
 * rule applies. Every answer in the "Test a case" tab comes from
 * `POST /company/tax/propose`, which runs the same `propose_tax` that P2's
 * finalize will run (CLAUDE.md rule 2). A rule evaluator in TypeScript would
 * be a second implementation of the thing that decides what goes on an
 * invoice, and the one on screen would be the one nobody tested against a
 * real region pack.
 *
 * It also never formats a rate into a sentence of its own: the proposal
 * arrives with `reasons` and `warnings` already written, so the explanation a
 * user reads is the explanation the engine produced.
 *
 * **Read by everyone, edited by owner and admin.** Reads are `company.view`
 * — a rate is printed on every document the company sends, and an accountant
 * or tax advisor who cannot see the table cannot check an invoice against it.
 * Editing needs `company.settings.edit`, so for everybody else the rows are
 * shown with a sentence saying why they cannot be changed rather than with a
 * dead button (rule 17c).
 */

type Tab = 'codes' | 'test' | 'id-checks'

/** The override kinds the screen offers, with the sentence that explains each. */
const OVERRIDE_CHOICES: {
  value: '' | TaxOverrideKind
  label: MessageKey
  help: MessageKey | null
}[] = [
  { value: '', label: 'tx.ov.none', help: null },
  { value: 'domestic_for_foreign_business', label: 'tx.ov.domestic', help: 'tx.ov.domesticHelp' },
  { value: 'code', label: 'tx.ov.code', help: 'tx.ov.codeHelp' },
]

export default function TaxPage() {
  const t = useT()
  // UI-3 part 5: the tab is held in the address.
  const [tab, setTab] = useUrlParam<Tab>('tab', 'codes', { allowed: ['codes', 'test', 'id-checks'] })

  return (
    <CompanySection
      title={t('tx.title')}
      group="accounting-tax"
      tab="/settings/company/tax"
      width="wide"
      description={t('tx.desc')}
      // Reading is `company.view`; the Codes tab gates its own editing.
      permission="company.view"
    >
      <p className="rounded-md border border-border bg-bg-secondary px-3 py-2 text-xs text-text-secondary">
        {t('tx.intro1')} <em>{t('tx.intro2')}</em>
        {t('tx.intro3')}
      </p>

      <div
        role="tablist"
        aria-label={t('tx.title')}
        className="mt-5 flex gap-1 border-b border-border"
      >
        {(
          [
            ['codes', t('tx.tab.codes')],
            ['test', t('tx.tab.test')],
            ['id-checks', t('tx.tab.ids')],
          ] as [Tab, string][]
        ).map(([value, label]) => (
          <button
            key={value}
            role="tab"
            type="button"
            aria-selected={tab === value}
            onClick={() => setTab(value)}
            className={
              tab === value
                ? 'border-b-2 border-accent px-3 py-2 text-sm font-medium text-text-primary'
                : 'border-b-2 border-transparent px-3 py-2 text-sm text-text-secondary hover:text-text-primary'
            }
          >
            {label}
          </button>
        ))}
      </div>

      {tab === 'codes' && <CodesTab />}
      {tab === 'test' && <TestTab />}
      {tab === 'id-checks' && <IdChecksTab />}
    </CompanySection>
  )
}

// ─── Codes: two sections, Rates and No-tax cases ────────────────────────────
//
// Two sections rather than one flat table, because they are two different
// things (Mathias, 2026-10-23). A RATE is what an item is labelled with, so it
// is a tax class and its code as a pair. A NO-TAX CASE is a property of a
// situation — this customer, this supply — so it has no class and is chosen as
// an override. Mixing them in one list made the shipped reverse-charge code
// look like something an item could be set to.

/** Whether this code is an unset rate: category `S`, 0 %, switched off. */
function needsARate(code: TaxCode): boolean {
  return !code.is_active && code.category === 'S' && code.rate === '0.0000'
}

function CodesTab() {
  const t = useT()
  const activeCompanyId = useCompanyStore((state) => state.activeCompanyId)
  const { can } = usePermissions()
  const canEdit = can('company.settings.edit')

  const [codes, setCodes] = React.useState<TaxCode[]>([])
  const [classes, setClasses] = React.useState<TaxClass[]>([])
  const [categories, setCategories] = React.useState<NoTaxCategoryOption[]>([])
  const [loading, setLoading] = React.useState(true)
  const [error, setError] = React.useState<string | null>(null)
  const [adding, setAdding] = React.useState<'rate' | 'no-tax' | null>(null)

  // `spinner` only on the FIRST load. A refresh after a save that flipped
  // `loading` would unmount this whole section, taking the row's own state
  // with it — including the notice the server just sent about what a rate
  // change means, which would appear for one frame and vanish.
  const refresh = React.useCallback(async (spinner = false) => {
    if (spinner) setLoading(true)
    try {
      const [loadedCodes, loadedClasses, loadedCategories] = await Promise.all([
        api.get<TaxCode[]>('/company/tax/codes'),
        api.get<TaxClass[]>('/company/tax/classes'),
        api.get<NoTaxCategoryOption[]>('/company/tax/no-tax-categories'),
      ])
      setCodes(loadedCodes)
      setClasses(loadedClasses)
      setCategories(loadedCategories)
      setError(null)
    } catch (err) {
      setError(
        err instanceof ApiError ? err.detail : t('tx.loadFailed'),
      )
    } finally {
      setLoading(false)
    }
  }, [t])

  React.useEffect(() => {
    void refresh(true)
    // Keyed on the active company: switching must not leave another
    // company's rates on screen.
  }, [activeCompanyId, refresh])

  const byId = React.useMemo(() => {
    const map = new Map<string, TaxCode>()
    codes.forEach((code) => map.set(code.id, code))
    return map
  }, [codes])

  // A no-tax case is a code no class points at. Derived rather than guessed
  // from the category, so a company's own rated code with no class — which
  // should not happen, and would otherwise vanish from the screen entirely —
  // still shows up somewhere a person can see it.
  const noTaxCases = React.useMemo(() => {
    const classed = new Set(classes.map((entry) => entry.code_id))
    return codes.filter((code) => !classed.has(code.id))
  }, [codes, classes])

  if (loading) {
    return (
      <div className="mt-6 flex items-center gap-2 p-4 text-sm text-text-tertiary">
        <Loader2 className="h-4 w-4 animate-spin" />
        {t('common.loading')}
      </div>
    )
  }

  if (error) {
    return (
      <p
        role="alert"
        className="mt-6 rounded-md border border-status-error/40 bg-status-error/10 px-3 py-2 text-sm text-status-error"
      >
        {error}
      </p>
    )
  }

  if (codes.length === 0) {
    // The state of a company with no country: the migration and the seeder
    // both skip it on purpose. Says what to do rather than showing nothing.
    return (
      <p
        data-testid="tax-codes-empty"
        className="mt-6 rounded-md border border-border px-3 py-4 text-sm text-text-secondary"
      >
        {t('tx.noCodes1')}{' '}
        <Link href="/settings/company" className="text-accent underline">
          {t('tx.noCodesLink')}
        </Link>{' '}
        {t('tx.noCodes2')}
      </p>
    )
  }

  return (
    <div className="mt-6 space-y-8">
      {!canEdit && (
        <p className="rounded-md border border-border bg-bg-secondary px-3 py-2 text-xs text-text-secondary">
          {t('tx.readOnly')}
        </p>
      )}

      <section>
        <SectionHeader
          title={t('tx.rates')}
          hint={t('tx.ratesHint')}
          action={
            canEdit ? (
              <button
                type="button"
                data-testid="tax-add-rate"
                onClick={() => setAdding('rate')}
                className="inline-flex items-center gap-1 rounded-md border border-border px-2.5 py-1.5 text-sm text-text-primary hover:bg-bg-hover"
              >
                <Plus className="h-3.5 w-3.5" /> {t('tx.addRate')}
              </button>
            ) : null
          }
        />
        <div className="mt-3 space-y-2">
          {classes.map((entry) => {
            const code = byId.get(entry.code_id)
            if (!code) return null
            return (
              <RateRow
                key={entry.id}
                taxClass={entry}
                code={code}
                canEdit={canEdit}
                onSaved={refresh}
              />
            )
          })}
        </div>
      </section>

      <section>
        <SectionHeader
          title={t('tx.noTax')}
          hint={t('tx.noTaxHint')}
          action={
            canEdit ? (
              <button
                type="button"
                data-testid="tax-add-no-tax-case"
                onClick={() => setAdding('no-tax')}
                className="inline-flex items-center gap-1 rounded-md border border-border px-2.5 py-1.5 text-sm text-text-primary hover:bg-bg-hover"
              >
                <Plus className="h-3.5 w-3.5" /> {t('tx.addNoTax')}
              </button>
            ) : null
          }
        />
        <div className="mt-3 space-y-2">
          {noTaxCases.map((code) => (
            <NoTaxRow
              key={code.id}
              code={code}
              categories={categories}
              canEdit={canEdit}
              onSaved={refresh}
            />
          ))}
        </div>
      </section>

      {adding === 'rate' && (
        <AddRateDialog
          onClose={() => setAdding(null)}
          onCreated={async () => {
            setAdding(null)
            await refresh()
          }}
        />
      )}
      {adding === 'no-tax' && (
        <AddNoTaxCaseDialog
          categories={categories}
          onClose={() => setAdding(null)}
          onCreated={async () => {
            setAdding(null)
            await refresh()
          }}
        />
      )}
    </div>
  )
}

function SectionHeader({
  title,
  hint,
  action,
}: {
  title: string
  hint: string
  action: React.ReactNode
}) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-border pb-2">
      <div>
        <h2 className="text-sm font-semibold text-text-primary">{title}</h2>
        <p className="mt-0.5 text-xs text-text-tertiary">{hint}</p>
      </div>
      {action}
    </div>
  )
}

/** The Activate / Deactivate control, and the 409 it may come back with.
 *
 *  Shared by both rows because the refusal is the interesting part and must
 *  read the same in both places: the server names what still points at the
 *  code, and showing a generic "could not save" instead would leave the user
 *  with nowhere to go. */
function ActivityButton({
  active,
  disabled,
  onToggle,
  testId,
}: {
  active: boolean
  disabled: boolean
  onToggle: (next: boolean) => Promise<void>
  testId: string
}) {
  const t = useT()
  const [busy, setBusy] = React.useState(false)
  return (
    <button
      type="button"
      data-testid={testId}
      disabled={disabled || busy}
      onClick={async () => {
        setBusy(true)
        try {
          await onToggle(!active)
        } finally {
          setBusy(false)
        }
      }}
      className="rounded-md border border-border px-2 py-1 text-xs text-text-secondary hover:bg-bg-hover disabled:opacity-50"
    >
      {busy ? '…' : active ? t('tx.deactivate') : t('tx.activate')}
    </button>
  )
}

function RateRow({
  taxClass,
  code,
  canEdit,
  onSaved,
}: {
  taxClass: TaxClass
  code: TaxCode
  canEdit: boolean
  onSaved: () => Promise<void>
}) {
  const t = useT()
  const [open, setOpen] = React.useState(false)
  const [label, setLabel] = React.useState(taxClass.label)
  const [rate, setRate] = React.useState(code.rate)
  const [saving, setSaving] = React.useState(false)
  const [message, setMessage] = React.useState<string | null>(null)
  const [notice, setNotice] = React.useState<string | null>(null)

  React.useEffect(() => {
    setLabel(taxClass.label)
    setRate(code.rate)
  }, [taxClass, code])

  const dirty = label !== taxClass.label || rate !== code.rate

  async function save() {
    setSaving(true)
    setMessage(null)
    setNotice(null)
    try {
      // Two requests, because a rate is two rows: the label belongs to the
      // class and the percentage to the code. The class goes first, so a
      // refused rate change does not leave the rename unsaved as well.
      if (label !== taxClass.label) {
        await api.patch(`/company/tax/classes/${taxClass.id}`, { label })
      }
      if (rate !== code.rate) {
        const updated = await api.patch<TaxCode>(
          `/company/tax/codes/${code.id}`,
          { rate },
        )
        // The server's own sentence about what a rate change means.
        setNotice(updated.notices[0] ?? null)
      }
      await onSaved()
    } catch (err) {
      setMessage(
        err instanceof ApiError ? err.detail : t('tx.rateSaveFailed'),
      )
    } finally {
      setSaving(false)
    }
  }

  async function toggle(next: boolean) {
    setMessage(null)
    try {
      // Through the CLASS, which switches the code with it: a rate is a 1:1
      // pair and one half off is a state nothing here could explain.
      await api.patch(`/company/tax/classes/${taxClass.id}`, {
        is_active: next,
      })
      await onSaved()
    } catch (err) {
      setMessage(
        err instanceof ApiError
          ? err.detail
          : t('tx.rateActiveFailed'),
      )
    }
  }

  return (
    <div className="rounded-md border border-border">
      <div className="flex items-center gap-3 px-3 py-2.5">
        <span className="w-28 font-mono text-sm text-text-primary">
          {code.code}
        </span>
        <span className="flex-1 truncate text-sm text-text-secondary">
          {taxClass.label}
          {taxClass.is_custom && (
            <span className="ml-2 text-xs text-text-tertiary">{t('tx.addedHere')}</span>
          )}
        </span>
        <span className="w-20 text-right font-mono text-sm text-text-primary">
          {code.rate} %
        </span>
        <span className="w-24 text-right text-xs">
          {taxClass.is_active ? (
            <span className="text-text-tertiary">{t('tx.active')}</span>
          ) : (
            <span className="text-status-warning">{t('tx.inactive')}</span>
          )}
        </span>
        {canEdit && (
          <>
            <button
              type="button"
              onClick={() => setOpen(!open)}
              className="rounded-md border border-border px-2 py-1 text-xs text-text-secondary hover:bg-bg-hover"
            >
              {t('tx.edit')}
            </button>
            <ActivityButton
              active={taxClass.is_active}
              disabled={false}
              onToggle={toggle}
              testId={`tax-rate-toggle-${code.code}`}
            />
          </>
        )}
      </div>

      {needsARate(code) && (
        <p
          data-testid={`tax-code-needs-rate-${code.code}`}
          className="border-t border-border bg-status-warning/10 px-3 py-2 text-xs text-status-warning"
        >
          {t('tx.needsRate')}
        </p>
      )}

      {message && (
        <p
          role="alert"
          data-testid={`tax-rate-error-${code.code}`}
          className="border-t border-border bg-status-error/10 px-3 py-2 text-sm text-status-error"
        >
          {message}
        </p>
      )}
      {notice && (
        <p
          data-testid={`tax-rate-notice-${code.code}`}
          className="border-t border-border bg-bg-secondary px-3 py-2 text-xs text-text-secondary"
        >
          {notice}
        </p>
      )}

      {open && canEdit && (
        <div className="space-y-4 border-t border-border p-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={t('tx.name')} hint={t('tx.nameHint')}>
              <Input
                value={label}
                onChange={(event) => setLabel(event.target.value)}
              />
            </Field>
            <Field label={t('tx.rateLabel')} hint={t('tx.rateHint')}>
              <Input
                value={rate}
                inputMode="decimal"
                onChange={(event) => setRate(event.target.value)}
              />
            </Field>
          </div>
          <p className="text-xs text-text-tertiary">
            <CodeText text={t('tx.codeFixed', { code: code.code })} />
          </p>
          <button
            type="button"
            onClick={() => void save()}
            disabled={saving || !dirty}
            className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60"
          >
            {saving ? t('settings.saving') : dirty ? t('tx.save') : t('tx.noChanges')}
          </button>
        </div>
      )}
    </div>
  )
}

function NoTaxRow({
  code,
  categories,
  canEdit,
  onSaved,
}: {
  code: TaxCode
  categories: NoTaxCategoryOption[]
  canEdit: boolean
  onSaved: () => Promise<void>
}) {
  const t = useT()
  const language = useLocale()
  const [open, setOpen] = React.useState(false)
  const [name, setName] = React.useState(code.name)
  const [notes, setNotes] = React.useState<Record<string, string>>(() => ({
    ...code.legal_notes,
  }))
  const [reviewed, setReviewed] = React.useState(code.notes_reviewed)
  const [saving, setSaving] = React.useState(false)
  const [message, setMessage] = React.useState<string | null>(null)

  React.useEffect(() => {
    setName(code.name)
    setNotes({ ...code.legal_notes })
    setReviewed(code.notes_reviewed)
  }, [code])

  const kind = categories.find((entry) => entry.category === code.category)
  const languages = Array.from(new Set(['de', 'en', ...Object.keys(notes)]))
  const dirty =
    name !== code.name ||
    reviewed !== code.notes_reviewed ||
    JSON.stringify(notes) !== JSON.stringify(code.legal_notes)

  async function save() {
    setSaving(true)
    setMessage(null)
    try {
      await api.patch(`/company/tax/codes/${code.id}`, {
        name,
        legal_notes: notes,
        notes_reviewed: reviewed,
      })
      await onSaved()
    } catch (err) {
      setMessage(
        err instanceof ApiError ? err.detail : t('tx.caseSaveFailed'),
      )
    } finally {
      setSaving(false)
    }
  }

  async function toggle(next: boolean) {
    setMessage(null)
    try {
      await api.patch(`/company/tax/codes/${code.id}`, { is_active: next })
      await onSaved()
    } catch (err) {
      setMessage(
        err instanceof ApiError
          ? err.detail
          : t('tx.caseActiveFailed'),
      )
    }
  }

  return (
    <div className="rounded-md border border-border">
      <div className="flex items-center gap-3 px-3 py-2.5">
        <span className="w-28 font-mono text-sm text-text-primary">
          {code.code}
        </span>
        <span className="flex-1 truncate text-sm text-text-secondary">
          {code.name}
        </span>
        <span className="w-56 truncate text-xs text-text-tertiary">
          {kind ? (kind.labels[language] ?? kind.labels.en ?? code.category) : code.category}
        </span>
        <span className="w-36 text-right text-xs">
          {Object.keys(code.legal_notes).length === 0 ? (
            <span className="text-text-tertiary">{t('tx.noNote')}</span>
          ) : code.notes_reviewed ? (
            <span className="inline-flex items-center gap-1 text-status-success">
              <Check className="h-3 w-3" /> {t('tx.noteReviewed')}
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 text-status-warning">
              <AlertTriangle className="h-3 w-3" /> {t('tx.noteNotReviewed')}
            </span>
          )}
        </span>
        <span className="w-20 text-right text-xs">
          {code.is_active ? (
            <span className="text-text-tertiary">{t('tx.active')}</span>
          ) : (
            <span className="text-status-warning">{t('tx.inactive')}</span>
          )}
        </span>
        {canEdit && (
          <>
            <button
              type="button"
              onClick={() => setOpen(!open)}
              className="rounded-md border border-border px-2 py-1 text-xs text-text-secondary hover:bg-bg-hover"
            >
              {t('tx.edit')}
            </button>
            <ActivityButton
              active={code.is_active}
              disabled={false}
              onToggle={toggle}
              testId={`tax-case-toggle-${code.code}`}
            />
          </>
        )}
      </div>

      {needsARate(code) && (
        <p
          data-testid={`tax-code-needs-rate-${code.code}`}
          className="border-t border-border bg-status-warning/10 px-3 py-2 text-xs text-status-warning"
        >
          {t('tx.needsRate')}
        </p>
      )}

      {message && (
        <p
          role="alert"
          data-testid={`tax-case-error-${code.code}`}
          className="border-t border-border bg-status-error/10 px-3 py-2 text-sm text-status-error"
        >
          {message}
        </p>
      )}

      {open && canEdit && (
        <div className="space-y-4 border-t border-border p-4">
          <Field label={t('tx.name')}>
            <Input
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
          </Field>
          <p className="text-xs text-text-tertiary">
            <CodeText text={t('tx.kindFixed', { category: code.category })} />
          </p>
          <div className="space-y-2">
            <p className="text-xs font-medium text-text-secondary">
              {t('tx.legalNote')}
            </p>
            {languages.map((lang) => (
              <Field key={lang} label={lang.toUpperCase()}>
                <Input
                  value={notes[lang] ?? ''}
                  placeholder={t('tx.noNotePh')}
                  onChange={(event) => {
                    const next = { ...notes }
                    if (event.target.value === '') delete next[lang]
                    else next[lang] = event.target.value
                    setNotes(next)
                  }}
                />
              </Field>
            ))}
          </div>
          <label className="flex items-start gap-2 text-sm text-text-secondary">
            <input
              type="checkbox"
              checked={reviewed}
              onChange={(event) => setReviewed(event.target.checked)}
              className="mt-0.5"
            />
            <span>
              {t('tx.reviewed')}
              <span className="block text-xs text-text-tertiary">
                {t('tx.reviewedHelp')}
              </span>
            </span>
          </label>
          <button
            type="button"
            onClick={() => void save()}
            disabled={saving || !dirty}
            className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60"
          >
            {saving ? t('settings.saving') : dirty ? t('tx.save') : t('tx.noChanges')}
          </button>
        </div>
      )}
    </div>
  )
}

/** The frame both dialogs share. Not a modal with a focus trap: these are two
 *  short forms, and a half-built dialog primitive is worse than a panel. */
function AddPanel({
  title,
  children,
  onClose,
}: {
  title: string
  children: React.ReactNode
  onClose: () => void
}) {
  const t = useT()
  return (
    <div
      role="dialog"
      aria-label={title}
      className="rounded-md border border-accent/40 bg-bg-secondary p-4"
    >
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold text-text-primary">{title}</h3>
        <button
          type="button"
          onClick={onClose}
          className="rounded-md border border-border px-2 py-1 text-xs text-text-secondary hover:bg-bg-hover"
        >
          {t('tx.cancel')}
        </button>
      </div>
      <div className="mt-4 space-y-4">{children}</div>
    </div>
  )
}

function AddRateDialog({
  onClose,
  onCreated,
}: {
  onClose: () => void
  onCreated: () => Promise<void>
}) {
  const t = useT()
  const [label, setLabel] = React.useState('')
  const [rate, setRate] = React.useState('')
  const [code, setCode] = React.useState('')
  const [saving, setSaving] = React.useState(false)
  const [message, setMessage] = React.useState<string | null>(null)

  async function create() {
    setSaving(true)
    setMessage(null)
    try {
      await api.post('/company/tax/rates', {
        label,
        rate,
        code: code.trim() || null,
      })
      await onCreated()
    } catch (err) {
      setMessage(
        err instanceof ApiError ? err.detail : t('tx.addRateFailed'),
      )
    } finally {
      setSaving(false)
    }
  }

  return (
    <AddPanel title={t('tx.addRate')} onClose={onClose}>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label={t('tx.name')} hint={t('tx.nameHint')}>
          <Input
            value={label}
            onChange={(event) => setLabel(event.target.value)}
          />
        </Field>
        <Field label={t('tx.rateLabel')} hint={t('tx.rateAboveZero')}>
          <Input
            value={rate}
            inputMode="decimal"
            onChange={(event) => setRate(event.target.value)}
          />
        </Field>
        <Field label={t('tx.codeOptional')} hint={t('tx.codeRateHint')}>
          <Input
            value={code}
            onChange={(event) => setCode(event.target.value.toUpperCase())}
          />
        </Field>
      </div>
      <p className="text-xs text-text-tertiary">
        <CodeText text={t('tx.rateExplain')} />
      </p>
      {message && (
        <p
          role="alert"
          data-testid="tax-add-rate-error"
          className="rounded-md border border-status-error/40 bg-status-error/10 px-3 py-2 text-sm text-status-error"
        >
          {message}
        </p>
      )}
      <button
        type="button"
        data-testid="tax-add-rate-submit"
        onClick={() => void create()}
        disabled={saving || !label.trim() || !rate.trim()}
        className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60"
      >
        {saving ? t('tx.adding') : t('tx.addRate')}
      </button>
    </AddPanel>
  )
}

function AddNoTaxCaseDialog({
  categories,
  onClose,
  onCreated,
}: {
  categories: NoTaxCategoryOption[]
  onClose: () => void
  onCreated: () => Promise<void>
}) {
  const t = useT()
  const language = useLocale()
  const [category, setCategory] = React.useState<string>('')
  const [label, setLabel] = React.useState('')
  const [code, setCode] = React.useState('')
  const [notes, setNotes] = React.useState<Record<string, string>>({})
  const [saving, setSaving] = React.useState(false)
  const [message, setMessage] = React.useState<string | null>(null)

  const chosen = categories.find((entry) => entry.category === category)

  async function create() {
    setSaving(true)
    setMessage(null)
    try {
      await api.post('/company/tax/no-tax-cases', {
        label,
        category,
        code: code.trim() || null,
        legal_notes: notes,
      })
      await onCreated()
    } catch (err) {
      setMessage(
        err instanceof ApiError ? err.detail : t('tx.addCaseFailed'),
      )
    } finally {
      setSaving(false)
    }
  }

  return (
    <AddPanel title={t('tx.addNoTax')} onClose={onClose}>
      <Field label={t('tx.kind')} hint={t('tx.kindHint')}>
        <select
          aria-label={t('tx.kind')}
          value={category}
          onChange={(event) => setCategory(event.target.value)}
          className="w-full rounded-md border border-border bg-bg-primary px-3 py-2 text-sm"
        >
          <option value="">{t('tx.chooseKind')}</option>
          {categories.map((entry) => (
            <option key={entry.category} value={entry.category}>
              {entry.category} — {entry.labels[language] ?? entry.labels.en}
            </option>
          ))}
        </select>
      </Field>
      {chosen && (
        <p
          data-testid="tax-no-tax-kind-help"
          className="rounded-md border border-border bg-bg-primary px-3 py-2 text-xs text-text-secondary"
        >
          <span className="block">{chosen.labels[language] ?? chosen.labels.en}</span>
          <span className="mt-1 block text-text-tertiary">
            {language === 'de' ? chosen.labels.en : chosen.labels.de}
          </span>
        </p>
      )}

      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t('tx.name')} hint={t('tx.caseNameHint')}>
          <Input
            value={label}
            onChange={(event) => setLabel(event.target.value)}
          />
        </Field>
        <Field label={t('tx.codeOptional')} hint={t('tx.codeCaseHint')}>
          <Input
            value={code}
            onChange={(event) => setCode(event.target.value.toUpperCase())}
          />
        </Field>
      </div>

      <div className="space-y-2">
        <p className="text-xs font-medium text-text-secondary">
          {t('tx.legalNote')}
        </p>
        {['de', 'en'].map((lang) => (
          <Field key={lang} label={lang.toUpperCase()}>
            <Input
              value={notes[lang] ?? ''}
              placeholder={t('tx.printedPh')}
              onChange={(event) => {
                const next = { ...notes }
                if (event.target.value === '') delete next[lang]
                else next[lang] = event.target.value
                setNotes(next)
              }}
            />
          </Field>
        ))}
      </div>

      <p
        data-testid="tax-no-tax-responsibility"
        className="rounded-md border border-status-warning/40 bg-status-warning/10 px-3 py-2 text-xs text-status-warning"
      >
        {t('tx.responsibility')}
      </p>

      {message && (
        <p
          role="alert"
          data-testid="tax-add-no-tax-error"
          className="rounded-md border border-status-error/40 bg-status-error/10 px-3 py-2 text-sm text-status-error"
        >
          {message}
        </p>
      )}
      <button
        type="button"
        data-testid="tax-add-no-tax-submit"
        onClick={() => void create()}
        disabled={saving || !label.trim() || !category}
        className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60"
      >
        {saving ? t('tx.adding') : t('tx.addNoTax')}
      </button>
    </AddPanel>
  )
}

// ─── Test a case ────────────────────────────────────────────────────────────

interface CaseDraft {
  buyer_country: string
  buyer_type: 'business' | 'private'
  buyer_vat_verified: boolean
  supply_kind: 'goods' | 'services'
  item_class: string
  item_override: '' | TaxOverrideKind
  item_override_code: string
  party_override: '' | TaxOverrideKind
  party_override_code: string
}

const EMPTY_CASE: CaseDraft = {
  buyer_country: 'AT',
  buyer_type: 'business',
  buyer_vat_verified: false,
  supply_kind: 'services',
  item_class: 'standard',
  item_override: '',
  item_override_code: '',
  party_override: '',
  party_override_code: '',
}

/** A translated sentence with **bold** spans and `code` spans. */
function RichText({ text }: { text: string }) {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/)
  return (
    <>
      {parts.map((part, index) =>
        part.startsWith('**') ? (
          <strong key={index}>{part.slice(2, -2)}</strong>
        ) : part.startsWith('`') ? (
          <span key={index} className="font-mono">
            {part.slice(1, -1)}
          </span>
        ) : (
          <React.Fragment key={index}>{part}</React.Fragment>
        ),
      )}
    </>
  )
}

function overrideBody(
  kind: '' | TaxOverrideKind,
  code: string,
): { kind: TaxOverrideKind; code?: string } | undefined {
  if (!kind) return undefined
  if (kind === 'code') return { kind, code }
  return { kind }
}

function TestTab() {
  const t = useT()
  const activeCompanyId = useCompanyStore((state) => state.activeCompanyId)
  const [draft, setDraft] = React.useState<CaseDraft>(EMPTY_CASE)
  // P1b: take the buyer from a real party instead of typing one.
  const [parties, setParties] = React.useState<Party[]>([])
  const [fromPartyId, setFromPartyId] = React.useState('')
  const [resolved, setResolved] = React.useState<ResolvedRecipient | null>(null)
  const [codes, setCodes] = React.useState<TaxCode[]>([])
  const [classes, setClasses] = React.useState<TaxClass[]>([])
  const [rules, setRules] = React.useState<TaxRule[]>([])
  const [proposal, setProposal] = React.useState<TaxProposal | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [pending, setPending] = React.useState(false)

  React.useEffect(() => {
    void (async () => {
      try {
        const [loadedCodes, loadedClasses, loadedRules] = await Promise.all([
          api.get<TaxCode[]>('/company/tax/codes'),
          api.get<TaxClass[]>('/company/tax/classes'),
          api.get<TaxRule[]>('/company/tax/rules'),
        ])
        setCodes(loadedCodes)
        setClasses(loadedClasses)
        setRules(loadedRules)
      } catch (err) {
        setError(
          err instanceof ApiError
            ? err.detail
            : t('tx.t.loadFailed'),
        )
      }
    })()
  }, [activeCompanyId, t])

  // The party list, for the "take the buyer from" selector. Loaded once —
  // a company has tens of customers, not thousands, and the selector is a
  // convenience rather than the search.
  React.useEffect(() => {
    void (async () => {
      try {
        const page = await api.get<PartyPage>('/parties?limit=200')
        setParties(page.parties)
      } catch {
        // No `parties.view`, or none yet. The selector simply does not
        // appear; the fields stay typeable.
        setParties([])
      }
    })()
  }, [activeCompanyId])

  // When a party is chosen, the buyer fields come from the API's RESOLVED
  // recipient — never from the party row, and never worked out here. A
  // department inherits its organisation's VAT ID and verified flag, and
  // only the resolver knows that.
  React.useEffect(() => {
    if (!fromPartyId) {
      setResolved(null)
      return
    }
    void (async () => {
      try {
        const answer = await api.get<ResolvedRecipient>(
          `/parties/${fromPartyId}/resolved`,
        )
        setResolved(answer)
        setDraft((current) => ({
          ...current,
          buyer_country: String(answer.tax_country.value ?? ''),
          buyer_type: answer.buyer_type === 'private' ? 'private' : 'business',
          buyer_vat_verified: Boolean(answer.vat_verified.value),
        }))
      } catch (err) {
        setResolved(null)
        setError(
          err instanceof ApiError
            ? err.detail
            : t('tx.t.contactFailed'),
        )
      }
    })()
  }, [fromPartyId, t])

  // The proposal, from the API, debounced. Every option change asks the
  // server — there is no local evaluation to fall back on, by design.
  React.useEffect(() => {
    setPending(true)
    const handle = setTimeout(async () => {
      try {
        setProposal(
          await api.post<TaxProposal>('/company/tax/propose', {
            buyer_country: draft.buyer_country || null,
            buyer_type: draft.buyer_type,
            buyer_vat_verified: draft.buyer_vat_verified,
            supply_kind: draft.supply_kind,
            item_class: draft.item_class,
            item_override: overrideBody(
              draft.item_override,
              draft.item_override_code,
            ),
            party_override: overrideBody(
              draft.party_override,
              draft.party_override_code,
            ),
          }),
        )
        setError(null)
      } catch (err) {
        setProposal(null)
        setError(
          err instanceof ApiError ? err.detail : t('tx.t.proposeFailed'),
        )
      } finally {
        setPending(false)
      }
    }, 250)
    return () => clearTimeout(handle)
  }, [draft, activeCompanyId, t])

  function set<K extends keyof CaseDraft>(key: K, value: CaseDraft[K]) {
    setDraft((current) => ({ ...current, [key]: value }))
  }

  // Only what can actually be proposed. A retired rate in the picker is a
  // selection whose only possible answer is `blocking`, and a retired no-tax
  // case as an override is the same — so neither is offered. Both halves have
  // to be active: the class and its code move together, and a disagreement
  // would be a bug worth not hiding.
  const activeClasses = React.useMemo(
    () =>
      classes.filter((entry) => entry.is_active && entry.code_is_active),
    [classes],
  )
  const activeCodes = React.useMemo(
    () => codes.filter((entry) => entry.is_active),
    [codes],
  )

  const ruleByPosition = React.useMemo(() => {
    const map = new Map<number, TaxRule>()
    rules.forEach((rule) => map.set(rule.position, rule))
    return map
  }, [rules])

  return (
    <div className="mt-6 grid gap-6 lg:grid-cols-2">
      <div className="space-y-4">
        <Field label={t('tx.t.seller')} hint={t('tx.t.sellerHint')}>
          <Input
            aria-label={t('tx.t.seller')}
            value={countryLabel(proposal?.seller_country)}
            placeholder={t('tx.t.notSet')}
            readOnly
            disabled
          />
        </Field>

        {parties.length > 0 && (
          <Field label={t('tx.t.fromContact')} hint={t('tx.t.fromContactHint')}>
            <select
              aria-label={t('tx.t.fromContact')}
              value={fromPartyId}
              onChange={(event) => setFromPartyId(event.target.value)}
              className="w-full rounded-md border border-border bg-bg-primary px-3 py-2 text-sm"
            >
              <option value="">{t('tx.t.byHand')}</option>
              {parties.map((entry) => (
                <option key={entry.id} value={entry.id}>
                  {entry.name} ({entry.type})
                </option>
              ))}
            </select>
          </Field>
        )}

        <Field
          label={t('tx.t.buyerCountry')}
          hint={resolved ? undefined : t('tx.t.buyerCountryHint')}
        >
          <CountrySelect
            aria-label={t('tx.t.buyerCountry')}
            allowEmpty
            value={draft.buyer_country}
            disabled={resolved !== null}
            onChange={(code) => set('buyer_country', code ?? '')}
          />
        </Field>
        {resolved && (
          <p
            data-testid="tax-buyer-from-party"
            className="rounded-md border border-border bg-bg-secondary px-3 py-2 text-xs text-text-secondary"
          >
            <RichText
              text={t('tx.t.fromParty', {
                name: String(resolved.names.organisation ?? resolved.names[resolved.own_level]),
                country: countryLabel(resolved.tax_country.value as string | null) || '—',
                countrySource: resolved.tax_country.source ?? t('tx.t.nowhere'),
                vatId: String(resolved.vat_id.value ?? '—'),
                vatSource: resolved.vat_id.source ?? t('tx.t.nowhere'),
                verified: resolved.vat_verified.value ? t('tx.t.verified') : t('tx.t.notVerified'),
                buyerType: resolved.buyer_type,
              })}
            />
          </p>
        )}

        <Field label={t('tx.t.buyer')}>
          <select
            aria-label={t('tx.t.buyer')}
            value={draft.buyer_type}
            disabled={resolved !== null}
            onChange={(event) =>
              set('buyer_type', event.target.value as 'business' | 'private')
            }
            className="w-full rounded-md border border-border bg-bg-primary px-3 py-2 text-sm"
          >
            <option value="business">{t('tx.t.business')}</option>
            <option value="private">{t('tx.t.private')}</option>
          </select>
        </Field>

        <label className="flex items-start gap-2 text-sm text-text-secondary">
          <input
            type="checkbox"
            checked={draft.buyer_vat_verified}
            disabled={draft.buyer_type !== 'business' || resolved !== null}
            onChange={(event) => set('buyer_vat_verified', event.target.checked)}
            className="mt-0.5"
          />
          <span>
            {t('tx.t.vatVerified')}
            <span className="block text-xs text-text-tertiary">
              {draft.buyer_type === 'business'
                ? t('tx.t.vatNeeds')
                : t('tx.t.vatPrivate')}
            </span>
          </span>
        </label>

        <Field label={t('tx.t.supply')}>
          <select
            aria-label={t('tx.t.supply')}
            value={draft.supply_kind}
            onChange={(event) =>
              set('supply_kind', event.target.value as 'goods' | 'services')
            }
            className="w-full rounded-md border border-border bg-bg-primary px-3 py-2 text-sm"
          >
            <option value="services">{t('tx.t.services')}</option>
            <option value="goods">{t('tx.t.goods')}</option>
          </select>
        </Field>

        <Field label={t('tx.t.itemClass')} hint={t('tx.t.itemClassHint')}>
          <select
            aria-label={t('tx.t.itemClass')}
            value={draft.item_class}
            onChange={(event) => set('item_class', event.target.value)}
            className="w-full rounded-md border border-border bg-bg-primary px-3 py-2 text-sm"
          >
            {activeClasses.length === 0 && (
              <option value="standard">standard</option>
            )}
            {activeClasses.map((entry) => (
              <option key={entry.key} value={entry.key}>
                {entry.label} — {entry.code}, {entry.rate} %
              </option>
            ))}
          </select>
        </Field>

        <OverrideField
          label={t('tx.t.itemOverride')}
          kind={draft.item_override}
          code={draft.item_override_code}
          codes={activeCodes}
          onKind={(value) => set('item_override', value)}
          onCode={(value) => set('item_override_code', value)}
        />
        <OverrideField
          label={t('tx.t.contactOverride')}
          kind={draft.party_override}
          code={draft.party_override_code}
          codes={activeCodes}
          onKind={(value) => set('party_override', value)}
          onCode={(value) => set('party_override_code', value)}
        />
      </div>

      <div>
        {error && (
          <p
            role="alert"
            className="rounded-md border border-status-error/40 bg-status-error/10 px-3 py-2 text-sm text-status-error"
          >
            {error}
          </p>
        )}
        {!error && proposal === null && (
          <div className="flex items-center gap-2 p-4 text-sm text-text-tertiary">
            <Loader2 className="h-4 w-4 animate-spin" />
            {t('tx.t.asking')}
          </div>
        )}
        {proposal && (
          <ProposalPanel
            proposal={proposal}
            pending={pending}
            ruleByPosition={ruleByPosition}
          />
        )}
      </div>
    </div>
  )
}

function OverrideField({
  label,
  kind,
  code,
  codes,
  onKind,
  onCode,
}: {
  label: string
  kind: '' | TaxOverrideKind
  code: string
  codes: TaxCode[]
  onKind: (value: '' | TaxOverrideKind) => void
  onCode: (value: string) => void
}) {
  const t = useT()
  const choice = OVERRIDE_CHOICES.find((entry) => entry.value === kind)
  return (
    <div className="space-y-2">
      <Field label={label} hint={choice?.help ? t(choice.help) : undefined}>
        <select
          aria-label={label}
          value={kind}
          onChange={(event) => onKind(event.target.value as '' | TaxOverrideKind)}
          className="w-full rounded-md border border-border bg-bg-primary px-3 py-2 text-sm"
        >
          {OVERRIDE_CHOICES.map((entry) => (
            <option key={entry.value} value={entry.value}>
              {t(entry.label)}
            </option>
          ))}
        </select>
      </Field>
      {kind === 'code' && (
        <Field label={t('tx.t.taxCode', { label })}>
          <select
            aria-label={t('tx.t.taxCode', { label })}
            value={code}
            onChange={(event) => onCode(event.target.value)}
            className="w-full rounded-md border border-border bg-bg-primary px-3 py-2 text-sm"
          >
            <option value="">{t('tx.t.pickCode')}</option>
            {codes.map((entry) => (
              <option key={entry.id} value={entry.code}>
                {entry.code} — {entry.name}
              </option>
            ))}
          </select>
        </Field>
      )}
    </div>
  )
}

function ProposalPanel({
  proposal,
  pending,
  ruleByPosition,
}: {
  proposal: TaxProposal
  pending: boolean
  ruleByPosition: Map<number, TaxRule>
}) {
  const t = useT()
  const rule =
    proposal.applied_rule_position === null ||
    proposal.applied_rule_position === undefined
      ? undefined
      : ruleByPosition.get(proposal.applied_rule_position)

  return (
    <div
      data-testid="tax-proposal"
      className={
        pending
          ? 'rounded-md border border-border p-4 opacity-60'
          : 'rounded-md border border-border p-4'
      }
    >
      {proposal.blocking ? (
        <p
          data-testid="tax-proposal-blocked"
          className="flex items-start gap-2 text-sm font-medium text-status-error"
        >
          <ShieldQuestion className="mt-0.5 h-4 w-4 shrink-0" />
          {t('tx.t.blocked')}
        </p>
      ) : (
        <>
          <p className="text-xs uppercase tracking-wide text-text-tertiary">
            {proposal.treatment_label}
          </p>
          <p className="mt-1 text-2xl font-semibold text-text-primary">
            <span className="font-mono">{proposal.code}</span>{' '}
            <span className="text-base font-normal text-text-secondary">
              {proposal.rate} %
            </span>
          </p>
        </>
      )}

      {proposal.legal_note && (
        <p className="mt-3 rounded-md border border-border bg-bg-secondary px-3 py-2 text-sm text-text-secondary">
          “{proposal.legal_note}”
          {proposal.warnings.some(
            (warning) => warning.code === TAX_WARNING_NOTE_NOT_REVIEWED,
          ) && (
            <span className="mt-1 block text-xs text-status-warning">
              {t('tx.t.notReviewed')}
            </span>
          )}
        </p>
      )}

      {proposal.applied_rule && (
        <p className="mt-3 text-sm text-text-secondary">
          {proposal.applied_rule.startsWith('override:') ? (
            <RichText
              text={t('tx.t.decidedBy', {
                which: proposal.applied_rule === 'override:item' ? t('tx.t.itemWord') : t('tx.t.contactWord'),
              })}
            />
          ) : (
            <RichText
              text={t('tx.t.decidedRule', {
                position: String(proposal.applied_rule_position),
                name: rule?.name ?? proposal.applied_rule ?? '',
              })}
            />
          )}
        </p>
      )}

      {proposal.would_have_applied && (
        <div
          data-testid="tax-would-have-applied"
          className="mt-3 rounded-md border border-status-warning/40 bg-status-warning/10 px-3 py-2 text-sm text-status-warning"
        >
          <p className="font-medium">
            <RichText
              text={t('tx.t.without', {
                code: proposal.would_have_applied.code ?? '',
                rate: proposal.would_have_applied.rate ?? '',
                label: proposal.would_have_applied.treatment_label ?? '',
              })}
            />
          </p>
          {proposal.would_have_applied.applied_rule_position !== null && (
            <p className="mt-0.5 text-xs">
              {t('tx.t.ruleLine', {
                position: proposal.would_have_applied.applied_rule_position ?? '',
                name: proposal.would_have_applied.applied_rule ?? '',
              })}
            </p>
          )}
        </div>
      )}

      {proposal.warnings.length > 0 && (
        <ul className="mt-3 space-y-2">
          {proposal.warnings.map((warning) => (
            <li
              key={warning.code}
              data-testid={`tax-warning-${warning.code}`}
              className="flex items-start gap-2 rounded-md border border-status-warning/40 bg-status-warning/10 px-3 py-2 text-sm text-status-warning"
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>
                {warning.text}
                <CompanyCountryLink code={warning.code} />
              </span>
            </li>
          ))}
        </ul>
      )}

      {proposal.reasons.length > 0 && (
        <>
          <p className="mt-4 text-xs font-medium uppercase tracking-wide text-text-tertiary">
            {t('tx.t.how')}
          </p>
          <ol className="mt-1 space-y-1 text-sm text-text-secondary">
            {proposal.reasons.map((reason, index) => (
              <li key={index}>{reason}</li>
            ))}
          </ol>
        </>
      )}
    </div>
  )
}


// ─── How often tax identifiers are re-checked (P1b-2) ──────────────────────

/**
 * The check policy.
 *
 * **The choices and the defaults come from the API**, not from constants
 * here. A screen offering an interval the server refuses is a form that
 * fails on save for no visible reason, and a "(default)" label that drifts
 * from the actual default is worse than none.
 *
 * The validation message is shown verbatim. It does the arithmetic for the
 * one mistake somebody actually makes — an age limit shorter than the
 * interval — and saying "invalid combination" instead would leave them
 * guessing which half to change.
 */
function IdChecksTab() {
  const t = useT()
  const activeCompanyId = useCompanyStore((state) => state.activeCompanyId)
  const canEdit = usePermissions().can('company.settings.edit')

  const [policy, setPolicy] = React.useState<TaxIdCheckPolicy | null>(null)
  const [offsets, setOffsets] = React.useState('')
  const [interval, setInterval] = React.useState<string>('')
  const [maxAge, setMaxAge] = React.useState('')
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [saved, setSaved] = React.useState(false)

  const load = React.useCallback(async () => {
    try {
      const body = await api.get<TaxIdCheckPolicy>(
        '/company/tax/id-check-policy',
      )
      setPolicy(body)
      setOffsets(body.initial_check_offsets.join(', '))
      setInterval(
        body.recheck_interval_days === null
          ? 'off'
          : String(body.recheck_interval_days),
      )
      setMaxAge(
        body.max_check_age_days === null ? '' : String(body.max_check_age_days),
      )
      setError(null)
    } catch (err) {
      setError(
        err instanceof ApiError ? err.detail : t('tx.i.loadFailed'),
      )
    }
  }, [t])

  React.useEffect(() => {
    void load()
  }, [activeCompanyId, load])

  async function save() {
    setSaving(true)
    setError(null)
    setSaved(false)
    try {
      const body = await api.patch<TaxIdCheckPolicy>(
        '/company/tax/id-check-policy',
        {
          initial_check_offsets: offsets
            .split(',')
            .map((part) => part.trim())
            .filter(Boolean)
            .map((part) => Number(part)),
          recheck_interval_days: interval === 'off' ? null : Number(interval),
          max_check_age_days: maxAge.trim() ? Number(maxAge) : null,
        },
      )
      setPolicy(body)
      setSaved(true)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('tx.i.saveFailed'))
    } finally {
      setSaving(false)
    }
  }

  if (!policy) {
    return (
      <div className="mt-6">
        {error ? (
          <p role="alert" data-testid="id-checks-error" className="text-sm text-status-error">
            {error}
          </p>
        ) : (
          <p className="text-sm text-text-tertiary">{t('common.loading')}</p>
        )}
      </div>
    )
  }

  // `defaults` and `interval_choices` are optional in the generated schema
  // (they have server-side defaults), so they are read defensively. The
  // first version dereferenced `policy.defaults` directly and the resulting
  // TypeError was an UNHANDLED error that broke the React tree for the
  // whole test file — a test two describes away timed out instead, which is
  // the least helpful possible symptom.
  const defaults = (policy.defaults ?? {}) as Record<string, unknown>
  const choices = policy.interval_choices ?? [7, 30, 90, 180, 365, null]

  return (
    <div className="mt-6 max-w-xl space-y-5" data-testid="id-checks-tab">
      <p className="text-sm text-text-secondary">
        {t('tx.i.intro1')} <strong>{t('tx.i.intro2')}</strong>
        {t('tx.i.intro3')}
      </p>

      <Field
        label={t('tx.i.first')}
        hint={t('tx.i.firstHint', {
          default: (defaults.initial_check_offsets as number[])?.join(', ') ?? '0, 1, 7',
        })}
      >
        <Input
          aria-label={t('tx.i.first')}
          value={offsets}
          disabled={!canEdit}
          onChange={(event) => setOffsets(event.target.value)}
        />
      </Field>

      <Field
        label={t('tx.i.every')}
        hint={t('tx.i.everyHint', { days: String(defaults.recheck_interval_days ?? 90) })}
      >
        <select
          aria-label={t('tx.i.every')}
          value={interval}
          disabled={!canEdit}
          onChange={(event) => setInterval(event.target.value)}
          className="w-full rounded-md border border-border bg-bg-primary px-3 py-2 text-sm"
        >
          {choices.map((choice) => (
            <option key={String(choice)} value={choice === null ? 'off' : String(choice)}>
              {choice === null ? t('tx.i.off') : t('tx.i.days', { count: choice })}
            </option>
          ))}
        </select>
      </Field>

      <Field
        label={t('tx.i.counts')}
        hint={t('tx.i.countsHint', { days: String(defaults.max_check_age_days ?? 180) })}
      >
        <Input
          aria-label={t('tx.i.counts')}
          value={maxAge}
          disabled={!canEdit}
          placeholder={t('tx.i.forever')}
          onChange={(event) => setMaxAge(event.target.value)}
        />
      </Field>

      {error && (
        <p
          role="alert"
          data-testid="id-checks-error"
          className="rounded-md border border-status-error/40 bg-status-error/10 px-3 py-2 text-sm text-status-error"
        >
          {error}
        </p>
      )}
      {saved && !error && (
        <p data-testid="id-checks-saved" className="text-sm text-status-success">
          {t('settings.saved')}
        </p>
      )}

      {canEdit ? (
        <button
          type="button"
          data-testid="id-checks-save"
          onClick={() => void save()}
          disabled={saving}
          className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60"
        >
          {saving ? t('settings.saving') : t('tx.save')}
        </button>
      ) : (
        <p className="text-xs text-text-secondary">
          {t('tx.i.readOnly')}
        </p>
      )}
    </div>
  )
}
