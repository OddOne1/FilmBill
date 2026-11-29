'use client'

import * as React from 'react'
import { Plus } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { LayoutEditor } from './layout-editor'
import { designApi, errorText, type Catalog, type LayoutResponse, type LayoutSummary, type ThemeResponse } from './design-api'

const LEAVE = 'You have unsaved changes in this layout. Leave without saving them?'

export function LayoutsTab({
  catalog,
  canEdit,
  onDirtyChange,
}: {
  catalog: Catalog
  canEdit: boolean
  onDirtyChange?: (dirty: boolean) => void
}) {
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
      setError(errorText(e, 'The layout could not be opened. Reload the page.'))
    }
  }, [])

  const load = React.useCallback(
    async (select?: string) => {
      try {
        const [{ layouts: list }, { themes: t }] = await Promise.all([designApi.layouts(showArchived), designApi.themes()])
        setLayouts(list)
        setThemes(t)
        setError(null)
        // An archived layout leaves the list unless archived ones are shown.
        const wanted = select && list.some((l) => l.id === select) ? select : list[0]?.id
        if (wanted) await open(wanted)
        else setCurrent(null)
      } catch (e) {
        setError(errorText(e, 'The layouts could not be loaded. Reload the page.'))
      }
    },
    [showArchived, open],
  )
  React.useEffect(() => {
    void load(current?.id)
    // Loading again when the archived filter changes, keeping the open one.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load])

  const create = async () => {
    if (dirty.current && !window.confirm(LEAVE)) return
    setCreating(true)
    try {
      const taken = new Set((layouts ?? []).map((l) => l.name.toLowerCase()))
      let name = 'New sheet layout'
      for (let n = 2; taken.has(name.toLowerCase()); n += 1) name = `New sheet layout ${n}`
      const created = await designApi.createLayout({ name, kind: 'sheet' })
      setDirty(false)
      await load(created.id)
    } catch (e) {
      setError(errorText(e, 'The layout could not be created. Try again.'))
    } finally {
      setCreating(false)
    }
  }

  const pick = (id: string) => {
    if (id === current?.id) return
    if (dirty.current && !window.confirm(LEAVE)) return
    setDirty(false)
    void open(id)
  }

  return (
    <div className="space-y-4">
      {/* A picker rather than a side list: the editor needs the width. */}
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-2 text-sm text-text-secondary">
          Sheet layout
          <select
            aria-label="Sheet layout"
            className="h-8 min-w-[16rem] rounded border border-border bg-bg-primary px-2 text-sm text-text-primary"
            value={current?.id ?? ''}
            onChange={(e) => pick(e.target.value)}
            disabled={!layouts?.length}
          >
            {!layouts?.length && <option value="">No sheet layout yet</option>}
            {(layouts ?? []).map((l) => (
              <option key={l.id} value={l.id}>
                {l.name} — {l.block_count} block{l.block_count === 1 ? '' : 's'}, {l.theme_name ?? 'default theme'}
                {l.is_active ? '' : ' (archived)'}
              </option>
            ))}
          </select>
        </label>
        {canEdit && (
          <Button size="sm" variant="secondary" onClick={create} disabled={creating}>
            <Plus className="h-3.5 w-3.5" /> New sheet layout
          </Button>
        )}
        <label className="flex items-center gap-1.5 text-xs text-text-secondary">
          <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
          Show archived
        </label>
        {error && <p role="alert" className="text-xs text-status-error">{error}</p>}
      </div>
      {layouts && layouts.length === 0 && (
        <p className="text-sm text-text-tertiary">
          No sheet layout yet.{canEdit ? ' Start one with New sheet layout.' : ' Someone who can edit designs can add one.'}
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
