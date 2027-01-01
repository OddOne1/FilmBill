'use client'

import * as React from 'react'
import { CalendarPlus, FileText, MapPin, Phone } from 'lucide-react'
import { COPY, otherLang, type Copy, type Lang } from '@/lib/crew-confirm/copy'
import {
  ConfirmError,
  icsUrl,
  loadPage,
  sendAnswer,
  sendChangeRequest,
  sendGotIt,
  sendUpdates,
  sheetPdfUrl,
  type CrewLinkPage,
} from '@/lib/crew-confirm/client'

/**
 * The page a crew member opens from a confirm link (CL1). No login.
 *
 * Phone first: one column, text never below 16 px (iOS zooms the page when a
 * field is smaller), every button at least 48 px tall and full width, no
 * hover-only anything. Opening the page changes nothing; only the buttons do.
 */

const BUTTON =
  'inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-lg px-4 text-base font-medium ' +
  'transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/60 ' +
  'disabled:cursor-not-allowed disabled:opacity-60'
const PRIMARY = `${BUTTON} bg-accent text-accent-foreground hover:bg-accent-hover`
const SECONDARY = `${BUTTON} border border-border bg-bg-tertiary text-text-primary hover:bg-bg-hover`
const LINK_BUTTON = `${SECONDARY} no-underline`
const FIELD =
  'w-full rounded-lg border border-border bg-bg-primary px-3 py-3 text-base text-text-primary ' +
  'placeholder:text-text-tertiary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/60'

type Failure = { kind: 'not_found' | 'too_many' | 'failed'; detail?: string }

function failureOf(error: unknown): Failure {
  if (error instanceof ConfirmError) {
    if (error.status === 404) return { kind: 'not_found' }
    if (error.status === 429) return { kind: 'too_many' }
  }
  return { kind: 'failed' }
}

/** "07:30:00" → "07:30". */
export function shortTime(time: string | null | undefined): string | null {
  return time ? time.slice(0, 5) : null
}

/** "2026-12-21" → "Mon, 21 Dec" / "Mo., 21. Dez.", read as a calendar date, never shifted by a time zone. */
export function dayLabel(date: string, lang: Lang): string {
  const [y, m, d] = date.split('-').map(Number)
  const at = new Date(Date.UTC(y, m - 1, d, 12))
  return new Intl.DateTimeFormat(lang === 'de' ? 'de-AT' : 'en-GB', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    timeZone: 'UTC',
  }).format(at)
}

function whenLabel(iso: string, lang: Lang): string {
  return new Intl.DateTimeFormat(lang === 'de' ? 'de-AT' : 'en-GB', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(iso))
}

function Shell({ lang, onLang, copy, children }: { lang: Lang; onLang: (l: Lang) => void; copy: Copy; children: React.ReactNode }) {
  return (
    <main lang={lang} className="min-h-screen bg-bg-primary text-text-primary">
      <div className="mx-auto flex w-full max-w-md flex-col gap-5 px-4 py-6">
        <header className="flex items-center justify-between gap-3">
          <h1 className="text-xl font-semibold">{copy.title}</h1>
          <button
            type="button"
            onClick={() => onLang(otherLang(lang))}
            aria-label={`${copy.language}: ${copy.otherLanguageName}`}
            className="min-h-12 rounded-lg border border-border px-4 text-base text-text-secondary hover:bg-bg-hover"
          >
            {copy.otherLanguageName}
          </button>
        </header>
        {children}
      </div>
    </main>
  )
}

function Notice({ title, body, action }: { title: string; body: string; action?: React.ReactNode }) {
  return (
    <section role="status" className="flex flex-col gap-3 rounded-xl border border-border bg-bg-secondary p-4">
      <h2 className="text-lg font-semibold">{title}</h2>
      <p className="text-base text-text-secondary">{body}</p>
      {action}
    </section>
  )
}

function Job({ page, lang, copy }: { page: CrewLinkPage; lang: Lang; copy: Copy }) {
  return (
    <section aria-label={copy.jobHeading} className="flex flex-col gap-3 rounded-xl border border-border bg-bg-secondary p-4">
      <dl className="grid grid-cols-[auto,1fr] gap-x-4 gap-y-2 text-base">
        {page.project_name && (
          <>
            <dt className="text-text-tertiary">{copy.project}</dt>
            <dd className="font-medium">{page.project_name}</dd>
          </>
        )}
        {page.strip_name && page.strip_name !== page.project_name && (
          <>
            <dt className="text-text-tertiary">{copy.stop}</dt>
            <dd>{page.strip_name}</dd>
          </>
        )}
        {page.role_name && (
          <>
            <dt className="text-text-tertiary">{copy.role}</dt>
            <dd>{page.role_name}</dd>
          </>
        )}
        {page.location && (
          <>
            <dt className="text-text-tertiary">{copy.where}</dt>
            <dd>
              <span className="block">{page.location}</span>
              {[
                { href: page.map_url, label: 'OpenStreetMap' },
                { href: page.google_map_url, label: 'Google Maps' },
              ].map(
                (map) =>
                  map.href && (
                    <a
                      key={map.label}
                      href={map.href}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="mr-4 inline-flex min-h-12 items-center gap-1 text-accent underline"
                    >
                      <MapPin className="h-4 w-4" aria-hidden /> {map.label}
                    </a>
                  ),
              )}
            </dd>
          </>
        )}
      </dl>
      {page.days.length > 0 && (
        <div>
          <h3 className="mb-2 text-base font-semibold">{copy.days}</h3>
          <ul className="flex flex-col gap-2">
            {page.days.map((day) => {
              const call = shortTime(day.call_time)
              const wrap = shortTime(day.wrap_time)
              return (
                <li key={day.date} className="rounded-lg bg-bg-tertiary px-3 py-2 text-base">
                  <span className="font-medium">{dayLabel(day.date, lang)}</span>
                  {(call || wrap) && (
                    <span className="block text-text-secondary">
                      {[call && copy.callTime(call), wrap && copy.wrapTime(wrap)].filter(Boolean).join(' · ')}
                    </span>
                  )}
                  {day.location && day.location !== page.location && (
                    <span className="block text-text-secondary">{day.location}</span>
                  )}
                </li>
              )
            })}
          </ul>
        </div>
      )}
    </section>
  )
}

/** The approved call sheet(s), only after a yes: open the PDF, and say "Got it". */
function CallSheets({
  page,
  lang,
  copy,
  token,
  busy,
  onGotIt,
}: {
  page: CrewLinkPage
  lang: Lang
  copy: Copy
  token: string
  busy: boolean
  onGotIt: (sheetId: string, revision: number) => void
}) {
  const sheets = page.call_sheets ?? []
  return (
    <section aria-label={copy.callSheetHeading} className="flex flex-col gap-3 rounded-xl border border-border bg-bg-secondary p-4">
      <h2 className="text-lg font-semibold">{copy.callSheetHeading}</h2>
      {sheets.length === 0 && <p className="text-base text-text-secondary">{copy.noCallSheet}</p>}
      {sheets.map((sheet) => (
        <div key={sheet.sheet_id} className="flex flex-col gap-2">
          <p className="text-base">
            <span className="font-medium">{sheet.name}</span>
            <br />
            <span className="text-text-secondary">{copy.callSheetRevision(sheet.revision, whenLabel(sheet.approved_at, lang))}</span>
          </p>
          <a href={sheetPdfUrl(token, sheet.sheet_id, sheet.revision)} target="_blank" rel="noopener noreferrer" className={LINK_BUTTON}>
            <FileText className="h-5 w-5" aria-hidden />
            {copy.downloadPdf}
          </a>
          {sheet.acknowledged ? (
            <p role="status" className="text-base text-status-success">
              {copy.gotItDone}
            </p>
          ) : (
            <button type="button" className={PRIMARY} disabled={busy} onClick={() => onGotIt(sheet.sheet_id, sheet.revision)}>
              {copy.gotIt}
            </button>
          )}
        </div>
      ))}
    </section>
  )
}

function Contact({ page, copy }: { page: CrewLinkPage; copy: Copy }) {
  if (!page.company_phone) return null
  const tel = page.company_phone.replace(/[^\d+]/g, '')
  return (
    <a href={`tel:${tel}`} className={LINK_BUTTON}>
      <Phone className="h-5 w-5" aria-hidden />
      {copy.callProducer(page.contact_name || page.company_name, page.company_phone)}
    </a>
  )
}

export function CrewConfirmPage({ token, initialLang }: { token: string; initialLang?: Lang }) {
  const [lang, setLang] = React.useState<Lang | undefined>(initialLang)
  const [page, setPage] = React.useState<CrewLinkPage | null>(null)
  const [failure, setFailure] = React.useState<Failure | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [declining, setDeclining] = React.useState(false)
  const [reason, setReason] = React.useState('')
  const [changing, setChanging] = React.useState(false)
  const [note, setNote] = React.useState('')
  const [changedWhileOpen, setChangedWhileOpen] = React.useState(false)
  const [problem, setProblem] = React.useState<string | null>(null)

  const shown: Lang = lang ?? page?.language ?? 'en'
  const copy = COPY[shown]

  const load = React.useCallback(
    async (language?: Lang) => {
      setFailure(null)
      try {
        setPage(await loadPage(token, language))
      } catch (error) {
        setFailure(failureOf(error))
      }
    },
    [token],
  )

  React.useEffect(() => {
    void load(initialLang)
  }, [load, initialLang])

  const onLang = (next: Lang) => {
    setLang(next)
    void load(next)
  }

  /** One place for every button: busy while it runs, a sentence if it fails. */
  const run = async (action: () => Promise<CrewLinkPage>) => {
    setBusy(true)
    setProblem(null)
    try {
      setPage(await action())
    } catch (error) {
      if (error instanceof ConfirmError && error.status === 409) {
        // The job moved under the person's feet (or the link was answered
        // elsewhere): show what is true now and ask them to look again.
        setChangedWhileOpen(true)
        setDeclining(false)
        await load(lang)
      } else if (error instanceof ConfirmError && error.status === 429) {
        setFailure({ kind: 'too_many' })
      } else {
        setProblem(copy.loadFailed)
      }
    } finally {
      setBusy(false)
    }
  }

  if (failure && !page) {
    const body =
      failure.kind === 'not_found'
        ? { title: copy.notFoundTitle, body: copy.notFoundBody }
        : failure.kind === 'too_many'
          ? { title: copy.tooManyTitle, body: copy.tooManyBody }
          : { title: copy.title, body: copy.loadFailed }
    return (
      <Shell lang={shown} onLang={onLang} copy={copy}>
        <Notice
          {...body}
          action={
            failure.kind === 'not_found' ? undefined : (
              <button type="button" className={SECONDARY} onClick={() => void load(lang)}>
                {copy.retry}
              </button>
            )
          }
        />
      </Shell>
    )
  }

  if (!page) {
    return (
      <Shell lang={shown} onLang={onLang} copy={copy}>
        <p role="status" className="text-base text-text-secondary">
          {copy.loading}
        </p>
      </Shell>
    )
  }

  const language: Lang = lang ?? page.language
  const hash = page.terms_hash

  let content: React.ReactNode
  if (page.state === 'cancelled') {
    content = <Notice title={copy.cancelledTitle} body={copy.cancelledBody(page.company_name)} />
  } else if (page.state === 'expired') {
    content = <Notice title={copy.expiredTitle} body={copy.expiredBody(page.company_name)} />
  } else if (page.state === 'ask') {
    content = (
      <>
        <p className="text-base">
          <strong>{copy.hello(page.person_name)}</strong>
          <br />
          <span className="text-text-secondary">{copy.askIntro(page.company_name)}</span>
        </p>
        {(page.changed || changedWhileOpen) && (
          <p role="alert" className="rounded-xl border border-status-warning/60 bg-status-warning/10 p-3 text-base">
            {changedWhileOpen ? copy.changedWhileOpen : copy.changedBanner}
          </p>
        )}
        <Job page={page} lang={language} copy={copy} />
        {declining ? (
          <section className="flex flex-col gap-3">
            <label htmlFor="crew-reason" className="text-base font-medium">
              {copy.reasonLabel}
            </label>
            <textarea
              id="crew-reason"
              className={FIELD}
              rows={3}
              maxLength={500}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
            <p className="text-base text-text-secondary">{copy.reasonHelp}</p>
            <button
              type="button"
              className={PRIMARY}
              disabled={busy || !hash}
              onClick={() => hash && void run(() => sendAnswer(token, { answer: 'no', terms_hash: hash, reason: reason.trim() || undefined }, lang))}
            >
              {copy.sendNo}
            </button>
            <button type="button" className={SECONDARY} disabled={busy} onClick={() => setDeclining(false)}>
              {copy.back}
            </button>
          </section>
        ) : (
          <section className="flex flex-col gap-3">
            <p className="text-base text-text-secondary">{copy.consent}</p>
            <button
              type="button"
              className={PRIMARY}
              disabled={busy || !hash}
              onClick={() => hash && void run(() => sendAnswer(token, { answer: 'yes', terms_hash: hash }, lang))}
            >
              {copy.yes}
            </button>
            <button type="button" className={SECONDARY} disabled={busy} onClick={() => setDeclining(true)}>
              {copy.no}
            </button>
          </section>
        )}
      </>
    )
  } else {
    // available, booked or no: the answer is in, the link now only tells the producer.
    // `yes` is booked; only a booked person gets call sheets, the calendar entry and the email switch.
    const yes = page.state === 'yes'
    const available = page.state === 'available'
    content = (
      <>
        <Notice
          title={yes ? copy.yesTitle : available ? copy.availableTitle : copy.noTitle}
          body={yes ? copy.yesBody(page.company_name) : available ? copy.availableBody(page.company_name) : copy.noBody}
        />
        {page.answered_at && (
          <p className="text-base text-text-secondary">{copy.answeredOn(whenLabel(page.answered_at, language))}</p>
        )}
        {(yes || available) && <Job page={page} lang={language} copy={copy} />}
        {yes && (
          <CallSheets
            page={page}
            lang={language}
            copy={copy}
            token={token}
            busy={busy}
            onGotIt={(sheetId, revision) => void run(() => sendGotIt(token, sheetId, revision, lang))}
          />
        )}
        {yes && (
          <a href={icsUrl(token, lang)} className={LINK_BUTTON}>
            <CalendarPlus className="h-5 w-5" aria-hidden />
            {copy.addToCalendar}
          </a>
        )}
        {yes && (
          <section className="flex flex-col gap-3">
            <p className="text-base text-text-secondary">{page.updates_on ? copy.updatesOn : copy.updatesOff}</p>
            <button
              type="button"
              className={SECONDARY}
              disabled={busy}
              onClick={() => void run(() => sendUpdates(token, !page.updates_on, lang))}
            >
              {page.updates_on ? copy.stopUpdates : copy.startUpdates}
            </button>
          </section>
        )}
        {page.change_requested ? (
          <p role="status" className="text-base text-status-success">
            {copy.changeSent}
          </p>
        ) : changing ? (
          <section className="flex flex-col gap-3">
            <p className="text-base text-text-secondary">{copy.changeAnswerHelp}</p>
            <label htmlFor="crew-note" className="text-base font-medium">
              {copy.changeNoteLabel}
            </label>
            <textarea id="crew-note" className={FIELD} rows={3} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
            <button
              type="button"
              className={PRIMARY}
              disabled={busy}
              onClick={() => void run(() => sendChangeRequest(token, note.trim() || undefined, lang))}
            >
              {copy.sendChange}
            </button>
            <button type="button" className={SECONDARY} disabled={busy} onClick={() => setChanging(false)}>
              {copy.back}
            </button>
          </section>
        ) : (
          <button type="button" className={SECONDARY} onClick={() => setChanging(true)}>
            {copy.changeAnswer}
          </button>
        )}
      </>
    )
  }

  return (
    <Shell lang={language} onLang={onLang} copy={copy}>
      {content}
      {problem && (
        <p role="alert" className="text-base text-status-error">
          {problem}
        </p>
      )}
      <Contact page={page} copy={copy} />
    </Shell>
  )
}
