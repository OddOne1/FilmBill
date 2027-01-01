'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { api, ApiError } from '@/lib/api'
import { Input } from '@/components/ui/input'
import { CountrySelect } from '@/components/ui/country-select'
import { countryLabel } from '@/lib/countries'
import {
  CompanySection,
  Field,
  SaveRow,
} from '@/components/settings/company-section'
import { usePermissions } from '@/hooks/use-permissions'
import { ReminderForm } from '@/components/tasks/reminder-form'
import { useCompanyStore } from '@/stores/company-store'
import { ITEM_KINDS, kindLabel } from '@/lib/item-kinds'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import { SETTINGS_SECTION_TITLE } from '@/components/settings/settings-page'
import type { MessageKey } from '@/lib/i18n/keys'
import type { Company, CompanyProductionFee, CompanyUpdate, CountryChangePlan, ItemKind } from '@/types'

/**
 * Settings → Company → General.
 *
 * The fields that end up printed on an invoice. That is why they are columns
 * on `Company` rather than a settings blob — a finalized document snapshots
 * them (CLAUDE.md rule 4) — and why this screen is the one P0b-1's acceptance
 * was missing: it shipped `POST /companies` and `PATCH /company` with no way
 * to reach either, so its own walkthrough had to go through Swagger.
 *
 * Reloads the switcher after a save, because the legal or trading name is what
 * the switcher shows: without it the top bar keeps the old name until the next
 * full page load, which reads as the save not having worked.
 */

const FIELDS: { key: keyof CompanyUpdate; hint?: boolean }[] = [
  { key: 'legal_name', hint: true },
  { key: 'trading_name', hint: true },
  { key: 'legal_form', hint: true },
  { key: 'register_number', hint: true },
  { key: 'register_court', hint: true },
  { key: 'managing_directors', hint: true },
  { key: 'vat_id', hint: true },
  { key: 'tax_number', hint: true },
  { key: 'address_street' },
  { key: 'address_zip' },
  { key: 'address_city' },
  { key: 'email' },
  { key: 'phone' },
  { key: 'website' },
  { key: 'default_currency', hint: true },
  { key: 'default_language', hint: true },
  { key: 'timezone', hint: true },
]

//: The columns the API declares NOT NULL. Blanking one of these is a
//: refusal, not a null — see `save` below.
const NOT_NULL = new Set([
  'legal_name',
  'default_currency',
  'default_language',
  'timezone',
])

type MapProvider = 'both' | 'google' | 'osm'

function asMapProvider(value: string | null | undefined): MapProvider {
  return value === 'google' || value === 'osm' ? value : 'both'
}

/** The twelve month names in the reader's language; the value stays 1–12. */
function monthNames(locale: string): string[] {
  return Array.from({ length: 12 }, (_, index) =>
    new Date(2000, index, 1).toLocaleDateString(locale, { month: 'long' }),
  )
}

export default function CompanyGeneralPage() {
  const t = useT()
  const locale = useIntlLocale()
  const { can, loaded } = usePermissions()
  const reload = useCompanyStore((state) => state.load)
  const activeCompanyId = useCompanyStore((state) => state.activeCompanyId)

  const [values, setValues] = React.useState<Record<string, string>>({})
  const [fiscalMonth, setFiscalMonth] = React.useState(1)
  // Q1: how long a new quote is valid, in days.
  const [quoteDays, setQuoteDays] = React.useState('30')
  // UI-2: `en` or `en+de`. Saved with the form; never rewrites a name.
  const [alsoGerman, setAlsoGerman] = React.useState(false)
  // D382: the maps printed on call sheets. Screens show both links.
  const [mapProvider, setMapProvider] = React.useState<MapProvider>('both')
  const [saving, setSaving] = React.useState(false)
  const [saved, setSaved] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const allowed = loaded && can('company.settings.edit')
  const [country, setCountry] = React.useState<string | null>(null)
  const [changingCountry, setChangingCountry] = React.useState(false)
  // UI-3 part 4: a company with no country picks it from a dropdown; the
  // choice opens the same dialog, with the plan, preselected.
  const [firstChoice, setFirstChoice] = React.useState('')
  // Only a LOADED company without a country gets the dropdown — not one
  // still loading, which would flash the first-time field.
  const [companyLoaded, setCompanyLoaded] = React.useState(false)
  const changeButton = React.useRef<HTMLButtonElement>(null)

  React.useEffect(() => {
    if (!allowed) return
    let cancelled = false
    void (async () => {
      try {
        const company = await api.get<Company>('/company')
        if (cancelled) return
        const next: Record<string, string> = {}
        for (const { key } of FIELDS) {
          const value = company[key as keyof Company]
          next[key as string] = typeof value === 'string' ? value : ''
        }
        setValues(next)
        setCountry(company.address_country ?? null)
        setCompanyLoaded(true)
        setFiscalMonth(company.fiscal_year_start_month)
        setQuoteDays(String(company.quote_valid_days ?? 30))
        setAlsoGerman(company.item_name_languages === 'en+de')
        setMapProvider(asMapProvider(company.map_provider))
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.detail : t('cg.loadFailed'))
        }
      }
    })()
    return () => {
      cancelled = true
    }
    // Re-reads when the active company changes — otherwise switching company
    // would leave the previous company's VAT ID in the form, which is the one
    // mistake on this screen that nobody would notice until an invoice went
    // out.
  }, [allowed, activeCompanyId, t])

  async function save(event: React.FormEvent) {
    event.preventDefault()
    setSaving(true)
    setSaved(false)
    setError(null)
    try {
      // An empty box is sent as `null`, not `""`. The columns are nullable
      // and the two are not the same thing: a company with
      // `trading_name: ""` renders an empty line where a name should be,
      // while `null` means "there isn't one" and renders nothing.
      //
      // The four NOT NULL columns are omitted instead when blank, so a
      // cleared box is refused by the server rather than sent as a null the
      // database cannot store. The browser also marks `legal_name` required;
      // this is the half that holds when the browser is bypassed.
      const body: Record<string, unknown> = {
        fiscal_year_start_month: fiscalMonth,
        item_name_languages: alsoGerman ? 'en+de' : 'en',
        map_provider: mapProvider,
      }
      if (/^\d+$/.test(quoteDays.trim())) body.quote_valid_days = Number(quoteDays.trim())
      for (const { key } of FIELDS) {
        const name = key as string
        const raw = (values[name] ?? '').trim()
        if (raw !== '') {
          body[name] = raw
        } else if (!NOT_NULL.has(name)) {
          body[name] = null
        }
      }
      await api.patch<Company>('/company', body)
      setSaved(true)
      // The switcher shows the trading or legal name, so it has to be told.
      await reload(activeCompanyId)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cg.saveFailed'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <CompanySection
      title={t('cg.title')}
      group="company"
      tab="/settings/company"
      description={t('cg.desc')}
    >
      <form onSubmit={save} className="space-y-6">
        <div className="grid gap-4 sm:grid-cols-2">
          {FIELDS.map(({ key, hint }) => (
            <Field
              key={key as string}
              label={t(`cg.f.${key as string}` as MessageKey)}
              hint={hint ? t(`cg.h.${key as string}` as MessageKey) : undefined}
            >
              <Input
                value={values[key as string] ?? ''}
                onChange={(e) =>
                  setValues((prev) => ({ ...prev, [key as string]: e.target.value }))
                }
                required={key === 'legal_name'}
              />
            </Field>
          ))}

          {/* The country is NOT an ordinary text box, because it decides
              which tax rates this company has. It used to be one, and that
              was the bug: typing over it changed the country and installed
              nothing, so a company that corrected DE to AT kept German rates
              and every invoice carried the wrong one. It now goes through a
              dialog that shows exactly what will happen first. */}
          {country || !companyLoaded ? (
            <Field label={t('cg.country')} hint={t('cg.countryHint')}>
              <div className="flex items-center gap-2">
                <Input
                  aria-label={t('cg.country')}
                  value={countryLabel(country)}
                  placeholder={t('cg.notSet')}
                  readOnly
                  disabled
                />
                {companyLoaded && (
                <button
                  ref={changeButton}
                  type="button"
                  data-testid="company-change-country"
                  onClick={() => {
                    setFirstChoice('')
                    setChangingCountry(true)
                  }}
                  className="shrink-0 rounded-md border border-border px-2.5 py-1.5 text-sm text-text-primary hover:bg-bg-hover"
                >
                  {t('cg.change')}
                </button>
                )}
              </div>
            </Field>
          ) : (
            <Field label={t('cg.country')} hint={t('cg.countryFirstHint')}>
              <CountrySelect
                aria-label={t('cg.country')}
                allowEmpty
                value={firstChoice}
                onChange={(code) => {
                  if (!code) return
                  setFirstChoice(code)
                  setChangingCountry(true)
                }}
              />
            </Field>
          )}

          <Field label={t('cg.fiscal')} hint={t('cg.fiscalHint')}>
            <select
              value={fiscalMonth}
              onChange={(e) => setFiscalMonth(Number(e.target.value))}
              className="h-9 rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary"
            >
              {monthNames(locale).map((month, index) => (
                <option key={index} value={index + 1}>
                  {month}
                </option>
              ))}
            </select>
          </Field>

          <Field label={t('cg.validFor')} hint={t('cg.validHint')}>
            <div className="flex items-center gap-2">
              <Input
                aria-label={t('cg.validFor')}
                inputMode="numeric"
                value={quoteDays}
                onChange={(e) => setQuoteDays(e.target.value)}
                className="w-24"
              />
              <span className="text-sm text-text-secondary">{t('cg.days')}</span>
            </div>
          </Field>

          <Field label={t('cg.map')} hint={t('cg.mapHint')}>
            <select
              aria-label={t('cg.map')}
              data-testid="company-map-provider"
              value={mapProvider}
              onChange={(e) => setMapProvider(asMapProvider(e.target.value))}
              className="h-9 rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary"
            >
              <option value="both">{t('maps.both')}</option>
              <option value="google">{t('maps.google')}</option>
              <option value="osm">{t('maps.osm')}</option>
            </select>
          </Field>

          <Field label={t('cg.itemNames')} hint={t('cg.itemNamesHint')}>
            <label className="flex items-center gap-2 text-sm text-text-primary">
              <input
                type="checkbox"
                data-testid="company-also-german"
                checked={alsoGerman}
                onChange={(e) => setAlsoGerman(e.target.checked)}
              />
              {t('cg.alsoGerman')}
            </label>
          </Field>
        </div>

        {/* The logo belongs here and is not here yet. Said out loud rather
            than left as a gap somebody has to notice: per-company branding is
            P4's, with the document layout work it exists for, and SCOPE keeps
            it there deliberately. */}
        <p className="rounded-md border border-border bg-bg-secondary px-3 py-2 text-xs text-text-tertiary">
          {t('cg.logoNote')}
        </p>

        <SaveRow saving={saving} saved={saved} error={error} />
      </form>

      {allowed && <DefaultProductionFee companyId={activeCompanyId} />}

      {allowed && (
        <section data-testid="task-reminder-settings" className="mt-8 space-y-3 border-t border-border pt-6">
          <h2 className={SETTINGS_SECTION_TITLE}>{t('tk.rem.companyTitle')}</h2>
          <ReminderForm scope="company" />
        </section>
      )}

      {changingCountry && (
        <ChangeCountryDialog
          current={country}
          initial={firstChoice}
          returnFocus={changeButton}
          onClose={() => {
            setChangingCountry(false)
            setFirstChoice('')
          }}
          onChanged={async (next) => {
            setCountry(next)
            setChangingCountry(false)
            await reload(activeCompanyId)
          }}
        />
      )}
    </CompanySection>
  )
}

/**
 * Changing the country, with the plan in front of you first.
 *
 * **Nothing here decides anything.** The plan, its counts, its warnings and
 * every sentence shown come from `POST /company/tax/country-change/preview`;
 * Confirm sends the same country and mode to the real endpoint, which
 * recomputes the plan server-side and applies that. A dialog that described
 * the change in its own words would be a second implementation of the
 * reconciliation, and the one on screen would be the one nobody tested
 * against real rows.
 *
 * The preview is re-fetched when the mode changes, because `country_only`
 * and `apply_pack` are genuinely different plans and showing one while the
 * other radio is selected is the worst thing this dialog could do.
 */
function ChangeCountryDialog({
  current,
  initial = '',
  returnFocus,
  onClose,
  onChanged,
}: {
  current: string | null
  /** The country chosen in the first-time dropdown, preselected. */
  initial?: string
  /** Where the focus goes back to on close: Change…. Radix returns it only
   *  to a `Dialog.Trigger`, and this dialog is opened from the page. */
  returnFocus?: React.RefObject<HTMLButtonElement>
  onClose: () => void
  onChanged: (country: string) => Promise<void>
}) {
  const t = useT()
  const [next, setNext] = React.useState(initial)
  const [mode, setMode] = React.useState<'apply_pack' | 'country_only'>(
    'apply_pack',
  )
  const [plan, setPlan] = React.useState<CountryChangePlan | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)

  const ready = next.trim().length === 2

  // Debounced, and keyed on the mode as well as the country.
  React.useEffect(() => {
    if (!ready) {
      setPlan(null)
      return
    }
    const handle = setTimeout(async () => {
      try {
        setPlan(
          await api.post<CountryChangePlan>(
            '/company/tax/country-change/preview',
            { country: next.trim().toUpperCase(), mode },
          ),
        )
        setError(null)
      } catch (err) {
        setPlan(null)
        setError(
          err instanceof ApiError
            ? err.detail
            : t('cg.d.planFailed'),
        )
      }
    }, 250)
    return () => clearTimeout(handle)
  }, [next, mode, ready, t])

  async function confirm() {
    setBusy(true)
    setError(null)
    try {
      const applied = await api.post<CountryChangePlan>(
        '/company/tax/country-change',
        { country: next.trim().toUpperCase(), mode },
      )
      await onChanged(applied.to_country)
    } catch (err) {
      setError(
        err instanceof ApiError ? err.detail : t('cg.d.changeFailed'),
      )
    } finally {
      setBusy(false)
    }
  }

  // UI-3 part 4 (D201): a real modal, centred, in a portal — not a panel
  // drawn under the form, out of sight. Radix moves the focus in, returns it
  // to Change… on close, closes on Escape and stops the page behind from
  // scrolling.
  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
        <Dialog.Content
          aria-label={t('cg.d.aria')}
          aria-describedby={undefined}
          data-testid="change-country-dialog"
          onCloseAutoFocus={(event) => {
            if (returnFocus?.current) {
              event.preventDefault()
              returnFocus.current.focus()
            }
          }}
          className="fixed left-1/2 top-1/2 z-50 max-h-[85vh] w-full max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-xl border border-border bg-bg-secondary p-5 shadow-xl"
        >
      <div className="flex items-center justify-between">
        <Dialog.Title className="text-sm font-semibold text-text-primary">
          {current ? t('cg.d.titleFrom', { country: countryLabel(current) }) : t('cg.d.titleSet')}
        </Dialog.Title>
        <button
          type="button"
          onClick={onClose}
          className="rounded-md border border-border px-2 py-1 text-xs text-text-secondary hover:bg-bg-hover"
        >
          {t('cg.d.cancel')}
        </button>
      </div>

      <div className="mt-4 space-y-4">
        <Field label={t('cg.d.newCountry')} hint={t('cg.d.newHint')}>
          <CountrySelect aria-label={t('cg.d.newCountry')} value={next} onChange={(code) => setNext(code ?? '')} />
        </Field>

        <fieldset className="space-y-2">
          <legend className="text-xs font-medium text-text-secondary">
            {t('cg.d.mode')}
          </legend>
          {(
            [
              ['apply_pack', t('cg.d.packLabel'), t('cg.d.packHelp')],
              ['country_only', t('cg.d.onlyLabel'), t('cg.d.onlyHelp')],
            ] as ['apply_pack' | 'country_only', string, string][]
          ).map(([value, label, help]) => (
            <label key={value} className="flex items-start gap-2 text-sm text-text-secondary">
              <input
                type="radio"
                name="country-change-mode"
                value={value}
                checked={mode === value}
                onChange={() => setMode(value)}
                className="mt-1"
              />
              <span>
                {label}
                <span className="block text-xs text-text-tertiary">{help}</span>
              </span>
            </label>
          ))}
        </fieldset>

        {error && (
          <p
            role="alert"
            data-testid="change-country-error"
            className="rounded-md border border-status-error/40 bg-status-error/10 px-3 py-2 text-sm text-status-error"
          >
            {error}
          </p>
        )}

        {plan && (
          <div
            data-testid="change-country-plan"
            className="rounded-md border border-border bg-bg-primary px-3 py-2"
          >
            <p className="text-xs font-medium uppercase tracking-wide text-text-tertiary">
              {t('cg.d.what')}
            </p>
            <ul className="mt-1 space-y-1 text-sm text-text-secondary">
              {plan.sentences.map((sentence, index) => (
                <li key={index}>{sentence}</li>
              ))}
            </ul>
            {plan.warnings.length > 0 && (
              <ul className="mt-2 space-y-1">
                {plan.warnings.map((warning, index) => (
                  <li
                    key={index}
                    data-testid="change-country-warning"
                    className="rounded-md border border-status-warning/40 bg-status-warning/10 px-2 py-1 text-xs text-status-warning"
                  >
                    {warning}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        <p className="text-xs text-text-tertiary">
          {t('cg.d.finalised')}
        </p>

        <button
          type="button"
          data-testid="change-country-confirm"
          onClick={() => void confirm()}
          disabled={busy || !ready || plan === null}
          className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60"
        >
          {busy
            ? t('cg.d.changing')
            : plan === null
              ? t('cg.d.enter')
              : t('cg.d.confirm', { code: next.trim().toUpperCase() })}
        </button>
      </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

/**
 * The production fee a NEW budget starts with (B1.2). Its own request and
 * its own save, because it is not printed on anything and lives on its own
 * endpoint (`/company/production-fee`) so that the fee never rides along on
 * the company record every member can read. Changing it changes no existing
 * budget — each budget has its own fee and a "Reset to preset" action.
 */
function DefaultProductionFee({ companyId }: { companyId: string | null }) {
  const t = useT()
  const [percent, setPercent] = React.useState('')
  const [kinds, setKinds] = React.useState<ItemKind[]>([])
  const [onlyKinds, setOnlyKinds] = React.useState(false)
  const [saving, setSaving] = React.useState(false)
  const [saved, setSaved] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const preset = await api.get<CompanyProductionFee>('/company/production-fee')
        if (cancelled) return
        setPercent(preset.percent ? preset.percent.replace(/\.?0+$/, '') : '')
        setKinds((preset.kinds ?? []) as ItemKind[])
        setOnlyKinds((preset.kinds ?? []).length > 0)
      } catch (err) {
        if (!cancelled) setError(err instanceof ApiError ? err.detail : t('cg.fee.loadFailed'))
      }
    })()
    return () => {
      cancelled = true
    }
  }, [companyId, t])

  async function save(event: React.FormEvent) {
    event.preventDefault()
    setSaving(true)
    setSaved(false)
    setError(null)
    try {
      const raw = percent.trim().replace(',', '.')
      await api.put<CompanyProductionFee>('/company/production-fee', {
        percent: raw === '' ? null : raw,
        kinds: raw !== '' && onlyKinds ? kinds : [],
      })
      setSaved(true)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cg.saveFailed'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={save} data-testid="default-production-fee" className="mt-8 space-y-3 border-t border-border pt-6">
      <h2 className={SETTINGS_SECTION_TITLE}>{t('cg.fee.title')}</h2>
      <p className="text-xs text-text-tertiary">
        {t('cg.fee.intro')}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <Input
          aria-label={t('cg.fee.percentAria')}
          value={percent}
          placeholder={t('cg.fee.none')}
          onChange={(e) => setPercent(e.target.value)}
          className="w-24"
        />
        <span className="text-sm text-text-secondary">%</span>
        <select
          aria-label={t('cg.fee.kindsAria')}
          value={onlyKinds ? 'kinds' : 'all'}
          onChange={(e) => setOnlyKinds(e.target.value === 'kinds')}
          className="h-9 rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary"
        >
          <option value="all">{t('cg.fee.all')}</option>
          <option value="kinds">{t('cg.fee.some')}</option>
        </select>
      </div>
      {onlyKinds && (
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-text-secondary">
          {ITEM_KINDS.map((kind) => (
            <label key={kind} className="flex items-center gap-1">
              <input
                type="checkbox"
                checked={kinds.includes(kind)}
                onChange={() => setKinds((prev) => (prev.includes(kind) ? prev.filter((k) => k !== kind) : [...prev, kind]))}
              />
              {kindLabel(kind, t)}
            </label>
          ))}
        </div>
      )}
      <SaveRow saving={saving} saved={saved} error={error} label={t('cg.fee.save')} />
    </form>
  )
}
