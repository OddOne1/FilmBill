'use client'

import * as React from 'react'
import Link from 'next/link'
import { api, ApiError } from '@/lib/api'
import { usePermissions } from '@/hooks/use-permissions'
import { RolePicker } from '@/components/shared/role-picker'
import {
  EMPTY_PERSON_NAME,
  PersonNameFields,
  hasPersonName,
  personNamePayload,
  type PersonName,
} from '@/components/shared/person-name-fields'
import type { CrewCreateResult } from '@/types'
import { useT } from '@/components/shared/i18n-provider'

/**
 * Quick add: a first and last name, and whatever else is known. No address, no tax data,
 * no number — those belong to the full party record, one click away.
 *
 * The form stays open after a save, emptied, because the case it exists for
 * is typing in "a bunch" of people one after another.
 */
export function QuickAdd({
  suggestions,
  onAdded,
  onClose,
}: {
  suggestions: string[]
  onAdded: () => void
  onClose: () => void
}) {
  const t = useT()
  const [name, setName] = React.useState<PersonName>(EMPTY_PERSON_NAME)
  const [roles, setRoles] = React.useState<string[]>([])
  const [phone, setPhone] = React.useState('')
  const [email, setEmail] = React.useState('')
  const [notes, setNotes] = React.useState('')
  const [dayRate, setDayRate] = React.useState('')
  const { can } = usePermissions()
  // R1: a day rate is cost data; the field is only there for budgets.view.
  const canSeeRates = can('budgets.view')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [last, setLast] = React.useState<CrewCreateResult | null>(null)
  const formRef = React.useRef<HTMLFormElement>(null)

  const save = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!hasPersonName(name)) return
    setBusy(true)
    setError(null)
    try {
      const result = await api.post<CrewCreateResult>('/crew', {
        ...personNamePayload(name),
        roles,
        phone: phone || null,
        email: email || null,
        notes: notes || null,
        ...(canSeeRates && dayRate.trim() ? { day_rate: dayRate.trim().replace(',', '.') } : {}),
      })
      setLast(result)
      setName(EMPTY_PERSON_NAME)
      setRoles([])
      setPhone('')
      setEmail('')
      setNotes('')
      setDayRate('')
      onAdded()
      formRef.current?.querySelector<HTMLInputElement>('input')?.focus()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('ct.qa.failed'))
    } finally {
      setBusy(false)
    }
  }

  const field =
    'mt-1 h-8 w-full rounded-md border border-border bg-bg-secondary px-2 text-sm text-text-primary'

  return (
    <form
      ref={formRef}
      onSubmit={(event) => void save(event)}
      data-testid="crew-quick-add"
      className="mt-5 rounded-md border border-border bg-bg-secondary p-4"
    >
      <PersonNameFields
        value={name}
        onChange={setName}
        testIdPrefix="crew-add"
        autoFocus
        inputClassName={field}
      />
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <div className="text-xs text-text-secondary">
          <label htmlFor="crew-roles">{t('ct.qa.roles')}</label>
          <div className="mt-1">
            <RolePicker value={roles} onChange={setRoles} suggestions={suggestions} />
          </div>
        </div>
        <label className="text-xs text-text-secondary">
          {t('ct.qa.phone')}
          <input
            data-testid="crew-add-phone"
            value={phone}
            onChange={(event) => setPhone(event.target.value)}
            className={field}
          />
        </label>
        <label className="text-xs text-text-secondary">
          {t('ct.qa.email')}
          <input
            type="email"
            data-testid="crew-add-email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            className={field}
          />
        </label>
        {canSeeRates && (
          <label className="text-xs text-text-secondary">
            {t('ct.qa.dayRate')}
            <input
              data-testid="crew-add-day-rate"
              inputMode="decimal"
              value={dayRate}
              onChange={(event) => setDayRate(event.target.value)}
              placeholder={t('ct.qa.dayRateHint')}
              className={field}
            />
            <span className="mt-0.5 block text-2xs text-text-tertiary">
              {t('ct.qa.dayRateNote')}
            </span>
          </label>
        )}
        <label className="text-xs text-text-secondary sm:col-span-2">
          {t('ct.qa.notes')}
          <input
            data-testid="crew-add-notes"
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
            className={field}
          />
        </label>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button
          type="submit"
          data-testid="crew-add-save"
          disabled={busy || !hasPersonName(name)}
          className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
        >
          {t('ct.qa.add')}
        </button>
        <button type="button" onClick={onClose} className="text-sm text-text-secondary hover:text-text-primary">
          {t('common.close')}
        </button>
        {!hasPersonName(name) && !busy && (
          // 17c: the button is disabled and this says why.
          <span data-testid="crew-add-why" className="text-xs text-text-tertiary">
            {t('ct.qa.why')}
          </span>
        )}
      </div>

      {error && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {error}
        </p>
      )}
      {last && (
        <div role="status" data-testid="crew-add-done" className="mt-3 text-sm text-text-secondary">
          <span className="text-success">{t('ct.qa.added', { name: last.member.name })}</span>{' '}
          <Link href={`/contacts/${last.member.id}`} className="underline">
            {t('ct.qa.openRecord')}
          </Link>
          {(last.notes ?? []).length > 0 && (
            <ul data-testid="crew-add-role-notes" className="mt-1 list-disc pl-5 text-xs text-text-secondary">
              {(last.notes ?? []).map((note) => (
                <li key={note}>{note}</li>
              ))}
            </ul>
          )}
          {(last.duplicates ?? []).length > 0 && (
            <ul data-testid="crew-add-duplicates" className="mt-1 list-disc pl-5 text-xs text-warning">
              {(last.duplicates ?? []).map((entry) => (
                <li key={entry.party_id}>
                  {entry.detail}{' '}
                  <Link href={`/contacts/${entry.party_id}`} className="underline">
                    {t('ct.qa.check', { name: entry.name })}
                  </Link>{' '}
                  {t('ct.qa.dupTail')}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </form>
  )
}
