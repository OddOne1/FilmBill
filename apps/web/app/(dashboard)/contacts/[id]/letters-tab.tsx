'use client'

import * as React from 'react'
import { api, ApiError } from '@/lib/api'
import { saveBlob } from '@/lib/save-file'
import { useT } from '@/components/shared/i18n-provider'
import { PageTextBoxes, pageButton as button, pageField as field, type PageTexts } from '@/components/shared/issued-page'
import { PageEmail } from '@/components/shared/page-email'
import { AutoGrowTextarea } from '@/components/ui/auto-grow-textarea'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import type { TextOption } from '@/components/quotes/quote-api'
import type { MessageKey } from '@/lib/i18n/keys'
import type { components } from '@/types/api.gen'

/**
 * Contacts → a contact → Letters (DD6e): free text on the company's letterhead.
 * No number. A made letter is kept as it was; it can be deleted, not changed.
 */

type LetterList = components['schemas']['LetterList']
type Letter = components['schemas']['LetterOut']
type Language = 'de' | 'en'

function today(): string {
  const now = new Date()
  const two = (n: number) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`
}

function shortDate(iso: string): string {
  const [y, m, d] = iso.slice(0, 10).split('-')
  return `${d}.${m}.${y}`
}

export function LettersTab({ partyId, canEdit }: { partyId: string; canEdit: boolean }) {
  const t = useT()
  const [list, setList] = React.useState<LetterList | null>(null)
  // Null until somebody picks one: the contact's own language.
  const [language, setLanguage] = React.useState<Language | null>(null)
  const [writing, setWriting] = React.useState(false)
  const [deleting, setDeleting] = React.useState<Letter | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)

  const load = React.useCallback(async () => {
    try {
      const next = await api.get<LetterList>(`/parties/${partyId}/letters${language ? `?language=${language}` : ''}`)
      setList(next)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('lt.loadFailed'))
    }
  }, [partyId, language, t])

  React.useEffect(() => {
    void load()
  }, [load])

  const download = async (letter: Letter) => {
    setBusy(true)
    setError(null)
    try {
      saveBlob(await api.download(`/letters/${letter.id}/pdf`), `${letter.subject}.pdf`)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('lt.pdfFailed'))
    } finally {
      setBusy(false)
    }
  }

  if (!list) {
    return error ? (
      <p role="alert" className="text-sm text-status-error">
        {error}
      </p>
    ) : (
      <p className="text-sm text-text-secondary">{t('common.loading')}</p>
    )
  }

  return (
    <div data-testid="letters-tab" className="space-y-3">
      {!writing && canEdit && (
        <button type="button" data-testid="lt-new" onClick={() => setWriting(true)} className={button}>
          {t('lt.new')}
        </button>
      )}
      {!canEdit && <p className="text-xs text-text-secondary">{t('lt.readOnly')}</p>}
      {error && (
        <p role="alert" className="text-xs text-status-error">
          {error}
        </p>
      )}
      {writing && (
        <LetterForm
          partyId={partyId}
          language={language ?? list.language}
          options={list.texts as TextOption[]}
          onLanguage={setLanguage}
          onClose={() => setWriting(false)}
          onMade={async () => {
            setWriting(false)
            await load()
          }}
        />
      )}
      {list.letters.length === 0 && !writing && (
        <p data-testid="lt-empty" className="text-xs text-text-secondary">
          {t('lt.none')}
        </p>
      )}
      <ul className="space-y-1">
        {list.letters.map((letter) => (
          <li key={letter.id} data-testid="lt-row" className="flex flex-wrap items-center gap-2 text-xs">
            <span className="font-medium">{letter.subject}</span>
            <span className="text-text-secondary">
              {shortDate(letter.document_date)} · {letter.language.toUpperCase()}
            </span>
            <button type="button" data-testid="lt-pdf" disabled={busy} onClick={() => void download(letter)} className={`${button} ml-auto`}>
              {t('lt.pdf')}
            </button>
            <PageEmail
              id={letter.id}
              noun="letter"
              base={`/letters/${letter.id}`}
              pdfPath={`/letters/${letter.id}/pdf`}
              description={t('pm.d.stored')}
              emails={letter.emails ?? []}
              canSend={canEdit}
              onChanged={load}
            />
            {canEdit && (
              <button type="button" data-testid="lt-delete" onClick={() => setDeleting(letter)} className={button}>
                {t('lt.delete')}
              </button>
            )}
          </li>
        ))}
      </ul>
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t('lt.deleteTitle')}
        description={t('lt.deleteText', { subject: deleting?.subject ?? '' })}
        confirmLabel={t('lt.delete')}
        cancelLabel={t('lt.back')}
        onConfirm={async () => {
          if (!deleting) return
          setError(null)
          try {
            await api.delete(`/letters/${deleting.id}`)
            await load()
          } catch (err) {
            setError(err instanceof ApiError ? err.detail : t('lt.saveFailed'))
          }
        }}
      />
    </div>
  )
}

function LetterForm({
  partyId,
  language,
  options,
  onLanguage,
  onClose,
  onMade,
}: {
  partyId: string
  language: Language
  options: TextOption[]
  onLanguage: (next: Language) => void
  onClose: () => void
  onMade: () => Promise<void>
}) {
  const t = useT()
  const [date, setDate] = React.useState(today())
  const [subject, setSubject] = React.useState('')
  // Null until typed: the box shows the greeting of the chosen language.
  const [body, setBody] = React.useState<string | null>(null)
  const [own, setOwn] = React.useState<PageTexts>({ intro: null, closing: null })
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const main = (kind: 'intro' | 'closing') => options.find((o) => o.kind === kind && o.is_main)?.body ?? ''
  const greeting = main('intro') ? `${main('intro')}\n\n` : ''
  const text = body ?? greeting

  // Why the letter cannot be made yet, in words (17c).
  const missing: string[] = []
  if (!subject.trim()) missing.push(t('lt.m.subject'))
  if (!text.trim() || text.trim() === greeting.trim()) missing.push(t('lt.m.text'))
  if (!date) missing.push(t('lt.m.date'))

  const payload = () => ({
    language,
    document_date: date,
    subject: subject.trim(),
    body: text,
    closing: own.closing ?? main('closing'),
  })

  const run = async (call: () => Promise<void>) => {
    setBusy(true)
    setError(null)
    try {
      await call()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('lt.saveFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div data-testid="lt-form" className="space-y-3 rounded-md border border-border bg-bg-secondary p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <input type="date" aria-label={t('lt.date')} value={date} onChange={(e) => setDate(e.target.value)} className={field} />
        <select aria-label={t('lt.language')} value={language} onChange={(e) => onLanguage(e.target.value as Language)} className={field}>
          <option value="de">Deutsch</option>
          <option value="en">English</option>
        </select>
      </div>
      <input aria-label={t('lt.subject')} placeholder={t('lt.subject')} value={subject} maxLength={255} onChange={(e) => setSubject(e.target.value)} className={`${field} w-full`} />
      <AutoGrowTextarea
        aria-label={t('lt.body')}
        value={text}
        onChange={(event) => setBody(event.target.value)}
        className="min-h-[14rem] w-full resize-y rounded border border-border bg-transparent px-2 py-1 text-sm"
      />
      <PageTextBoxes
        kinds={['closing']}
        options={options}
        own={own}
        onChange={(kind, value) => setOwn((all) => ({ ...all, [kind]: value }))}
        words={{
          label: (kind) => t(`lt.text.${kind}` as MessageKey),
          saved: (what) => t('lt.savedText', { what }),
          ownText: t('lt.ownText'),
          standard: t('lt.standard'),
          reset: t('lt.reset'),
        }}
      />
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          data-testid="lt-preview"
          disabled={busy || missing.length > 0}
          onClick={() => void run(async () => saveBlob(await api.postForBlob(`/parties/${partyId}/letters/preview`, payload()), `${t('lt.previewFile')}.pdf`))}
          className={button}
        >
          {t('lt.preview')}
        </button>
        <button
          type="button"
          data-testid="lt-make"
          disabled={busy || missing.length > 0}
          onClick={() =>
            void run(async () => {
              await api.post(`/parties/${partyId}/letters`, payload())
              await onMade()
            })
          }
          className="rounded bg-accent px-3 py-1.5 text-xs text-white disabled:opacity-50"
        >
          {t('lt.make')}
        </button>
        <button type="button" onClick={onClose} className="rounded px-3 py-1.5 text-xs text-text-secondary">
          {t('lt.back')}
        </button>
        {missing.length > 0 && <span data-testid="lt-missing" className="text-xs text-text-secondary">{t('lt.m.needs', { what: missing.join(', ') })}</span>}
      </div>
      {error && (
        <p role="alert" className="text-xs text-status-error">
          {error}
        </p>
      )}
    </div>
  )
}
