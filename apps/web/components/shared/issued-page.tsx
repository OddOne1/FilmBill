'use client'

import * as React from 'react'
import { api, ApiError } from '@/lib/api'
import { AutoGrowTextarea } from '@/components/ui/auto-grow-textarea'
import type { TextOption } from '@/components/quotes/quote-api'

/** What the pages that are numbered once and never change share (DD6): the two text boxes and the cancel form. */

export const pageField = 'rounded border border-border bg-transparent px-2 py-1 text-xs'
export const pageButton = 'rounded border border-border px-2 py-1 text-xs disabled:opacity-50'

export const PAGE_TEXT_KINDS = ['intro', 'closing'] as const
export type PageTextKind = (typeof PAGE_TEXT_KINDS)[number]
/** Null follows the company's preset text. */
export type PageTexts = Record<PageTextKind, string | null>

export function PageTextBoxes({
  kinds = PAGE_TEXT_KINDS,
  options,
  own,
  onChange,
  words,
}: {
  kinds?: readonly PageTextKind[]
  options: TextOption[]
  own: PageTexts
  onChange: (kind: PageTextKind, value: string | null) => void
  words: { label: (kind: PageTextKind) => string; saved: (label: string) => string; ownText: string; standard: string; reset: string }
}) {
  return (
    <>
      {kinds.map((kind) => {
        const choices = options.filter((o) => o.kind === kind)
        const main = choices.find((o) => o.is_main)?.body ?? ''
        const value = own[kind] ?? main
        const label = words.label(kind)
        return (
          <div key={kind} className="space-y-1">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="font-medium">{label}</span>
              {choices.length > 1 && (
                <select
                  aria-label={words.saved(label)}
                  className={pageField}
                  value={choices.findIndex((o) => o.body === value)}
                  onChange={(event) => {
                    const picked = choices[Number(event.target.value)]
                    if (picked) onChange(kind, picked.is_main ? null : picked.body)
                  }}
                >
                  {choices.every((o) => o.body !== value) && <option value={-1}>{words.ownText}</option>}
                  {choices.map((o, index) => (
                    <option key={o.id ?? 'built-in'} value={index}>
                      {o.name ?? words.standard}
                    </option>
                  ))}
                </select>
              )}
              {own[kind] !== null && (
                <button type="button" className="text-accent hover:underline" onClick={() => onChange(kind, null)}>
                  {words.reset}
                </button>
              )}
            </div>
            <AutoGrowTextarea
              aria-label={label}
              value={value}
              onChange={(event) => onChange(kind, event.target.value === main ? null : event.target.value)}
              className="min-h-[3rem] w-full resize-y rounded border border-border bg-transparent px-2 py-1 text-xs"
            />
          </div>
        )
      })}
    </>
  )
}

export function CancelForm({
  path,
  testId,
  words,
  onClose,
  onDone,
}: {
  path: string
  testId: string
  words: { why: string; confirm: string; back: string; needsReason: string; failed: string }
  onClose: () => void
  onDone: () => Promise<void>
}) {
  const [reason, setReason] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const missing = !reason.trim()
  return (
    <form
      data-testid={testId}
      className="flex flex-wrap items-center gap-2 rounded border border-border bg-bg-secondary p-2"
      onSubmit={async (event) => {
        event.preventDefault()
        if (missing) return
        setBusy(true)
        setError(null)
        try {
          await api.post(path, { reason: reason.trim() })
          await onDone()
        } catch (err) {
          setError(err instanceof ApiError ? err.detail : words.failed)
        } finally {
          setBusy(false)
        }
      }}
    >
      <input aria-label={words.why} placeholder={words.why} value={reason} onChange={(e) => setReason(e.target.value)} className={`${pageField} flex-1`} />
      <button type="submit" disabled={busy || missing} className={pageButton}>
        {words.confirm}
      </button>
      <button type="button" onClick={onClose} className="rounded px-2 py-1 text-xs text-text-secondary">
        {words.back}
      </button>
      {missing && <span className="text-text-secondary">{words.needsReason}</span>}
      {error && (
        <p role="alert" className="w-full text-status-error">
          {error}
        </p>
      )}
    </form>
  )
}
