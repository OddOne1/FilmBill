'use client'

import * as React from 'react'
import { errorText } from '@/components/design/design-api'
import { fieldClass } from '@/components/design/fields'
import { useT } from '@/components/shared/i18n-provider'
import { PageTextBoxes, pageButton, type PageTexts } from '@/components/shared/issued-page'
import { saveBlob } from '@/lib/save-file'
import { cn } from '@/lib/utils'
import type { MessageKey } from '@/lib/i18n/keys'
import type { TextOption } from '@/components/quotes/quote-api'
import { dunningApi } from './invoice-api'

/** The reminder letter that can go with a reminder (DD6c): whether, pay by when, and its two texts. */

export interface LetterChoice {
  attach: boolean
  payBy: string
  texts: PageTexts
}

function isoDay(offset: number): string {
  const day = new Date()
  day.setDate(day.getDate() + offset)
  const two = (n: number) => String(n).padStart(2, '0')
  return `${day.getFullYear()}-${two(day.getMonth() + 1)}-${two(day.getDate())}`
}

/** A week from today, the same the server suggests. */
export const newLetterChoice = (): LetterChoice => ({ attach: true, payBy: isoDay(7), texts: { intro: null, closing: null } })

export const letterBody = (choice: LetterChoice) => ({
  pay_by: choice.payBy,
  intro_text: choice.texts.intro,
  closing_text: choice.texts.closing,
})

/** Whether the day is one the letter can ask for. */
export const letterDateOk = (choice: LetterChoice) => !!choice.payBy && choice.payBy >= isoDay(0)

export function ReminderLetterFields({
  invoiceId,
  level,
  value,
  onChange,
}: {
  invoiceId: string
  level: number
  value: LetterChoice
  onChange: (next: LetterChoice) => void
}) {
  const t = useT()
  const [options, setOptions] = React.useState<TextOption[]>([])
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)

  React.useEffect(() => {
    let live = true
    Promise.resolve(dunningApi.letterDraft(invoiceId, level))
      .then((draft) => live && Array.isArray(draft?.texts) && setOptions(draft.texts as TextOption[]))
      // Without the texts the server prints the preset ones, so this never blocks (17c).
      .catch(() => {})
    return () => {
      live = false
    }
  }, [invoiceId, level])

  const preview = async () => {
    setBusy(true)
    setError(null)
    try {
      saveBlob(await dunningApi.letterPreview(invoiceId, level, letterBody(value)), `reminder-${level}.pdf`)
    } catch (e) {
      setError(errorText(e, t('ov.letter.failed')))
    } finally {
      setBusy(false)
    }
  }

  return (
    <fieldset data-testid="reminder-letter" className="space-y-2 rounded border border-border p-2 text-xs">
      <label className="flex items-center gap-1.5 text-text-primary">
        <input type="checkbox" checked={value.attach} onChange={(e) => onChange({ ...value, attach: e.target.checked })} />
        {t('ov.letter.attach')}
      </label>
      {value.attach && (
        <>
          <label className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{t('ov.letter.payBy')}</span>
            <input type="date" className={cn(fieldClass, 'w-44')} value={value.payBy} onChange={(e) => onChange({ ...value, payBy: e.target.value })} />
          </label>
          {options.length > 0 && (
            <PageTextBoxes
              options={options}
              own={value.texts}
              onChange={(kind, text) => onChange({ ...value, texts: { ...value.texts, [kind]: text } })}
              words={{
                label: (kind) => t(`ov.letter.text.${kind}` as MessageKey),
                saved: (what) => t('ov.letter.savedText', { what }),
                ownText: t('ov.letter.ownText'),
                standard: t('ov.letter.standard'),
                reset: t('ov.letter.reset'),
              }}
            />
          )}
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" data-testid="letter-preview" disabled={busy || !letterDateOk(value)} onClick={() => void preview()} className={pageButton}>
              {t('ov.letter.preview')}
            </button>
            <span className="text-text-tertiary">{letterDateOk(value) ? t('ov.letter.previewHint') : t('ov.letter.needsDate')}</span>
          </div>
          {error && (
            <p role="alert" className="text-status-error">
              {error}
            </p>
          )}
        </>
      )}
    </fieldset>
  )
}
