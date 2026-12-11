'use client'

import * as React from 'react'
import { AlertTriangle } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { SlotText, SLOT } from '@/components/shared/slot-text'
import { SaveRow } from '@/components/settings/company-section'
import { usePermissions } from '@/hooks/use-permissions'
import { useCompanyStore } from '@/stores/company-store'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type { Company, CompanyMember, CompanyRole } from '@/types'

/**
 * Settings → Admin → Security → the company's two-factor rules.
 *
 * Used to be its own page under Settings → Company; it moved into Admin so all
 * security settings are in one place. Still gated on the COMPANY permission
 * (`company.settings.edit`), not on the installation role: a company owner who
 * is not an installation administrator can still reach it.
 *
 * `require_2fa_roles` and `tax_advisor_reports` have been columns since P0b-1
 * and `PATCH /company` has always written them; what was missing was the
 * screen.
 *
 * **The consequence is stated before the save, not after.** Adding a role here
 * forces every member holding it into two-factor enrolment at their next
 * login, and `two_factor_required_for` then refuses to let them turn it off
 * again. For someone whose mail is broken and who has no authenticator, that
 * is a lockout — recoverable only by a superadmin through Settings → Admin.
 *
 * So the warning is not a toast afterwards and not help text beside the field.
 * It appears the moment a role is ticked, it NAMES the people it would affect
 * and says which of them have 2FA already, and the save button says what it is
 * about to do. The person making the change is the only one who can know
 * whether those people can receive mail.
 *
 * `tax_advisor` is shown as permanently on and cannot be unticked: that role
 * is required to have 2FA on every install, because it is the one role
 * routinely held by someone outside the company.
 */

const ROLES: { value: CompanyRole; label: MessageKey }[] = [
  { value: 'owner', label: 'mb.role.owner' },
  { value: 'admin', label: 'mb.role.admin' },
  { value: 'accountant', label: 'mb.role.accountant' },
  { value: 'producer', label: 'mb.role.producer' },
  { value: 'staff', label: 'mb.role.staff' },
]

export function CompanySecurityPanel() {
  const t = useT()
  const { can, loaded, active } = usePermissions()
  const activeCompanyId = useCompanyStore((state) => state.activeCompanyId)

  const [company, setCompany] = React.useState<Company | null>(null)
  const [roles, setRoles] = React.useState<CompanyRole[]>([])
  const [members, setMembers] = React.useState<CompanyMember[]>([])
  const [saving, setSaving] = React.useState(false)
  const [saved, setSaved] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const allowed = loaded && can('company.settings.edit')
  // Members are only readable with `company.members.manage`. Owners and admins
  // hold both keys, so in practice this is always available on this screen —
  // but asked for rather than assumed, because the warning degrades to a
  // general sentence rather than 404-ing the page if it ever is not.
  const canSeeMembers = loaded && can('company.members.manage')

  React.useEffect(() => {
    if (!allowed) return
    let cancelled = false
    void (async () => {
      try {
        const loadedCompany = await api.get<Company>('/company')
        if (cancelled) return
        setCompany(loadedCompany)
        setRoles(loadedCompany.require_2fa_roles)
        if (canSeeMembers) {
          setMembers(await api.get<CompanyMember[]>('/company/members'))
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.detail : t('adm.sec.loadFailed'))
        }
      }
    })()
    return () => {
      cancelled = true
    }
  }, [allowed, canSeeMembers, activeCompanyId, t])

  const stored = company?.require_2fa_roles ?? []
  const added = roles.filter((role) => !stored.includes(role))

  /** Members who hold a role being ADDED and have no second factor yet.
   *
   *  The whole point of the warning: these are the accounts that will be
   *  forced into enrolment, and the ones among them who cannot receive mail
   *  are the ones who will be locked out. Named rather than counted, because
   *  the person saving has to recognise them to judge it. */
  const affected = members.filter(
    (member) =>
      member.is_active &&
      added.includes(member.role) &&
      !member.two_factor_enabled,
  )

  function toggle(role: CompanyRole, on: boolean) {
    setRoles((prev) => (on ? [...prev, role] : prev.filter((r) => r !== role)))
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
        require_2fa_roles: roles,
        tax_advisor_reports: company.tax_advisor_reports,
      })
      setCompany(updated)
      setRoles(updated.require_2fa_roles)
      setSaved(true)
      if (canSeeMembers) {
        setMembers(await api.get<CompanyMember[]>('/company/members'))
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('adm.sec.saveFailed'))
    } finally {
      setSaving(false)
    }
  }

  if (!loaded) {
    return <p className="text-sm text-text-tertiary">{t('common.loading')}</p>
  }
  if (!allowed) {
    return (
      <p className="text-sm text-text-secondary">
        {t('adm.sec.noPermission', { company: active?.display_name ?? t('adm.sec.thisCompanyNo') })}
      </p>
    )
  }

  return (
    <section className="max-w-3xl" data-testid="company-security">
      <h2 className="text-sm font-semibold text-text-primary">
        {t('adm.sec.title', { company: active?.display_name ?? t('adm.sec.thisCompany') })}
      </h2>
      <p className="mt-1 mb-5 text-sm text-text-secondary">
        {t('adm.sec.intro')}
      </p>
      {!company ? (
        <p className="text-sm text-text-tertiary">{error ?? t('common.loading')}</p>
      ) : (
        <form onSubmit={save} className="space-y-6">
          <fieldset className="space-y-2">
            <legend className="text-xs font-medium text-text-secondary">
              {t('adm.sec.legend')}
            </legend>

            {ROLES.map((role) => (
              <label key={role.value} className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={roles.includes(role.value)}
                  onChange={(e) => toggle(role.value, e.target.checked)}
                />
                <span className="text-sm text-text-primary">{t(role.label)}</span>
              </label>
            ))}

            <label
              className="flex items-center gap-2 opacity-70"
              title={t('adm.sec.taxTitle')}
            >
              <input type="checkbox" checked disabled readOnly />
              <span className="text-sm text-text-primary">{t('mb.role.tax_advisor')}</span>
              <span className="text-[11px] text-text-tertiary">
                {t('adm.sec.taxAlways')}
              </span>
            </label>
          </fieldset>

          {/* The consequence, BEFORE the save, and only when there is one. */}
          {added.length > 0 && (
            <div
              role="status"
              data-testid="require-2fa-consequence"
              className="flex gap-2.5 rounded-md border border-status-warning/40 bg-status-warning/10 px-3 py-2.5"
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-status-warning" />
              <div className="space-y-1.5 text-xs text-text-secondary">
                <p className="font-medium text-text-primary">
                  {t('adm.sec.forceTitle')}
                </p>
                <p>
                  {t('adm.sec.forceBody', {
                    roles: added
                      .map((role) => {
                        const known = ROLES.find((r) => r.value === role)
                        return known ? t(known.label) : role
                      })
                      .join(', '),
                  })}
                </p>
                {canSeeMembers ? (
                  affected.length > 0 ? (
                    <p>
                      <SlotText
                        text={t('adm.sec.affects', { names: SLOT })}
                        slot={
                          <strong className="text-text-primary">
                            {affected.map((member) => member.name).join(', ')}
                          </strong>
                        }
                      />
                    </p>
                  ) : (
                    <p>
                      {t('adm.sec.noneAffected', { count: added.length })}
                    </p>
                  )
                ) : (
                  <p>
                    {t('adm.sec.check', { count: added.length })}
                  </p>
                )}
              </div>
            </div>
          )}

          <label className="flex items-start gap-2 border-t border-border pt-5">
            <input
              type="checkbox"
              checked={company.tax_advisor_reports}
              onChange={(e) => {
                setCompany({ ...company, tax_advisor_reports: e.target.checked })
                setSaved(false)
              }}
              className="mt-0.5"
            />
            <span className="flex flex-col">
              <span className="text-xs font-medium text-text-secondary">
                {t('adm.sec.advisorReports')}
              </span>
              <span className="text-[11px] text-text-tertiary">
                {t('adm.sec.advisorReportsHint')}
              </span>
            </span>
          </label>

          <SaveRow
            saving={saving}
            saved={saved}
            error={error}
            label={added.length > 0 ? t('adm.sec.saveForce') : t('settings.saveChanges')}
          />
        </form>
      )}
    </section>
  )
}
