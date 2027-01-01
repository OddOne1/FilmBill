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
 * Each box can have several saved texts per language (DD2): the main one
 * starts a new document, the others are picked on the document itself.
 *
 * A document copies its texts when it is made; changing a
 * template here changes the next one, never one already made. The email
 * wording is read when the composer opens. An empty box goes back to the
 * built-in text.
 */
const TYPE_ORDER: TextDocumentType[] = ['quote', 'invoice', 'credit_note', 'purchase_order', 'delivery_note', 'equipment_list', 'order_confirmation', 'dunning_letter', 'overtime_sheet', 'letter']

export default function DocumentTextsPage() {
  const t = useT()
  const activeCompanyId = useCompanyStore((s) => s.activeCompanyId)
  const [texts, setTexts] = React.useState<DocumentText[] | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [tab, setTab] = React.useState<TextDocumentType>('quote')
  // One language at a time per document type (W5): German first, as the customers are Austrian.
  const [chosen, setChosen] = React.useState<Partial<Record<TextDocumentType, Language>>>({})
  // Raised when another text takes over a box, so its editor starts afresh.
  const [generation, setGeneration] = React.useState(0)

  const reload = React.useCallback(async () => {
    try {
      setTexts((await quoteApi.texts()).texts)
      setGeneration((g) => g + 1)
      setError(null)
    } catch (e) {
      setError(errorText(e, t('dtx.loadFailed')))
    }
  }, [t])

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
      <div role="tablist" aria-label={t('dtx.typeAria')} className="mt-4 flex flex-wrap gap-1 border-b border-border">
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
            {boxesOf(own).map((box) => {
              const [main, ...others] = box
              const key = `${main.document_type}-${main.language}-${main.kind}`
              return (
                <div key={key} hidden={main.language !== shown} className="space-y-3">
                  <TextEditor
                    key={`main-${generation}`}
                    text={main}
                    several={others.length > 0}
                    onChanged={reload}
                    onSaved={(next) =>
                      setTexts((all) =>
                        (all ?? []).map((x) => (x.is_main && sameBox(x, next) ? next : x)),
                      )
                    }
                  />
                  {others.map((other) => (
                    <TextEditor
                      key={other.id}
                      text={other}
                      several
                      onChanged={reload}
                      onSaved={(next) => setTexts((all) => (all ?? []).map((x) => (x.id === next.id ? next : x)))}
                    />
                  ))}
                  <AddText box={main} onAdded={reload} />
                </div>
              )
            })}
          </div>
        )
      })}
    </CompanySection>
  )
}

const sameBox = (a: DocumentText, b: DocumentText) =>
  a.document_type === b.document_type && a.language === b.language && a.kind === b.kind

/** The texts of each box together, in the order the server gives: main first. */
function boxesOf(texts: DocumentText[]): DocumentText[][] {
  const boxes: DocumentText[][] = []
  for (const text of texts) {
    const box = boxes.find((b) => sameBox(b[0], text))
    if (box) box.push(text)
    else boxes.push([text])
  }
  return boxes
}

function boxLabel(text: DocumentText, t: ReturnType<typeof useT>): string {
  // A quote's boxes keep the labels they always had; the others say which document they are for.
  return t('dtx.label', {
    what: t(`dtx.l.${text.document_type}.${text.kind}` as MessageKey),
    language: t(text.language === 'de' ? 'dtx.lang.de' : 'dtx.lang.en'),
  })
}

function AddText({ box, onAdded }: { box: DocumentText; onAdded: () => Promise<void> }) {
  const t = useT()
  const [open, setOpen] = React.useState(false)
  const [name, setName] = React.useState('')
  const [body, setBody] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const label = boxLabel(box, t)
  const complete = name.trim() !== '' && body.trim() !== ''

  if (!open) {
    return (
      <button type="button" className="text-xs text-accent hover:underline" aria-label={`${t('dtx.add')}: ${label}`} onClick={() => setOpen(true)}>
        {t('dtx.add')}
      </button>
    )
  }
  return (
    <div className="space-y-1.5 rounded border border-border p-2">
      <input aria-label={t('dtx.name')} placeholder={t('dtx.name')} maxLength={80} className={cn(fieldClass, 'h-9 max-w-xs')} value={name} onChange={(e) => setName(e.target.value)} />
      <textarea aria-label={t('dtx.addBody')} placeholder={t('dtx.addBody')} className={cn(fieldClass, 'h-28 py-1')} value={body} onChange={(e) => setBody(e.target.value)} />
      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          disabled={busy || !complete}
          onClick={() =>
            void (async () => {
              setBusy(true)
              setError(null)
              try {
                await quoteApi.addText({
                  document_type: box.document_type as TextDocumentType,
                  language: box.language as Language,
                  kind: box.kind as TextKind,
                  name,
                  body,
                })
                setOpen(false)
                setName('')
                setBody('')
                await onAdded()
              } catch (e) {
                setError(errorText(e, t('dtx.saveFailed')))
              } finally {
                setBusy(false)
              }
            })()
          }
        >
          {t('dtx.addSave')}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>
          {t('common.cancel')}
        </Button>
        {!complete && <span className="text-xs text-text-tertiary">{t('dtx.needsBoth')}</span>}
      </div>
      {error && (
        <p role="alert" className="text-xs text-status-error">
          {error}
        </p>
      )}
    </div>
  )
}

function TextEditor({
  text,
  several,
  onSaved,
  onChanged,
}: {
  text: DocumentText
  /** The box has more than one text, so each is told apart by its name. */
  several: boolean
  onSaved: (next: DocumentText) => void
  /** Another text became the main one, or one was deleted. */
  onChanged: () => Promise<void>
}) {
  const t = useT()
  const [body, setBody] = React.useState(text.body)
  const [preview, setPreview] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [saved, setSaved] = React.useState(false)
  const language = text.language as Language
  const type = text.document_type as TextDocumentType
  const main = text.is_main !== false
  const label = main ? boxLabel(text, t) : `${boxLabel(text, t)}: ${text.name}`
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
  const act = async (call: () => Promise<unknown>) => {
    setError(null)
    try {
      await call()
      await onChanged()
    } catch (e) {
      setError(errorText(e, t('dtx.saveFailed')))
    }
  }
  return (
    <section aria-label={label} className="space-y-1.5">
      <div className="flex items-center gap-2">
        <h2 className="text-sm font-medium text-text-primary">{label}</h2>
        {text.is_default && <span className="text-xs text-text-tertiary">{t('dtx.builtin')}</span>}
        {several && main && (
          <span className="text-xs text-text-tertiary" title={t('dtx.mainNote')}>
            {text.name ? `${text.name} · ` : ''}
            {t('dtx.main')}
          </span>
        )}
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
          disabled={busy || unchanged || (!main && body.trim() === '')}
          onClick={() =>
            void (async () => {
              setBusy(true)
              setError(null)
              try {
                const next = main
                  ? await quoteApi.setText(language, text.kind as TextKind, body, type)
                  : await quoteApi.changeText(text.id as string, { body })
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
        {main && !text.is_default && (
          <button
            type="button"
            className="text-xs text-accent hover:underline"
            onClick={() => setBody('')}
          >
            {t('dtx.reset')}
          </button>
        )}
        {!main && (
          <>
            <button type="button" className="text-xs text-accent hover:underline" aria-label={`${t('dtx.makeMain')}: ${label}`} onClick={() => void act(() => quoteApi.changeText(text.id as string, { is_main: true }))}>
              {t('dtx.makeMain')}
            </button>
            <button type="button" className="text-xs text-accent hover:underline" aria-label={`${t('dtx.remove')}: ${label}`} onClick={() => void act(() => quoteApi.removeText(text.id as string))}>
              {t('dtx.remove')}
            </button>
          </>
        )}
        {body.trim() === '' && <span className="text-xs text-text-tertiary">{main ? t('dtx.empty') : t('dtx.needsBoth')}</span>}
      </div>
      {error && (
        <p role="alert" className="text-xs text-status-error">
          {error}
        </p>
      )}
    </section>
  )
}
