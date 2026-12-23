'use client'

import * as React from 'react'
import { Field, fieldClass } from '@/components/design/fields'
import { useT } from '@/components/shared/i18n-provider'
import { cn } from '@/lib/utils'
import { BlurInput } from './quote-inputs'
import type { DocumentApi, TextOption } from './quote-api'

export interface TextChoices {
  options: TextOption[]
  /** The placeholders a box of this document can use. */
  variables: string[]
}

const NO_CHOICES: TextChoices = { options: [], variables: [] }

/** The saved texts a draft's boxes can take, in the document's language, and
 *  the placeholders they know. A finalized document asks for none. */
export function useTextOptions(api: Pick<DocumentApi, 'textOptions'>, id: string, language: string, editable: boolean): TextChoices {
  const [choices, setChoices] = React.useState<TextChoices>(NO_CHOICES)
  React.useEffect(() => {
    if (!editable) return setChoices(NO_CHOICES)
    let live = true
    api
      .textOptions(id)
      // Without the list the boxes are still typed by hand.
      .then((r) => live && setChoices({ options: r.options ?? [], variables: r.variables ?? [] }))
      .catch(() => live && setChoices(NO_CHOICES))
    return () => {
      live = false
    }
  }, [api, id, language, editable])
  return choices
}

/** The placeholders, to add at the cursor of the text box in use. */
export function PlaceholderList({ variables }: { variables: string[] }) {
  const t = useT()
  if (variables.length === 0) return null
  const add = (word: string) => {
    const box = document.activeElement
    if (!(box instanceof HTMLTextAreaElement)) return
    box.setRangeText(word, box.selectionStart, box.selectionEnd, 'end')
    box.dispatchEvent(new Event('input', { bubbles: true }))
  }
  return (
    <details className="text-xs text-text-tertiary">
      <summary className="cursor-pointer">{t('quote.placeholders')}</summary>
      <p className="mt-1">{t('quote.placeholdersHow')}</p>
      <div className="mt-1 flex flex-wrap gap-1.5">
        {variables.map((v) => (
          <button
            key={v}
            type="button"
            aria-label={t('dtx.insertAria', { variable: `{${v}}` })}
            // Keep the cursor in the box when the chip is pressed.
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => add(`{${v}}`)}
            className="rounded border border-border bg-bg-secondary px-1.5 py-0.5 font-mono text-text-primary hover:border-accent hover:text-accent"
          >
            {`{${v}}`}
          </button>
        ))}
      </div>
    </details>
  )
}

/**
 * One text box of a document (DD2): free text, with the company's saved texts
 * for this box in a list above it when there is more than one to pick from.
 */
export function TextBoxField({
  kind,
  label,
  hint,
  value,
  choices,
  editable,
  onSave,
}: {
  kind: TextOption['kind']
  label: string
  hint?: string
  value: string
  choices: TextChoices
  editable: boolean
  onSave: (next: string) => void
}) {
  const t = useT()
  const own = choices.options.filter((o) => o.kind === kind)
  const picked = own.findIndex((o) => o.body.trim() === value.trim())
  // What is still in braces on a draft is filled in when it is printed.
  const note = choices.variables.some((v) => value.includes(`{${v}}`))
    ? [hint, t('quote.bracesHint')].filter(Boolean).join(' ')
    : hint
  return (
    <div className="space-y-1">
      {editable && own.length > 1 && (
        <label className="flex items-center justify-end gap-2 text-xs text-text-tertiary">
          {t('quote.savedText')}
          <select
            aria-label={t('quote.savedTextFor', { box: label })}
            className={cn(fieldClass, 'w-auto max-w-[18rem]')}
            value={picked}
            onChange={(e) => onSave(own[Number(e.target.value)].body)}
          >
            {picked < 0 && <option value={-1}>{t('quote.savedTextCustom')}</option>}
            {own.map((o, i) => (
              <option key={o.id ?? 'builtin'} value={i}>
                {o.name ?? t('dtx.builtin')}
                {o.is_main ? ` (${t('dtx.main')})` : ''}
              </option>
            ))}
          </select>
        </label>
      )}
      <Field label={label} hint={note}>
        {/* Keyed by the value: the box takes a picked or re-translated text. */}
        <BlurInput key={value} label={label} multiline value={value} disabled={!editable} onSave={onSave} />
      </Field>
    </div>
  )
}
