'use client'

import * as React from 'react'
import useSWR from 'swr'
import {
  DndContext,
  KeyboardSensor,
  PointerSensor,
  TouchSensor,
  closestCenter,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core'
import { SortableContext, rectSortingStrategy, sortableKeyboardCoordinates } from '@dnd-kit/sortable'
import { Plus, SlidersHorizontal } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { useT } from '@/components/shared/i18n-provider'
import { useCompanyStore } from '@/stores/company-store'
import { add, changeSetting, moveBy, moveTo, remove, resize } from '@/lib/dashboard/layout'
import { WIDGET_VIEWS } from '@/lib/dashboard/registry'
import type { DashboardLayout, DashboardWidgetEntry } from '@/types'
import { AddWidgetDialog } from './add-widget-dialog'
import { WidgetFrame } from './widget-frame'

/**
 * The widgets of the person's dashboard in the company they are in, and the
 * *Customize* mode that changes them.
 *
 * While customizing the page works on a **draft** and sends it once, on Done;
 * Cancel throws the draft away. The key carries the company, so switching
 * company shows that company's dashboard and never the previous one's.
 */
export function Dashboard() {
  const t = useT()
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const { data, error, mutate } = useSWR<DashboardLayout>(companyId ? ['/dashboard', companyId] : null, ([path]: [string]) =>
    api.get<DashboardLayout>(path),
  )
  const [draft, setDraft] = React.useState<DashboardWidgetEntry[] | null>(null)
  const [saving, setSaving] = React.useState(false)
  const [problem, setProblem] = React.useState<string | null>(null)
  const [adding, setAdding] = React.useState(false)
  const [resetting, setResetting] = React.useState(false)

  // Another company's draft must never carry over.
  React.useEffect(() => {
    setDraft(null)
    setProblem(null)
  }, [companyId])

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 8 } }),
    // A touch screen scrolls with a swipe, so a drag starts on a press and hold.
    useSensor(TouchSensor, { activationConstraint: { delay: 250, tolerance: 5 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  )

  if (error) {
    return (
      <div role="alert" className="space-y-2">
        <p className="text-sm text-text-secondary">{t('dashboard.loadFailed')}</p>
        <Button size="sm" variant="secondary" onClick={() => mutate()}>
          {t('dashboard.retry')}
        </Button>
      </div>
    )
  }
  if (!data) return null

  const editing = draft !== null
  const shown = (draft ?? data.widgets).filter((w) => WIDGET_VIEWS[w.type])
  const catalogue = new Map(data.catalogue.map((entry) => [entry.type, entry]))

  async function save() {
    if (draft === null) return
    setSaving(true)
    setProblem(null)
    try {
      const saved = await api.put<DashboardLayout>('/dashboard', { widgets: draft })
      await mutate(saved, { revalidate: false })
      setDraft(null)
    } catch (e) {
      setProblem(e instanceof ApiError ? e.detail : t('dashboard.saveFailed'))
    } finally {
      setSaving(false)
    }
  }

  async function reset() {
    const fresh = await api.delete<DashboardLayout>('/dashboard')
    await mutate(fresh, { revalidate: false })
    setDraft(null)
    setProblem(null)
  }

  function onDragEnd(event: DragEndEvent) {
    if (!draft || !event.over || event.active.id === event.over.id) return
    const from = draft.findIndex((w) => w.id === event.active.id)
    const to = draft.findIndex((w) => w.id === event.over!.id)
    setDraft(moveTo(draft, from, to))
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-end gap-2">
        {editing ? (
          <>
            <Button size="sm" variant="secondary" onClick={() => setAdding(true)}>
              <Plus className="h-4 w-4" />
              {t('dashboard.addWidget')}
            </Button>
            {!data.is_default && (
              <Button size="sm" variant="ghost" onClick={() => setResetting(true)}>
                {t('dashboard.reset')}
              </Button>
            )}
            <Button size="sm" variant="ghost" onClick={() => { setDraft(null); setProblem(null) }} disabled={saving}>
              {t('dashboard.cancel')}
            </Button>
            <Button size="sm" onClick={save} loading={saving}>
              {t('dashboard.done')}
            </Button>
          </>
        ) : (
          <Button size="sm" variant="secondary" onClick={() => setDraft(data.widgets)}>
            <SlidersHorizontal className="h-4 w-4" />
            {t('dashboard.customize')}
          </Button>
        )}
      </div>

      {problem && (
        <p role="alert" className="rounded-md border border-status-error/40 bg-status-error/10 px-3 py-2 text-sm text-text-primary">
          {t('dashboard.saveFailedWith', { reason: problem })}
        </p>
      )}

      {shown.length === 0 ? (
        <p className="text-sm text-text-tertiary">{t('dashboard.empty')}</p>
      ) : (
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
          <SortableContext items={shown.map((w) => w.id)} strategy={rectSortingStrategy}>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
              {shown.map((widget, index) => (
                <WidgetFrame
                  key={widget.id}
                  widget={widget}
                  catalogue={catalogue.get(widget.type)}
                  editing={editing}
                  isFirst={index === 0}
                  isLast={index === shown.length - 1}
                  onMove={(delta) => setDraft((d) => (d ? moveBy(d, widget.id, delta) : d))}
                  onResize={(size) => setDraft((d) => (d ? resize(d, widget.id, size) : d))}
                  onSetting={(key, value) => setDraft((d) => (d ? changeSetting(d, widget.id, key, value) : d))}
                  onRemove={() => setDraft((d) => (d ? remove(d, widget.id) : d))}
                />
              ))}
            </div>
          </SortableContext>
        </DndContext>
      )}

      <AddWidgetDialog
        open={adding}
        onOpenChange={setAdding}
        catalogue={data.catalogue}
        onAdd={(entry) => setDraft((d) => (d ? add(d, entry) : d))}
      />
      <ConfirmDialog
        open={resetting}
        onOpenChange={setResetting}
        title={t('dashboard.resetTitle')}
        description={t('dashboard.resetText')}
        confirmLabel={t('dashboard.reset')}
        cancelLabel={t('dashboard.cancel')}
        onConfirm={reset}
      />
    </div>
  )
}
