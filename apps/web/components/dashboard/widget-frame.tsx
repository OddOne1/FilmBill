'use client'

import * as React from 'react'
import { ArrowLeft, ArrowRight, GripVertical, Trash2 } from 'lucide-react'
import useSWR from 'swr'
import { useSortable } from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { useCompanyStore } from '@/stores/company-store'
import { useT } from '@/components/shared/i18n-provider'
import { CALENDAR_TITLES, CHOICE_LABELS, SETTING_LABELS, WIDGET_VIEWS } from '@/lib/dashboard/registry'
import { SIZES } from '@/lib/dashboard/layout'
import type { MessageKey } from '@/lib/i18n/keys'
import type { DashboardCatalogueEntry, DashboardSize, DashboardWidgetEntry, ProjectPage } from '@/types'

/**
 * How wide each size is on the three-column grid (one column on a phone): a
 * third, two thirds, the whole row. **These class names live in this file on
 * purpose**: Tailwind only writes the classes it finds in `app/` and
 * `components/`, and while they sat in `lib/` no size had any effect at all
 * (`__tests__/widths.test.ts` builds the real CSS and checks).
 */
export const SPAN: Record<DashboardSize, string> = {
  S: 'md:col-span-1',
  M: 'md:col-span-2',
  L: 'md:col-span-3',
}

const SIZE_LABEL: Record<DashboardSize, MessageKey> = {
  S: 'dashboard.sizeS',
  M: 'dashboard.sizeM',
  L: 'dashboard.sizeL',
}

interface Props {
  widget: DashboardWidgetEntry
  catalogue: DashboardCatalogueEntry | undefined
  editing: boolean
  isFirst: boolean
  isLast: boolean
  onMove: (delta: -1 | 1) => void
  onResize: (size: DashboardSize) => void
  onSetting: (key: string, value: string | number) => void
  onRemove: () => void
}

const control =
  'h-7 rounded border border-border bg-bg-primary px-1.5 text-xs text-text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/50'
const iconButton =
  'flex h-7 w-7 items-center justify-center rounded text-text-secondary hover:bg-bg-hover hover:text-text-primary disabled:opacity-40 disabled:pointer-events-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/50'

/** The project option of a widget: all projects, or one. Only drawn while
 *  customizing, so the project list is only fetched then. */
function ProjectSetting({
  label,
  value,
  onChange,
}: {
  label: string
  value: string
  onChange: (value: string) => void
}) {
  const t = useT()
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const { data } = useSWR<ProjectPage>(companyId ? ['/projects?limit=200', companyId] : null, ([path]: [string]) =>
    api.get<ProjectPage>(path),
  )
  const projects = data?.projects ?? []
  const known = value === 'all' || projects.some((p) => p.id === value)
  return (
    <label className="flex items-center gap-1 text-xs text-text-secondary">
      {label}
      <select className={cn(control, 'max-w-[12rem]')} value={value} onChange={(e) => onChange(e.target.value)} aria-label={label}>
        <option value="all">{t('dashboard.allProjects')}</option>
        {projects.map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
        {!known && <option value={value}>{t('dashboard.projectUnknown')}</option>}
      </select>
    </label>
  )
}

/** The name of the project a widget is set to, or null while it shows all
 *  projects, while the list loads, or when the project is not in it. Uses the
 *  same list the project option fetches, so one request serves both. */
function useScopeName(widget: DashboardWidgetEntry): string | null {
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const project = widget.settings.project
  const scoped = typeof project === 'string' && project !== 'all' ? project : null
  const { data } = useSWR<ProjectPage>(
    companyId && scoped ? ['/projects?limit=200', companyId] : null,
    ([path]: [string]) => api.get<ProjectPage>(path),
  )
  if (!scoped) return null
  return data?.projects.find((p) => p.id === scoped)?.name ?? null
}

/** One widget: its title, its content, and — while customizing — its controls. */
export function WidgetFrame({ widget, catalogue, editing, isFirst, isLast, onMove, onResize, onSetting, onRemove }: Props) {
  const t = useT()
  const view = WIDGET_VIEWS[widget.type]
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging } = useSortable({
    id: widget.id,
    disabled: !editing,
  })
  const scope = useScopeName(widget)
  if (!view) return null
  const Icon = view.icon
  // The controls name the widget by its plain title; the header adds the
  // project when the widget shows only one ("Calendar – Spot Sommer").
  const calendarTitle = widget.type === 'calendar' ? CALENDAR_TITLES[String(widget.settings.calendar)] : undefined
  const title = t(calendarTitle ?? view.title)
  const heading = scope ? t('dashboard.widgetForProject', { widget: title, project: scope }) : title

  return (
    <section
      ref={setNodeRef}
      aria-label={heading}
      style={{ transform: CSS.Transform.toString(transform), transition }}
      className={cn(
        'rounded-lg border bg-bg-secondary p-4 min-w-0',
        SPAN[widget.size],
        editing ? 'border-dashed border-border-focus' : 'border-border',
        isDragging && 'z-10 opacity-80 shadow-lg',
      )}
    >
      <header
        // While customizing the whole header is the drag handle, not only the
        // grip: a bigger target, and the same keyboard way (focus, Space,
        // arrow keys). The controls are below it, never inside it.
        ref={editing ? setActivatorNodeRef : undefined}
        {...(editing ? { ...attributes, ...listeners } : {})}
        aria-label={editing ? t('dashboard.drag', { widget: title }) : undefined}
        title={editing ? t('dashboard.dragHint') : undefined}
        className={cn('flex items-center gap-2 mb-3', editing && 'cursor-grab touch-none rounded-md -m-1 mb-2 p-1 hover:bg-bg-hover active:cursor-grabbing')}
      >
        {editing && <GripVertical className="h-4 w-4 shrink-0 text-text-tertiary" aria-hidden />}
        <Icon className="h-4 w-4 text-text-tertiary" aria-hidden />
        <h2 className="text-sm font-semibold text-text-primary truncate">{heading}</h2>
      </header>

      {editing && (
        <div className="mb-3 flex flex-wrap items-center gap-2 rounded-md bg-bg-tertiary p-2">
          <button
            type="button"
            className={iconButton}
            disabled={isFirst}
            onClick={() => onMove(-1)}
            aria-label={t('dashboard.moveEarlier', { widget: title })}
            title={isFirst ? t('dashboard.alreadyFirst') : t('dashboard.moveEarlierShort')}
          >
            <ArrowLeft className="h-4 w-4" />
          </button>
          <button
            type="button"
            className={iconButton}
            disabled={isLast}
            onClick={() => onMove(1)}
            aria-label={t('dashboard.moveLater', { widget: title })}
            title={isLast ? t('dashboard.alreadyLast') : t('dashboard.moveLaterShort')}
          >
            <ArrowRight className="h-4 w-4" />
          </button>
          <label className="flex items-center gap-1 text-xs text-text-secondary">
            {t('dashboard.size')}
            <select
              className={control}
              value={widget.size}
              onChange={(e) => onResize(e.target.value as DashboardSize)}
              aria-label={t('dashboard.sizeOf', { widget: title })}
            >
              {SIZES.map((size) => (
                <option key={size} value={size}>
                  {t(SIZE_LABEL[size])}
                </option>
              ))}
            </select>
          </label>
          {catalogue?.settings.map((setting) => {
            // Crew names only matter where crew are drawn.
            if (widget.type === 'calendar' && setting.key === 'names' && !['company', 'people'].includes(String(widget.settings.calendar))) return null
            const label = SETTING_LABELS[setting.key]
            if (setting.kind === 'project') {
              return (
                <ProjectSetting
                  key={setting.key}
                  label={`${label ? t(label) : setting.key}: ${title}`}
                  value={String(widget.settings[setting.key] ?? setting.default)}
                  onChange={(value) => onSetting(setting.key, value)}
                />
              )
            }
            return (
              <label key={setting.key} className="flex items-center gap-1 text-xs text-text-secondary">
                {label ? t(label) : setting.key}
                <select
                  className={control}
                  value={String(widget.settings[setting.key] ?? setting.default)}
                  onChange={(e) => {
                    const choice = setting.choices.find((c) => String(c) === e.target.value)
                    if (choice !== undefined) onSetting(setting.key, choice)
                  }}
                  aria-label={`${label ? t(label) : setting.key}: ${title}`}
                >
                  {setting.choices.map((choice) => (
                    <option key={String(choice)} value={String(choice)}>
                      {CHOICE_LABELS[String(choice)] ? t(CHOICE_LABELS[String(choice)]) : String(choice)}
                    </option>
                  ))}
                </select>
              </label>
            )
          })}
          <button
            type="button"
            className={cn(iconButton, 'ml-auto hover:text-status-error')}
            onClick={onRemove}
            aria-label={t('dashboard.remove', { widget: title })}
            title={t('dashboard.removeShort')}
          >
            <Trash2 className="h-4 w-4" />
          </button>
        </div>
      )}

      <view.Component settings={widget.settings} />
    </section>
  )
}
