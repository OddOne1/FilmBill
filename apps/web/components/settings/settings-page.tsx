import * as React from 'react'
import { cn } from '@/lib/utils'

/**
 * The frame of every settings page, Admin included: one padding, one headline,
 * one intro line, and tabs and content in the same place on all of them.
 *
 * The design rule, so a new page does not have to guess it:
 * - page headline `text-lg font-semibold`, no icon; one intro paragraph under it
 * - tabs with `SETTINGS_TAB_BAR` and `settingsTab`
 * - section headings `SETTINGS_SECTION_TITLE`, headings inside a section
 *   `text-sm font-medium`
 * - `form` keeps a short form at a readable width; `wide` is for tables,
 *   logs and screens with two columns
 */
export function SettingsPage({
  title,
  intro,
  aside,
  tabs,
  width = 'form',
  children,
}: {
  title: React.ReactNode
  intro?: React.ReactNode
  /** Sits right of the headline: a spinner, a "Saved". */
  aside?: React.ReactNode
  tabs?: React.ReactNode
  width?: 'form' | 'wide'
  children?: React.ReactNode
}) {
  return (
    <div data-testid="settings-page" className={cn('p-4 md:p-8', width === 'form' && 'max-w-3xl')}>
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <h1 className="text-lg font-semibold text-text-primary">{title}</h1>
          {intro && <p className="mt-1 text-sm text-text-secondary">{intro}</p>}
        </div>
        {aside}
      </div>
      {tabs}
      <div className="mt-6">{children}</div>
    </div>
  )
}

/** The width of a `form` page's content, for a short form inside a wide page
 *  (Admin's tabs beside its user table): the frame's 48rem less its padding. */
export const SETTINGS_FORM_WIDTH = 'max-w-[44rem]'

export const SETTINGS_SECTION_TITLE = 'text-sm font-semibold text-text-primary'

export const SETTINGS_TAB_BAR = 'mt-5 flex gap-1 border-b border-border'

export function settingsTab(active: boolean): string {
  return cn(
    'border-b-2 px-3 py-2 text-sm',
    active
      ? 'border-accent font-medium text-text-primary'
      : 'border-transparent text-text-secondary hover:text-text-primary',
  )
}
