'use client'

import * as React from 'react'
import { ChevronDown, ChevronRight } from 'lucide-react'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type { PlannerLayer, PlannerProject } from '@/types'
import { projectColour } from './planner-entries'
import type { PlannerChoice } from './planner-prefs'

export const LAYER_LABEL: Record<PlannerLayer, MessageKey> = {
  days: 'pn.layerDays',
  crew: 'pn.layerCrew',
  gear: 'pn.layerGear',
  due: 'pn.layerDue',
  tasks: 'pn.layerTasks',
  entries: 'pn.layerEntries',
}

/**
 * What is switched on: the layers this person may see, and every project.
 * On a phone it is folded away behind one button that says how much is off.
 */
export function PlannerSwitches({
  projects,
  layers,
  choice,
  onChange,
}: {
  projects: PlannerProject[]
  layers: PlannerLayer[]
  choice: PlannerChoice
  onChange: (next: PlannerChoice) => void
}) {
  const t = useT()
  const [open, setOpen] = React.useState(false)
  const [search, setSearch] = React.useState('')
  const hidden = new Set(choice.hidden)
  const off = new Set(choice.off)
  const offCount = projects.filter((p) => hidden.has(p.id)).length
  const needle = search.trim().toLocaleLowerCase()
  const shown = needle
    ? projects.filter((p) => `${p.name} ${p.project_number}`.toLocaleLowerCase().includes(needle))
    : projects

  const toggleProject = (id: string) =>
    onChange({ ...choice, hidden: hidden.has(id) ? choice.hidden.filter((h) => h !== id) : [...choice.hidden, id] })
  const toggleLayer = (layer: PlannerLayer) =>
    onChange({ ...choice, off: off.has(layer) ? choice.off.filter((l) => l !== layer) : [...choice.off, layer] })

  return (
    <div className="md:w-56 md:shrink-0">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="flex min-h-10 w-full items-center gap-1 rounded border border-border px-3 text-sm text-text-primary md:hidden"
      >
        {open ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
        {t('pn.switches')}
        {offCount > 0 && <span className="ml-auto text-xs text-text-tertiary">{t('pn.offCount', { count: offCount })}</span>}
      </button>

      <div className={cn('mt-2 space-y-4 md:mt-0 md:block', open ? 'block' : 'hidden')}>
        <fieldset className="min-w-0">
          <legend className="mb-1 text-xs font-medium uppercase tracking-wide text-text-tertiary">{t('pn.show')}</legend>
          {layers.map((layer) => (
            <label key={layer} className="flex min-h-8 cursor-pointer items-center gap-2 text-sm text-text-primary max-md:min-h-10">
              <input type="checkbox" checked={!off.has(layer)} onChange={() => toggleLayer(layer)} />
              {t(LAYER_LABEL[layer])}
            </label>
          ))}
        </fieldset>

        <fieldset className="min-w-0">
          <legend className="mb-1 text-xs font-medium uppercase tracking-wide text-text-tertiary">{t('pn.projects')}</legend>
          {projects.length === 0 ? (
            <p className="text-sm text-text-tertiary">{t('pn.noProjects')}</p>
          ) : (
            <>
              <div className="mb-1 flex gap-3 text-xs">
                <button type="button" className="text-accent hover:underline" onClick={() => onChange({ ...choice, hidden: [] })}>
                  {t('pn.all')}
                </button>
                <button
                  type="button"
                  className="text-accent hover:underline"
                  onClick={() => onChange({ ...choice, hidden: projects.map((p) => p.id) })}
                >
                  {t('pn.none')}
                </button>
              </div>
              {projects.length > 8 && (
                <input
                  type="search"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder={t('pn.search')}
                  aria-label={t('pn.search')}
                  className="mb-1 h-8 w-full rounded border border-border bg-bg-primary px-2 text-sm text-text-primary"
                />
              )}
              <ul className="max-h-[50vh] overflow-y-auto">
                {shown.map((project) => (
                  <li key={project.id} className="group flex items-center gap-1">
                    <label className="flex min-h-8 min-w-0 flex-1 cursor-pointer items-center gap-2 text-sm text-text-primary max-md:min-h-10">
                      <input type="checkbox" checked={!hidden.has(project.id)} onChange={() => toggleProject(project.id)} />
                      <span
                        aria-hidden
                        className="h-2.5 w-2.5 shrink-0 rounded-sm"
                        style={{ backgroundColor: projectColour(project.id) }}
                      />
                      <span className="truncate" title={`${project.project_number} · ${project.name}`}>
                        {project.name}
                      </span>
                    </label>
                    <button
                      type="button"
                      onClick={() => onChange({ ...choice, hidden: projects.filter((p) => p.id !== project.id).map((p) => p.id) })}
                      aria-label={t('pn.onlyThis', { name: project.name })}
                      className="rounded px-1 text-xs text-text-tertiary hover:text-accent md:opacity-0 md:focus:opacity-100 md:group-hover:opacity-100"
                    >
                      {t('pn.only')}
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </fieldset>
      </div>
    </div>
  )
}
