'use client'

import * as React from 'react'
import { Button } from '@/components/ui/button'
import { CompanySection } from '@/components/settings/company-section'
import { errorText } from '@/components/design/design-api'
import { fieldClass } from '@/components/design/fields'
import { cn } from '@/lib/utils'
import { useCompanyStore } from '@/stores/company-store'
import { quoteApi, type DocumentText, type Language, type TextKind } from '@/components/quotes/quote-api'

/**
 * Settings → Company → Document texts (Q1, Q3): the intro and closing text a
 * new quote starts with, and the subject and text of the email it goes out
 * with, per language, with the variables filled in.
 *
 * A quote copies its intro and closing text when it is made; changing a
 * template here changes the next quote, never one already made. The email
 * wording is read when the composer opens. An empty box goes back to the
 * built-in text.
 */
const KIND_LABELS: Record<TextKind, string> = {
  intro: 'Intro text',
  closing: 'Closing text',
  email_subject: 'Email subject',
  email_body: 'Email text',
}
export default function DocumentTextsPage() {
  const activeCompanyId = useCompanyStore((s) => s.activeCompanyId)
  const [texts, setTexts] = React.useState<DocumentText[] | null>(null)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    let live = true
    quoteApi
      .texts()
      .then((r) => {
        if (!live) return
        setTexts(r.texts)
      })
      .catch((e) => live && setError(errorText(e, 'The texts could not be loaded. Reload the page.')))
    return () => {
      live = false
    }
  }, [activeCompanyId])

  return (
    <CompanySection title="Document texts" description="The intro and closing text of a new quote, and the email it goes out with —" permission="quotes.edit">
      <p className="text-sm text-text-secondary">
        Words in braces are filled in for each quote; the variables are listed under each text. A quote keeps the intro and closing text it was
        made with; a change here applies to the next quote. The email wording is used the next time the email is written.
      </p>
      {error && (
        <p role="alert" className="mt-3 text-sm text-status-error">
          {error}
        </p>
      )}
      <div className="mt-4 space-y-6">
        {(texts ?? []).map((t) => (
          <TextEditor
            key={`${t.language}-${t.kind}`}
            text={t}
            onSaved={(next) => setTexts((all) => (all ?? []).map((x) => (x.language === next.language && x.kind === next.kind ? next : x)))}
          />
        ))}
      </div>
    </CompanySection>
  )
}

function TextEditor({ text, onSaved }: { text: DocumentText; onSaved: (next: DocumentText) => void }) {
  const [body, setBody] = React.useState(text.body)
  const [preview, setPreview] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [saved, setSaved] = React.useState(false)
  const language = text.language as Language
  const label = `${KIND_LABELS[text.kind as TextKind]}, ${language === 'de' ? 'German' : 'English'}`
  const single = text.kind === 'email_subject'

  React.useEffect(() => {
    let live = true
    const timer = setTimeout(() => {
      quoteApi
        .previewText(language, body, text.kind as TextKind)
        .then((r) => live && setPreview(r.text))
        .catch(() => live && setPreview(null))
    }, 300)
    return () => {
      live = false
      clearTimeout(timer)
    }
  }, [language, body, text.kind])

  const unchanged = body === text.body
  return (
    <section aria-label={label} className="space-y-1.5">
      <div className="flex items-center gap-2">
        <h2 className="text-sm font-medium text-text-primary">{label}</h2>
        {text.is_default && <span className="text-xs text-text-tertiary">Built-in text</span>}
      </div>
      <textarea aria-label={label} className={cn(fieldClass, single ? 'h-9 py-1' : text.kind === 'email_body' ? 'h-44 py-1' : 'h-28 py-1')} value={body} onChange={(e) => { setBody(e.target.value); setSaved(false) }} />
      <p className="text-xs text-text-tertiary">
        Variables:{' '}
        {text.variables.map((v, i) => (
          <React.Fragment key={v}>
            {i > 0 && ', '}
            <code className="rounded bg-bg-secondary px-1">{`{${v}}`}</code>
          </React.Fragment>
        ))}
      </p>
      {preview !== null && (
        <div className="whitespace-pre-wrap rounded border border-border bg-bg-secondary px-2 py-1.5 text-xs text-text-secondary" data-testid="text-preview">
          {preview}
        </div>
      )}
      <div className="flex items-center gap-2">
        <Button
          size="sm"
          disabled={busy || unchanged}
          onClick={() =>
            void (async () => {
              setBusy(true)
              setError(null)
              try {
                const next = await quoteApi.setText(language, text.kind as TextKind, body)
                setBody(next.body)
                onSaved(next)
                setSaved(true)
              } catch (e) {
                setError(errorText(e, 'The text was not saved. Try again.'))
              } finally {
                setBusy(false)
              }
            })()
          }
        >
          Save
        </Button>
        {unchanged && !saved && <span className="text-xs text-text-tertiary">Nothing changed yet.</span>}
        {saved && <span className="text-xs text-status-success">Saved. {single || text.kind === 'email_body' ? 'The next email uses it.' : 'New quotes use it.'}</span>}
        {!text.is_default && (
          <button
            type="button"
            className="text-xs text-accent hover:underline"
            onClick={() => setBody('')}
          >
            Go back to the built-in text
          </button>
        )}
        {body.trim() === '' && <span className="text-xs text-text-tertiary">Empty: saving goes back to the built-in text.</span>}
      </div>
      {error && (
        <p role="alert" className="text-xs text-status-error">
          {error}
        </p>
      )}
    </section>
  )
}
