'use client'

import * as React from 'react'
import { api, ApiError } from '@/lib/api'
import { Input } from '@/components/ui/input'
import {
  EMPTY_PERSON_NAME,
  PersonNameFields,
  SalutationField,
  type Salutation,
  hasPersonName,
  personNamePayload,
  type PersonName,
} from '@/components/shared/person-name-fields'
import type { Party, PartyPage, PartyType } from '@/types'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'

/**
 * The New-contact dialog: the fields that match the chosen type — a person's
 * name in parts, an organisation's name and its additional line (P1b-4).
 */

/** One row of "Add people now": created with the organisation, in the
 *  same transaction — one bad row and nothing is created (P1b-4 part 5). */
interface PersonRow {
  first_name: string
  last_name: string
  email: string
  phone: string
  position: string
}

const EMPTY_ROW: PersonRow = { first_name: '', last_name: '', email: '', phone: '', position: '' }

const TYPE_CHOICES: { value: PartyType; label: MessageKey; help: MessageKey }[] = [
  { value: 'organisation', label: 'ct.type.organisation', help: 'ct.new.orgHelp' },
  { value: 'department', label: 'ct.type.department', help: 'ct.new.deptHelp' },
  { value: 'person', label: 'ct.type.person', help: 'ct.new.personHelp' },
]

const ROW_FIELDS = ['first_name', 'last_name', 'email', 'phone', 'position'] as const

export function NewPartyPanel({
  onClose,
  onCreated,
}: {
  onClose: () => void
  onCreated: () => Promise<void>
}) {
  const t = useT()
  const [type, setType] = React.useState<PartyType>('organisation')
  const [name, setName] = React.useState('')
  const [nameAddition, setNameAddition] = React.useState('')
  const [personName, setPersonName] = React.useState<PersonName>(EMPTY_PERSON_NAME)
  const [title, setTitle] = React.useState('')
  const [salutation, setSalutation] = React.useState<Salutation>('')
  const [position, setPosition] = React.useState('')
  const [people, setPeople] = React.useState<PersonRow[]>([])
  const [parentId, setParentId] = React.useState('')
  const [organisations, setOrganisations] = React.useState<Party[]>([])
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  // A department needs a parent and a person may have one, so the picker is
  // loaded whenever either is chosen rather than on every render.
  React.useEffect(() => {
    if (type === 'organisation') return
    void (async () => {
      try {
        const page = await api.get<PartyPage>('/parties?type=organisation')
        setOrganisations(page.parties)
      } catch {
        setOrganisations([])
      }
    })()
  }, [type])

  const choice = TYPE_CHOICES.find((entry) => entry.value === type)
  const needsParent = type === 'department'
  const isPerson = type === 'person'
  const hasName = isPerson ? hasPersonName(personName) : Boolean(name.trim())

  async function create() {
    setSaving(true)
    setError(null)
    try {
      await api.post(
        '/parties',
        isPerson
          ? {
              type,
              ...personNamePayload(personName),
              title: title.trim() || null,
              salutation: salutation || null,
              position: position.trim() || null,
              parent_id: parentId || null,
            }
          : {
              type,
              name,
              name_addition: nameAddition.trim() || null,
              parent_id: parentId || null,
              ...(type === 'organisation' && people.length > 0
                ? {
                    people: people.map((row) => ({
                      first_name: row.first_name.trim() || null,
                      last_name: row.last_name.trim() || null,
                      email: row.email.trim() || null,
                      phone: row.phone.trim() || null,
                      position: row.position.trim() || null,
                    })),
                  }
                : {}),
            },
      )
      await onCreated()
    } catch (err) {
      setError(
        err instanceof ApiError ? err.detail : t('ct.new.failed'),
      )
    } finally {
      setSaving(false)
    }
  }

  return (
    <div
      role="dialog"
      aria-label={t('ct.new.title')}
      data-testid="parties-new-panel"
      className="mt-4 rounded-md border border-accent/40 bg-bg-secondary p-4"
    >
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold text-text-primary">{t('ct.new.title')}</h2>
        <button
          type="button"
          onClick={onClose}
          className="rounded-md border border-border px-2 py-1 text-xs text-text-secondary hover:bg-bg-hover"
        >
          {t('common.cancel')}
        </button>
      </div>

      <div className="mt-4 space-y-3">
        <label className="block text-xs font-medium text-text-secondary">
          {t('ct.new.kind')}
          <select
            aria-label={t('ct.new.kind')}
            value={type}
            onChange={(event) => setType(event.target.value as PartyType)}
            className="mt-1 w-full rounded-md border border-border bg-bg-primary px-3 py-2 text-sm text-text-primary"
          >
            {TYPE_CHOICES.map((entry) => (
              <option key={entry.value} value={entry.value}>
                {t(entry.label)}
              </option>
            ))}
          </select>
        </label>
        {choice && (
          <p className="text-xs text-text-tertiary">{t(choice.help)}</p>
        )}

        {isPerson ? (
          <>
            <SalutationField value={salutation} onChange={setSalutation} />
            <label className="block text-xs font-medium text-text-secondary">
              {t('ct.new.titleField')}
              <Input
                aria-label={t('ct.new.titleAria')}
                value={title}
                placeholder={t('ct.new.titleHint')}
                onChange={(event) => setTitle(event.target.value)}
                className="mt-1"
              />
            </label>
            <PersonNameFields
              value={personName}
              onChange={setPersonName}
              testIdPrefix="parties-new"
            />
            <label className="block text-xs font-medium text-text-secondary">
              {t('ct.new.position')}
              <Input
                aria-label={t('ct.new.positionAria')}
                value={position}
                onChange={(event) => setPosition(event.target.value)}
                className="mt-1"
              />
            </label>
          </>
        ) : (
          <>
            <label className="block text-xs font-medium text-text-secondary">
              {t('ct.new.name')}
              <Input
                aria-label={t('ct.new.name')}
                value={name}
                onChange={(event) => setName(event.target.value)}
                className="mt-1"
              />
            </label>
            <label className="block text-xs font-medium text-text-secondary">
              {t('ct.new.addition')}
              <Input
                aria-label={t('ct.new.additionAria')}
                value={nameAddition}
                placeholder={t('ct.new.additionHint')}
                onChange={(event) => setNameAddition(event.target.value)}
                className="mt-1"
              />
            </label>
          </>
        )}

        {type === 'organisation' && (
          <div data-testid="parties-new-people" className="space-y-2">
            {people.map((row, index) => (
              <div
                key={index}
                data-testid={`parties-new-person-${index}`}
                className="grid gap-2 rounded-md border border-border p-2 sm:grid-cols-[repeat(5,minmax(0,1fr))_auto]"
              >
                {ROW_FIELDS.map((key) => (
                  <Input
                    key={key}
                    aria-label={t(`ct.new.rowAria.${key}` as MessageKey, { n: index + 1 })}
                    placeholder={t(`ct.new.row.${key}` as MessageKey)}
                    value={row[key]}
                    onChange={(event) =>
                      setPeople(
                        people.map((entry, at) =>
                          at === index ? { ...entry, [key]: event.target.value } : entry,
                        ),
                      )
                    }
                  />
                ))}
                <button
                  type="button"
                  aria-label={t('ct.new.removePerson', { n: index + 1 })}
                  onClick={() => setPeople(people.filter((_, at) => at !== index))}
                  className="rounded-md border border-border px-2 text-xs text-text-secondary hover:bg-bg-hover"
                >
                  {t('ct.new.remove')}
                </button>
              </div>
            ))}
            <button
              type="button"
              data-testid="parties-new-add-person"
              onClick={() => setPeople([...people, EMPTY_ROW])}
              className="rounded-md border border-border px-2.5 py-1.5 text-xs text-text-primary hover:bg-bg-hover"
            >
              {people.length === 0 ? t('ct.new.addPeople') : t('ct.new.addAnother')}
            </button>
            {people.length > 0 && (
              <p className="text-[11px] text-text-tertiary">
                {t('ct.new.peopleHint')}
              </p>
            )}
          </div>
        )}

        {type !== 'organisation' && (
          <label className="block text-xs font-medium text-text-secondary">
            {needsParent ? t('ct.new.orgRequired') : t('ct.new.orgOptional')}
            <select
              aria-label={t('ct.new.orgAria')}
              value={parentId}
              onChange={(event) => setParentId(event.target.value)}
              className="mt-1 w-full rounded-md border border-border bg-bg-primary px-3 py-2 text-sm text-text-primary"
            >
              <option value="">
                {needsParent ? t('ct.new.chooseOrg') : t('ct.new.none')}
              </option>
              {organisations.map((entry) => (
                <option key={entry.id} value={entry.id}>
                  {entry.name}
                </option>
              ))}
            </select>
          </label>
        )}

        {error && (
          <p
            role="alert"
            data-testid="parties-new-error"
            className="rounded-md border border-status-error/40 bg-status-error/10 px-3 py-2 text-sm text-status-error"
          >
            {error}
          </p>
        )}

        <button
          type="button"
          data-testid="parties-new-submit"
          onClick={() => void create()}
          disabled={saving || !hasName || (needsParent && !parentId)}
          className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60"
        >
          {saving
            ? t('ct.new.adding')
            : !hasName
              ? isPerson
                ? t('ct.new.needPersonName')
                : t('ct.new.needName')
              : needsParent && !parentId
                ? t('ct.new.needOrg')
                : t('ct.new.add')}
        </button>
      </div>
    </div>
  )
}
