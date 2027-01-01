'use client'

import * as React from 'react'
import { cn } from '@/lib/utils'
import { parseTime } from '@/components/time/hours'
import { useT } from '@/components/shared/i18n-provider'

/**
 * The app's time field. With a mouse or trackpad it is a plain text box that
 * reads "HH:MM": the colon writes itself after the hour and typing carries on
 * into the minutes, in every browser. The browser's own time field did not
 * (Safari), and drew a grey time into an empty field that read as a value.
 *
 * On a touch screen it stays the browser's time field, for its wheel.
 *
 * Nothing is saved on a pause: `onCommit` runs when the field is left (or on
 * Enter), so a save can never redraw the field under someone still typing.
 */

/** What the box shows after more has been typed at its end: "9" → "09:",
 *  "14" → "14:", "0930" → "09:30". */
export function formatTyped(text: string): string {
  const cleaned = text.replace(/[.,]/g, ':').replace(/[^\d:]/g, '')
  const colon = cleaned.indexOf(':')
  if (colon > 0 && colon <= 2) {
    const minutes = cleaned.slice(colon + 1).replace(/:/g, '').slice(0, 2)
    return `${cleaned.slice(0, colon).padStart(2, '0')}:${minutes}`
  }
  const digits = cleaned.replace(/:/g, '')
  if (!digits) return ''
  // No hour starts with 3–9, and none is above 23: the first digit is the hour.
  if (digits[0] > '2') return `0${digits[0]}:${digits.slice(1, 3)}`
  if (digits.length === 1) return digits
  if (Number(digits.slice(0, 2)) > 23) return `0${digits[0]}:${digits.slice(1, 3)}`
  return `${digits.slice(0, 2)}:${digits.slice(2, 4)}`
}

/** A finished entry as "HH:MM", "" for an empty box, null when it is no time.
 *  An hour on its own ("14") means the full hour. */
export function readTime(text: string): string | null {
  const raw = text.trim()
  if (!raw) return ''
  const hourOnly = /^(\d{1,2}):?$/.exec(raw)
  const parsed = parseTime(hourOnly ? `${hourOnly[1]}:00` : raw)
  return parsed ? parsed.slice(0, 5) : null
}

function useTouchPointer(): boolean {
  const [touch, setTouch] = React.useState(false)
  React.useEffect(() => {
    setTouch(window.matchMedia?.('(pointer: coarse)').matches ?? false)
  }, [])
  return touch
}

export interface TimeInputProps
  extends Omit<React.InputHTMLAttributes<HTMLInputElement>, 'value' | 'onChange' | 'type'> {
  /** "HH:MM", or "" for no time. */
  value: string
  /** Every keystroke, for a form's own state: the complete time, else "". */
  onChange?: (value: string) => void
  /** The finished entry, on leaving the field, only when it differs. */
  onCommit?: (value: string) => void
}

export function TimeInput({
  value,
  onChange,
  onCommit,
  className,
  onBlur,
  onKeyDown,
  placeholder = '--:--',
  ...props
}: TimeInputProps) {
  const t = useT()
  const touch = useTouchPointer()
  const errorId = React.useId()
  const [draft, setDraft] = React.useState<string | null>(null)
  const [invalid, setInvalid] = React.useState(false)
  const emitted = React.useRef<string | null>(null)
  const focusingByMouse = React.useRef(false)

  // A value from outside (a save, a Reset, a cleared form) redraws the box;
  // our own `onChange` coming back does not.
  React.useEffect(() => {
    if (value === emitted.current) return
    emitted.current = null
    setDraft(null)
    setInvalid(false)
  }, [value])

  const emit = (next: string) => {
    if (!onChange) return
    emitted.current = next
    onChange(next)
  }

  /** Reads what is in the box as a finished entry. */
  const finish = (input: HTMLInputElement): string | null => {
    const next = readTime(input.value)
    setInvalid(next === null)
    input.setCustomValidity(next === null ? t('ui.time.invalid') : '')
    if (next === null) return null
    setDraft(next)
    emit(next)
    return next
  }

  if (touch) {
    return (
      <input
        {...props}
        type="time"
        key={onChange ? 'form' : value}
        {...(onChange ? { value } : { defaultValue: value })}
        onChange={(event) => onChange?.(event.target.value)}
        onBlur={(event) => {
          if (event.target.value !== value) onCommit?.(event.target.value)
          onBlur?.(event)
        }}
        onKeyDown={(event) => {
          if (event.key === 'Enter') event.currentTarget.blur()
          onKeyDown?.(event)
        }}
        className={className}
      />
    )
  }

  return (
    <>
      <input
        {...props}
        type="text"
        inputMode="numeric"
        autoComplete="off"
        maxLength={5}
        placeholder={placeholder}
        value={draft ?? value}
        aria-invalid={invalid || undefined}
        aria-describedby={invalid ? errorId : undefined}
        onChange={(event) => {
          const input = event.target
          const kind = (event.nativeEvent as InputEvent).inputType ?? ''
          const atEnd = input.selectionStart === null || input.selectionStart === input.value.length
          const next = !kind.startsWith('delete') && atEnd ? formatTyped(input.value) : input.value
          setDraft(next)
          setInvalid(false)
          const complete = parseTime(next)?.slice(0, 5) ?? ''
          input.setCustomValidity(next && !complete ? t('ui.time.invalid') : '')
          emit(complete)
        }}
        // Entering the field selects it, so typing replaces the time.
        onFocus={(event) => {
          event.target.select()
          props.onFocus?.(event)
        }}
        onMouseDown={(event) => {
          focusingByMouse.current = document.activeElement !== event.currentTarget
        }}
        onMouseUp={(event) => {
          // Safari would drop the selection again on the same click.
          if (focusingByMouse.current) event.preventDefault()
          focusingByMouse.current = false
        }}
        onBlur={(event) => {
          if (draft !== null) {
            const next = finish(event.target)
            if (next !== null && next !== value) onCommit?.(next)
          }
          onBlur?.(event)
        }}
        onKeyDown={(event) => {
          if (event.key === 'Enter') {
            // In a form the press also submits it, so read the box first.
            if (event.currentTarget.form) finish(event.currentTarget)
            else event.currentTarget.blur()
          }
          onKeyDown?.(event)
        }}
        className={cn('tabular-nums', className, invalid && 'border-status-error')}
      />
      {invalid && (
        <span id={errorId} role="alert" className="block text-2xs text-status-error">
          {t('ui.time.invalid')}
        </span>
      )}
    </>
  )
}
