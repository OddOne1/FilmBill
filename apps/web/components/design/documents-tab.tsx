'use client'

import * as React from 'react'
import { Archive, Copy, Plus } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { Field, fieldClass } from './fields'
import { LetterCanvas } from './letter-canvas'
import { toSave } from './letter-ops'
import { PreviewPane, type PreviewSource } from './preview-pane'
import { RestoreButton, useUnsavedGuard } from './themes-tab'
import {
  designApi,
  errorText,
  type DocType,
  type LetterAssignment,
  type LetterBlock,
  type LetterCatalog,
  type LetterLanguage,
  type LetterLayout,
  type LetterPreviewBody,
  type ThemeResponse,
} from './design-api'

const DOC_TYPES: DocType[] = ['quote', 'invoice', 'credit_note', 'purchase_order', 'delivery_note', 'equipment_list', 'order_confirmation', 'dunning_letter', 'overtime_sheet', 'letter']
const LANGUAGES: (LetterLanguage | null)[] = [null, 'de', 'en']

export const docTypeKey = (type: string) => `dz.doc.type.${type}` as MessageKey
const languageKey = (language: LetterLanguage | null) => `dz.doc.lang.${language ?? 'both'}` as MessageKey

/** The preview pane's source for a letter: its routes take no sample size. */
const LETTER_SOURCE: PreviewSource = {
  preview: (body) => {
    const { sample_size: _, ...rest } = body as unknown as LetterPreviewBody & { sample_size: number }
    return designApi.letterPreview(rest)
  },
  previewPdf: (body) => {
    const { sample_size: _, ...rest } = body as unknown as LetterPreviewBody & { sample_size: number }
    return designApi.letterPreviewPdf(rest)
  },
}

/**
 * Settings → Design → Documents (DD2): the layouts of quotes, invoices and
 * credit notes, and which document uses which.
 */
export function DocumentsTab({
  canEdit,
  canEditTexts = false,
  onDirtyChange,
}: {
  canEdit: boolean
  /** May change the preset texts (`quotes.edit`). */
  canEditTexts?: boolean
  onDirtyChange?: (dirty: boolean) => void
}) {
  const t = useT()
  const [catalog, setCatalog] = React.useState<LetterCatalog | null>(null)
  const [layouts, setLayouts] = React.useState<LetterLayout[] | null>(null)
  const [themes, setThemes] = React.useState<ThemeResponse[]>([])
  const [assignments, setAssignments] = React.useState<LetterAssignment[]>([])
  const [showArchived, setShowArchived] = React.useState(false)
  const [selectedId, setSelectedId] = React.useState<string | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const dirty = React.useRef(false)

  const setDirty = React.useCallback(
    (value: boolean) => {
      dirty.current = value
      onDirtyChange?.(value)
    },
    [onDirtyChange],
  )

  const load = React.useCallback(
    async (select?: string) => {
      try {
        const [letterCatalog, { layouts: list }, { themes: themeList }, used] = await Promise.all([
          designApi.letterCatalog(),
          designApi.letterLayouts(showArchived),
          designApi.themes(),
          designApi.letterAssignments(),
        ])
        setCatalog(letterCatalog)
        setLayouts(list)
        setThemes(themeList)
        setAssignments(used.assignments)
        setError(null)
        setSelectedId((current) => {
          const wanted = select ?? current
          return wanted && list.some((l) => l.id === wanted) ? wanted : (list[0]?.id ?? null)
        })
      } catch (e) {
        setError(errorText(e, t('dz.l.loadFailed')))
      }
    },
    [showArchived, t],
  )
  React.useEffect(() => {
    void load()
  }, [load])

  const create = async () => {
    if (dirty.current && !window.confirm(t('dz.leave'))) return
    setBusy(true)
    setError(null)
    try {
      const taken = new Set((layouts ?? []).map((l) => l.name.toLowerCase()))
      const base = t('dz.doc.newName')
      let name = base
      for (let n = 2; taken.has(name.toLowerCase()); n += 1) name = `${base} ${n}`
      const created = await designApi.createLetterLayout({ name })
      setDirty(false)
      await load(created.id)
    } catch (e) {
      setError(errorText(e, t('dz.l.createFailed')))
    } finally {
      setBusy(false)
    }
  }

  const pick = (id: string) => {
    if (id === selectedId) return
    if (dirty.current && !window.confirm(t('dz.leave'))) return
    setDirty(false)
    setSelectedId(id)
  }

  const current = layouts?.find((l) => l.id === selectedId) ?? null

  return (
    <div className="space-y-4">
      <p className="text-sm text-text-secondary">{t('dz.doc.intro')}</p>
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-2 text-sm text-text-secondary">
          {t('dz.doc.layout')}
          <select
            aria-label={t('dz.doc.layout')}
            className="h-8 min-w-[16rem] rounded border border-border bg-bg-primary px-2 text-sm text-text-primary"
            value={selectedId ?? ''}
            onChange={(e) => pick(e.target.value)}
            disabled={!layouts?.length}
          >
            {!layouts?.length && <option value="">{t('dz.doc.none')}</option>}
            {(layouts ?? []).map((l) => (
              <option key={l.id} value={l.id}>
                {l.name}
                {l.is_active ? '' : ` (${t('dz.archived')})`}
              </option>
            ))}
          </select>
        </label>
        {canEdit && (
          <Button size="sm" variant="secondary" onClick={create} disabled={busy}>
            <Plus className="h-3.5 w-3.5" /> {t('dz.doc.newName')}
          </Button>
        )}
        <label className="flex items-center gap-1.5 text-xs text-text-secondary">
          <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
          {t('dz.showArchived')}
        </label>
        {error && <p role="alert" className="text-xs text-status-error">{error}</p>}
      </div>
      {layouts && layouts.length === 0 && (
        <p className="text-sm text-text-tertiary">{canEdit ? t('dz.doc.emptyEdit') : t('dz.doc.emptyView')}</p>
      )}
      {current && catalog && (
        <DocumentEditor
          key={`${current.id}:${current.version}:${current.is_active}`}
          saved={current}
          catalog={catalog}
          themes={themes}
          layouts={layouts ?? []}
          assignments={assignments}
          canEdit={canEdit}
          canEditTexts={canEditTexts}
          onDirtyChange={setDirty}
          onChanged={(id) => {
            setDirty(false)
            void load(id)
          }}
          onUsed={() => void load(current.id)}
        />
      )}
    </div>
  )
}

function DocumentEditor({
  saved,
  catalog,
  themes,
  layouts,
  assignments,
  canEdit,
  canEditTexts,
  onDirtyChange,
  onChanged,
  onUsed,
}: {
  saved: LetterLayout
  catalog: LetterCatalog
  themes: ThemeResponse[]
  layouts: LetterLayout[]
  assignments: LetterAssignment[]
  canEdit: boolean
  canEditTexts: boolean
  onDirtyChange: (dirty: boolean) => void
  onChanged: (id: string) => void
  onUsed: () => void
}) {
  const t = useT()
  const savedBlocks = React.useMemo(() => toSave(saved.blocks), [saved])
  const [name, setName] = React.useState(saved.name)
  const [themeId, setThemeId] = React.useState(saved.theme_id)
  const [blocks, setBlocks] = React.useState<LetterBlock[]>(savedBlocks)
  const [docType, setDocType] = React.useState<DocType>(saved.used_for[0]?.doc_type ?? 'quote')
  const [language, setLanguage] = React.useState<LetterLanguage>(saved.used_for[0]?.language ?? 'de')
  const [headStyle, setHeadStyle] = React.useState<'letter' | 'compact'>('letter')
  const [busy, setBusy] = React.useState(false)
  const [message, setMessage] = React.useState<string | null>(null)
  const editable = canEdit && saved.is_active
  // The preset texts are edited in another tab: coming back shows the new ones.
  const [returned, setReturned] = React.useState(0)
  React.useEffect(() => {
    const again = () => setReturned((n) => n + 1)
    window.addEventListener('focus', again)
    return () => window.removeEventListener('focus', again)
  }, [])

  const dirty =
    name !== saved.name || themeId !== saved.theme_id || JSON.stringify(toSave(blocks)) !== JSON.stringify(savedBlocks)
  useUnsavedGuard(dirty)
  React.useEffect(() => onDirtyChange(dirty), [dirty, onDirtyChange])

  const info = catalog.doc_types.find((d) => d.doc_type === docType)
  const previewBody = React.useMemo(
    () => ({ doc_type: docType, language, theme_id: themeId, page: saved.page, head_style: headStyle, blocks }),
    [docType, language, themeId, saved.page, headStyle, blocks],
  )

  const act = async (what: () => Promise<LetterLayout>, fallback: string, done: (result: LetterLayout) => void) => {
    setBusy(true)
    setMessage(null)
    try {
      done(await what())
    } catch (e) {
      setMessage(errorText(e, fallback))
    } finally {
      setBusy(false)
    }
  }

  const save = () =>
    act(
      () =>
        designApi.updateLetterLayout(saved.id, {
          name: name.trim(),
          theme_id: themeId,
          blocks,
          expected_version: saved.version,
        }),
      t('dz.doc.saveFailed'),
      (result) => onChanged(result.id),
    )

  return (
    <div className="space-y-4">
      {!editable && (
        <p className="rounded border border-border bg-bg-secondary px-3 py-2 text-xs text-text-secondary">
          {saved.is_active ? t('dz.readOnly') : t('dz.doc.archivedNote')}
        </p>
      )}
      <div className="flex flex-wrap items-end gap-3">
        <Field label={t('dz.name')} className="min-w-[14rem]">
          <input className={fieldClass} value={name} disabled={!editable} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label={t('dz.doc.theme')}>
          <select
            aria-label={t('dz.doc.theme')}
            className={cn(fieldClass, 'w-56')}
            value={themeId ?? ''}
            disabled={!editable}
            onChange={(e) => setThemeId(e.target.value || null)}
          >
            <option value="">{t('dz.doc.themeFollow')}</option>
            {themes.map((theme) => (
              <option key={theme.id} value={theme.id}>
                {theme.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t('dz.doc.previewAs')}>
          <select
            aria-label={t('dz.doc.previewAs')}
            className={cn(fieldClass, 'w-40')}
            value={docType}
            onChange={(e) => setDocType(e.target.value as DocType)}
          >
            {DOC_TYPES.map((type) => (
              <option key={type} value={type}>
                {t(docTypeKey(type))}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t('dz.doc.previewLanguage')}>
          <select
            aria-label={t('dz.doc.previewLanguage')}
            className={cn(fieldClass, 'w-32')}
            value={language}
            onChange={(e) => setLanguage(e.target.value as LetterLanguage)}
          >
            <option value="de">{t('dz.doc.lang.de')}</option>
            <option value="en">{t('dz.doc.lang.en')}</option>
          </select>
        </Field>
        <Field label={t('dz.doc.previewHead')} hint={t('dz.doc.previewHeadHint')}>
          <select
            aria-label={t('dz.doc.previewHead')}
            className={cn(fieldClass, 'w-52')}
            value={headStyle}
            onChange={(e) => setHeadStyle(e.target.value as 'letter' | 'compact')}
          >
            <option value="letter">{t('docs.headLetter')}</option>
            <option value="compact">{t('docs.headCompact')}</option>
          </select>
        </Field>
      </div>

      {message && (
        <p role="alert" className="text-xs text-status-error">
          {message}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {editable && (
          <>
            <Button size="sm" onClick={save} disabled={busy || !dirty || !name.trim()}>
              {t('dz.doc.save')}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              disabled={busy || !dirty}
              onClick={() => {
                setName(saved.name)
                setThemeId(saved.theme_id)
                setBlocks(savedBlocks)
                setMessage(null)
              }}
            >
              {t('dz.discard')}
            </Button>
            <span className={cn('text-xs', dirty ? 'text-status-warning' : 'text-text-tertiary')}>
              {dirty ? t('dz.unsavedTag') : t('dz.nothingToSave')}
            </span>
            {!name.trim() && <span className="text-xs text-status-error">{t('dz.doc.needsName')}</span>}
          </>
        )}
        {canEdit && (
          <div className="ml-auto flex flex-wrap gap-2">
            <Button
              size="sm"
              variant="secondary"
              disabled={busy}
              onClick={() =>
                act(() => designApi.duplicateLetterLayout(saved.id), t('dz.t.duplicateFailed'), (r) => onChanged(r.id))
              }
            >
              <Copy className="h-3.5 w-3.5" /> {t('dz.duplicate')}
            </Button>
            {saved.is_active ? (
              <Button
                size="sm"
                variant="secondary"
                disabled={busy}
                onClick={() =>
                  act(() => designApi.archiveLetterLayout(saved.id), t('dz.t.archiveFailed'), (r) => onChanged(r.id))
                }
              >
                <Archive className="h-3.5 w-3.5" /> {t('dz.archive')}
              </Button>
            ) : (
              <RestoreButton id={saved.id} kind="letter" onDone={() => onChanged(saved.id)} />
            )}
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,30rem)]">
        <LetterCanvas
          blocks={blocks}
          catalog={catalog}
          standard={info?.standard_blocks ?? []}
          required={info?.required ?? []}
          canEdit={editable}
          canEditTexts={canEditTexts}
          lockedColumns={info?.locked_columns ?? []}
          absentColumns={info?.absent_columns ?? []}
          absentBlocks={info?.absent_blocks ?? []}
          onChange={setBlocks}
        />
        <div className="min-h-[640px]">
          <PreviewPane
            body={previewBody as never}
            sampleSize={5}
            showSampleSize={false}
            source={LETTER_SOURCE}
            refreshToken={returned}
          />
        </div>
      </div>

      <UseFor
        types={DOC_TYPES}
        saved={saved}
        layouts={layouts}
        assignments={assignments}
        blocked={!canEdit ? t('dz.readOnly') : !saved.is_active ? t('dz.doc.archivedNote') : dirty ? t('dz.doc.saveFirst') : null}
        note={t('dz.doc.useForNote')}
        assign={designApi.useLetterLayout}
        unassign={designApi.useStandardLetterLayout}
        onUsed={onUsed}
      />
    </div>
  )
}

/** Which documents are printed (or, for emails, sent) with this layout. A
 *  layout for one language wins over the one for both. */
export function UseFor<T extends string>({
  types,
  saved,
  layouts,
  assignments,
  blocked,
  note,
  assign,
  unassign,
  onUsed,
}: {
  types: readonly T[]
  saved: { id: string }
  layouts: { id: string; name: string }[]
  assignments: { doc_type: T; language: LetterLanguage | null; layout_id: string }[]
  blocked: string | null
  note: string
  assign: (id: string, type: T, language: LetterLanguage | null) => Promise<unknown>
  unassign: (type: T, language: LetterLanguage | null) => Promise<unknown>
  onUsed: () => void
}) {
  const t = useT()
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const toggle = async (type: T, language: LetterLanguage | null, on: boolean) => {
    setBusy(true)
    setError(null)
    try {
      if (on) await assign(saved.id, type, language)
      else await unassign(type, language)
      onUsed()
    } catch (e) {
      setError(errorText(e, t('dz.doc.useFailed')))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="space-y-2 border-t border-border pt-3" data-testid="use-for">
      <h3 className="text-sm font-semibold text-text-primary">{t('dz.doc.useFor')}</h3>
      <p className="text-[11px] text-text-tertiary">{note}</p>
      {blocked && <p className="text-xs text-text-secondary">{blocked}</p>}
      {error && (
        <p role="alert" className="text-xs text-status-error">
          {error}
        </p>
      )}
      <div className="overflow-x-auto">
        <table className="text-xs">
          <thead className="text-left text-text-tertiary">
            <tr>
              <th />
              {LANGUAGES.map((language) => (
                <th key={language ?? 'both'} className="px-3 py-1 font-medium">
                  {t(languageKey(language))}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {types.map((type) => (
              <tr key={type} className="border-t border-border">
                <th scope="row" className="py-1.5 pr-3 text-left font-medium text-text-primary">
                  {t(docTypeKey(type))}
                </th>
                {LANGUAGES.map((language) => {
                  const assigned = assignments.find((a) => a.doc_type === type && a.language === language)
                  const mine = assigned?.layout_id === saved.id
                  const other = assigned && !mine ? layouts.find((l) => l.id === assigned.layout_id)?.name : null
                  return (
                    <td key={language ?? 'both'} className="px-3 py-1.5">
                      <label className="flex items-center gap-1.5 text-text-secondary">
                        <input
                          type="checkbox"
                          aria-label={`${t(docTypeKey(type))}, ${t(languageKey(language))}`}
                          checked={mine}
                          disabled={busy || !!blocked}
                          onChange={(e) => toggle(type, language, e.target.checked)}
                        />
                        {other && <span className="text-text-tertiary">{t('dz.doc.usedBy', { name: other })}</span>}
                      </label>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
