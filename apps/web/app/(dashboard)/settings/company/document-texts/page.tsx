'use client'

import * as React from 'react'
import { Button } from '@/components/ui/button'
import { CompanySection } from '@/components/settings/company-section'
import { errorText } from '@/components/design/design-api'
import { fieldClass } from '@/components/design/fields'
import { cn } from '@/lib/utils'
import { useCompanyStore } from '@/stores/company-store'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { quoteApi, type DocumentText, type Language, type TextDocumentType, type TextKind } from '@/components/quotes/quote-api'

/**
 * Settings → Company → Document texts (Q1, Q3, I2): the texts a new quote,
 * invoice or credit note starts with, and the subject and text of
 * the email it goes out with, per language, with the variables filled in.
 *
 * A document copies its texts when it is made; changing a
 * template here changes the next one, never one already made. The email
 * wording is read when the composer opens. An empty box goes back to the
 * built-in text.
 */
const TYPE_ORDER: TextDocumentType[] = ['quote', 'invoice', 'credit_note']

export default function DocumentTextsPage() {
  const t = useT()
  const activeCompanyId = useCompanyStore((s) => s.activeCompanyId)
  const [texts, setTexts] = React.useState<DocumentText[] | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [tab, setTab] = React.useState<TextDocumentType>('quote')
  // One language at a time per document type (W5): German first, as the customers are Austrian.
  const [chosen, setChosen] = React.useState<Partial<Record<TextDocumentType, Language>>>({})

  React.useEffect(() => {
    // A fresh page load (the designer's "Edit preset text" opens one) gets here
    // before the company is known; asking then only fetches an error.
    if (!activeCompanyId) return
    let live = true
    setError(null)
    quoteApi
      .texts()
      .then((r) => {
        if (!live) return
        setTexts(r.texts)
      })
      .catch((e) => live && setError(errorText(e, t('dtx.loadFailed'))))
    return () => {
      live = false
    }
  }, [activeCompanyId, t])

  return (
    <CompanySection title={t('dtx.title')} description={t('dtx.desc')} permission="quotes.edit">
      <p className="text-sm text-text-secondary">
        {t('dtx.intro')}
      </p>
      {error && (
        <p role="alert" className="mt-3 text-sm text-status-error">
          {error}
        </p>
      )}
      <div role="tablist" aria-label={t('dtx.typeAria')} className="mt-4 flex gap-1 border-b border-border">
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
            {t(`dtx.tab.${type}` as MessageKey)}
          </button>
        ))}
      </div>
      {/* Every tab stays mounted, so a text typed in one and not yet saved is not lost by looking at another. */}
      {TYPE_ORDER.map((type) => {
        const own = (texts ?? []).filter((x) => (x.document_type as TextDocumentType) === type)
        if (own.length === 0) return null
        const languages = (['de', 'en'] as Language[]).filter((l) => own.some((x) => x.language === l))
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
              <div role="group" aria-label={t('dtx.langAria', { type: t(`dtx.noun.${type}` as MessageKey) })} className="flex gap-1" data-testid={`language-toggle-${type}`}>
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
            {own.map((entry) => (
              <div key={`${entry.document_type}-${entry.language}-${entry.kind}`} hidden={entry.language !== shown}>
                <TextEditor
                  text={entry}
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
  const t = useT()
  const [body, setBody] = React.useState(text.body)
  const [preview, setPreview] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [saved, setSaved] = React.useState(false)
  const language = text.language as Language
  const type = text.document_type as TextDocumentType
  // A quote's boxes keep the labels they always had; the others say which document they are for.
  const label = t('dtx.label', {
    what: t(`dtx.l.${type}.${text.kind}` as MessageKey),
    language: t(language === 'de' ? 'dtx.lang.de' : 'dtx.lang.en'),
  })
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
        {text.is_default && <span className="text-xs text-text-tertiary">{t('dtx.builtin')}</span>}
      </div>
      <textarea ref={field} aria-label={label} className={cn(fieldClass, single ? 'h-9 py-1' : text.kind === 'email_body' ? 'h-44 py-1' : 'h-28 py-1')} value={body} onChange={(e) => { setBody(e.target.value); setSaved(false) }} />
      <div className="flex flex-wrap items-center gap-1.5 text-xs text-text-tertiary" data-testid="variable-chips">
        <span>{t('dtx.vars')}</span>
        {text.variables.map((v) => (
          <button
            key={v}
            type="button"
            draggable
            aria-label={t('dtx.insertAria', { variable: `{${v}}` })}
            title={t('dtx.insertTip', { variable: `{${v}}` })}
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
                setError(errorText(e, t('dtx.saveFailed')))
              } finally {
                setBusy(false)
              }
            })()
          }
        >
          {t('dtx.save')}
        </Button>
        {unchanged && !saved && <span className="text-xs text-text-tertiary">{t('dtx.unchanged')}</span>}
        {saved && <span className="text-xs text-status-success">{t('dtx.saved')} {single || text.kind === 'email_body' ? t('dtx.usedEmail') : t(`dtx.usedBy.${type}` as MessageKey)}</span>}
        {!text.is_default && (
          <button
            type="button"
            className="text-xs text-accent hover:underline"
            onClick={() => setBody('')}
          >
            {t('dtx.reset')}
          </button>
        )}
        {body.trim() === '' && <span className="text-xs text-text-tertiary">{t('dtx.empty')}</span>}
      </div>
      {error && (
        <p role="alert" className="text-xs text-status-error">
          {error}
        </p>
      )}
    </section>
  )
}
