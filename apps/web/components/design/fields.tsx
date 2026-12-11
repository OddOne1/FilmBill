'use client'

import * as React from 'react'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import { paletteLabel } from './words'

export const HEX = /^#[0-9a-fA-F]{6}$/

export const fieldClass =
  'h-8 w-full rounded border border-border bg-bg-primary px-2 text-sm text-text-primary disabled:opacity-60'

export function Field({
  label,
  children,
  hint,
  className,
  group = false,
}: {
  label: string
  children: React.ReactNode
  hint?: string
  className?: string
  /** For a field made of several controls that name themselves (a colour:
   *  picker and hex text) — a <label> around both would name both alike. */
  group?: boolean
}) {
  const Tag = group ? 'div' : 'label'
  return (
    <Tag className={cn('flex flex-col gap-1 text-xs text-text-secondary', className)} role={group ? 'group' : undefined}>
      <span className="font-medium">{label}</span>
      {children}
      {hint && <span className="text-[11px] text-text-tertiary">{hint}</span>}
    </Tag>
  )
}

/** A hex colour: a picker and the text, kept in step. */
export function HexInput({
  value,
  onChange,
  label,
  disabled,
}: {
  value: string
  onChange: (hex: string) => void
  label: string
  disabled?: boolean
}) {
  const t = useT()
  const [text, setText] = React.useState(value)
  React.useEffect(() => setText(value), [value])
  return (
    <div className="flex items-center gap-1.5">
      <input
        type="color"
        aria-label={t('dz.f.picker', { label })}
        value={HEX.test(value) ? value : '#000000'}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value.toUpperCase())}
        className="h-8 w-9 shrink-0 cursor-pointer rounded border border-border bg-bg-primary p-0.5 disabled:cursor-default"
      />
      <input
        aria-label={label}
        value={text}
        disabled={disabled}
        maxLength={7}
        onChange={(e) => {
          const next = e.target.value.trim()
          setText(next)
          if (HEX.test(next)) onChange(next.toUpperCase())
        }}
        onBlur={() => setText(value)}
        className={cn(fieldClass, 'w-24 font-mono')}
      />
    </div>
  )
}

/**
 * A colour that is a palette token OR a hex — what text styles and the four
 * block overrides take. `allowNone` adds "Theme default" (null).
 */
export function ColourChoice({
  value,
  onChange,
  tokens,
  label,
  allowNone = false,
  disabled,
}: {
  value: string | null
  onChange: (value: string | null) => void
  tokens: { name: string; label: string }[]
  label: string
  allowNone?: boolean
  disabled?: boolean
}) {
  const t = useT()
  const isToken = value !== null && tokens.some((token) => token.name === value)
  const mode = value === null ? 'none' : isToken ? value : 'custom'
  return (
    <div className="flex items-center gap-1.5">
      <select
        aria-label={label}
        value={mode}
        disabled={disabled}
        onChange={(e) => {
          const next = e.target.value
          if (next === 'none') onChange(null)
          else if (next === 'custom') onChange(HEX.test(value ?? '') ? value : '#000000')
          else onChange(next)
        }}
        className={cn(fieldClass, 'w-auto min-w-[8rem]')}
      >
        {allowNone && <option value="none">{t('dz.f.themeDefault')}</option>}
        {tokens.map((token) => (
          <option key={token.name} value={token.name}>
            {paletteLabel(token.name, token.label, t)}
          </option>
        ))}
        <option value="custom">{t('dz.f.custom')}</option>
      </select>
      {mode === 'custom' && (
        <HexInput value={value ?? '#000000'} onChange={onChange} label={t('dz.f.hex', { label })} disabled={disabled} />
      )}
    </div>
  )
}

export function NumberInput({
  value,
  onChange,
  label,
  min,
  max,
  step = 1,
  disabled,
  className,
}: {
  value: number | null | undefined
  onChange: (value: number) => void
  label: string
  min?: number
  max?: number
  step?: number
  disabled?: boolean
  className?: string
}) {
  const [text, setText] = React.useState(value === null || value === undefined ? '' : String(value))
  React.useEffect(() => setText(value === null || value === undefined ? '' : String(value)), [value])
  return (
    <input
      type="number"
      aria-label={label}
      value={text}
      min={min}
      max={max}
      step={step}
      disabled={disabled}
      onChange={(e) => {
        setText(e.target.value)
        const number = Number(e.target.value.replace(',', '.'))
        if (e.target.value !== '' && Number.isFinite(number)) onChange(number)
      }}
      className={cn(fieldClass, 'w-20', className)}
    />
  )
}
