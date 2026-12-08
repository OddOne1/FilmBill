'use client'

import * as React from 'react'
import { cn } from '@/lib/utils'

/**
 * The one responsive grid of the document forms (Q2 Part 7): the quote's
 * Details, the quote list's filters and the New quote dialog.
 *
 * One column below 700 px of its own width, two from 700 px, three from
 * 1100 px (`.form-grid` in globals.css, a container query). Every cell may
 * shrink (`min-width: 0`), so a field never runs into its neighbour. A child
 * with `data-span="full"` takes the whole row — the long text boxes.
 */
export function FormGrid({ children, className, ...rest }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className="form-grid-host">
      <div {...rest} className={cn('form-grid', className)} data-form-grid="">
        {children}
      </div>
    </div>
  )
}

/** A cell that spans the whole grid row. */
export function FullRow({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <div data-span="full" className={className}>
      {children}
    </div>
  )
}
