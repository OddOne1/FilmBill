'use client'

import * as React from 'react'
import { Field, fieldClass } from '@/components/design/fields'
import { useT } from '@/components/shared/i18n-provider'
import { cn } from '@/lib/utils'
import { BlurInput } from './quote-inputs'
import type { DocumentApi, TextOption } from './quote-api'

/** The saved texts a draft's boxes can take, in the document's language.
 *  A finalized document asks for none. */
export function useTextOptions(api: Pick<DocumentApi, 'textOptions'>, id: string, language: string, editable: boolean): TextOption[] {
  const [options, setOptions] = React.useState<TextOption[]>([])
  React.useEffect(() => {
    if (!editable) return setOptions([])
    let live = true
    api
      .textOptions(id)
      // Without the list the boxes are still typed by hand.
      .then((r) => live && setOptions(r.options ?? []))
      .catch(() => live && setOptions([]))
    return () => {
      live = false
    }
  }, [api, id, language, editable])
  return options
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
  options,
  editable,
  onSave,
}: {
  kind: TextOption['kind']
  label: string
  hint?: string
  value: string
  options: TextOption[]
  editable: boolean
  onSave: (next: string) => void
}) {
  const t = useT()
  const own = options.filter((o) => o.kind === kind)
  const picked = own.findIndex((o) => o.body.trim() === value.trim())
  // Amounts change with the lines, so the draft keeps them in braces.
  const note = /\{(total_net|total_gross|due_date)\}/.test(value)
    ? [hint, t('quote.amountHint')].filter(Boolean).join(' ')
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
