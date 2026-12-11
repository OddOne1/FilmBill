'use client'

import * as React from 'react'
import { Plus } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { useT } from '@/components/shared/i18n-provider'
import { LayoutEditor } from './layout-editor'
import { designApi, errorText, type Catalog, type LayoutResponse, type LayoutSummary, type ThemeResponse } from './design-api'

export function LayoutsTab({
  catalog,
  canEdit,
  onDirtyChange,
}: {
  catalog: Catalog
  canEdit: boolean
  onDirtyChange?: (dirty: boolean) => void
}) {
  const t = useT()
  const [layouts, setLayouts] = React.useState<LayoutSummary[] | null>(null)
  const [themes, setThemes] = React.useState<ThemeResponse[]>([])
  const [showArchived, setShowArchived] = React.useState(false)
  const [current, setCurrent] = React.useState<LayoutResponse | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [creating, setCreating] = React.useState(false)
  const dirty = React.useRef(false)

  const setDirty = React.useCallback(
    (value: boolean) => {
      dirty.current = value
      onDirtyChange?.(value)
    },
    [onDirtyChange],
  )

  const open = React.useCallback(async (id: string) => {
    try {
      setCurrent(await designApi.layout(id))
      setError(null)
    } catch (e) {
      setError(errorText(e, t('dz.l.openFailed')))
    }
  }, [t])

  const load = React.useCallback(
    async (select?: string) => {
      try {
        const [{ layouts: list }, { themes: loadedThemes }] = await Promise.all([designApi.layouts(showArchived), designApi.themes()])
        setLayouts(list)
        setThemes(loadedThemes)
        setError(null)
        // An archived layout leaves the list unless archived ones are shown.
        const wanted = select && list.some((l) => l.id === select) ? select : list[0]?.id
        if (wanted) await open(wanted)
        else setCurrent(null)
      } catch (e) {
        setError(errorText(e, t('dz.l.loadFailed')))
      }
    },
    [showArchived, open, t],
  )
  React.useEffect(() => {
    void load(current?.id)
    // Loading again when the archived filter changes, keeping the open one.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load])

  const create = async () => {
    if (dirty.current && !window.confirm(t('dz.leave'))) return
    setCreating(true)
    try {
      const taken = new Set((layouts ?? []).map((l) => l.name.toLowerCase()))
      const base = t('dz.l.newName')
      let name = base
      for (let n = 2; taken.has(name.toLowerCase()); n += 1) name = `${base} ${n}`
      const created = await designApi.createLayout({ name, kind: 'sheet' })
      setDirty(false)
      await load(created.id)
    } catch (e) {
      setError(errorText(e, t('dz.l.createFailed')))
    } finally {
      setCreating(false)
    }
  }

  const pick = (id: string) => {
    if (id === current?.id) return
    if (dirty.current && !window.confirm(t('dz.leave'))) return
    setDirty(false)
    void open(id)
  }

  return (
    <div className="space-y-4">
      {/* A picker rather than a side list: the editor needs the width. */}
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-2 text-sm text-text-secondary">
          {t('dz.l.label')}
          <select
            aria-label={t('dz.l.label')}
            className="h-8 min-w-[16rem] rounded border border-border bg-bg-primary px-2 text-sm text-text-primary"
            value={current?.id ?? ''}
            onChange={(e) => pick(e.target.value)}
            disabled={!layouts?.length}
          >
            {!layouts?.length && <option value="">{t('dz.l.none')}</option>}
            {(layouts ?? []).map((l) => (
              <option key={l.id} value={l.id}>
                {l.name} — {t('dz.l.blocks', { count: l.block_count })}, {l.theme_name ?? t('dz.l.defaultTheme')}
                {l.is_active ? '' : ` (${t('dz.archived')})`}
              </option>
            ))}
          </select>
        </label>
        {canEdit && (
          <Button size="sm" variant="secondary" onClick={create} disabled={creating}>
            <Plus className="h-3.5 w-3.5" /> {t('dz.l.newName')}
          </Button>
        )}
        <label className="flex items-center gap-1.5 text-xs text-text-secondary">
          <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
          {t('dz.showArchived')}
        </label>
        {error && <p role="alert" className="text-xs text-status-error">{error}</p>}
      </div>
      {layouts && layouts.length === 0 && (
        <p className="text-sm text-text-tertiary">
          {canEdit ? t('dz.l.emptyEdit') : t('dz.l.emptyView')}
        </p>
      )}
      <div className="min-w-0">
        {current && (
          <LayoutEditor
            key={`${current.id}:${current.version}:${current.is_active}`}
            saved={current}
            catalog={catalog}
            themes={themes}
            canEdit={canEdit}
            onDirtyChange={setDirty}
            onSaved={(result) => {
              setDirty(false)
              void load(result.id)
            }}
          />
        )}
      </div>
    </div>
  )
}
