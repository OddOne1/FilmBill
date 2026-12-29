'use client'

import { TeamLoginLine } from './team-login'
import { TeamChip } from '@/components/shared/team-chip'
import * as React from 'react'
import { useUrlParam } from '@/lib/use-url-state'
import Link from 'next/link'
import { useParams } from 'next/navigation'
import { AlertTriangle, Loader2, ShieldQuestion } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { HierarchyTab } from '../hierarchy'
import { CrewRolesSection } from './crew-roles'
import { UnavailabilitySection } from './unavailability'
import { PartyBookingsTab } from './bookings-tab'
import { LettersTab } from './letters-tab'
import { DocumentsTab } from './documents-tab'
import {
  PersonNameFields,
  SalutationField,
  type Salutation,
  personNamePayload,
} from '@/components/shared/person-name-fields'
import { Input } from '@/components/ui/input'
import { CountrySelect } from '@/components/ui/country-select'
import { countryLabel } from '@/lib/countries'
import { CompanyCountryLink } from '@/components/settings/company-country-link'
import { usePermissions } from '@/hooks/use-permissions'
import { useT, useIntlLocale, type TranslateFn } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type {
  Party,
  PartyTaxId,
  PartyVatCheck,
  ResolvedField,
  ResolvedRecipient,
  TaxIdDetect,
  TaxProposal,
} from '@/types'

/**
 * One party: Basics · Addresses · Contacts · Hierarchy · Tax · Banking.
 *
 * **Inherited values are greyed and named.** Every field in
 * `GET /parties/{id}/resolved` carries the level it came from, and this
 * screen shows that rather than deriving it: "from ORF — organisation" is
 * the difference between a user understanding why the address is what it is
 * and a user editing the wrong record to change it.
 *
 * **Nothing here computes tax or decides a VAT status.** The tax panel calls
 * `POST /parties/{id}/tax-preview`, which runs the one engine with the buyer
 * side built from the resolved recipient; the VIES chip shows the status the
 * server recorded. The failure this prevents is a screen that says "verified"
 * because it saw a check row, when the check was of a different number.
 */

type Tab = 'basics' | 'bookings' | 'addresses' | 'contacts' | 'hierarchy' | 'tax' | 'banking' | 'letters' | 'documents'

const TABS: Tab[] = [
  'basics',
  // Crew & Roles rework: only for a person who works as crew (and a reader of projects).
  'bookings',
  'addresses',
  // P1b-4: "Contacts" is the whole screen now; this tab holds emails and phones.
  'contacts',
  'hierarchy',
  'tax',
  'banking',
  // DD6e: free letters on the company's letterhead.
  'letters',
  // V3: stored documents that concern this contact.
  'documents',
]

/** What each kind of identifier is called, in words: `cd.taxid.<kind>`. */
const TAX_ID_KINDS = ['vat', 'uid_ch', 'abn', 'ein', 'tax_number', 'company_register', 'other']

/** The words for a kind of identifier. */
function taxIdKindLabel(t: TranslateFn, kind: string): string {
  return TAX_ID_KINDS.includes(kind) ? t(`cd.taxid.${kind}` as MessageKey) : kind
}

/** Mirrors `vat_like_kinds` in the tax-ID data: the kinds one of which is
 *  THE number a document uses. Only decides whether the direct field shows. */
const VAT_LIKE_KINDS = ['vat', 'uid_ch', 'abn']

/** Why a contact counts as a business or private: `cd.buyer.<reason>`. */
const BUYER_REASONS = ['explicit', 'organisation', 'person_with_vat_id', 'sole_proprietor', 'explicit_without_tax_id', 'person']

export default function PartyDetailPage() {
  const t = useT()
  const params = useParams<{ id: string }>()
  const partyId = params?.id
  const { can, loaded } = usePermissions()
  const canEdit = can('parties.edit')

  // UI-3 part 5: the tab is held in the address (`?tab=tax`).
  const [tab, setTab] = useUrlParam<Tab>('tab', 'basics', { allowed: TABS })
  const [party, setParty] = React.useState<Party | null>(null)
  const [resolved, setResolved] = React.useState<ResolvedRecipient | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [loading, setLoading] = React.useState(true)

  const refresh = React.useCallback(
    async (spinner = false) => {
      if (!partyId) return
      if (spinner) setLoading(true)
      try {
        const [loadedParty, loadedResolved] = await Promise.all([
          api.get<Party>(`/parties/${partyId}`),
          api.get<ResolvedRecipient>(`/parties/${partyId}/resolved`),
        ])
        setParty(loadedParty)
        setResolved(loadedResolved)
        setError(null)
      } catch (err) {
        setError(
          err instanceof ApiError ? err.detail : t('cd.loadFailed'),
        )
      } finally {
        setLoading(false)
      }
    },
    [partyId, t],
  )

  React.useEffect(() => {
    if (!loaded) return
    void refresh(true)
  }, [loaded, refresh])

  if (loading) {
    return (
      <div className="flex items-center gap-2 p-4 md:p-8 text-sm text-text-tertiary">
        <Loader2 className="h-4 w-4 animate-spin" />
        {t('common.loading')}
      </div>
    )
  }

  if (error || !party || !resolved) {
    return (
      <div className="p-4 md:p-8">
        <p
          role="alert"
          className="rounded-md border border-status-error/40 bg-status-error/10 px-3 py-2 text-sm text-status-error"
        >
          {error ?? t('cd.loadFailed')}
        </p>
        <Link href="/contacts" className="mt-4 inline-block text-sm text-accent">
          {t('cd.back')}
        </Link>
      </div>
    )
  }

  // The Bookings tab is only there for crew, and only for someone who may see
  // projects (the API answers 404 without it, so the tab is not there to be dead).
  const hasBookings = party.is_crew && can('projects.view')
  const visibleTabs = TABS.filter((value) => value !== 'bookings' || hasBookings)
  const shownTab: Tab = visibleTabs.includes(tab) ? tab : 'basics'

  return (
    <div className="max-w-5xl p-4 md:p-8">
      <Link href="/contacts" className="text-xs text-text-tertiary hover:text-text-primary">
        {t('cd.backArrow')}
      </Link>
      <div className="mt-2 flex items-start justify-between gap-4">
        <div>
          <h1 className="text-lg font-semibold text-text-primary">
            {party.title ? `${party.title} ${party.name}` : party.name}
            {party.is_team_member && <TeamChip />}
          </h1>
          {party.is_team_member && (
            <TeamLoginLine party={party} canUnlink={can('company.members.manage')} onDone={refresh} />
          )}
          {party.name_addition && (
            <p data-testid="party-name-addition" className="text-sm text-text-secondary">
              {party.name_addition}
            </p>
          )}
          <p className="mt-1 text-sm text-text-secondary">
            {['organisation', 'department', 'person'].includes(party.type) ? t(`ct.type.${party.type}` as MessageKey) : party.type}
            {party.party_number && ` · ${party.party_number}`}
            {!party.is_active && t('cd.archivedSuffix')}
          </p>
        </div>
        {canEdit && (
          <ArchiveButton party={party} onDone={refresh} />
        )}
      </div>

      {!canEdit && (
        <p className="mt-4 rounded-md border border-border bg-bg-secondary px-3 py-2 text-xs text-text-secondary">
          {t('cd.readOnly')}
        </p>
      )}

      {party.name_not_split && (
        <p
          role="status"
          data-testid="party-name-not-split"
          className="mt-4 rounded-md border border-status-warning/40 bg-status-warning/10 px-3 py-2 text-xs text-status-warning"
        >
          {t('cd.notSplit', { name: party.name })}{' '}
          {canEdit ? t('cd.notSplitEdit') : t('cd.notSplitRead')}
        </p>
      )}

      {party.duplicates.length > 0 && (
        <ul className="mt-4 space-y-1">
          {party.duplicates.map((entry) => (
            <li
              key={entry.party_id}
              data-testid={`party-duplicate-${entry.reason}`}
              className="rounded-md border border-status-warning/40 bg-status-warning/10 px-3 py-2 text-xs text-status-warning"
            >
              {entry.detail}{' '}
              <Link href={`/contacts/${entry.party_id}`} className="underline">
                {t('cd.openIt')}
              </Link>
            </li>
          ))}
        </ul>
      )}

      <div role="tablist" aria-label={t('cd.contactAria')} className="mt-5 flex gap-1 border-b border-border">
        {visibleTabs.map((value) => (
          <button
            key={value}
            role="tab"
            type="button"
            aria-selected={shownTab === value}
            onClick={() => setTab(value)}
            className={
              shownTab === value
                ? 'border-b-2 border-accent px-3 py-2 text-sm font-medium text-text-primary'
                : 'border-b-2 border-transparent px-3 py-2 text-sm text-text-secondary hover:text-text-primary'
            }
          >
            {t(`cd.tab.${value}` as MessageKey)}
          </button>
        ))}
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-[2fr_1fr]">
        <div>
          {shownTab === 'basics' && (
            <BasicsTab party={party} resolved={resolved} canEdit={canEdit} onSaved={refresh}>
              {/* Roles & rates sit between the fields and Save, so Save is the
                  last thing of the whole form (Mathias, 2026-12-15). */}
              {party.is_crew && (
                <CrewRolesSection
                  partyId={party.id}
                  partyName={party.name}
                  canEdit={canEdit}
                  onChanged={() => void refresh()}
                />
              )}
            </BasicsTab>
          )}
          {shownTab === 'basics' && party.is_crew && !hasBookings && (
            <UnavailabilitySection partyId={party.id} partyName={party.name} canEdit={canEdit} />
          )}
          {shownTab === 'bookings' && (
            <PartyBookingsTab partyId={party.id} partyName={party.name} canEdit={canEdit} />
          )}
          {shownTab === 'addresses' && (
            <AddressesTab party={party} resolved={resolved} canEdit={canEdit} onSaved={refresh} />
          )}
          {shownTab === 'letters' && <LettersTab partyId={party.id} canEdit={canEdit} />}
          {shownTab === 'documents' && <DocumentsTab partyId={party.id} />}
          {shownTab === 'contacts' && (
            <ContactsTab party={party} canEdit={canEdit} onSaved={refresh} />
          )}
          {shownTab === 'hierarchy' && (
            <HierarchyTab party={party} canEdit={canEdit} onSaved={refresh} />
          )}
          {shownTab === 'tax' && (
            <TaxTab party={party} resolved={resolved} canEdit={canEdit} onSaved={refresh} />
          )}
          {shownTab === 'banking' && (
            <BankingTab party={party} canEdit={canEdit} onSaved={refresh} />
          )}
        </div>
        <ResolvedPanel party={party} resolved={resolved} />
      </div>
    </div>
  )
}

/** A value with its origin. Greyed and labelled when it is not this party's.
 *
 *  The label is the whole point: a user who cannot see that an address came
 *  from the organisation edits the person to change it, and nothing happens. */
function Inherited({
  field,
  ownLevel,
  names,
  children,
}: {
  field: ResolvedField
  ownLevel: string
  names: Record<string, unknown>
  children?: React.ReactNode
}) {
  const t = useT()
  const inherited = field.source !== null && field.source !== ownLevel
  if (!inherited) return <>{children}</>
  const from = field.source ? String(names[field.source] ?? field.source) : ''
  return (
    <span
      data-testid={`inherited-from-${field.source}`}
      className="text-text-tertiary"
    >
      {children}{' '}
      <span className="text-[11px]">
        {t('cd.from', { from, source: ['organisation', 'department', 'person'].includes(field.source ?? '') ? t(`cd.level.${field.source}` as MessageKey) : String(field.source) })}
      </span>
    </span>
  )
}

const SALUTATION_LABEL: Record<Salutation, MessageKey> = {
  '': 'ct.pn.salutationNone',
  mr: 'ct.pn.salutationMr',
  ms: 'ct.pn.salutationMs',
  neutral: 'ct.pn.salutationNeutral',
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex gap-4 border-b border-border py-2 text-sm last:border-0">
      <span className="w-40 shrink-0 text-text-tertiary">{label}</span>
      <span className="flex-1 text-text-primary">{children}</span>
    </div>
  )
}

function BasicsTab({
  party,
  resolved,
  canEdit,
  onSaved,
  children,
}: {
  party: Party
  resolved: ResolvedRecipient
  canEdit: boolean
  onSaved: () => Promise<void>
  /** Rendered after the fields and before Save (the Roles & rates section). */
  children?: React.ReactNode
}) {
  const t = useT()
  const [draft, setDraft] = React.useState({
    name: party.name,
    first_name: party.first_name ?? '',
    middle_name: party.middle_name ?? '',
    last_name: party.last_name ?? '',
    name_addition: party.name_addition ?? '',
    title: party.title ?? '',
    salutation: (party.salutation ?? '') as Salutation,
    is_sole_proprietor: party.is_sole_proprietor ?? false,
    business_name: party.business_name ?? '',
    register_number: party.register_number ?? '',
    trading_name: party.trading_name ?? '',
    legal_form: party.legal_form ?? '',
    position: party.position ?? '',
    is_customer: party.is_customer,
    is_supplier: party.is_supplier,
    is_partner: party.is_partner,
    is_crew: party.is_crew ?? false,
    tags: party.tags ?? [],
    party_number: party.party_number ?? '',
    notes: party.notes ?? '',
  })
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const isPerson = party.type === 'person'

  React.useEffect(() => {
    setDraft({
      name: party.name,
      first_name: party.first_name ?? '',
      middle_name: party.middle_name ?? '',
      last_name: party.last_name ?? '',
      name_addition: party.name_addition ?? '',
      title: party.title ?? '',
      salutation: (party.salutation ?? '') as Salutation,
      is_sole_proprietor: party.is_sole_proprietor ?? false,
      business_name: party.business_name ?? '',
      register_number: party.register_number ?? '',
      trading_name: party.trading_name ?? '',
      legal_form: party.legal_form ?? '',
      position: party.position ?? '',
      is_customer: party.is_customer,
      is_supplier: party.is_supplier,
      is_partner: party.is_partner,
      is_crew: party.is_crew ?? false,
      tags: party.tags ?? [],
      party_number: party.party_number ?? '',
      notes: party.notes ?? '',
    })
  }, [party])

  async function save() {
    setSaving(true)
    setError(null)
    try {
      // A person's display name is built by the API from the parts, so a
      // person's save never sends `name` (P1b-4). An unsplit person whose
      // parts are still empty keeps the stored name untouched.
      const identity = isPerson
        ? {
            ...personNamePayload(draft),
            title: draft.title || null,
            salutation: draft.salutation || null,
            position: draft.position || null,
            // P1b-4 part 2. One record, person and business at once. The
            // business name is cleared with the box, so an unticked person
            // never carries a business name nobody can see.
            is_sole_proprietor: draft.is_sole_proprietor,
            business_name: draft.is_sole_proprietor
              ? draft.business_name.trim() || null
              : null,
            register_number: draft.register_number.trim() || null,
          }
        : {
            name: draft.name,
            name_addition: draft.name_addition || null,
            trading_name: draft.trading_name || null,
          }
      await api.patch(`/parties/${party.id}`, {
        ...identity,
        legal_form: draft.legal_form || null,
        is_customer: draft.is_customer,
        is_supplier: draft.is_supplier,
        is_partner: draft.is_partner,
        is_crew: draft.is_crew,
        tags: draft.tags,
        party_number: draft.party_number || null,
        notes: draft.notes || null,
      })
      await onSaved()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cd.b.saveFailed'))
    } finally {
      setSaving(false)
    }
  }

  if (!canEdit) {
    return (
      <div>
        <Row label={t('cd.b.name')}>{party.name}</Row>
        {isPerson ? (
          <>
            <Row label={t('ct.pn.salutation')}>{t(SALUTATION_LABEL[(party.salutation ?? '') as Salutation])}</Row>
            <Row label={t('cd.b.title')}>{party.title ?? '—'}</Row>
            <Row label={t('cd.b.position')}>{party.position ?? '—'}</Row>
            {party.is_sole_proprietor && (
              <Row label={t('cd.b.sole')}>
                {party.business_name
                  ? t('cd.b.soleTrading', { name: party.business_name })
                  : t('cd.b.soleOwn')}
              </Row>
            )}
          </>
        ) : (
          <>
            <Row label={t('cd.b.addition')}>{party.name_addition ?? '—'}</Row>
            <Row label={t('cd.b.trading')}>{party.trading_name ?? '—'}</Row>
          </>
        )}
        <Row label={t('cd.b.roles')}>
          {[
            party.is_customer && t('ct.role.customer'),
            party.is_supplier && t('ct.role.supplier'),
            party.is_partner && t('ct.role.partner'),
            party.is_crew && t('ct.role.crew'),
          ]
            .filter(Boolean)
            .join(', ') || '—'}
        </Row>
        <Row label={t('cd.b.number')}>{party.party_number ?? '—'}</Row>
        <Row label={t('cd.b.terms')}>
          <Inherited
            field={resolved.payment_terms_days}
            ownLevel={resolved.own_level}
            names={resolved.names as Record<string, unknown>}
          >
            {resolved.payment_terms_days.value
              ? t('cd.b.days', { count: Number(resolved.payment_terms_days.value) })
              : '—'}
          </Inherited>
        </Row>
        {children}
      </div>
    )
  }

  return (
    <div className="space-y-4">
      {isPerson ? (
        <>
          <SalutationField value={draft.salutation} onChange={(salutation) => setDraft({ ...draft, salutation })} />
          <label className="block text-xs font-medium text-text-secondary">
            {t('cd.b.titleField')}
            <Input
              aria-label={t('cd.b.title')}
              value={draft.title}
              placeholder={t('ct.new.titleHint')}
              onChange={(event) => setDraft({ ...draft, title: event.target.value })}
              className="mt-1"
            />
          </label>
          <div>
            <PersonNameFields
              value={draft}
              onChange={(next) => setDraft({ ...draft, ...next })}
              testIdPrefix="party-basics"
            />
            {party.name_not_split && (
              <p
                data-testid="party-basics-old-name"
                className="mt-1 text-[11px] text-text-tertiary"
              >
                {t('cd.b.storedAs', { name: party.name })}
              </p>
            )}
          </div>
          <label className="block text-xs font-medium text-text-secondary">
            {t('cd.b.position')}
            <Input
              aria-label={t('cd.b.position')}
              value={draft.position}
              onChange={(event) =>
                setDraft({ ...draft, position: event.target.value })
              }
              className="mt-1"
            />
          </label>
          <label className="flex items-center gap-2 text-sm text-text-secondary">
            <input
              type="checkbox"
              data-testid="party-sole-proprietor"
              checked={draft.is_sole_proprietor}
              onChange={(event) =>
                setDraft({ ...draft, is_sole_proprietor: event.target.checked })
              }
            />
            {t('cd.b.soleLabel')}
          </label>
          {draft.is_sole_proprietor && (
            <div
              data-testid="party-sole-proprietor-fields"
              className="space-y-3 rounded-md border border-border p-3"
            >
              <label className="block text-xs font-medium text-text-secondary">
                {t('cd.b.businessName')}
                <Input
                  aria-label={t('cd.b.businessNameAria')}
                  value={draft.business_name}
                  placeholder={t('cd.b.businessHint')}
                  onChange={(event) =>
                    setDraft({ ...draft, business_name: event.target.value })
                  }
                  className="mt-1"
                />
              </label>
              <label className="block text-xs font-medium text-text-secondary">
                {t('cd.b.legalForm')}
                <Input
                  aria-label={t('cd.b.legalForm')}
                  list="party-legal-form-suggestions"
                  value={draft.legal_form}
                  placeholder="Einzelunternehmen"
                  onChange={(event) =>
                    setDraft({ ...draft, legal_form: event.target.value })
                  }
                  className="mt-1"
                />
                <datalist id="party-legal-form-suggestions">
                  <option value="Einzelunternehmen" />
                  <option value="e.U." />
                </datalist>
              </label>
              <label className="block text-xs font-medium text-text-secondary">
                {t('cd.b.registerNumber')}
                <Input
                  aria-label={t('cd.b.registerNumberAria')}
                  value={draft.register_number}
                  placeholder="FN 123456a"
                  onChange={(event) =>
                    setDraft({ ...draft, register_number: event.target.value })
                  }
                  className="mt-1"
                />
              </label>
              <p className="text-[11px] text-text-tertiary">
                {t('cd.b.soleHelp')}
              </p>
            </div>
          )}
        </>
      ) : (
        <>
          <label className="block text-xs font-medium text-text-secondary">
            {t('cd.b.name')}
            <Input
              aria-label={t('cd.b.name')}
              value={draft.name}
              onChange={(event) => setDraft({ ...draft, name: event.target.value })}
              className="mt-1"
            />
          </label>
          <label className="block text-xs font-medium text-text-secondary">
            {t('cd.b.additionOpt')}
            <Input
              aria-label={t('cd.b.addition')}
              value={draft.name_addition}
              placeholder={t('ct.new.additionHint')}
              onChange={(event) =>
                setDraft({ ...draft, name_addition: event.target.value })
              }
              className="mt-1"
            />
          </label>
          <label className="block text-xs font-medium text-text-secondary">
            {t('cd.b.trading')}
            <Input
              aria-label={t('cd.b.trading')}
              value={draft.trading_name}
              onChange={(event) =>
                setDraft({ ...draft, trading_name: event.target.value })
              }
              className="mt-1"
            />
          </label>
        </>
      )}
      <fieldset className="space-y-1">
        <legend className="text-xs font-medium text-text-secondary">
          {t('cd.b.rolesLegend')}
        </legend>
        {(
          [
            ['is_customer', t('ct.role.customer')],
            ['is_supplier', t('ct.role.supplier')],
            ['is_partner', t('ct.role.partner')],
            // B2b. Bookable on a production; listed under Crew. Gives no
            // number — only customer and supplier do.
            ['is_crew', t('ct.role.crew')],
          ] as ['is_customer' | 'is_supplier' | 'is_partner' | 'is_crew', string][]
        ).map(([key, label]) => (
          <label key={key} className="flex items-center gap-2 text-sm text-text-secondary">
            <input
              type="checkbox"
              checked={draft[key]}
              onChange={(event) => setDraft({ ...draft, [key]: event.target.checked })}
            />
            {label}
          </label>
        ))}
      </fieldset>
      <label className="block text-xs font-medium text-text-secondary">
        {t('cd.b.number')}
        <Input
          aria-label={t('cd.b.number')}
          value={draft.party_number}
          placeholder={t('cd.b.numberHint')}
          onChange={(event) =>
            setDraft({ ...draft, party_number: event.target.value })
          }
          className="mt-1"
        />
      </label>

      {children}

      {error && (
        <p
          role="alert"
          data-testid="party-basics-error"
          className="rounded-md border border-status-error/40 bg-status-error/10 px-3 py-2 text-sm text-status-error"
        >
          {error}
        </p>
      )}
      <button
        type="button"
        data-testid="party-basics-save"
        onClick={() => void save()}
        disabled={saving}
        className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60"
      >
        {saving ? t('quote.saving') : t('common.save')}
      </button>
    </div>
  )
}

function AddressesTab({
  party,
  resolved,
  canEdit,
  onSaved,
}: {
  party: Party
  resolved: ResolvedRecipient
  canEdit: boolean
  onSaved: () => Promise<void>
}) {
  const t = useT()
  const [draft, setDraft] = React.useState({
    kind: 'billing',
    street: '',
    zip: '',
    city: '',
    country: '',
    is_default: true,
  })
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  async function add() {
    setSaving(true)
    setError(null)
    try {
      await api.post(`/parties/${party.id}/addresses`, {
        ...draft,
        street: draft.street || null,
        zip: draft.zip || null,
        city: draft.city || null,
        country: draft.country || null,
      })
      setDraft({ ...draft, street: '', zip: '', city: '' })
      await onSaved()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cd.a.addFailed'))
    } finally {
      setSaving(false)
    }
  }

  const billing = resolved.billing_address

  return (
    <div className="space-y-4">
      <div>
        <p className="text-xs font-medium uppercase tracking-wide text-text-tertiary">
          {t('cd.a.billingUsed')}
        </p>
        <p className="mt-1 text-sm" data-testid="party-billing-resolved">
          <Inherited
            field={billing}
            ownLevel={resolved.own_level}
            names={resolved.names as Record<string, unknown>}
          >
            {billing.value
              ? [
                  (billing.value as Record<string, string>).street,
                  (billing.value as Record<string, string>).zip,
                  (billing.value as Record<string, string>).city,
                  countryLabel((billing.value as Record<string, string>).country),
                ]
                  .filter(Boolean)
                  .join(', ')
              : t('cd.a.none')}
          </Inherited>
        </p>
      </div>

      {party.addresses.length > 0 && (
        <div>
          {party.addresses.map((address) => (
            <Row key={address.id} label={['billing', 'delivery', 'postal'].includes(address.kind) ? t(`cd.a.kind.${address.kind}` as MessageKey) : address.kind}>
              {[address.street, address.zip, address.city, countryLabel(address.country)]
                .filter(Boolean)
                .join(', ')}
              {address.is_default && (
                <span className="ml-2 text-[11px] text-text-tertiary">{t('cd.a.default')}</span>
              )}
            </Row>
          ))}
        </div>
      )}

      {canEdit && (
        <div className="space-y-2 rounded-md border border-border p-3">
          <p className="text-xs font-medium text-text-secondary">{t('cd.a.addTitle')}</p>
          <select
            aria-label={t('cd.a.kindAria')}
            value={draft.kind}
            onChange={(event) => setDraft({ ...draft, kind: event.target.value })}
            className="w-full rounded-md border border-border bg-bg-primary px-3 py-2 text-sm"
          >
            <option value="billing">{t('cd.a.optBilling')}</option>
            <option value="delivery">{t('cd.a.optDelivery')}</option>
            <option value="postal">{t('cd.a.optPostal')}</option>
          </select>
          <Input
            aria-label={t('cd.a.street')}
            placeholder={t('cd.a.street')}
            value={draft.street}
            onChange={(event) => setDraft({ ...draft, street: event.target.value })}
          />
          <div className="flex gap-2">
            <Input
              aria-label={t('cd.a.zip')}
              placeholder={t('cd.a.zip')}
              value={draft.zip}
              onChange={(event) => setDraft({ ...draft, zip: event.target.value })}
            />
            <Input
              aria-label={t('cd.a.city')}
              placeholder={t('cd.a.city')}
              value={draft.city}
              onChange={(event) => setDraft({ ...draft, city: event.target.value })}
            />
            <CountrySelect
              aria-label={t('cd.a.country')}
              allowEmpty
              value={draft.country}
              onChange={(code) => setDraft({ ...draft, country: code ?? '' })}
              className="min-w-[12rem]"
            />
          </div>
          <label className="flex items-center gap-2 text-xs text-text-secondary">
            <input
              type="checkbox"
              checked={draft.is_default}
              onChange={(event) =>
                setDraft({ ...draft, is_default: event.target.checked })
              }
            />
            {t('cd.a.useDefault')}
          </label>
          {error && (
            <p
              role="alert"
              data-testid="party-address-error"
              className="rounded-md border border-status-error/40 bg-status-error/10 px-3 py-2 text-sm text-status-error"
            >
              {error}
            </p>
          )}
          <button
            type="button"
            data-testid="party-address-add"
            onClick={() => void add()}
            disabled={saving}
            className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60"
          >
            {saving ? t('cd.a.adding') : t('cd.a.add')}
          </button>
        </div>
      )}
    </div>
  )
}

function ContactsTab({
  party,
  canEdit,
  onSaved,
}: {
  party: Party
  canEdit: boolean
  onSaved: () => Promise<void>
}) {
  const t = useT()
  const [draft, setDraft] = React.useState({
    kind: 'email',
    value: '',
    purpose: 'general',
    is_primary: true,
  })
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  async function add() {
    setSaving(true)
    setError(null)
    try {
      await api.post(`/parties/${party.id}/contact-points`, draft)
      setDraft({ ...draft, value: '' })
      await onSaved()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('ct.h.addFailed'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-4">
      {party.contact_points.map((contact) => (
        <Row key={contact.id} label={`${['email', 'phone'].includes(contact.kind) ? t(`cd.cp.kind.${contact.kind}` as MessageKey) : contact.kind} · ${['general', 'invoice'].includes(contact.purpose) ? t(`cd.cp.purpose.${contact.purpose}` as MessageKey) : contact.purpose}`}>
          {contact.value}
          {contact.is_primary && (
            <span className="ml-2 text-[11px] text-text-tertiary">{t('cd.cp.primary')}</span>
          )}
        </Row>
      ))}
      {party.contact_points.length === 0 && (
        <p className="text-sm text-text-tertiary">{t('cd.cp.none')}</p>
      )}

      {canEdit && (
        <div className="space-y-2 rounded-md border border-border p-3">
          <p className="text-xs font-medium text-text-secondary">{t('cd.cp.addTitle')}</p>
          <div className="flex gap-2">
            <select
              aria-label={t('cd.cp.kindAria')}
              value={draft.kind}
              onChange={(event) => setDraft({ ...draft, kind: event.target.value })}
              className="rounded-md border border-border bg-bg-primary px-3 py-2 text-sm"
            >
              <option value="email">{t('cd.cp.optEmail')}</option>
              <option value="phone">{t('cd.cp.optPhone')}</option>
            </select>
            <select
              aria-label={t('cd.cp.purposeAria')}
              value={draft.purpose}
              onChange={(event) =>
                setDraft({ ...draft, purpose: event.target.value })
              }
              className="rounded-md border border-border bg-bg-primary px-3 py-2 text-sm"
            >
              <option value="general">{t('cd.cp.optGeneral')}</option>
              <option value="invoice">{t('cd.cp.optInvoices')}</option>
            </select>
            <Input
              aria-label={t('cd.cp.valueAria')}
              value={draft.value}
              onChange={(event) => setDraft({ ...draft, value: event.target.value })}
            />
          </div>
          {error && (
            <p role="alert" className="text-sm text-status-error">
              {error}
            </p>
          )}
          <button
            type="button"
            data-testid="party-contact-add"
            onClick={() => void add()}
            disabled={saving || !draft.value.trim()}
            className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60"
          >
            {saving ? t('cd.a.adding') : t('cd.cp.add')}
          </button>
        </div>
      )}
    </div>
  )
}

/** Status chips for one identifier's latest check.
 *
 *  **Six states, and the three that are not findings say so in plain words.**
 *  `unavailable` is the one that matters: "could not reach the registry" is
 *  not a statement about somebody's number, and a chip that said "failed" or
 *  showed a red cross would have users chasing their customers over a
 *  government service having a bad afternoon. */
const CHECK_CHIPS: Record<string, { label: MessageKey; tone: string; icon?: React.ReactNode }> = {
  valid: { label: 'ct.check.valid', tone: 'success' },
  invalid: { label: 'ct.check.invalid', tone: 'error' },
  unavailable: { label: 'ct.check.unavailable', tone: 'warning' },
  not_configured: { label: 'ct.check.not_configured', tone: 'neutral' },
  not_checkable: { label: 'ct.check.not_checkable', tone: 'neutral' },
}

const TONES: Record<string, string> = {
  success: 'border-status-success/40 text-status-success',
  error: 'border-status-error/40 text-status-error',
  warning: 'border-status-warning/40 text-status-warning',
  neutral: 'border-border text-text-tertiary',
}

/** What each plain-words explanation is, per state. */
const CHECK_SENTENCES: Record<string, MessageKey> = {
  unavailable: 'cd.chip.unavailable',
  not_configured: 'cd.chip.not_configured',
  not_checkable: 'cd.chip.not_checkable',
}

const NAME_MATCH_CHIPS: Record<string, { label: MessageKey; tone: string }> = {
  match: { label: 'cd.chip.nameMatch', tone: 'success' },
  partial: { label: 'cd.chip.namePartial', tone: 'warning' },
  mismatch: { label: 'cd.chip.nameMismatch', tone: 'error' },
  unknown: { label: 'cd.chip.nameUnknown', tone: 'neutral' },
}

function Chip({
  tone,
  children,
  testid,
}: {
  tone: string
  children: React.ReactNode
  testid?: string
}) {
  return (
    <span
      data-testid={testid}
      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] ${
        TONES[tone] ?? TONES.neutral
      }`}
    >
      {children}
    </span>
  )
}

/** A date in the person's language (`de-AT`: 24.12.2026). */
function useFormatDate(): (value?: string | null) => string {
  const intl = useIntlLocale()
  return (value) => (value ? new Date(value).toLocaleDateString(intl) : '—')
}

/**
 * The Tax tab: a list of typed identifiers, plus the buyer position.
 *
 * **Nothing here decides anything.** `verified` comes from the API's own
 * flag and never from the chip beside it — those two can legitimately
 * disagree, and the case where they do is exactly the one that matters: a
 * manual confirmation on an EU VAT ID shows a green "Confirmed" chip and is
 * NOT verified for tax purposes (D66). A screen that read the chip would
 * put a reverse charge on an invoice with nothing behind it.
 */
function TaxTab({
  party,
  resolved,
  canEdit,
  onSaved,
}: {
  party: Party
  resolved: ResolvedRecipient
  canEdit: boolean
  onSaved: () => Promise<void>
}) {
  const t = useT()
  const [taxCountry, setTaxCountry] = React.useState(party.tax_country ?? '')
  const [businessStatus, setBusinessStatus] = React.useState(party.business_status)
  const [statusNote, setStatusNote] = React.useState(party.tax_status_note ?? '')
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [preview, setPreview] = React.useState<TaxProposal | null>(null)
  // P1b-4 part 3: the number typed straight into the tab, and — only when
  // the server could not tell — the kind the person picked for it.
  const [directValue, setDirectValue] = React.useState('')
  const [directKinds, setDirectKinds] = React.useState<string[]>([])
  const [directKind, setDirectKind] = React.useState('')

  React.useEffect(() => {
    setTaxCountry(party.tax_country ?? '')
    setBusinessStatus(party.business_status)
    setStatusNote(party.tax_status_note ?? '')
    setDirectValue('')
    setDirectKinds([])
    setDirectKind('')
  }, [party])

  const activeIds = party.tax_ids.filter((taxId) => taxId.is_active)
  const hasVatLike = activeIds.some((taxId) => VAT_LIKE_KINDS.includes(taxId.kind))
  // The note explains a business with no number at all (D65), so it is
  // shown only while that is the situation.
  const showNote =
    party.buyer_type === 'business' && activeIds.length === 0 && !resolved.vat_id.value

  React.useEffect(() => {
    void (async () => {
      try {
        setPreview(
          await api.post<TaxProposal>(`/parties/${party.id}/tax-preview`, {
            supply_kind: 'services',
          }),
        )
      } catch {
        setPreview(null)
      }
    })()
  }, [party])

  /** Add the typed number exactly as "Add another identifier" does —
   *  `POST /tax-ids` — and then run its first check at once, so the status
   *  shows without anybody pressing Check now. Returns false when nothing
   *  may be saved yet (an invalid number, or a kind still to choose). */
  async function addDirect(): Promise<boolean> {
    const value = directValue.trim()
    if (!value) return true
    let kind = directKind
    if (!kind) {
      const found = await api.post<TaxIdDetect>(`/parties/${party.id}/tax-ids/detect`, {
        value,
        country: taxCountry || null,
      })
      if (found.message) {
        setError(found.message)
        return false
      }
      if (!found.kind) {
        setDirectKinds(found.candidates)
        return false
      }
      kind = found.kind
    }
    const created = await api.post<PartyTaxId>(`/parties/${party.id}/tax-ids`, {
      kind,
      value,
      country: taxCountry || null,
    })
    if (created.verifiable) {
      await api.post(`/parties/${party.id}/tax-ids/${created.id}/check`, {})
    }
    return true
  }

  async function save() {
    setSaving(true)
    setError(null)
    try {
      if (!(await addDirect())) return
      await api.patch(`/parties/${party.id}`, {
        tax_country: taxCountry || null,
        business_status: businessStatus,
        // Hidden, the note is left exactly as it is.
        ...(showNote ? { tax_status_note: statusNote || null } : {}),
      })
      await onSaved()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cd.b.saveFailed'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-6">
      {/* ── P1b-4 part 3: type the number straight in ─────────────── */}
      {canEdit && !hasVatLike && (
        <div data-testid="tax-id-direct" className="space-y-2">
          <label className="block text-xs font-medium text-text-secondary">
            {t('cd.t.directLabel')}
            <Input
              aria-label={t('cd.t.directAria')}
              data-testid="tax-id-direct-value"
              value={directValue}
              placeholder={party.tax_id_example ?? undefined}
              onChange={(event) => {
                setDirectValue(event.target.value)
                setDirectKinds([])
                setDirectKind('')
              }}
              className="mt-1"
            />
            <span className="mt-1 block text-[11px] font-normal text-text-tertiary">
              {t('cd.t.directHelp')}
            </span>
          </label>
          {directKinds.length > 0 && (
            <label className="block text-xs font-medium text-text-secondary">
              {t('cd.t.whatKind')}
              <select
                aria-label={t('cd.t.whatKind')}
                data-testid="tax-id-direct-kind"
                value={directKind}
                onChange={(event) => setDirectKind(event.target.value)}
                className="mt-1 w-full rounded-md border border-border bg-bg-primary px-3 py-2 text-sm"
              >
                <option value="">{t('cd.t.choose')}</option>
                {directKinds.map((kind) => (
                  <option key={kind} value={kind}>
                    {taxIdKindLabel(t, kind)}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
      )}

      {/* ── What a document would use ─────────────────────────────── */}
      <div>
        <p className="text-xs font-medium uppercase tracking-wide text-text-tertiary">
          {t('cd.t.docUses')}
        </p>
        <p className="mt-1 text-sm" data-testid="party-resolved-tax-id">
          <Inherited
            field={resolved.vat_id}
            ownLevel={resolved.own_level}
            names={resolved.names as Record<string, unknown>}
          >
            {resolved.vat_id.value ? (
              <>
                <span className="font-mono">{String(resolved.vat_id.value)}</span>
                {resolved.tax_id_kind.value ? (
                  <span className="ml-2 text-xs text-text-tertiary">
                    {taxIdKindLabel(t, String(resolved.tax_id_kind.value))}
                  </span>
                ) : null}
              </>
            ) : (
              t('cd.a.none')
            )}
          </Inherited>
        </p>
        {/* The API's flag, never the chip. A manual confirmation on an EU
            VAT ID shows a green chip and is not verified (D66). */}
        <p
          data-testid="party-verified-flag"
          className="mt-1 text-xs text-text-tertiary"
        >
          {party.vat_verified
            ? t('cd.t.verified')
            : t('cd.t.notVerified')}
        </p>
      </div>

      {/* ── The identifiers ───────────────────────────────────────── */}
      <TaxIdList party={party} canEdit={canEdit} onChanged={onSaved} />

      {/* ── The buyer position ────────────────────────────────────── */}
      <div className="space-y-3 border-t border-border pt-5">
        <label className="block text-xs font-medium text-text-secondary">
          {t('cd.t.taxCountry')}
          <CountrySelect
            aria-label={t('cd.t.taxCountry')}
            allowEmpty
            value={taxCountry}
            disabled={!canEdit}
            onChange={(code) => setTaxCountry(code ?? '')}
            className="mt-1"
          />
        </label>
        <label className="block text-xs font-medium text-text-secondary">
          {t('cd.t.bizOrPrivate')}
          <select
            aria-label={t('cd.t.bizOrPrivate')}
            value={businessStatus}
            disabled={!canEdit}
            onChange={(event) => setBusinessStatus(event.target.value)}
            className="mt-1 w-full rounded-md border border-border bg-bg-primary px-3 py-2 text-sm"
          >
            <option value="auto">{t('cd.t.auto')}</option>
            <option value="business">{t('cd.t.business')}</option>
            <option value="private">{t('cd.t.private')}</option>
          </select>
        </label>
        <p data-testid="party-buyer-type" className="text-xs text-text-tertiary">
          {t('cd.t.treatedAs')}{' '}
          <strong>
            {party.buyer_type === 'business' || party.buyer_type === 'private'
              ? t(`cd.t.buyerType.${party.buyer_type}` as MessageKey)
              : party.buyer_type}
          </strong>{' '}
          —{' '}
          {party.buyer_type_reason && BUYER_REASONS.includes(party.buyer_type_reason)
            ? t(`cd.buyer.${party.buyer_type_reason}` as MessageKey)
            : party.buyer_type_reason}
          .
        </p>
        {showNote && (
          <label className="block text-xs font-medium text-text-secondary">
            {t('cd.t.noteLabel')}
            <Input
              aria-label={t('cd.t.noteAria')}
              data-testid="party-tax-status-note"
              value={statusNote}
              disabled={!canEdit}
              placeholder="Kleinunternehmer, keine UID"
              onChange={(event) => setStatusNote(event.target.value)}
              className="mt-1"
            />
            <span className="mt-1 block text-[11px] font-normal text-text-tertiary">
              {t('cd.t.noteHelp')}
            </span>
          </label>
        )}

        {error && (
          <p
            role="alert"
            data-testid="party-tax-error"
            className="rounded-md border border-status-error/40 bg-status-error/10 px-3 py-2 text-sm text-status-error"
          >
            {error}
          </p>
        )}
        {canEdit && (
          <button
            type="button"
            data-testid="party-tax-save"
            onClick={() => void save()}
            disabled={saving}
            className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60"
          >
            {saving ? t('cd.t.saving') : t('cd.t.save')}
          </button>
        )}
      </div>

      {preview && (
        <div
          data-testid="party-tax-preview"
          className="rounded-md border border-border p-3"
        >
          <p className="text-xs font-medium uppercase tracking-wide text-text-tertiary">
            {t('cd.t.previewTitle')}
          </p>
          {preview.blocking ? (
            <p className="mt-1 flex items-start gap-2 text-sm text-status-error">
              <ShieldQuestion className="mt-0.5 h-4 w-4 shrink-0" />
              {t('cd.t.nothingProposed')}
            </p>
          ) : (
            <p className="mt-1 text-sm text-text-primary">
              <span className="font-mono">{preview.code}</span> {t('cd.t.at')} {preview.rate}{' '}
              % — {preview.treatment_label}
            </p>
          )}
          {preview.warnings.map((warning) => (
            <p
              key={warning.code}
              data-testid={`party-tax-warning-${warning.code}`}
              className="mt-2 rounded-md border border-status-warning/40 bg-status-warning/10 px-2 py-1 text-xs text-status-warning"
            >
              {warning.text}
              <CompanyCountryLink code={warning.code} />
            </p>
          ))}
        </div>
      )}
    </div>
  )
}

/** The list of identifiers, each with its own state and actions. */
function TaxIdList({
  party,
  canEdit,
  onChanged,
}: {
  party: Party
  canEdit: boolean
  onChanged: () => Promise<void>
}) {
  const t = useT()
  const [adding, setAdding] = React.useState(false)

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs font-medium uppercase tracking-wide text-text-tertiary">
          {t('cd.t.identifiers')}
        </p>
        {canEdit && (
          <button
            type="button"
            data-testid="tax-id-add"
            onClick={() => setAdding((open) => !open)}
            className="rounded-md border border-border px-2.5 py-1.5 text-xs text-text-primary hover:bg-bg-hover"
          >
            {adding ? t('cd.t.cancel') : t('cd.t.addAnother')}
          </button>
        )}
      </div>

      {adding && (
        <NewTaxIdPanel
          party={party}
          onDone={async () => {
            setAdding(false)
            await onChanged()
          }}
        />
      )}

      {party.tax_ids.length === 0 ? (
        <p data-testid="tax-ids-empty" className="text-sm text-text-tertiary">
          {t('cd.t.none')}
        </p>
      ) : (
        <ul className="space-y-2">
          {party.tax_ids.map((taxId) => (
            <li key={taxId.id}>
              <TaxIdRow
                party={party}
                taxId={taxId}
                canEdit={canEdit}
                onChanged={onChanged}
              />
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function TaxIdRow({
  party,
  taxId,
  canEdit,
  onChanged,
}: {
  party: Party
  taxId: PartyTaxId
  canEdit: boolean
  onChanged: () => Promise<void>
}) {
  const t = useT()
  const formatDate = useFormatDate()
  const [busy, setBusy] = React.useState<string | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [historyOpen, setHistoryOpen] = React.useState(false)
  const [confirming, setConfirming] = React.useState(false)

  const check = taxId.latest_check
  const chip = check ? CHECK_CHIPS[check.status] : null
  const manual = check?.provider === 'manual'
  const nameChip = check?.name_match
    ? NAME_MATCH_CHIPS[check.name_match]
    : null

  async function act(path: string, label: string, failed: string) {
    setBusy(label)
    setError(null)
    try {
      await api.post(`/parties/${party.id}/tax-ids/${taxId.id}/${path}`, {})
      await onChanged()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : failed)
    } finally {
      setBusy(null)
    }
  }

  return (
    <div
      data-testid={`tax-id-${taxId.id}`}
      className={`rounded-md border border-border p-3 ${
        taxId.is_active ? '' : 'opacity-60'
      }`}
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-sm text-text-primary">{taxId.value}</span>
        <span className="text-xs text-text-tertiary">
          {taxIdKindLabel(t, taxId.kind)}
          {taxId.country && ` · ${countryLabel(taxId.country)}`}
        </span>
        {taxId.is_primary && (
          <Chip tone="neutral" testid={`tax-id-primary-${taxId.id}`}>
            {t('cd.t.primary')}
          </Chip>
        )}
        {!taxId.is_active && (
          <Chip tone="warning" testid={`tax-id-retired-${taxId.id}`}>
            {t('cd.t.retired')}
          </Chip>
        )}
        {/* Manual confirmations are their own chip, never the registry's.
            A green "Confirmed" that turned out to be a colleague's note
            would be the most expensive kind of mistake here. */}
        {manual ? (
          <Chip tone="neutral" testid={`tax-id-status-manual-${taxId.id}`}>
            {t('cd.t.byHand')}
          </Chip>
        ) : (
          chip && (
            <Chip
              tone={chip.tone}
              testid={`tax-id-status-${check!.status}-${taxId.id}`}
            >
              {t(chip.label)}
            </Chip>
          )
        )}
        {nameChip && (
          <Chip
            tone={nameChip.tone}
            testid={`tax-id-name-${check!.name_match}-${taxId.id}`}
          >
            {t(nameChip.label)}
          </Chip>
        )}
      </div>

      {/* When and when next. */}
      <p className="mt-1 text-xs text-text-tertiary">
        {check
          ? t('cd.t.checked', { date: formatDate(check.checked_at) })
          : t('cd.t.never')}
        {taxId.next_check_at
          ? t('cd.t.next', { date: formatDate(taxId.next_check_at) })
          : taxId.verifiable
            ? t('cd.t.noFurther')
            : t('cd.t.noRegister')}
        {check?.qualified && t('cd.t.qualifiedConsult')}
      </p>

      {/* The plain-words explanation, for the states that are not findings. */}
      {check && CHECK_SENTENCES[check.status] && (
        <p
          data-testid={`tax-id-plain-${check.status}-${taxId.id}`}
          className="mt-1 text-xs text-text-secondary"
        >
          {t(CHECK_SENTENCES[check.status])}
        </p>
      )}

      {/* Both names, side by side, so a reviewer can see what differs. */}
      {check?.registered_name && (
        <p className="mt-1 text-xs text-text-secondary">
          <span data-testid={`tax-id-registry-name-${taxId.id}`}>
            {t('cd.t.registrySays')} <strong>{check.registered_name}</strong>
          </span>
          {' · '}
          <span data-testid={`tax-id-party-name-${taxId.id}`}>
            {t('cd.t.contactSays')} <strong>{party.name}</strong>
          </span>
        </p>
      )}
      {check?.consultation_ref && (
        <p className="mt-1 text-[11px] text-text-tertiary">
          {t('cd.t.consultRef', { ref: check.consultation_ref })}
        </p>
      )}
      {manual && check?.manual_note && (
        <p className="mt-1 text-xs text-text-secondary">
          “{check.manual_note}”
          {check.evidence_reference && ` (${check.evidence_reference})`}
        </p>
      )}

      {/* A flagged change, with its own acknowledgement. */}
      {taxId.needs_attention && (
        <AcknowledgePanel
          party={party}
          taxId={taxId}
          canEdit={canEdit}
          onDone={onChanged}
        />
      )}

      {error && (
        <p
          role="alert"
          data-testid={`tax-id-error-${taxId.id}`}
          className="mt-2 rounded-md border border-status-error/40 bg-status-error/10 px-2 py-1 text-xs text-status-error"
        >
          {error}
        </p>
      )}

      <div className="mt-2 flex flex-wrap gap-2">
        {canEdit && taxId.is_active && (
          <button
            type="button"
            data-testid={`tax-id-check-${taxId.id}`}
            onClick={() => void act('check', 'check this', t('cd.t.checkFailed'))}
            disabled={busy !== null || !taxId.verifiable}
            className="rounded-md border border-border px-2 py-1 text-xs text-text-primary hover:bg-bg-hover disabled:opacity-50"
          >
            {busy === 'check this'
              ? t('cd.t.checking')
              : taxId.verifiable
                ? t('cd.t.checkNow')
                : t('cd.t.noRegisterBtn')}
          </button>
        )}
        {canEdit && taxId.is_active && !taxId.verifiable && (
          <button
            type="button"
            data-testid={`tax-id-confirm-${taxId.id}`}
            onClick={() => setConfirming((open) => !open)}
            className="rounded-md border border-border px-2 py-1 text-xs text-text-primary hover:bg-bg-hover"
          >
            {confirming ? t('cd.t.cancel') : t('cd.t.confirmManually')}
          </button>
        )}
        <button
          type="button"
          data-testid={`tax-id-history-${taxId.id}`}
          onClick={() => setHistoryOpen((open) => !open)}
          className="rounded-md border border-border px-2 py-1 text-xs text-text-secondary hover:bg-bg-hover"
        >
          {historyOpen ? t('cd.t.hideHistory') : t('cd.t.history')}
        </button>
        {canEdit && (
          <button
            type="button"
            data-testid={`tax-id-retire-${taxId.id}`}
            onClick={() =>
              void act(
                taxId.is_active ? 'retire' : 'reactivate',
                taxId.is_active ? 'retire this' : 'use this again',
                taxId.is_active ? t('cd.t.retireFailed') : t('cd.t.reactivateFailed'),
              )
            }
            disabled={busy !== null}
            className="rounded-md border border-border px-2 py-1 text-xs text-text-secondary hover:bg-bg-hover disabled:opacity-50"
          >
            {taxId.is_active ? t('cd.t.retire') : t('cd.t.useAgain')}
          </button>
        )}
      </div>

      {confirming && (
        <ManualConfirmPanel
          party={party}
          taxId={taxId}
          onDone={async () => {
            setConfirming(false)
            await onChanged()
          }}
        />
      )}
      {historyOpen && <HistoryDrawer party={party} taxId={taxId} />}
    </div>
  )
}

function AcknowledgePanel({
  party,
  taxId,
  canEdit,
  onDone,
}: {
  party: Party
  taxId: PartyTaxId
  canEdit: boolean
  onDone: () => Promise<void>
}) {
  const t = useT()
  const [note, setNote] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  async function go() {
    setBusy(true)
    setError(null)
    try {
      await api.post(
        `/parties/${party.id}/tax-ids/${taxId.id}/checks/${taxId.latest_check?.id}/acknowledge`,
        { note },
      )
      await onDone()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cd.t.ackFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      data-testid={`tax-id-attention-${taxId.id}`}
      className="mt-2 space-y-2 rounded-md border border-status-warning/40 bg-status-warning/10 p-2"
    >
      <p className="flex items-start gap-2 text-xs text-status-warning">
        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
        {taxId.needs_attention_reason}
      </p>
      {canEdit && (
        <>
          <Input
            aria-label={t('cd.t.ackAria')}
            value={note}
            placeholder={t('cd.t.ackPlaceholder')}
            onChange={(event) => setNote(event.target.value)}
          />
          {error && (
            <p role="alert" className="text-xs text-status-error">
              {error}
            </p>
          )}
          <button
            type="button"
            data-testid={`tax-id-acknowledge-${taxId.id}`}
            onClick={() => void go()}
            disabled={busy || note.trim().length < 3}
            className="rounded-md bg-accent px-2.5 py-1 text-xs font-medium text-white disabled:opacity-60"
          >
            {busy
              ? t('cd.t.saving')
              : note.trim().length < 3
                ? t('cd.t.ackAddNote')
                : t('cd.t.ack')}
          </button>
        </>
      )}
    </div>
  )
}

function ManualConfirmPanel({
  party,
  taxId,
  onDone,
}: {
  party: Party
  taxId: PartyTaxId
  onDone: () => Promise<void>
}) {
  const t = useT()
  const [note, setNote] = React.useState('')
  const [reference, setReference] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  async function go() {
    setBusy(true)
    setError(null)
    try {
      await api.post(
        `/parties/${party.id}/tax-ids/${taxId.id}/manual-confirmation`,
        { note, evidence_reference: reference || null },
      )
      await onDone()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cd.t.manualFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      data-testid={`tax-id-confirm-panel-${taxId.id}`}
      className="mt-2 space-y-2 rounded-md border border-border bg-bg-secondary p-2"
    >
      <p className="text-xs text-text-secondary">
        {t('cd.t.manualExplain')}
      </p>
      <Input
        aria-label={t('cd.t.confirmAria')}
        value={note}
        placeholder={t('cd.t.confirmPlaceholder')}
        onChange={(event) => setNote(event.target.value)}
      />
      <Input
        aria-label={t('cd.t.evidenceAria')}
        value={reference}
        placeholder={t('cd.t.evidencePlaceholder')}
        onChange={(event) => setReference(event.target.value)}
      />
      {error && (
        <p role="alert" className="text-xs text-status-error">
          {error}
        </p>
      )}
      <button
        type="button"
        data-testid={`tax-id-confirm-submit-${taxId.id}`}
        onClick={() => void go()}
        disabled={busy || note.trim().length < 3}
        className="rounded-md bg-accent px-2.5 py-1 text-xs font-medium text-white disabled:opacity-60"
      >
        {busy
          ? t('cd.t.saving')
          : note.trim().length < 3
            ? t('cd.t.sayHow')
            : t('cd.t.record')}
      </button>
    </div>
  )
}

/** Every check of one identifier, with what came back. */
function HistoryDrawer({
  party,
  taxId,
}: {
  party: Party
  taxId: PartyTaxId
}) {
  const t = useT()
  const formatDate = useFormatDate()
  const [rows, setRows] = React.useState<PartyVatCheck[] | null>(null)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    void (async () => {
      try {
        setRows(
          await api.get<PartyVatCheck[]>(
            `/parties/${party.id}/tax-ids/${taxId.id}/checks`,
          ),
        )
      } catch (err) {
        setError(err instanceof ApiError ? err.detail : t('cd.t.historyFailed'))
      }
    })()
  }, [party.id, taxId.id, t])

  if (error) {
    return (
      <p role="alert" className="mt-2 text-xs text-status-error">
        {error}
      </p>
    )
  }
  if (rows === null) {
    return (
      <p className="mt-2 text-xs text-text-tertiary">{t('cd.t.historyLoading')}</p>
    )
  }
  if (rows.length === 0) {
    return (
      <p
        data-testid={`tax-id-history-empty-${taxId.id}`}
        className="mt-2 text-xs text-text-tertiary"
      >
        {t('cd.t.historyEmpty')}
      </p>
    )
  }

  return (
    <ul
      data-testid={`tax-id-history-list-${taxId.id}`}
      className="mt-2 space-y-1 border-t border-border pt-2"
    >
      {rows.map((row) => (
        <li key={row.id} className="text-xs text-text-secondary">
          <span className="text-text-tertiary">{formatDate(row.checked_at)}</span>{' '}
          <strong>
            {row.provider === 'manual'
              ? t('cd.t.handLower')
              : CHECK_CHIPS[row.status]
                ? t(CHECK_CHIPS[row.status].label)
                : row.status}
          </strong>{' '}
          <span className="text-text-tertiary">
            · {row.provider} · {row.trigger_kind} ·{' '}
            {row.qualified ? t('cd.t.qualified') : t('cd.t.simple')}
          </span>
          {row.consultation_ref && (
            <span className="text-text-tertiary"> · {row.consultation_ref}</span>
          )}
          {row.registered_name && (
            <span className="text-text-tertiary">
              {' '}
              · {t('cd.t.registryName', { name: row.registered_name })}
            </span>
          )}
        </li>
      ))}
    </ul>
  )
}

function NewTaxIdPanel({
  party,
  onDone,
}: {
  party: Party
  onDone: () => Promise<void>
}) {
  const t = useT()
  const [kind, setKind] = React.useState('vat')
  const [value, setValue] = React.useState('')
  const [country, setCountry] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  async function go() {
    setBusy(true)
    setError(null)
    try {
      await api.post(`/parties/${party.id}/tax-ids`, {
        kind,
        value,
        country: country || null,
      })
      setValue('')
      await onDone()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cd.t.newFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      data-testid="tax-id-new-panel"
      className="space-y-2 rounded-md border border-border p-3"
    >
      <select
        aria-label={t('cd.t.kindAria')}
        value={kind}
        onChange={(event) => setKind(event.target.value)}
        className="w-full rounded-md border border-border bg-bg-primary px-3 py-2 text-sm"
      >
        {TAX_ID_KINDS.map((key) => (
          <option key={key} value={key}>
            {taxIdKindLabel(t, key)}
          </option>
        ))}
      </select>
      <div className="flex gap-2">
        <Input
          aria-label={t('cd.t.identifierAria')}
          value={value}
          placeholder="ATU12345678"
          onChange={(event) => setValue(event.target.value)}
        />
        <CountrySelect
          aria-label={t('cd.t.countryAria')}
          allowEmpty
          placeholder={t('cd.t.fromNumber')}
          value={country}
          onChange={(code) => setCountry(code ?? '')}
          className="min-w-[12rem]"
        />
      </div>
      {error && (
        <p
          role="alert"
          data-testid="tax-id-new-error"
          className="rounded-md border border-status-error/40 bg-status-error/10 px-2 py-1 text-xs text-status-error"
        >
          {error}
        </p>
      )}
      <button
        type="button"
        data-testid="tax-id-new-submit"
        onClick={() => void go()}
        disabled={busy || !value.trim()}
        className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60"
      >
        {busy ? t('cd.t.adding') : t('cd.t.add')}
      </button>
    </div>
  )
}


function BankingTab({
  party,
  canEdit,
  onSaved,
}: {
  party: Party
  canEdit: boolean
  onSaved: () => Promise<void>
}) {
  const t = useT()
  const [iban, setIban] = React.useState('')
  const [label, setLabel] = React.useState('')
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  async function add() {
    setSaving(true)
    setError(null)
    try {
      await api.post(`/parties/${party.id}/bank-accounts`, {
        iban,
        label: label || null,
        is_default: party.bank_accounts.length === 0,
      })
      setIban('')
      setLabel('')
      await onSaved()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('cd.bk.addFailed'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-4">
      {party.bank_accounts.map((account) => (
        <Row key={account.id} label={account.label ?? t('cd.bk.account')}>
          <span className="font-mono">{account.iban}</span>
          {account.is_default && (
            <span className="ml-2 text-[11px] text-text-tertiary">{t('cd.a.default')}</span>
          )}
        </Row>
      ))}
      {party.bank_accounts.length === 0 && (
        <p className="text-sm text-text-tertiary">{t('cd.bk.none')}</p>
      )}

      {canEdit && (
        <div className="space-y-2 rounded-md border border-border p-3">
          <p className="text-xs font-medium text-text-secondary">{t('cd.bk.addTitle')}</p>
          <Input
            aria-label="IBAN"
            placeholder="AT61 1904 3002 3457 3201"
            value={iban}
            onChange={(event) => setIban(event.target.value)}
          />
          <Input
            aria-label={t('cd.bk.labelAria')}
            placeholder={t('cd.bk.labelPlaceholder')}
            value={label}
            onChange={(event) => setLabel(event.target.value)}
          />
          {error && (
            <p role="alert" className="text-sm text-status-error">
              {error}
            </p>
          )}
          <button
            type="button"
            data-testid="party-bank-add"
            onClick={() => void add()}
            disabled={saving || !iban.trim()}
            className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60"
          >
            {saving ? t('cd.t.adding') : t('cd.bk.add')}
          </button>
        </div>
      )}
    </div>
  )
}

/** Exactly what a document would use, with every source named.
 *
 *  Its own panel rather than scattered through the tabs, because "what will
 *  the invoice actually say" is one question and answering it in six places
 *  is six places for it to disagree with itself. */
function ResolvedPanel({
  party,
  resolved,
}: {
  party: Party
  resolved: ResolvedRecipient
}) {
  const t = useT()
  const address = resolved.billing_address.value as Record<string, string> | null

  return (
    <aside
      data-testid="party-resolved-panel"
      className="h-fit rounded-md border border-border bg-bg-secondary p-4"
    >
      <h2 className="text-xs font-semibold uppercase tracking-wide text-text-tertiary">
        {t('cd.rp.title')}
      </h2>
      <dl className="mt-3 space-y-3 text-sm">
        <Resolved label={t('cd.rp.madeOutTo')} field={resolved.invoice_name} resolved={resolved} />
        {resolved.owner_name?.value ? (
          <Resolved label={t('cd.rp.owner')} field={resolved.owner_name} resolved={resolved} />
        ) : null}
        <Resolved label={t('cd.rp.attention')} field={resolved.contact_name} resolved={resolved} />
        <div>
          <dt className="text-xs text-text-tertiary">{t('cd.rp.billingAddress')}</dt>
          <dd className="text-text-primary">
            <Inherited
              field={resolved.billing_address}
              ownLevel={resolved.own_level}
              names={resolved.names as Record<string, unknown>}
            >
              {address
                ? [address.street, address.zip, address.city, countryLabel(address.country)]
                    .filter(Boolean)
                    .join(', ')
                : '—'}
            </Inherited>
          </dd>
        </div>
        <Resolved label={t('cd.rp.vatId')} field={resolved.vat_id} resolved={resolved} />
        <Resolved label={t('cd.t.taxCountry')} field={resolved.tax_country} resolved={resolved} format={countryLabel} />
        <Resolved label={t('cd.rp.email')} field={resolved.email} resolved={resolved} />
        <div>
          <dt className="text-xs text-text-tertiary">{t('cd.t.treatedAs')}</dt>
          <dd className="text-text-primary">
            {resolved.buyer_type === 'business' || resolved.buyer_type === 'private'
              ? t(`cd.t.buyerType.${resolved.buyer_type}` as MessageKey)
              : resolved.buyer_type}
          </dd>
        </div>
      </dl>
      <p className="mt-3 text-[11px] text-text-tertiary">
        {t('cd.rp.copy')}
      </p>
    </aside>
  )
}

function Resolved({
  label,
  field,
  resolved,
  format = String,
}: {
  label: string
  field: ResolvedField
  resolved: ResolvedRecipient
  /** How the value is written — `countryLabel` for a country. */
  format?: (value: string) => string
}) {
  return (
    <div>
      <dt className="text-xs text-text-tertiary">{label}</dt>
      <dd className="text-text-primary">
        <Inherited
          field={field}
          ownLevel={resolved.own_level}
          names={resolved.names as Record<string, unknown>}
        >
          {field.value === null || field.value === undefined
            ? '—'
            : format(String(field.value))}
        </Inherited>
      </dd>
    </div>
  )
}

function ArchiveButton({
  party,
  onDone,
}: {
  party: Party
  onDone: () => Promise<void>
}) {
  const t = useT()
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  async function go() {
    setBusy(true)
    setError(null)
    try {
      await api.post(
        `/parties/${party.id}/${party.is_active ? 'archive' : 'reactivate'}`,
        {},
      )
      await onDone()
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : t('cd.ar.failed'),
      )
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="text-right">
      <button
        type="button"
        data-testid="party-archive"
        onClick={() => void go()}
        disabled={busy}
        className="rounded-md border border-border px-2.5 py-1.5 text-sm text-text-primary hover:bg-bg-hover disabled:opacity-50"
      >
        {busy ? '…' : party.is_active ? t('cd.ar.archive') : t('cd.ar.reactivate')}
      </button>
      {error && (
        <p
          role="alert"
          data-testid="party-archive-error"
          className="mt-2 max-w-sm rounded-md border border-status-error/40 bg-status-error/10 px-3 py-2 text-left text-xs text-status-error"
        >
          {error}
        </p>
      )}
    </div>
  )
}
