'use client'

import * as React from 'react'
import type { Project } from '@/types'
import type { StopWords } from '@/lib/stops'
import { CARDS, TOP_CARDS } from './overview-cards'

/**
 * Project → Overview: a summary, not a form. The project's name, client,
 * dates and the rest are edited in Settings (Mathias, 2026-12-18).
 *
 * Layout: full-width cards from `TOP_CARDS` first, then a grid of `CARDS`
 * (one column on a phone, two from `md`), then the stops panel. See
 * overview-cards.tsx for how a feature adds its own card.
 */
export function ProjectOverview({
  project,
  stopsPanel,
}: {
  project: Project
  words: StopWords
  stopsPanel: React.ReactNode
}) {
  return (
    <div className="mt-5 space-y-4" data-testid="project-overview">
      {TOP_CARDS.map((Card, index) => (
        <Card key={index} project={project} />
      ))}
      <div className="grid gap-4 md:grid-cols-2">
        {CARDS.map((Card, index) => (
          <Card key={index} project={project} />
        ))}
      </div>
      {stopsPanel}
    </div>
  )
}
