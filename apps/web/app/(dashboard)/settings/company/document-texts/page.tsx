'use client'

import * as React from 'react'
import { Button } from '@/components/ui/button'
import { CompanySection } from '@/components/settings/company-section'
import { errorText } from '@/components/design/design-api'
import { fieldClass } from '@/components/design/fields'
import { cn } from '@/lib/utils'
import { useCompanyStore } from '@/stores/company-store'
import { quoteApi, type DocumentText, type Language, type TextDocumentType, type TextKind } from '@/components/quotes/quote-api'

/**
 * Settings → Company → Document texts (Q1, Q3, I2): the intro and closing text
 * a new quote, invoice or credit note starts with, and the subject and text of
 * the email it goes out with, per language, with the variables filled in.
 *
 * A document copies its intro and closing text when it is made; changing a
 * template here changes the next one, never one already made. The email
 * wording is read when the composer opens. An empty box goes back to the
 * built-in text.
 */
const TYPE_LABELS: Record<TextDocumentType, { title: string; noun: string }> = {
  quote: { title: 'Quotes', noun: 'quote' },
  invoice: { title: 'Invoices', noun: 'invoice' },
  credit_note: { title: 'Credit notes', noun: 'credit note' },
}
const TYPE_ORDER: TextDocumentType[] = ['quote', 'invoice', 'credit_note']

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
  const [tab, setTab] = React.useState<TextDocumentType>('quote')
  // One language at a time per document type (W5): German first, as the customers are Austrian.
  const [chosen, setChosen] = React.useState<Partial<Record<TextDocumentType, Language>>>({})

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
    <CompanySection title="Document texts" description="The intro and closing text of a new quote, invoice or credit note, and the email it goes out with —" permission="quotes.edit">
      <p className="text-sm text-text-secondary">
        Words in braces are filled in for each document; the variables are listed under each text. A document keeps the intro and closing text it was
        made with; a change here applies to the next one. The email wording is used the next time the email is written.
      </p>
      {error && (
        <p role="alert" className="mt-3 text-sm text-status-error">
          {error}
        </p>
      )}
      <div role="tablist" aria-label="Document type" className="mt-4 flex gap-1 border-b border-border">
        {TYPE_ORDER.map((type) => (
          <button
            key={type}
            type="button"
            role="tab"
            id={`texts-tab-${type}`}
            aria-selected={tab === type}
            aria-controls={`texts-panel-${type}`}
            onClick={() => setTab(type)}
            className={cn(
              '-mb-px border-b-2 px-3 py-1.5 text-sm',
              tab === type ? 'border-accent text-text-primary' : 'border-transparent text-text-secondary hover:text-text-primary',
            )}
          >
            {TYPE_LABELS[type].title}
          </button>
        ))}
      </div>
      {/* Every tab stays mounted, so a text typed in one and not yet saved is not lost by looking at another. */}
      {TYPE_ORDER.map((type) => {
        const own = (texts ?? []).filter((t) => (t.document_type as TextDocumentType) === type)
        if (own.length === 0) return null
        const languages = (['de', 'en'] as Language[]).filter((l) => own.some((t) => t.language === l))
        const picked = chosen[type]
        const shown = picked && languages.includes(picked) ? picked : languages[0]
        return (
          <div
            key={type}
            role="tabpanel"
            id={`texts-panel-${type}`}
            aria-labelledby={`texts-tab-${type}`}
            hidden={tab !== type}
            className="mt-5 space-y-6"
          >
            {languages.length > 1 && (
              <div role="group" aria-label={`Language of the ${TYPE_LABELS[type].noun} texts`} className="flex gap-1" data-testid={`language-toggle-${type}`}>
                {languages.map((lang) => (
                  <button
                    key={lang}
                    type="button"
                    aria-pressed={shown === lang}
                    onClick={() => setChosen((c) => ({ ...c, [type]: lang }))}
                    className={cn(
                      'rounded border px-2.5 py-1 text-xs',
                      shown === lang ? 'border-accent bg-accent/10 text-text-primary' : 'border-border text-text-secondary hover:text-text-primary',
                    )}
                  >
                    {lang === 'de' ? 'Deutsch' : 'English'}
                  </button>
                ))}
              </div>
            )}
            {/* Both languages stay mounted, so a text typed and not yet saved survives a switch. */}
            {own.map((t) => (
              <div key={`${t.document_type}-${t.language}-${t.kind}`} hidden={t.language !== shown}>
                <TextEditor
                  text={t}
                  onSaved={(next) =>
                    setTexts((all) =>
                      (all ?? []).map((x) =>
                        x.document_type === next.document_type && x.language === next.language && x.kind === next.kind ? next : x,
                      ),
                    )
                  }
                />
              </div>
            ))}
          </div>
        )
      })}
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
  const type = text.document_type as TextDocumentType
  // A quote's boxes keep the labels they always had; the others say which document they are for.
  const label = `${type === 'quote' ? '' : `${TYPE_LABELS[type].noun[0].toUpperCase()}${TYPE_LABELS[type].noun.slice(1)} `}${KIND_LABELS[text.kind as TextKind]}, ${language === 'de' ? 'German' : 'English'}`
  const single = text.kind === 'email_subject'
  const field = React.useRef<HTMLTextAreaElement>(null)

  // A variable goes in where the cursor is (or replaces the selected words), and the cursor stays after it.
  const insert = (variable: string) => {
    const el = field.current
    const token = `{${variable}}`
    const from = el?.selectionStart ?? body.length
    const to = el?.selectionEnd ?? body.length
    setBody(`${body.slice(0, from)}${token}${body.slice(to)}`)
    setSaved(false)
    const caret = from + token.length
    requestAnimationFrame(() => {
      el?.focus()
      el?.setSelectionRange(caret, caret)
    })
  }

  React.useEffect(() => {
    let live = true
    const timer = setTimeout(() => {
      quoteApi
        .previewText(language, body, text.kind as TextKind, type)
        .then((r) => live && setPreview(r.text))
        .catch(() => live && setPreview(null))
    }, 300)
    return () => {
      live = false
      clearTimeout(timer)
    }
  }, [language, body, text.kind, type])

  const unchanged = body === text.body
  return (
    <section aria-label={label} className="space-y-1.5">
      <div className="flex items-center gap-2">
        <h2 className="text-sm font-medium text-text-primary">{label}</h2>
        {text.is_default && <span className="text-xs text-text-tertiary">Built-in text</span>}
      </div>
      <textarea ref={field} aria-label={label} className={cn(fieldClass, single ? 'h-9 py-1' : text.kind === 'email_body' ? 'h-44 py-1' : 'h-28 py-1')} value={body} onChange={(e) => { setBody(e.target.value); setSaved(false) }} />
      <div className="flex flex-wrap items-center gap-1.5 text-xs text-text-tertiary" data-testid="variable-chips">
        <span>Variables, click one or drag it into the text:</span>
        {text.variables.map((v) => (
          <button
            key={v}
            type="button"
            draggable
            aria-label={`Insert {${v}}`}
            title={`Click to put {${v}} at the cursor, or drag it into the text`}
            // Keep the cursor in the box when the chip is pressed.
            onMouseDown={(e) => e.preventDefault()}
            onDragStart={(e) => e.dataTransfer.setData('text/plain', `{${v}}`)}
            onClick={() => insert(v)}
            className="cursor-grab rounded border border-border bg-bg-secondary px-1.5 py-0.5 font-mono text-text-primary hover:border-accent hover:text-accent"
          >
            {`{${v}}`}
          </button>
        ))}
      </div>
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
                const next = await quoteApi.setText(language, text.kind as TextKind, body, type)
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
        {saved && <span className="text-xs text-status-success">Saved. {single || text.kind === 'email_body' ? 'The next email uses it.' : `New ${TYPE_LABELS[type].noun}s use it.`}</span>}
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
