'use client'

import * as React from 'react'
import { Loader2, UserPlus, X } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { usePermissions } from '@/hooks/use-permissions'
import { CrewCell } from '@/components/settings/team-crew'
import { useIntlLocale, useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type { CompanyMember, CompanyRole, CrewRoleSuggestions, LaborItemChoice, TeamMember, TeamPage } from '@/types'

/**
 * Settings → Company → Team (the members page; R2 renamed it and added the
 * Crew column — there is no second page).
 *
 * Invite by email with a role and an optional expiry; change either; revoke.
 * Everything here talks to `/company/members`, which resolves the company
 * from the header `lib/api` attaches — there is no company id anywhere on
 * this page, which is what makes "the screen is showing the wrong company's
 * members" impossible rather than unlikely.
 *
 * The expiry field is the reason the whole screen exists in P0b-1 rather than
 * with the rest of company settings in P0b-2: a tax advisor is engaged for a
 * period (SCOPE §9.3b), and granting one without being able to say until when
 * is how a temporary access becomes a permanent one.
 */

const ROLES: { value: CompanyRole; label: MessageKey; hint: MessageKey }[] = [
  { value: 'owner', label: 'mb.role.owner', hint: 'mb.hint.owner' },
  { value: 'admin', label: 'mb.role.admin', hint: 'mb.hint.admin' },
  { value: 'accountant', label: 'mb.role.accountant', hint: 'mb.hint.accountant' },
  { value: 'producer', label: 'mb.role.producer', hint: 'mb.hint.producer' },
  { value: 'staff', label: 'mb.role.staff', hint: 'mb.hint.staff' },
  { value: 'tax_advisor', label: 'mb.role.tax_advisor', hint: 'mb.hint.tax_advisor' },
]

/** The browser's own date format in English (as before); the reader's language otherwise. */
function formatDate(value: string | null, locale: string): string {
  if (!value) return '—'
  return new Date(value).toLocaleDateString(locale === 'en-GB' ? undefined : locale)
}

export default function CompanyMembersPage() {
  const t = useT()
  const locale = useIntlLocale()
  const { can, loaded, active } = usePermissions()
  const [members, setMembers] = React.useState<CompanyMember[]>([])
  const [loading, setLoading] = React.useState(true)
  const [error, setError] = React.useState<string | null>(null)

  const [email, setEmail] = React.useState('')
  const [name, setName] = React.useState('')
  const [role, setRole] = React.useState<CompanyRole>('staff')
  const [expiresAt, setExpiresAt] = React.useState('')
  const [inviting, setInviting] = React.useState(false)
  const [notice, setNotice] = React.useState<string | null>(null)
  // R2. The Crew column, keyed by user id, and the roles one can pick.
  const [team, setTeam] = React.useState<Record<string, TeamMember>>({})
  const [laborItems, setLaborItems] = React.useState<LaborItemChoice[]>([])
  const [crewNotice, setCrewNotice] = React.useState<string | null>(null)

  const allowed = can('company.members.manage')

  const refresh = React.useCallback(async () => {
    setLoading(true)
    try {
      const [loadedMembers, loadedTeam] = await Promise.all([
        api.get<CompanyMember[]>('/company/members'),
        // The Crew column is extra: if it fails, the members still show.
        api.get<TeamPage>('/team').catch(() => ({ members: [] }) as TeamPage),
      ])
      setMembers(loadedMembers)
      setTeam(Object.fromEntries(loadedTeam.members.map((entry) => [entry.user_id, entry])))
      setError(null)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('mb.loadFailed'))
    } finally {
      setLoading(false)
    }
  }, [t])

  React.useEffect(() => {
    if (!loaded || !allowed) {
      setLoading(false)
      return
    }
    void refresh()
    api
      .get<CrewRoleSuggestions>('/crew/roles')
      .then((roles) => setLaborItems(roles.labor_items ?? []))
      .catch(() => setLaborItems([]))
    // Re-fetches when the active company changes, which is the whole point of
    // keying on it: switching company must not leave the previous company's
    // members on screen.
  }, [loaded, allowed, active?.id, refresh])

  async function invite(event: React.FormEvent) {
    event.preventDefault()
    setInviting(true)
    setNotice(null)
    setError(null)
    try {
      const created = await api.post<CompanyMember>('/company/members', {
        email: email.trim(),
        role,
        name: name.trim() || null,
        // A date input gives "2026-10-30" with no time. Sent as the end of
        // that day in UTC rather than its start, so "expires 30 October"
        // means the 30th is still a working day for them.
        expires_at: expiresAt ? new Date(`${expiresAt}T23:59:59Z`).toISOString() : null,
      })
      setNotice(
        created.status === 'pending_invite'
          ? t('mb.invited', { email: created.email })
          : t('mb.added', { email: created.email }),
      )
      setEmail('')
      setName('')
      setExpiresAt('')
      await refresh()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('mb.addFailed'))
    } finally {
      setInviting(false)
    }
  }

  async function changeRole(member: CompanyMember, next: CompanyRole) {
    setError(null)
    try {
      await api.patch(`/company/members/${member.id}`, { role: next })
      await refresh()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('mb.roleFailed'))
    }
  }

  async function revoke(member: CompanyMember) {
    setError(null)
    try {
      await api.delete(`/company/members/${member.id}`)
      await refresh()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('mb.revokeFailed'))
    }
  }

  if (!loaded) {
    return (
      <div className="flex items-center gap-2 p-4 md:p-8 text-sm text-text-tertiary">
        <Loader2 className="h-4 w-4 animate-spin" />
        {t('common.loading')}
      </div>
    )
  }

  if (!allowed) {
    // Stated, not blank. Rule 17c: a screen that shows nothing and says
    // nothing is the state this codebase has agreed never to produce.
    return (
      <div className="p-4 md:p-8">
        <h1 className="text-lg font-semibold text-text-primary">{t('mb.title')}</h1>
        <p className="mt-2 text-sm text-text-secondary">
          {t('mb.noPermission', { company: active?.display_name ?? t('mb.thisCompany') })}
        </p>
      </div>
    )
  }

  return (
    <div className="p-4 md:p-8">
      <h1 className="text-lg font-semibold text-text-primary">{t('mb.title')}</h1>
      <p className="mt-1 text-sm text-text-secondary">
        {t('mb.intro', { company: active?.display_name ?? t('mb.thisCompany') })}
      </p>

      <form
        onSubmit={invite}
        className="mt-6 space-y-3 rounded-lg border border-border bg-bg-secondary p-4"
      >
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="flex flex-col gap-1">
            <span className="text-xs font-medium text-text-secondary">{t('mb.email')}</span>
            <Input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="advisor@example.com"
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-xs font-medium text-text-secondary">
              {t('mb.name')} <span className="text-text-tertiary">{t('mb.nameFor')}</span>
            </span>
            <Input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Anna Berger"
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-xs font-medium text-text-secondary">{t('mb.role')}</span>
            <select
              value={role}
              onChange={(e) => setRole(e.target.value as CompanyRole)}
              className="h-9 rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary"
            >
              {ROLES.map((option) => (
                <option key={option.value} value={option.value}>
                  {t(option.label)}
                </option>
              ))}
            </select>
            <span className="text-[11px] text-text-tertiary">
              {t(ROLES.find((option) => option.value === role)?.hint ?? 'mb.hint.staff')}
            </span>
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-xs font-medium text-text-secondary">
              {t('mb.ends')} <span className="text-text-tertiary">{t('mb.optional')}</span>
            </span>
            <Input
              type="date"
              value={expiresAt}
              onChange={(e) => setExpiresAt(e.target.value)}
            />
            <span className="text-[11px] text-text-tertiary">
              {t('mb.endsHint')}
            </span>
          </label>
        </div>

        <div className="flex items-center gap-3">
          {/* Disabled only while the request is in flight, and it says so.
              A control that is dead because something is merely unknown is
              exactly what rule 17c forbids — the server enforces the rules
              regardless, so there is nothing to wait for. */}
          <Button type="submit" disabled={inviting}>
            {inviting ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <UserPlus className="h-4 w-4" />
            )}
            {inviting ? t('mb.adding') : t('mb.add')}
          </Button>
          {notice && <span className="text-xs text-text-secondary">{notice}</span>}
        </div>
      </form>

      {crewNotice && (
        <p data-testid="crew-notice" className="mt-4 rounded-md border border-border bg-bg-secondary px-3 py-2 text-sm text-text-secondary">
          {crewNotice}
        </p>
      )}

      {error && (
        <p className="mt-4 rounded-md border border-status-error/40 bg-status-error/10 px-3 py-2 text-sm text-status-error">
          {error}
        </p>
      )}

      <div className="mt-6 overflow-hidden rounded-lg border border-border">
        {loading ? (
          <div className="flex items-center gap-2 p-4 text-sm text-text-tertiary">
            <Loader2 className="h-4 w-4 animate-spin" />
            {t('mb.loadingMembers')}
          </div>
        ) : members.length === 0 ? (
          <p className="p-4 text-sm text-text-tertiary">{t('mb.none')}</p>
        ) : (
          <table className="w-full text-sm">
            <thead className="bg-bg-secondary text-left text-xs text-text-tertiary">
              <tr>
                <th className="px-3 py-2 font-medium">{t('mb.h.person')}</th>
                <th className="px-3 py-2 font-medium">{t('mb.h.role')}</th>
                <th className="px-3 py-2 font-medium">{t('mb.h.ends')}</th>
                <th className="px-3 py-2 font-medium">2FA</th>
                <th className="px-3 py-2 font-medium">{t('mb.h.crew')}</th>
                <th className="px-3 py-2" />
              </tr>
            </thead>
            <tbody>
              {members.map((member) => (
                <tr key={member.id} className="border-t border-border">
                  <td className="px-3 py-2">
                    <div className="text-text-primary">{member.name}</div>
                    <div className="text-xs text-text-tertiary">{member.email}</div>
                    {member.status === 'pending_invite' && (
                      <div className="text-[11px] text-text-tertiary">
                        {t('mb.pending')}
                      </div>
                    )}
                  </td>
                  <td className="px-3 py-2">
                    <select
                      value={member.role}
                      onChange={(e) =>
                        changeRole(member, e.target.value as CompanyRole)
                      }
                      className="h-8 rounded-md border border-border bg-bg-primary px-2 text-sm text-text-primary"
                    >
                      {ROLES.map((option) => (
                        <option key={option.value} value={option.value}>
                          {t(option.label)}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td className="px-3 py-2 text-text-secondary">
                    {formatDate(member.expires_at ?? null, locale)}
                  </td>
                  <td className="px-3 py-2 text-text-secondary">
                    {member.two_factor_enabled ? t('mb.on') : '—'}
                  </td>
                  <td className="px-3 py-2">
                    {team[member.user_id] ? (
                      <CrewCell
                        member={team[member.user_id]}
                        laborItems={laborItems}
                        onChanged={refresh}
                        onNotice={setCrewNotice}
                      />
                    ) : (
                      <span className="text-xs text-text-tertiary">—</span>
                    )}
                  </td>
                  <td className="px-3 py-2 text-right">
                    <button
                      type="button"
                      onClick={() => revoke(member)}
                      title={t('mb.revokeTip')}
                      className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-text-tertiary hover:bg-bg-hover hover:text-status-error transition-colors"
                    >
                      <X className="h-3.5 w-3.5" />
                      {t('mb.revoke')}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}
