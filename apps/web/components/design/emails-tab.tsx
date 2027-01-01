'use client'

import * as React from 'react'
import { Archive, Copy, Plus } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import { Field, fieldClass } from './fields'
import { MailBlocks, tidy } from './mail-blocks'
import { MailPreview } from './mail-preview'
import { RestoreButton, useUnsavedGuard } from './themes-tab'
import { docTypeKey, UseFor } from './use-for'
import {
  designApi,
  errorText,
  type LetterLanguage,
  type MailAssignment,
  type MailBlock,
  type MailCatalog,
  type MailDocType,
  type MailLayout,
  type ThemeResponse,
} from './design-api'

const DOC_TYPES: MailDocType[] = ['quote', 'invoice', 'credit_note', 'reminder', 'call_sheet', 'crew', 'purchase_order', 'order_confirmation', 'delivery_note', 'equipment_list', 'letter']

/**
 * Settings → Design → Emails (DD4): the layouts of the mails that quotes,
 * invoices, credit notes and payment reminders are sent with, and which mail
 * uses which.
 */
export function EmailsTab({ canEdit, onDirtyChange }: { canEdit: boolean; onDirtyChange?: (dirty: boolean) => void }) {
  const t = useT()
  const [catalog, setCatalog] = React.useState<MailCatalog | null>(null)
  const [layouts, setLayouts] = React.useState<MailLayout[] | null>(null)
  const [themes, setThemes] = React.useState<ThemeResponse[]>([])
  const [assignments, setAssignments] = React.useState<MailAssignment[]>([])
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
        const [mailCatalog, { layouts: list }, { themes: themeList }, used] = await Promise.all([
          designApi.mailCatalog(),
          designApi.mailLayouts(showArchived),
          designApi.themes(),
          designApi.mailAssignments(),
        ])
        setCatalog(mailCatalog)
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
      const base = t('dz.m.newName')
      let name = base
      for (let n = 2; taken.has(name.toLowerCase()); n += 1) name = `${base} ${n}`
      const created = await designApi.createMailLayout({ name })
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
      <p className="text-sm text-text-secondary">{t('dz.m.intro')}</p>
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-2 text-sm text-text-secondary">
          {t('dz.m.layout')}
          <select
            aria-label={t('dz.m.layout')}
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
            <Plus className="h-3.5 w-3.5" /> {t('dz.m.newName')}
          </Button>
        )}
        <label className="flex items-center gap-1.5 text-xs text-text-secondary">
          <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
          {t('dz.showArchived')}
        </label>
        {error && <p role="alert" className="text-xs text-status-error">{error}</p>}
      </div>
      {layouts && layouts.length === 0 && (
        <p className="text-sm text-text-tertiary">{canEdit ? t('dz.m.emptyEdit') : t('dz.m.emptyView')}</p>
      )}
      {current && catalog && (
        <MailEditor
          key={`${current.id}:${current.version}:${current.is_active}`}
          saved={current}
          catalog={catalog}
          themes={themes}
          layouts={layouts ?? []}
          assignments={assignments}
          canEdit={canEdit}
          onDirtyChange={setDirty}
          onChanged={(id) => {
            setDirty(false)
            void load(id)
          }}
          onUsed={() => load(current.id)}
        />
      )}
    </div>
  )
}

function MailEditor({
  saved,
  catalog,
  themes,
  layouts,
  assignments,
  canEdit,
  onDirtyChange,
  onChanged,
  onUsed,
}: {
  saved: MailLayout
  catalog: MailCatalog
  themes: ThemeResponse[]
  layouts: MailLayout[]
  assignments: MailAssignment[]
  canEdit: boolean
  onDirtyChange: (dirty: boolean) => void
  onChanged: (id: string) => void
  onUsed: () => void | Promise<unknown>
}) {
  const t = useT()
  const savedBlocks = React.useMemo(() => tidy(saved.blocks), [saved])
  const [name, setName] = React.useState(saved.name)
  const [themeId, setThemeId] = React.useState(saved.theme_id)
  const [blocks, setBlocks] = React.useState<MailBlock[]>(savedBlocks)
  const [docType, setDocType] = React.useState<MailDocType>(saved.used_for[0]?.doc_type ?? 'quote')
  const [language, setLanguage] = React.useState<LetterLanguage>(saved.used_for[0]?.language ?? 'de')
  const [busy, setBusy] = React.useState(false)
  const [message, setMessage] = React.useState<string | null>(null)
  const editable = canEdit && saved.is_active

  const dirty = name !== saved.name || themeId !== saved.theme_id || JSON.stringify(tidy(blocks)) !== JSON.stringify(savedBlocks)
  useUnsavedGuard(dirty)
  React.useEffect(() => onDirtyChange(dirty), [dirty, onDirtyChange])

  const act = async (what: () => Promise<MailLayout>, fallback: string) => {
    setBusy(true)
    setMessage(null)
    try {
      onChanged((await what()).id)
    } catch (e) {
      setMessage(errorText(e, fallback))
    } finally {
      setBusy(false)
    }
  }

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
            onChange={(e) => setDocType(e.target.value as MailDocType)}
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
      </div>

      {message && (
        <p role="alert" className="text-xs text-status-error">
          {message}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {editable && (
          <>
            <Button
              size="sm"
              onClick={() =>
                act(
                  () =>
                    designApi.updateMailLayout(saved.id, {
                      name: name.trim(),
                      theme_id: themeId,
                      blocks: tidy(blocks),
                      expected_version: saved.version,
                    }),
                  t('dz.doc.saveFailed'),
                )
              }
              disabled={busy || !dirty || !name.trim()}
            >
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
              onClick={() => act(() => designApi.duplicateMailLayout(saved.id), t('dz.t.duplicateFailed'))}
            >
              <Copy className="h-3.5 w-3.5" /> {t('dz.duplicate')}
            </Button>
            {saved.is_active ? (
              <Button
                size="sm"
                variant="secondary"
                disabled={busy}
                onClick={() => act(() => designApi.archiveMailLayout(saved.id), t('dz.t.archiveFailed'))}
              >
                <Archive className="h-3.5 w-3.5" /> {t('dz.archive')}
              </Button>
            ) : (
              <RestoreButton id={saved.id} kind="mail" onDone={() => onChanged(saved.id)} />
            )}
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,44rem)]">
        <MailBlocks blocks={blocks} catalog={catalog} canEdit={editable} onChange={setBlocks} />
        <MailPreview body={{ doc_type: docType, language, theme_id: themeId, blocks: tidy(blocks) }} />
      </div>

      <UseFor
        types={DOC_TYPES}
        saved={saved}
        layouts={layouts}
        assignments={assignments}
        blocked={!canEdit ? t('dz.readOnly') : !saved.is_active ? t('dz.doc.archivedNote') : dirty ? t('dz.doc.saveFirst') : null}
        note={t('dz.m.useForNote')}
        standard={t('dz.use.plainMail')}
        assign={designApi.useMailLayout}
        unassign={designApi.usePlainMail}
        onUsed={onUsed}
      />
    </div>
  )
}
