'use client'

import * as React from 'react'
import { Archive, Copy, Plus, RotateCcw, Star } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import { paletteLabel, styleLabel } from './words'
import { ColourChoice, Field, HexInput, NumberInput, fieldClass } from './fields'
import { PreviewPane } from './preview-pane'
import {
  designApi,
  errorText,
  type Catalog,
  type SampleSize,
  type TextStyle,
  type ThemeContent,
  type ThemeResponse,
  THEME_DOC_TYPES,
  type ThemeDocType,
} from './design-api'
import type { MessageKey } from '@/lib/i18n/keys'
import type { Row } from './layout-ops'

const WEIGHTS = [300, 400, 500, 600, 700, 800]
const GENERIC: Record<string, string> = { sans: 'sans-serif', serif: 'serif', mono: 'monospace' }

function contentOf(theme: ThemeResponse): ThemeContent {
  return { palette: { ...theme.palette }, fonts: { ...theme.fonts }, text_styles: JSON.parse(JSON.stringify(theme.text_styles)) }
}

/** A small sheet that uses every text style, for the theme's preview. */
export function themeSampleRows(catalog: Catalog): Row[] {
  const block = (type: string, id: string) => {
    const b = JSON.parse(JSON.stringify(catalog.blocks.find((x) => x.type === type)!.default_block))
    b.id = id
    return b
  }
  const text = block('free_text', 'theme_text')
  text.settings = {
    ...text.settings,
    html: '<h1>Heading 1</h1><h2>Heading 2</h2><h3>Heading 3</h3><p>Body text in P1: call time, parking and the day’s notes.</p>',
  }
  return [
    { id: 'theme_r1', blocks: [block('header', 'theme_header')] },
    { id: 'theme_r2', blocks: [block('contacts_table', 'theme_contacts')] },
    { id: 'theme_r3', blocks: [text] },
  ]
}

export function ThemesTab({ catalog, canEdit }: { catalog: Catalog; canEdit: boolean }) {
  const t = useT()
  const [themes, setThemes] = React.useState<ThemeResponse[] | null>(null)
  const [showArchived, setShowArchived] = React.useState(false)
  const [selectedId, setSelectedId] = React.useState<string | null>(null)
  const [loadError, setLoadError] = React.useState<string | null>(null)

  const load = React.useCallback(
    async (select?: string) => {
      try {
        const { themes: list } = await designApi.themes(showArchived)
        setThemes(list)
        setLoadError(null)
        setSelectedId((current) => select ?? (current && list.some((x) => x.id === current) ? current : list[0]?.id ?? null))
      } catch (e) {
        setLoadError(errorText(e, t('dz.t.loadFailed')))
      }
    },
    [showArchived, t],
  )
  React.useEffect(() => {
    void load()
  }, [load])

  const [creating, setCreating] = React.useState(false)
  const [createError, setCreateError] = React.useState<string | null>(null)
  const create = async () => {
    setCreating(true)
    setCreateError(null)
    try {
      const base = catalog.default_theme
      const taken = new Set((themes ?? []).map((x) => x.name.toLowerCase()))
      const baseName = t('dz.t.newName')
      let name = baseName
      for (let n = 2; taken.has(name.toLowerCase()); n += 1) name = `${baseName} ${n}`
      const created = await designApi.createTheme({ ...base, name })
      await load(created.id)
    } catch (e) {
      setCreateError(errorText(e, t('dz.t.createFailed')))
    } finally {
      setCreating(false)
    }
  }

  const selected = themes?.find((x) => x.id === selectedId) ?? null
  // Kept here, not in the editor: a save reloads the theme and remounts it.
  const [notice, setNotice] = React.useState<string | null>(null)

  return (
    <div className="flex min-h-0 gap-4">
      <aside className="w-56 shrink-0 space-y-2">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-text-primary">{t('dz.t.title')}</h2>
          {canEdit && (
            <Button size="sm" variant="secondary" onClick={create} disabled={creating}>
              <Plus className="h-3.5 w-3.5" /> {t('dz.t.new')}
            </Button>
          )}
        </div>
        {createError && <p role="alert" className="text-xs text-status-error">{createError}</p>}
        {loadError && <p role="alert" className="text-xs text-status-error">{loadError}</p>}
        <ul className="space-y-0.5">
          {(themes ?? []).map((item) => (
            <li key={item.id}>
              <button
                type="button"
                onClick={() => setSelectedId(item.id)}
                aria-current={item.id === selectedId}
                className={cn(
                  'flex w-full items-center gap-1.5 rounded px-2 py-1.5 text-left text-sm',
                  item.id === selectedId ? 'bg-bg-hover text-text-primary' : 'text-text-secondary hover:bg-bg-hover/70',
                  !item.is_active && 'italic opacity-70',
                )}
              >
                <span className="truncate">{item.name}</span>
                {item.is_default && <Star className="h-3 w-3 shrink-0 text-accent" aria-label={t('dz.t.default')} />}
                {!item.is_active && <span className="text-[11px]">({t('dz.archived')})</span>}
              </button>
            </li>
          ))}
        </ul>
        {themes && themes.length === 0 && (
          <p className="text-xs text-text-tertiary">
            {canEdit ? t('dz.t.emptyEdit') : t('dz.t.emptyView')}
          </p>
        )}
        <label className="flex items-center gap-1.5 text-xs text-text-secondary">
          <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
          {t('dz.showArchived')}
        </label>
      </aside>
      <div className="min-w-0 flex-1">
        {notice && (
          <p role="status" className="mb-2 text-xs text-status-success">
            {notice}
          </p>
        )}
        {selected ? (
          <ThemeEditor
            key={`${selected.id}:${selected.updated_at}`}
            theme={selected}
            catalog={catalog}
            canEdit={canEdit && selected.is_active}
            onSaved={(id, text) => {
              setNotice(text ?? null)
              void load(id)
            }}
            onChange={() => setNotice(null)}
          />
        ) : null}
      </div>
    </div>
  )
}

function ThemeEditor({
  theme,
  catalog,
  canEdit,
  onSaved,
  onChange,
}: {
  theme: ThemeResponse
  catalog: Catalog
  canEdit: boolean
  onSaved: (id?: string, notice?: string) => void
  onChange: () => void
}) {
  const t = useT()
  const [name, setName] = React.useState(theme.name)
  const [draft, setDraft] = React.useState<ThemeContent>(() => contentOf(theme))
  const [busy, setBusy] = React.useState(false)
  const [message, setMessage] = React.useState<{ kind: 'error' | 'ok'; text: string } | null>(null)
  const [sampleSize, setSampleSize] = React.useState<SampleSize>(5)

  const dirty = name !== theme.name || JSON.stringify(draft) !== JSON.stringify(contentOf(theme))
  useUnsavedGuard(dirty)
  React.useEffect(() => {
    if (dirty) onChange()
  }, [dirty, onChange])

  const setPalette = (token: string, hex: string) =>
    setDraft((d) => ({ ...d, palette: { ...d.palette, [token]: hex } }))
  const setFont = (role: string, id: string) => setDraft((d) => ({ ...d, fonts: { ...d.fonts, [role]: id } }))
  const setStyle = (name: string, change: Partial<TextStyle>) =>
    setDraft((d) => ({
      ...d,
      text_styles: { ...d.text_styles, [name]: { ...(d.text_styles ?? {})[name], ...change } as TextStyle },
    }))

  const act = async (what: () => Promise<ThemeResponse>, ok: string, fallback: string, select?: boolean) => {
    setBusy(true)
    setMessage(null)
    try {
      const result = await what()
      onSaved(select ? result.id : theme.id, ok)
    } catch (e) {
      setMessage({ kind: 'error', text: errorText(e, fallback) })
    } finally {
      setBusy(false)
    }
  }

  const save = () =>
    act(
      () => designApi.updateTheme(theme.id, { name: name.trim(), ...draft }),
      t('dz.t.saved'),
      t('dz.t.saveFailed'),
    )

  // Saved at once, beside whatever is being edited: which documents use the
  // theme is not part of the theme.
  const favourite = async (type: ThemeDocType, on: boolean) => {
    setBusy(true)
    setMessage(null)
    try {
      if (on) await designApi.favouriteTheme(theme.id, type)
      else await designApi.clearFavourite(type)
      onSaved(theme.id)
    } catch (e) {
      setMessage({ kind: 'error', text: errorText(e, t('dz.t.favouriteFailed')) })
    } finally {
      setBusy(false)
    }
  }

  const fontCategory = (role: string) =>
    catalog.fonts.find((f) => f.id === (draft.fonts ?? {})[role])?.category ?? 'sans'
  const colourOf = (value: string) => (draft.palette ?? {})[value] ?? (value.startsWith('#') ? value : '#111827')

  const previewBody = React.useMemo(
    () => ({ page: catalog.default_page as never, rows: themeSampleRows(catalog), theme: draft }),
    [catalog, draft],
  )

  return (
    <div className="grid min-h-0 grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
      <div className="min-w-0 space-y-5">
        {!canEdit && (
          <p className="rounded border border-border bg-bg-secondary px-3 py-2 text-xs text-text-secondary">
            {theme.is_active
              ? t('dz.t.readOnly')
              : t('dz.t.archivedNote')}
          </p>
        )}
        <div className="flex flex-wrap items-end gap-2">
          <Field label={t('dz.name')} className="min-w-[14rem] flex-1">
            <input className={fieldClass} value={name} disabled={!canEdit} onChange={(e) => setName(e.target.value)} />
          </Field>
          {theme.is_default ? (
            <span className="flex items-center gap-1 text-xs text-accent">
              <Star className="h-3.5 w-3.5" /> {t('dz.t.default')}
            </span>
          ) : null}
        </div>

        <fieldset className="space-y-1">
          <legend className="text-sm font-semibold text-text-primary">{t('dz.t.favourite')}</legend>
          <p className="text-[11px] text-text-tertiary">{t('dz.t.favouriteNote')}</p>
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            {THEME_DOC_TYPES.map((type) => (
              <label key={type} className="flex items-center gap-1.5 text-xs text-text-secondary">
                <input
                  type="checkbox"
                  checked={(theme.favourite_for ?? []).includes(type)}
                  disabled={!canEdit || busy}
                  onChange={(e) => favourite(type, e.target.checked)}
                />
                {t(`dz.doc.type.${type}` as MessageKey)}
              </label>
            ))}
          </div>
        </fieldset>

        <section className="space-y-2">
          <h3 className="text-sm font-semibold text-text-primary">{t('dz.t.colours')}</h3>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {catalog.palette_tokens.map((token) => (
              <Field key={token.name} label={paletteLabel(token.name, token.label, t)} group>
                <HexInput
                  label={paletteLabel(token.name, token.label, t)}
                  value={(draft.palette ?? {})[token.name] ?? '#000000'}
                  disabled={!canEdit}
                  onChange={(hex) => setPalette(token.name, hex)}
                />
              </Field>
            ))}
          </div>
        </section>

        <section className="space-y-2">
          <h3 className="text-sm font-semibold text-text-primary">{t('dz.t.fonts')}</h3>
          <div className="flex flex-wrap gap-3">
            {(['heading', 'body'] as const).map((role) => (
              <Field key={role} label={role === 'heading' ? t('dz.t.headingFont') : t('dz.t.bodyFont')}>
                <select
                  className={cn(fieldClass, 'w-52')}
                  value={(draft.fonts ?? {})[role] ?? ''}
                  disabled={!canEdit}
                  onChange={(e) => setFont(role, e.target.value)}
                >
                  {catalog.fonts.map((f) => (
                    <option key={f.id} value={f.id}>
                      {f.label} ({f.category})
                    </option>
                  ))}
                </select>
              </Field>
            ))}
          </div>
          <p className="text-[11px] text-text-tertiary">
            {t('dz.t.fontsNote')}
          </p>
        </section>

        <section className="space-y-2">
          <h3 className="text-sm font-semibold text-text-primary">{t('dz.t.styles')}</h3>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="text-left text-text-tertiary">
                <tr>
                  <th className="py-1 pr-2 font-medium">{t('dz.t.col.style')}</th>
                  <th className="py-1 pr-2 font-medium">{t('dz.t.col.font')}</th>
                  <th className="py-1 pr-2 font-medium">{t('dz.t.col.size')}</th>
                  <th className="py-1 pr-2 font-medium">{t('dz.t.col.weight')}</th>
                  <th className="py-1 pr-2 font-medium">{t('dz.t.col.lineHeight')}</th>
                  <th className="py-1 pr-2 font-medium">{t('dz.t.col.colour')}</th>
                  <th className="py-1 pr-2 font-medium">{t('dz.t.col.caps')}</th>
                  <th className="py-1 font-medium">{t('dz.t.col.sample')}</th>
                </tr>
              </thead>
              <tbody>
                {catalog.text_styles.map(({ name: style, label: apiLabel }) => {
                  const label = styleLabel(style, apiLabel, t)
                  const s = (draft.text_styles ?? {})[style] as TextStyle | undefined
                  if (!s) return null
                  return (
                    <tr key={style} className="border-t border-border" data-testid={`text-style-${style}`}>
                      <td className="py-1.5 pr-2 font-medium text-text-primary">{label}</td>
                      <td className="py-1.5 pr-2">
                        <select
                          aria-label={t('dz.t.ariaFont', { label })}
                          className={cn(fieldClass, 'w-24')}
                          value={s.font ?? 'body'}
                          disabled={!canEdit}
                          onChange={(e) => setStyle(style, { font: e.target.value as TextStyle['font'] })}
                        >
                          <option value="heading">{t('dz.t.fontHeading')}</option>
                          <option value="body">{t('dz.t.fontBody')}</option>
                        </select>
                      </td>
                      <td className="py-1.5 pr-2">
                        <NumberInput
                          label={t('dz.t.ariaSize', { label })}
                          value={s.size_pt}
                          min={5}
                          max={72}
                          step={0.5}
                          disabled={!canEdit}
                          className="w-16"
                          onChange={(v) => setStyle(style, { size_pt: v })}
                        />
                      </td>
                      <td className="py-1.5 pr-2">
                        <select
                          aria-label={t('dz.t.ariaWeight', { label })}
                          className={cn(fieldClass, 'w-20')}
                          value={s.weight ?? 400}
                          disabled={!canEdit}
                          onChange={(e) => setStyle(style, { weight: Number(e.target.value) })}
                        >
                          {WEIGHTS.map((w) => (
                            <option key={w} value={w}>
                              {w}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td className="py-1.5 pr-2">
                        <NumberInput
                          label={t('dz.t.ariaLineHeight', { label })}
                          value={s.line_height}
                          min={0.8}
                          max={3}
                          step={0.05}
                          disabled={!canEdit}
                          className="w-16"
                          onChange={(v) => setStyle(style, { line_height: v })}
                        />
                      </td>
                      <td className="py-1.5 pr-2">
                        <ColourChoice
                          label={t('dz.t.ariaColour', { label })}
                          value={s.color ?? 'text'}
                          tokens={catalog.palette_tokens}
                          disabled={!canEdit}
                          onChange={(v) => setStyle(style, { color: v ?? 'text' })}
                        />
                      </td>
                      <td className="py-1.5 pr-2">
                        <input
                          type="checkbox"
                          aria-label={t('dz.t.ariaUppercase', { label })}
                          checked={!!s.uppercase}
                          disabled={!canEdit}
                          onChange={(e) => setStyle(style, { uppercase: e.target.checked })}
                        />
                      </td>
                      <td className="py-1.5">
                        {/* A quick look only — the preview beside is the exact one. */}
                        <span
                          data-testid={`sample-${style}`}
                          style={{
                            fontFamily: GENERIC[fontCategory(s.font ?? 'body')] ?? 'sans-serif',
                            fontSize: `${s.size_pt}pt`,
                            fontWeight: s.weight,
                            lineHeight: s.line_height,
                            color: colourOf(s.color ?? 'text'),
                            textTransform: s.uppercase ? 'uppercase' : 'none',
                            whiteSpace: 'nowrap',
                          }}
                        >
                          {t('dz.t.sample', { label })}
                        </span>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </section>

        {message && (
          <p role={message.kind === 'error' ? 'alert' : 'status'} className={cn('text-xs', message.kind === 'error' ? 'text-status-error' : 'text-status-success')}>
            {message.text}
          </p>
        )}

        <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
          {canEdit && (
            <>
              <Button size="sm" onClick={save} disabled={busy || !dirty || !name.trim()}>
                {t('dz.t.save')}
              </Button>
              <Button
                size="sm"
                variant="ghost"
                disabled={busy || !dirty}
                onClick={() => {
                  setName(theme.name)
                  setDraft(contentOf(theme))
                }}
              >
                {t('dz.discard')}
              </Button>
              {dirty && <span className="text-xs text-status-warning">{t('dz.unsavedTag')}</span>}
              {!dirty && <span className="text-xs text-text-tertiary">{t('dz.nothingToSave')}</span>}
              {!name.trim() && <span className="text-xs text-status-error">{t('dz.t.needsName')}</span>}
            </>
          )}
          <div className="ml-auto flex flex-wrap gap-2">
            {canEdit && !theme.is_default && (
              <Button
                size="sm"
                variant="secondary"
                disabled={busy}
                onClick={() => act(() => designApi.defaultTheme(theme.id), t('dz.t.nowDefault'), t('dz.t.defaultFailed'))}
              >
                <Star className="h-3.5 w-3.5" /> {t('dz.t.makeDefault')}
              </Button>
            )}
            {canEdit && (
              <Button
                size="sm"
                variant="secondary"
                disabled={busy}
                onClick={() => act(() => designApi.duplicateTheme(theme.id), t('dz.t.duplicated'), t('dz.t.duplicateFailed'), true)}
              >
                <Copy className="h-3.5 w-3.5" /> {t('dz.duplicate')}
              </Button>
            )}
            {canEdit && (
              <Button
                size="sm"
                variant="secondary"
                disabled={busy}
                onClick={() => act(() => designApi.archiveTheme(theme.id), t('dz.t.archived'), t('dz.t.archiveFailed'))}
              >
                <Archive className="h-3.5 w-3.5" /> {t('dz.archive')}
              </Button>
            )}
          </div>
          {!theme.is_active && <RestoreButton id={theme.id} kind="theme" onDone={() => onSaved(theme.id)} />}
        </div>
      </div>
      <div className="min-h-[520px]">
        <PreviewPane body={previewBody} sampleSize={sampleSize} onSampleSize={setSampleSize} />
      </div>
    </div>
  )
}

function RestoreButton({ id, kind, onDone }: { id: string; kind: 'theme' | 'layout' | 'letter' | 'mail'; onDone: () => void }) {
  const t = useT()
  const [error, setError] = React.useState<string | null>(null)
  return (
    <span className="flex items-center gap-2">
      <Button
        size="sm"
        variant="secondary"
        onClick={async () => {
          try {
            await (kind === 'theme'
              ? designApi.restoreTheme(id)
              : kind === 'letter'
                ? designApi.restoreLetterLayout(id)
                : kind === 'mail'
                  ? designApi.restoreMailLayout(id)
                : designApi.restoreLayout(id))
            onDone()
          } catch (e) {
            setError(errorText(e, t('dz.restoreFailed')))
          }
        }}
      >
        <RotateCcw className="h-3.5 w-3.5" /> {t('dz.restore')}
      </Button>
      {error && <span role="alert" className="text-xs text-status-error">{error}</span>}
    </span>
  )
}

export { RestoreButton }

/**
 * Unsaved changes are not lost on a route change (D1): leaving the tab
 * asks the browser's question, and a click on any link inside the app asks
 * first. The App Router has no navigation events to hook, so the guard
 * listens for the click itself, in the capture phase, before Next.js does.
 */
export function useUnsavedGuard(dirty: boolean) {
  const t = useT()
  React.useEffect(() => {
    if (!dirty) return
    const beforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault()
      event.returnValue = ''
    }
    const click = (event: MouseEvent) => {
      const anchor = (event.target as Element | null)?.closest?.('a[href]') as HTMLAnchorElement | null
      if (!anchor || anchor.target === '_blank') return
      if (!window.confirm(t('dz.leavePage'))) {
        event.preventDefault()
        event.stopPropagation()
      }
    }
    window.addEventListener('beforeunload', beforeUnload)
    document.addEventListener('click', click, true)
    return () => {
      window.removeEventListener('beforeunload', beforeUnload)
      document.removeEventListener('click', click, true)
    }
  }, [dirty, t])
}
