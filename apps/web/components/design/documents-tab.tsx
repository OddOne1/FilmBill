'use client'

import * as React from 'react'
import { Archive, Copy, Plus } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import { Field, fieldClass } from './fields'
import { LayoutEditor } from './layout-editor'
import { LetterCanvas } from './letter-canvas'
import { toSave } from './letter-ops'
import { PreviewPane, type PreviewSource } from './preview-pane'
import { RestoreButton, useUnsavedGuard } from './themes-tab'
import { docTypeKey, UseFor } from './use-for'
import {
  designApi,
  errorText,
  type Catalog,
  type DocType,
  type LetterAssignment,
  type LetterBlock,
  type LetterCatalog,
  type LetterLanguage,
  type LayoutResponse,
  type LayoutSummary,
  type LetterLayout,
  type LetterPreviewBody,
  type ThemeResponse,
} from './design-api'

const DOC_TYPES: DocType[] = ['quote', 'invoice', 'credit_note', 'purchase_order', 'delivery_note', 'equipment_list', 'order_confirmation', 'dunning_letter', 'overtime_sheet', 'letter']

/** A layout of the list: a document's, or a call sheet's. */
type Kind = 'letter' | 'sheet'
interface Picked {
  kind: Kind
  id: string
}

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
 * Settings → Design → Documents: every layout in one list, those of the
 * documents (quotes, invoices, letters, …) and those of call sheets, each
 * opening the editor it needs, and which document uses which.
 */
export function DocumentsTab({
  canEdit,
  canEditTexts = false,
  sheetCatalog = null,
  openCallSheets = false,
  onDirtyChange,
}: {
  canEdit: boolean
  /** May change the preset texts (`quotes.edit`). */
  canEditTexts?: boolean
  /** The blocks a call sheet layout is built from. */
  sheetCatalog?: Catalog | null
  /** Open on a call sheet layout (an old address of the call sheet tab). */
  openCallSheets?: boolean
  onDirtyChange?: (dirty: boolean) => void
}) {
  const t = useT()
  const [catalog, setCatalog] = React.useState<LetterCatalog | null>(null)
  const [layouts, setLayouts] = React.useState<LetterLayout[] | null>(null)
  const [sheets, setSheets] = React.useState<LayoutSummary[] | null>(null)
  const [sheet, setSheet] = React.useState<LayoutResponse | null>(null)
  const [themes, setThemes] = React.useState<ThemeResponse[]>([])
  const [assignments, setAssignments] = React.useState<LetterAssignment[]>([])
  const [showArchived, setShowArchived] = React.useState(false)
  const [picked, setPicked] = React.useState<Picked | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [adding, setAdding] = React.useState(false)
  const [from, setFrom] = React.useState('new:letter')
  const dirty = React.useRef(false)
  const pickedRef = React.useRef<Picked | null>(null)

  const setDirty = React.useCallback(
    (value: boolean) => {
      dirty.current = value
      onDirtyChange?.(value)
    },
    [onDirtyChange],
  )

  /** Shows one layout. A call sheet's blocks are read when it is opened. */
  const show = React.useCallback(
    async (next: Picked | null) => {
      pickedRef.current = next
      setPicked(next)
      if (next?.kind !== 'sheet') return
      try {
        const loaded = await designApi.layout(next.id)
        if (pickedRef.current?.id === next.id) setSheet(loaded)
      } catch (e) {
        setError(errorText(e, t('dz.l.openFailed')))
      }
    },
    [t],
  )

  const load = React.useCallback(
    async (select?: Picked) => {
      try {
        const [letterCatalog, { layouts: list }, { layouts: sheetList }, { themes: themeList }, used] = await Promise.all([
          designApi.letterCatalog(),
          designApi.letterLayouts(showArchived),
          designApi.layouts(showArchived),
          designApi.themes(),
          designApi.letterAssignments(),
        ])
        setCatalog(letterCatalog)
        setLayouts(list)
        setSheets(sheetList)
        setThemes(themeList)
        setAssignments(used.assignments)
        setError(null)
        const all: Picked[] = [
          ...list.map((l) => ({ kind: 'letter' as const, id: l.id })),
          ...sheetList.map((l) => ({ kind: 'sheet' as const, id: l.id })),
        ]
        const wanted = select ?? pickedRef.current
        const kind = wanted?.kind ?? (openCallSheets ? 'sheet' : 'letter')
        // An archived layout leaves the list: stay with its kind.
        await show(all.find((l) => l.id === wanted?.id) ?? all.find((l) => l.kind === kind) ?? all[0] ?? null)
      } catch (e) {
        setError(errorText(e, t('dz.l.loadFailed')))
      }
    },
    [showArchived, openCallSheets, show, t],
  )
  React.useEffect(() => {
    void load()
  }, [load])

  const names = [...(layouts ?? []), ...(sheets ?? [])].map((l) => l.name.toLowerCase())
  const freeName = (base: string) => {
    let name = base
    for (let n = 2; names.includes(name.toLowerCase()); n += 1) name = `${base} ${n}`
    return name
  }

  const create = async () => {
    if (dirty.current && !window.confirm(t('dz.leave'))) return
    setBusy(true)
    setError(null)
    const [how, kind, id] = from.split(':') as ['new' | 'copy', Kind, string | undefined]
    try {
      const created =
        kind === 'letter'
          ? how === 'copy'
            ? await designApi.duplicateLetterLayout(id!)
            : await designApi.createLetterLayout({ name: freeName(t('dz.doc.newName')) })
          : how === 'copy'
            ? await designApi.duplicateLayout(id!)
            : await designApi.createLayout({ name: freeName(t('dz.l.newName')), kind: 'sheet' })
      setDirty(false)
      setAdding(false)
      setFrom('new:letter')
      await load({ kind, id: created.id })
    } catch (e) {
      setError(errorText(e, t('dz.l.createFailed')))
    } finally {
      setBusy(false)
    }
  }

  const pick = (value: string) => {
    const [kind, id] = value.split(':') as [Kind, string]
    if (id === picked?.id) return
    if (dirty.current && !window.confirm(t('dz.leave'))) return
    setDirty(false)
    void show({ kind, id })
  }

  const current = picked?.kind === 'letter' ? (layouts?.find((l) => l.id === picked.id) ?? null) : null
  const currentSheet = picked?.kind === 'sheet' && sheet?.id === picked.id ? sheet : null
  const loaded = !!layouts && !!sheets
  const empty = loaded && layouts.length + sheets.length === 0

  const option = (kind: Kind, l: { id: string; name: string; is_active: boolean }) => (
    <option key={l.id} value={`${kind}:${l.id}`}>
      {l.name}
      {l.is_active ? '' : ` (${t('dz.archived')})`}
    </option>
  )
  const copies = (kind: Kind, list: { id: string; name: string; is_active: boolean }[]) =>
    list
      .filter((l) => l.is_active)
      .map((l) => (
        <option key={l.id} value={`copy:${kind}:${l.id}`}>
          {l.name}
        </option>
      ))

  return (
    <div className="space-y-4">
      <p className="text-sm text-text-secondary">{t('dz.doc.intro')}</p>
      {/* A picker rather than a side list: the editors need the width. */}
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-2 text-sm text-text-secondary">
          {t('dz.doc.layout')}
          <select
            aria-label={t('dz.doc.layout')}
            className="h-8 min-w-[16rem] rounded border border-border bg-bg-primary px-2 text-sm text-text-primary"
            value={picked ? `${picked.kind}:${picked.id}` : ''}
            onChange={(e) => pick(e.target.value)}
            disabled={!loaded || empty}
          >
            {(!loaded || empty) && <option value="">{t('dz.doc.none')}</option>}
            {!!layouts?.length && (
              <optgroup label={t('dz.lay.documents')}>{layouts.map((l) => option('letter', l))}</optgroup>
            )}
            {!!sheets?.length && (
              <optgroup label={t('dz.doc.type.call_sheet')}>{sheets.map((l) => option('sheet', l))}</optgroup>
            )}
          </select>
        </label>
        {canEdit && !adding && (
          <Button size="sm" variant="secondary" onClick={() => setAdding(true)} disabled={busy}>
            <Plus className="h-3.5 w-3.5" /> {t('dz.lay.new')}
          </Button>
        )}
        <label className="flex items-center gap-1.5 text-xs text-text-secondary">
          <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
          {t('dz.showArchived')}
        </label>
        {error && <p role="alert" className="text-xs text-status-error">{error}</p>}
      </div>
      {canEdit && adding && (
        <div className="flex flex-wrap items-center gap-2 rounded border border-border bg-bg-secondary px-3 py-2" data-testid="new-layout">
          <label className="flex items-center gap-2 text-sm text-text-secondary">
            {t('dz.lay.from')}
            <select
              aria-label={t('dz.lay.from')}
              className="h-8 min-w-[18rem] rounded border border-border bg-bg-primary px-2 text-sm text-text-primary"
              value={from}
              onChange={(e) => setFrom(e.target.value)}
            >
              <optgroup label={t('dz.lay.blank')}>
                <option value="new:letter">{t('dz.lay.blankDocument')}</option>
                <option value="new:sheet">{t('dz.lay.blankSheet')}</option>
              </optgroup>
              {!!layouts?.some((l) => l.is_active) && (
                <optgroup label={t('dz.lay.copyDocument')}>{copies('letter', layouts)}</optgroup>
              )}
              {!!sheets?.some((l) => l.is_active) && (
                <optgroup label={t('dz.lay.copySheet')}>{copies('sheet', sheets)}</optgroup>
              )}
            </select>
          </label>
          <Button size="sm" onClick={create} disabled={busy}>
            {t('dz.lay.create')}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setAdding(false)} disabled={busy}>
            {t('common.cancel')}
          </Button>
        </div>
      )}
      {empty && <p className="text-sm text-text-tertiary">{canEdit ? t('dz.doc.emptyEdit') : t('dz.doc.emptyView')}</p>}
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
            void load({ kind: 'letter', id })
          }}
          onUsed={() => load()}
        />
      )}
      {currentSheet &&
        (sheetCatalog ? (
          <div className="min-w-0 space-y-4">
            <LayoutEditor
              key={`${currentSheet.id}:${currentSheet.version}:${currentSheet.is_active}`}
              saved={currentSheet}
              catalog={sheetCatalog}
              themes={themes}
              canEdit={canEdit}
              onDirtyChange={setDirty}
              onSaved={(result) => {
                setDirty(false)
                void load({ kind: 'sheet', id: result.id })
              }}
            />
            <section className="space-y-1 border-t border-border pt-3" data-testid="use-for">
              <h3 className="text-sm font-semibold text-text-primary">{t('dz.doc.useFor')}</h3>
              <p className="text-xs text-text-secondary">{t('dz.lay.sheetUse')}</p>
            </section>
          </div>
        ) : (
          <p className="text-sm text-text-tertiary">{t('common.loading')}</p>
        ))}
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
  onUsed: () => void | Promise<unknown>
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
        standard={t('dz.use.standardPage')}
        assign={designApi.useLetterLayout}
        unassign={designApi.useStandardLetterLayout}
        onUsed={onUsed}
      />
    </div>
  )
}
