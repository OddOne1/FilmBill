'use client'

import * as React from 'react'
import { fillFrom } from '@/lib/date-fields'
import { api, ApiError } from '@/lib/api'
import { Input } from '@/components/ui/input'
import type { Party, PartyPage, Project, ProjectUpdate } from '@/types'
import { STATUS_LABELS, useProjectLabels } from '../projects-chrome'
import { DeleteProject } from './delete-project'
import { STOP_WORD_CHOICES, type StopWords } from '@/lib/stops'
import { useT } from '@/components/shared/i18n-provider'

/**
 * The project's own details: name, status, client, dates, description, notes,
 * the word for a stop, and Delete. They used to be the Overview; Mathias moved
 * them to the project's Settings tab (2026-12-18) so Overview can be a summary.
 * Read-only for someone who may not edit projects.
 */
export function ProjectDetailsForm({
  project,
  canEdit,
  canViewParties,
  onSaved,
  words,
}: {
  project: Project
  canEdit: boolean
  canViewParties: boolean
  onSaved: (project: Project) => void
  words: StopWords
}) {
  const t = useT()
  const labels = useProjectLabels()
  const [draft, setDraft] = React.useState<ProjectUpdate>({})
  const [clients, setClients] = React.useState<Party[]>([])
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)

  // A saved or another project drops the draft. Done while rendering, not in
  // an effect: an effect also runs after the first draw, and wiped whatever
  // was typed in between.
  const shown = `${project.id}:${project.updated_at}`
  const [draftFor, setDraftFor] = React.useState(shown)
  if (draftFor !== shown) {
    setDraftFor(shown)
    setDraft({})
  }

  React.useEffect(() => {
    if (!canEdit || !canViewParties) return
    void (async () => {
      try {
        const page = await api.get<PartyPage>('/parties?role=customer&limit=200')
        setClients(page?.parties ?? [])
      } catch {
        // Without the list the client stays as it is.
      }
    })()
  }, [canEdit, canViewParties])

  const value = <K extends keyof ProjectUpdate>(key: K) =>
    (key in draft ? draft[key] : (project as unknown as ProjectUpdate)[key]) ?? ''

  const save = async () => {
    setBusy(true)
    setError(null)
    try {
      onSaved(await api.patch<Project>(`/projects/${project.id}`, draft))
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('projects.saveFailed'))
    } finally {
      setBusy(false)
    }
  }

  const changeStatus = async (status: string) => {
    setError(null)
    try {
      onSaved(await api.post<Project>(`/projects/${project.id}/status`, { status }))
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('projects.statusFailed'))
    }
  }

  const dirty = Object.keys(draft).length > 0

  if (!canEdit) {
    return (
      <>
      <dl className="mt-5 grid max-w-2xl grid-cols-[10rem_1fr] gap-y-2 text-sm">
        <dt className="text-text-tertiary">{t('projects.fClient')}</dt>
        <dd className="text-text-primary">{project.client_name ?? '—'}</dd>
        <dt className="text-text-tertiary">{t('projects.colDates')}</dt>
        <dd className="text-text-primary">
          {project.start_date}
          {project.end_date ? ` – ${project.end_date}` : ''}
        </dd>
        <dt className="text-text-tertiary">{t('projects.fLanguage')}</dt>
        <dd className="text-text-primary">
          {project.language ? t(project.language === 'de' ? 'docs.german' : 'docs.english') : t('projects.languageNotSet')}
        </dd>
        <dt className="text-text-tertiary">{t('projects.fDescription')}</dt>
        <dd className="text-text-primary">{project.description || '—'}</dd>
        <dt className="text-text-tertiary">{t('projects.fNotes')}</dt>
        <dd className="whitespace-pre-wrap text-text-primary">{project.notes || '—'}</dd>
      </dl>
      </>
    )
  }

  return (
    <>
    <div className="mt-5 grid max-w-3xl gap-3 sm:grid-cols-2">
      <label className="text-xs text-text-secondary">
        {t('projects.fName')}
        <Input
          aria-label={t('projects.fName')}
          value={String(value('name'))}
          onChange={(e) => setDraft({ ...draft, name: e.target.value })}
        />
      </label>
      <label className="text-xs text-text-secondary">
        {t('projects.fStatus')}
        <select
          aria-label={t('projects.fStatus')}
          value={project.status}
          onChange={(e) => void changeStatus(e.target.value)}
          className="mt-1 block w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
        >
          {Object.keys(STATUS_LABELS).map((status) => (
            <option key={status} value={status}>
              {labels.status(status)}
            </option>
          ))}
        </select>
      </label>
      <label className="text-xs text-text-secondary">
        {t('projects.fClient')}
        {canViewParties ? (
          <select
            aria-label={t('projects.fClient')}
            value={String(value('client_party_id'))}
            onChange={(e) => setDraft({ ...draft, client_party_id: e.target.value || null })}
            className="mt-1 block w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
          >
            <option value="">{t('projects.noClient')}</option>
            {project.client_party_id &&
              !clients.some((client) => client.id === project.client_party_id) && (
                <option value={project.client_party_id}>{project.client_name}</option>
              )}
            {clients.map((client) => (
              <option key={client.id} value={client.id}>
                {client.name}
              </option>
            ))}
          </select>
        ) : (
          <span className="mt-1 block text-sm text-text-primary">
            {project.client_name ?? '—'}{' '}
            <span className="text-xs text-text-tertiary">
              {t('projects.needsContacts')}
            </span>
          </span>
        )}
      </label>
      <label className="text-xs text-text-secondary">
        {t('projects.fLanguage')}
        <select
          aria-label={t('projects.fLanguage')}
          value={String(value('language'))}
          onChange={(e) => setDraft({ ...draft, language: (e.target.value || null) as ProjectUpdate['language'] })}
          className="mt-1 block w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
        >
          <option value="">{t('projects.languageNotSet')}</option>
          <option value="de">{t('docs.german')}</option>
          <option value="en">{t('docs.english')}</option>
        </select>
        <span className="mt-1 block text-text-tertiary">{t('projects.languageHint')}</span>
      </label>
      <label className="text-xs text-text-secondary">
        {t('projects.startDate')}
        <Input
          aria-label={t('projects.startDate')}
          type="date"
          value={String(value('start_date'))}
          onChange={(e) => setDraft({ ...draft, start_date: e.target.value })}
        />
      </label>
      <label className="text-xs text-text-secondary">
        {t('projects.endDate')}
        <Input
          aria-label={t('projects.endDate')}
          type="date"
          value={String(value('end_date'))}
          min={String(value('start_date')) || undefined}
          onFocus={fillFrom(String(value('end_date')), String(value('start_date')), (next) =>
            setDraft({ ...draft, end_date: next }),
          )}
          onChange={(e) => setDraft({ ...draft, end_date: e.target.value || null })}
        />
      </label>
      <label className="text-xs text-text-secondary sm:col-span-2">
        {t('projects.fDescription')}
        <Input
          aria-label={t('projects.fDescription')}
          value={String(value('description'))}
          onChange={(e) => setDraft({ ...draft, description: e.target.value })}
        />
      </label>
      <label className="text-xs text-text-secondary sm:col-span-2">
        {t('projects.fNotes')}
        <textarea
          aria-label={t('projects.fNotes')}
          value={String(value('notes'))}
          onChange={(e) => setDraft({ ...draft, notes: e.target.value })}
          rows={4}
          className="mt-1 block w-full rounded-md border border-border bg-bg-primary px-2 py-1.5 text-sm text-text-primary"
        />
      </label>
      <fieldset className="grid gap-3 sm:col-span-2 sm:grid-cols-2">
        <legend className="text-xs text-text-secondary">
          {t('stops.wordSetting')} <span className="text-text-tertiary">· {t('stops.wordSettingHint')}</span>
        </legend>
        <label className="text-xs text-text-secondary">
          {t('stops.wordSingular')}
          <Input
            aria-label={t('stops.wordSingular')}
            data-testid="stop-label-singular"
            list="stop-word-choices"
            value={String(value('stop_label'))}
            placeholder={words.word}
            onChange={(e) => {
              const next = e.target.value
              const known = STOP_WORD_CHOICES.find((c) => c.singular === next)
              setDraft({ ...draft, stop_label: next, ...(known ? { stop_label_plural: known.plural } : {}) })
            }}
          />
          <datalist id="stop-word-choices">
            {STOP_WORD_CHOICES.map((c) => (
              <option key={c.singular} value={c.singular} />
            ))}
          </datalist>
        </label>
        <label className="text-xs text-text-secondary">
          {t('stops.wordPlural')}
          <Input
            aria-label={t('stops.wordPlural')}
            data-testid="stop-label-plural"
            value={String(value('stop_label_plural'))}
            placeholder={words.words}
            onChange={(e) => setDraft({ ...draft, stop_label_plural: e.target.value })}
          />
        </label>
      </fieldset>
      <div className="flex items-center gap-3 sm:col-span-2">
        <button
          type="button"
          onClick={() => void save()}
          disabled={!dirty || busy}
          className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
        >
          {t('common.save')}
        </button>
        {!dirty && <span className="text-xs text-text-tertiary">{t('projects.nothingChanged')}</span>}
        {error && (
          <span role="alert" className="text-xs text-danger">
            {error}
          </span>
        )}
      </div>
      <DeleteProject project={project} onArchive={() => changeStatus('archived')} />
    </div>
    </>
  )
}


