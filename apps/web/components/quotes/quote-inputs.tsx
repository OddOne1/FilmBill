'use client'

import * as React from 'react'
import { fieldClass } from '@/components/design/fields'
import { AutoGrowTextarea } from '@/components/ui/auto-grow-textarea'
import { cn } from '@/lib/utils'

/** "1.234,56" or "1234,56" (German) → "1234.56"; text handling, no arithmetic. */
export function toApiDecimal(typed: string): string {
  const text = typed.trim().replace(/\s/g, '')
  if (text.includes(',')) return text.replace(/\./g, '').replace(',', '.')
  return text
}

/** "3.0000" → "3" for an input; no number is made. */
export function trimZeros(value: string | null | undefined): string {
  if (!value) return ''
  if (!value.includes('.')) return value
  return value.replace(/0+$/, '').replace(/\.$/, '')
}

/**
 * A text box that saves on blur when its value changed. Multi-line boxes grow
 * with their text (Q2 Part 7): no inner scrolling, no cut-off last line.
 * `wrap` is a one-line value that wraps instead of being cut off (a line's
 * name in a narrow column): it grows with its text, and Enter saves rather
 * than starting a new line.
 */
export function BlurInput({
  value,
  onSave,
  label,
  disabled,
  className,
  type = 'text',
  multiline = false,
  inputMode,
  plain = false,
  title,
  wrap = false,
}: {
  value: string
  onSave: (next: string) => void
  label: string
  disabled?: boolean
  className?: string
  type?: string
  multiline?: boolean
  inputMode?: React.HTMLAttributes<HTMLInputElement>['inputMode']
  /** A decimal field that holds no money (days, a percentage): it stays
   *  readable while amounts are hidden. */
  plain?: boolean
  title?: string
  wrap?: boolean
}) {
  const props = {
    'aria-label': label,
    defaultValue: value,
    disabled,
    title,
    onBlur: (e: React.FocusEvent<HTMLInputElement | HTMLTextAreaElement>) => {
      if (e.target.value !== value) onSave(e.target.value)
    },
  }
  if (wrap) {
    return (
      <AutoGrowTextarea
        key={value}
        {...props}
        rows={1}
        onKeyDown={(e) => {
          if (e.key === 'Enter') {
            e.preventDefault()
            e.currentTarget.blur()
          }
        }}
        className={cn(fieldClass, 'h-auto min-h-8 py-1 leading-5', className)}
      />
    )
  }
  return multiline ? (
    <AutoGrowTextarea key={value} {...props} className={cn(fieldClass, 'h-auto min-h-[5rem] py-1', className)} />
  ) : (
    <input key={value} type={type} inputMode={inputMode} data-plain={plain || undefined} {...props} className={cn(fieldClass, className)} />
  )
}
