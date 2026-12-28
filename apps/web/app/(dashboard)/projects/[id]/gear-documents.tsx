'use client'

import * as React from 'react'
import { api, ApiError } from '@/lib/api'
import { saveBlob } from '@/lib/save-file'
import { useT } from '@/components/shared/i18n-provider'
import { useCalendarWords } from './calendar/shared'
import { AutoGrowTextarea } from '@/components/ui/auto-grow-textarea'
import { ConfirmDialog } from '@/components/ui/confirm-dialog'
import { today } from './budgets/[budgetId]/budget-costs'
import { toApiAmount } from './budgets/[budgetId]/budget-tracking'
import type { TextOption } from '@/components/quotes/quote-api'
import type { MessageKey } from '@/lib/i18n/keys'
import type { DeliveryNote, DeliveryNoteDraft, DeliveryNoteList, PartyPage } from '@/types'

/**
 * Project → Gear: the equipment list and the delivery notes (DD6).
 *
 * Both start from what is booked and scheduled on the strips. The equipment
 * list is a PDF made when asked. A delivery note can be changed first, is then
 * numbered and stored by the API, and never changes again: a wrong one is
 * cancelled and a new one made. Neither states a price.
 */

interface Strip {
  block_id: string
  strip_name: string
  start_date: string
  end_date: string
}

interface Choice {
  scope: string
  from: string
  to: string
}

/** The query or body fields of a choice; null while a date range lacks a day. */
function scopeFields(choice: Choice): Record<string, string> | null {
  if (choice.scope === 'range') {
    return choice.from && choice.to && choice.from <= choice.to ? { date_from: choice.from, date_to: choice.to } : null
  }
  return choice.scope ? { block_id: choice.scope } : {}
}

const field = 'rounded border border-border bg-transparent px-2 py-1 text-xs'
const button = 'rounded border border-border px-2 py-1 text-xs disabled:opacity-50'

export function GearDocuments({
  projectId,
  strips,
  canEdit,
  canPickParty,
}: {
  projectId: string
  strips: Strip[]
  canEdit: boolean
  canPickParty: boolean
}) {
  const t = useT()
  const { dayLabel } = useCalendarWords()
  const [choice, setChoice] = React.useState<Choice>({ scope: '', from: '', to: '' })
  const [notes, setNotes] = React.useState<DeliveryNote[] | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  // The choice a new delivery note was started with; null while none is open.
  const [writing, setWriting] = React.useState<Record<string, string> | null>(null)
  const [cancelling, setCancelling] = React.useState<string | null>(null)

  const load = React.useCallback(async () => {
    try {
      const list = await api.get<DeliveryNoteList>(`/projects/${projectId}/delivery-notes`)
      setNotes(list?.delivery_notes ?? [])
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('dn.loadFailed'))
    }
  }, [projectId, t])

  React.useEffect(() => {
    void load()
  }, [load])

  const fields = scopeFields(choice)

  const download = async (path: string, name: string) => {
    setBusy(true)
    setError(null)
    try {
      saveBlob(await api.download(path), name)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('dn.pdfFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section data-testid="gear-documents" className="space-y-3 rounded-md border border-border p-3">
      <h3 className="text-sm font-medium text-text-primary">{t('dn.title')}</h3>
      <div className="flex flex-wrap items-center gap-2">
        <select
          aria-label={t('dn.what')}
          value={choice.scope}
          onChange={(event) => setChoice({ ...choice, scope: event.target.value })}
          className={field}
        >
          <option value="">{t('dn.wholeProject')}</option>
          {strips.map((strip) => (
            <option key={strip.block_id} value={strip.block_id}>
              {strip.strip_name} · {dayLabel(strip.start_date, true)} – {dayLabel(strip.end_date, true)}
            </option>
          ))}
          <option value="range">{t('dn.range')}</option>
        </select>
        {choice.scope === 'range' && (
          <>
            <input type="date" aria-label={t('dn.from')} value={choice.from} onChange={(e) => setChoice({ ...choice, from: e.target.value })} className={field} />
            <input type="date" aria-label={t('dn.to')} value={choice.to} onChange={(e) => setChoice({ ...choice, to: e.target.value })} className={field} />
          </>
        )}
        <button
          type="button"
          data-testid="dn-equipment-list"
          disabled={busy || !fields}
          onClick={() => fields && void download(`/projects/${projectId}/equipment-list?${new URLSearchParams(fields)}`, `${t('dn.listFile')}.pdf`)}
          className={button}
        >
          {t('dn.list')}
        </button>
        {canEdit && (
          <button
            type="button"
            data-testid="dn-new"
            disabled={!fields || writing !== null}
            onClick={() => setWriting(fields)}
            className={button}
          >
            {t('dn.new')}
          </button>
        )}
        {!fields && <span className="text-xs text-text-secondary">{t('dn.needsRange')}</span>}
      </div>
      {error && (
        <p role="alert" className="text-xs text-status-error">
          {error}
        </p>
      )}
      {writing !== null && (
        <NoteForm
          projectId={projectId}
          scope={writing}
          canPickParty={canPickParty}
          onClose={() => setWriting(null)}
          onMade={async () => {
            setWriting(null)
            await load()
          }}
        />
      )}
      {notes !== null && notes.length === 0 && writing === null && (
        <p data-testid="dn-empty" className="text-xs text-text-secondary">
          {t('dn.none')}
        </p>
      )}
      <ul className="space-y-1">
        {(notes ?? []).map((note) => (
          <li key={note.id} data-testid="dn-row" data-status={note.status} className="space-y-1 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{note.number}</span>
              <span className="text-text-secondary">
                {dayLabel(note.document_date, true)} · {note.party_name ?? ''} · {t('dn.lines', { count: note.lines })}
              </span>
              {note.status === 'cancelled' && (
                <span className="rounded-full border border-border px-2 py-0.5">{t('dn.cancelled')}</span>
              )}
              <button
                type="button"
                data-testid="dn-pdf"
                disabled={busy}
                onClick={() => void download(`/delivery-notes/${note.id}/pdf`, `${note.number}.pdf`)}
                className={`${button} ml-auto`}
              >
                {t('dn.pdf')}
              </button>
              {canEdit && note.status === 'issued' && (
                <button type="button" data-testid="dn-cancel" onClick={() => setCancelling(note.id)} className={button}>
                  {t('dn.cancel')}
                </button>
              )}
            </div>
            {note.status === 'cancelled' && note.cancel_reason && (
              <p className="text-text-secondary">{t('dn.cancelledBecause', { reason: note.cancel_reason })}</p>
            )}
            {cancelling === note.id && (
              <CancelNote
                id={note.id}
                onClose={() => setCancelling(null)}
                onDone={async () => {
                  setCancelling(null)
                  await load()
                }}
              />
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}

function CancelNote({ id, onClose, onDone }: { id: string; onClose: () => void; onDone: () => Promise<void> }) {
  const t = useT()
  const [reason, setReason] = React.useState('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const missing = !reason.trim()
  return (
    <form
      data-testid="dn-cancel-form"
      className="flex flex-wrap items-center gap-2 rounded border border-border bg-bg-secondary p-2"
      onSubmit={async (event) => {
        event.preventDefault()
        if (missing) return
        setBusy(true)
        setError(null)
        try {
          await api.post(`/delivery-notes/${id}/cancel`, { reason: reason.trim() })
          await onDone()
        } catch (err) {
          setError(err instanceof ApiError ? err.detail : t('dn.saveFailed'))
        } finally {
          setBusy(false)
        }
      }}
    >
      <input aria-label={t('dn.why')} placeholder={t('dn.why')} value={reason} onChange={(e) => setReason(e.target.value)} className={`${field} flex-1`} />
      <button type="submit" disabled={busy || missing} className={button}>
        {t('dn.cancelConfirm')}
      </button>
      <button type="button" onClick={onClose} className="rounded px-2 py-1 text-xs text-text-secondary">
        {t('dn.back')}
      </button>
      {missing && <span className="text-text-secondary">{t('dn.needsReason')}</span>}
      {error && (
        <p role="alert" className="w-full text-status-error">
          {error}
        </p>
      )}
    </form>
  )
}

interface Line {
  key: number
  name: string
  quantity: string
  unit: string
  note: string
  category: string
}

const TEXT_KINDS = ['intro', 'closing'] as const
type TextKind = (typeof TEXT_KINDS)[number]

let lineKey = 0

function NoteForm({
  projectId,
  scope,
  canPickParty,
  onClose,
  onMade,
}: {
  projectId: string
  scope: Record<string, string>
  canPickParty: boolean
  onClose: () => void
  onMade: () => Promise<void>
}) {
  const t = useT()
  const [draft, setDraft] = React.useState<DeliveryNoteDraft | null>(null)
  const [lines, setLines] = React.useState<Line[]>([])
  const [changed, setChanged] = React.useState(false)
  const [partyId, setPartyId] = React.useState('')
  const [language, setLanguage] = React.useState('')
  const [date, setDate] = React.useState(today())
  // Null follows the company's preset text.
  const [own, setOwn] = React.useState<Record<TextKind, string | null>>({ intro: null, closing: null })
  const [parties, setParties] = React.useState<{ id: string; name: string }[]>([])
  const [busy, setBusy] = React.useState(false)
  const [confirming, setConfirming] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [loadFailed, setLoadFailed] = React.useState(false)
  const changedRef = React.useRef(changed)
  changedRef.current = changed

  // Recipient and language decide the greeting and the texts, so they are read again.
  React.useEffect(() => {
    let live = true
    const query = new URLSearchParams({ ...scope, ...(partyId ? { party_id: partyId } : {}), ...(language ? { language } : {}) })
    api
      .get<DeliveryNoteDraft>(`/projects/${projectId}/delivery-note-draft?${query}`)
      .then((next) => {
        if (!live) return
        setDraft(next)
        setLoadFailed(false)
        // Lines somebody has already worked on are theirs; only untouched ones follow.
        if (!changedRef.current) {
          setLines(
            (next.lines ?? []).map((l) => ({
              key: ++lineKey, name: l.name, quantity: l.quantity, unit: l.unit, note: '', category: l.category ?? '',
            })),
          )
        }
      })
      .catch((err) => {
        if (!live) return
        setLoadFailed(true)
        setError(err instanceof ApiError ? err.detail : t('dn.loadFailed'))
      })
    return () => {
      live = false
    }
  }, [projectId, scope, partyId, language, t])

  React.useEffect(() => {
    if (!canPickParty) return
    let live = true
    api
      .get<PartyPage>('/parties?limit=200')
      .then((page) => live && page && Array.isArray(page.parties) && setParties(page.parties))
      // The project's customer stays chosen; a failed list must not block (rule 17c).
      .catch(() => {})
    return () => {
      live = false
    }
  }, [canPickParty])

  const change = (next: Line[]) => {
    setChanged(true)
    setLines(next)
  }
  const setLine = (key: number, patch: Partial<Line>) => change(lines.map((l) => (l.key === key ? { ...l, ...patch } : l)))

  if (!draft) {
    return loadFailed ? (
      <div className="space-y-1 text-xs">
        <p role="alert" className="text-status-error">
          {error}
        </p>
        <button type="button" onClick={onClose} className={button}>
          {t('dn.back')}
        </button>
      </div>
    ) : (
      <p className="text-xs text-text-secondary">{t('dn.loading')}</p>
    )
  }

  const chosen = partyId || draft.party_id || ''
  const options = parties.some((p) => p.id === draft.party_id) || !draft.party_id
    ? parties
    : [{ id: draft.party_id, name: draft.party_name ?? '' }, ...parties]
  const texts = (draft.texts ?? []) as TextOption[]

  // Why the note cannot be made yet, in words (rule 17c).
  const missing: string[] = []
  if (!chosen) missing.push(t('dn.m.recipient'))
  if (!date) missing.push(t('dn.m.date'))
  if (lines.length === 0) missing.push(t('dn.m.lines'))
  else if (lines.some((l) => !l.name.trim() || !(Number(toApiAmount(l.quantity)) > 0))) missing.push(t('dn.m.line'))

  const body = () => ({
    party_id: chosen,
    document_date: date,
    language: language || draft.language,
    ...scope,
    intro_text: own.intro,
    closing_text: own.closing,
    lines: lines.map((l) => ({
      name: l.name.trim(),
      quantity: toApiAmount(l.quantity),
      unit: l.unit.trim() || null,
      note: l.note.trim() || null,
      category: l.category || null,
    })),
  })

  const run = async (call: () => Promise<void>) => {
    setBusy(true)
    setError(null)
    try {
      await call()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('dn.saveFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div data-testid="dn-form" className="space-y-3 rounded-md border border-border bg-bg-secondary p-3 text-sm">
      <p className="text-xs font-medium">{t('dn.new')}</p>
      <div className="grid gap-2 sm:grid-cols-3">
        <select aria-label={t('dn.recipient')} value={chosen} onChange={(e) => setPartyId(e.target.value)} className={field}>
          <option value="">{t('dn.recipientPick')}</option>
          {options.map((party) => (
            <option key={party.id} value={party.id}>
              {party.name}
            </option>
          ))}
        </select>
        <input type="date" aria-label={t('dn.date')} value={date} onChange={(e) => setDate(e.target.value)} className={field} />
        <select aria-label={t('dn.language')} value={language || draft.language} onChange={(e) => setLanguage(e.target.value)} className={field}>
          <option value="de">Deutsch</option>
          <option value="en">English</option>
        </select>
      </div>
      {!canPickParty && !draft.party_id && <p className="text-xs text-text-secondary">{t('dn.noCustomer')}</p>}
      {lines.length === 0 && <p className="text-xs text-text-secondary">{t('dn.noGear')}</p>}
      <ul className="space-y-1">
        {lines.map((line, index) => (
          <li key={line.key} data-testid="dn-form-line" className="grid grid-cols-6 gap-1 sm:grid-cols-12">
            <input aria-label={t('dn.name')} placeholder={t('dn.name')} value={line.name} onChange={(e) => setLine(line.key, { name: e.target.value })} className={`${field} order-1 col-span-6 sm:col-span-5`} />
            <input aria-label={t('dn.qty')} placeholder={t('dn.qty')} inputMode="decimal" value={line.quantity} onChange={(e) => setLine(line.key, { quantity: e.target.value })} className={`${field} order-2 col-span-2 sm:col-span-1`} />
            <input aria-label={t('dn.unit')} placeholder={t('dn.unit')} value={line.unit} onChange={(e) => setLine(line.key, { unit: e.target.value })} className={`${field} order-3 col-span-3 sm:col-span-1`} />
            <input aria-label={t('dn.lineNote')} placeholder={t('dn.lineNote')} value={line.note} onChange={(e) => setLine(line.key, { note: e.target.value })} className={`${field} order-5 col-span-6 sm:order-4 sm:col-span-4`} />
            <button type="button" aria-label={t('dn.removeLine', { n: String(index + 1) })} onClick={() => change(lines.filter((l) => l.key !== line.key))} className={`${button} order-4 col-span-1 sm:order-5`}>
              ×
            </button>
          </li>
        ))}
      </ul>
      <button type="button" onClick={() => change([...lines, { key: ++lineKey, name: '', quantity: '1', unit: '', note: '', category: '' }])} className={button}>
        {t('dn.addLine')}
      </button>
      {TEXT_KINDS.map((kind) => {
        const choices = texts.filter((o) => o.kind === kind)
        const main = choices.find((o) => o.is_main)?.body ?? ''
        const value = own[kind] ?? main
        const label = t(`dn.text.${kind}` as MessageKey)
        return (
          <div key={kind} className="space-y-1">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="font-medium">{label}</span>
              {choices.length > 1 && (
                <select
                  aria-label={t('dn.savedText', { what: label })}
                  className={field}
                  value={choices.findIndex((o) => o.body === value)}
                  onChange={(event) => {
                    const picked = choices[Number(event.target.value)]
                    if (picked) setOwn((all) => ({ ...all, [kind]: picked.is_main ? null : picked.body }))
                  }}
                >
                  {choices.every((o) => o.body !== value) && <option value={-1}>{t('dn.ownText')}</option>}
                  {choices.map((o, index) => (
                    <option key={o.id ?? 'built-in'} value={index}>
                      {o.name ?? t('dn.standard')}
                    </option>
                  ))}
                </select>
              )}
              {own[kind] !== null && (
                <button type="button" className="text-accent hover:underline" onClick={() => setOwn((all) => ({ ...all, [kind]: null }))}>
                  {t('dn.reset')}
                </button>
              )}
            </div>
            <AutoGrowTextarea
              aria-label={label}
              value={value}
              onChange={(event) => setOwn((all) => ({ ...all, [kind]: event.target.value === main ? null : event.target.value }))}
              className="min-h-[3rem] w-full resize-y rounded border border-border bg-transparent px-2 py-1 text-xs"
            />
          </div>
        )
      })}
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          data-testid="dn-preview"
          disabled={busy || missing.length > 0}
          onClick={() => void run(async () => saveBlob(await api.postForBlob(`/projects/${projectId}/delivery-notes/preview`, body()), `${t('dn.previewFile')}.pdf`))}
          className={button}
        >
          {t('dn.preview')}
        </button>
        <button type="button" data-testid="dn-make" disabled={busy || missing.length > 0} onClick={() => setConfirming(true)} className="rounded bg-accent px-3 py-1.5 text-xs text-white disabled:opacity-50">
          {t('dn.make')}
        </button>
        <button type="button" onClick={onClose} className="rounded px-3 py-1.5 text-xs text-text-secondary">
          {t('dn.back')}
        </button>
        {missing.length > 0 && <span data-testid="dn-missing" className="text-xs text-text-secondary">{t('dn.m.needs', { what: missing.join(', ') })}</span>}
      </div>
      {error && (
        <p role="alert" className="text-xs text-status-error">
          {error}
        </p>
      )}
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={t('dn.confirmTitle')}
        description={t('dn.confirmText')}
        confirmLabel={t('dn.make')}
        cancelLabel={t('dn.back')}
        onConfirm={() =>
          run(async () => {
            await api.post(`/projects/${projectId}/delivery-notes`, body())
            await onMade()
          })
        }
      />
    </div>
  )
}
