'use client'

import * as React from 'react'
import Link from 'next/link'
import { Mail } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Field, fieldClass } from '@/components/design/fields'
import { errorText } from '@/components/design/design-api'
import { EmailComposer } from '@/components/quotes/quote-email'
import { usePermissions } from '@/hooks/use-permissions'
import { formatMoney, NO_VALUE } from '@/lib/money'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { ROW, ROW_ABOVE, ROW_LINK } from '@/components/shared/row-link'
import { dunningApi, reminderEmailApi, shortDate, type DunningSettings, type OverdueInvoice } from './invoice-api'
import { ReminderLetterFields, letterBody, letterDateOk, newLetterChoice } from './reminder-letter'
import { saveBlob } from '@/lib/save-file'

const LEVEL_KEYS = ['ov.level0', 'ov.level1', 'ov.level2', 'ov.level3'] as const

/** The level the button offers: the one whose time has come, else the next after the last one sent (at most 3). */
export function offeredLevel(row: Pick<OverdueInvoice, 'level' | 'suggested_level'>): number {
  return row.suggested_level ?? Math.min(row.level + 1, 3)
}

/**
 * Overdue invoices (D276): what is late, which reminder was sent last, and
 * Send reminder, which opens the same review-and-send window as an invoice's
 * own email. The server decides what is late, how late and what the interest
 * is; this screen shows it (rule 2).
 */
export function OverdueTab() {
  const t = useT()
  const WORDS = { empty: t('ov.empty'), noEdit: t('ov.noEdit'), noSettings: t('ov.noSettings') }
  const { can } = usePermissions()
  const [rows, setRows] = React.useState<OverdueInvoice[] | null>(null)
  const [settings, setSettings] = React.useState<DunningSettings | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [sending, setSending] = React.useState<{ row: OverdueInvoice; level: number } | null>(null)
  const [notice, setNotice] = React.useState<string | null>(null)
  const [letter, setLetter] = React.useState(newLetterChoice)
  const letterRef = React.useRef(letter)
  letterRef.current = letter
  // One object per window: the composer reads the draft again whenever it changes, over what was typed.
  const emailApi = React.useMemo(
    () => (sending ? reminderEmailApi(sending.level, () => (letterRef.current.attach ? letterBody(letterRef.current) : null)) : null),
    [sending],
  )

  const downloadLetter = async (row: OverdueInvoice) => {
    if (!row.last_letter_id) return
    try {
      saveBlob(await dunningApi.sentLetter(row.last_letter_id), `reminder-${row.number ?? row.id}.pdf`)
    } catch (e) {
      setError(errorText(e, t('ov.letter.failed')))
    }
  }

  const load = React.useCallback(async () => {
    try {
      const data = await dunningApi.overdue()
      setRows(data.invoices)
      setSettings(data.settings)
      setError(null)
    } catch (e) {
      setError(errorText(e, t('ov.loadFailed')))
    }
  }, [t])
  React.useEffect(() => {
    void load()
  }, [load])

  const canSend = can('invoices.edit')
  return (
    <div className="space-y-4" data-testid="overdue-tab">
      {error && (
        <p role="alert" className="text-sm text-status-error">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="text-sm text-status-success" data-testid="overdue-notice">
          {notice}
        </p>
      )}
      {settings && <TimingPanel settings={settings} canEdit={can('company.settings.edit')} onSaved={(s) => { setSettings(s); void load() }} />}
      {rows && rows.length === 0 && (
        <p className="text-sm text-text-secondary" data-testid="overdue-empty">
          {WORDS.empty}
        </p>
      )}
      {rows && rows.length > 0 && (
        <div className="overflow-x-auto">
          <table className="phone-cards w-full text-sm" data-testid="overdue-list">
            <thead>
              <tr className="border-b border-border text-left text-xs text-text-tertiary">
                <th className="py-1.5">{t('docs.colNumber')}</th>
                <th>{t('docs.colCustomer')}</th>
                <th>{t('docs.colDue')}</th>
                <th className="text-right">{t('ov.colDaysLate')}</th>
                <th className="text-right">{t('docs.colOpen')}</th>
                <th className="pl-4">{t('ov.colReminders')}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const level = offeredLevel(r)
                return (
                  <tr key={r.id} className={`border-b border-border ${ROW}`} data-testid="overdue-row">
                    <td data-primary className="py-1.5">
                      <Link href={`/invoices/${r.id}`} className={`text-accent hover:underline ${ROW_LINK}`}>
                        {r.number ?? t('docs.draft')}
                      </Link>
                    </td>
                    <td data-wide>{r.customer_name ?? NO_VALUE}</td>
                    <td data-label={t('docs.colDue')}>{shortDate(r.due_date)}</td>
                    <td data-label={t('ov.colDaysLate')} className="text-right tabular-nums">{r.days_overdue}</td>
                    <td data-label={t('docs.colOpen')} className="text-right tabular-nums">{formatMoney(r.open, r.currency)}</td>
                    <td data-wide className="pl-4 text-xs text-text-secondary max-md:pl-0">
                      {t(LEVEL_KEYS[r.level] as MessageKey)}
                      {r.last_sent_at ? ` · ${shortDate(r.last_sent_at.slice(0, 10))}` : ''}
                      {r.last_letter_id && (
                        <button type="button" data-testid="sent-letter" onClick={() => void downloadLetter(r)} className={`ml-1 text-accent hover:underline ${ROW_ABOVE}`}>
                          {t('ov.letter.last')}
                        </button>
                      )}
                      {r.suggested_level ? (
                        <span className="ml-1 rounded bg-status-warning/15 px-1 text-status-warning" data-testid="reminder-due">
                          {t('ov.due', { level: r.suggested_level })}
                        </span>
                      ) : null}
                    </td>
                    <td className={`text-right ${ROW_ABOVE}`}>
                      <Button
                        size="sm"
                        variant={r.suggested_level ? 'primary' : 'secondary'}
                        className={cn('h-7 px-2 text-xs')}
                        disabled={!canSend}
                        title={canSend ? undefined : WORDS.noEdit}
                        onClick={() => {
                          setLetter(newLetterChoice())
                          setSending({ row: r, level })
                        }}
                        data-testid="send-reminder"
                      >
                        <Mail className="h-3.5 w-3.5" /> {t('ov.send', { level })}
                      </Button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          {!canSend && (
            <p className="mt-2 text-xs text-text-tertiary" data-testid="send-reminder-reason">
              {WORDS.noEdit}
            </p>
          )}
        </div>
      )}
      {sending && emailApi && (
        <EmailComposer
          key={`${sending.row.id}-${sending.level}`}
          quote={{ id: sending.row.id, number: sending.row.number }}
          open
          onOpenChange={(o) => !o && setSending(null)}
          noun="reminder"
          emailApi={emailApi}
          extra={<ReminderLetterFields invoiceId={sending.row.id} level={sending.level} value={letter} onChange={setLetter} />}
          extraWhy={letter.attach && !letterDateOk(letter) ? t('ov.letter.needsDate') : null}
          description={t('ov.emailDescription', { level: sending.level })}
          onQueued={() => {
            setSending(null)
            setNotice(t('ov.queued', { level: sending.level, number: sending.row.number ?? t('ov.theInvoice') }))
            window.setTimeout(() => void load(), 4000)
          }}
        />
      )}
    </div>
  )
}

/** When reminders become due, and the yearly interest the later ones may name. */
function TimingPanel({ settings, canEdit, onSaved }: { settings: DunningSettings; canEdit: boolean; onSaved: (s: DunningSettings) => void }) {
  const t = useT()
  const noSettings = t('ov.noSettings')
  const [days, setDays] = React.useState<[string, string, string]>([String(settings.level1_days), String(settings.level2_days), String(settings.level3_days)])
  const [rate, setRate] = React.useState(settings.interest_rate ?? '')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [saved, setSaved] = React.useState(false)
  const set = (i: number, value: string) => setDays((d) => d.map((v, k) => (k === i ? value : v)) as [string, string, string])

  const save = async () => {
    setBusy(true)
    setError(null)
    setSaved(false)
    try {
      const next = await dunningApi.saveSettings({
        level1_days: Number(days[0]),
        level2_days: Number(days[1]),
        level3_days: Number(days[2]),
        interest_rate: rate.trim() === '' ? null : rate.trim().replace(',', '.'),
      })
      onSaved(next)
      setSaved(true)
    } catch (e) {
      setError(errorText(e, t('ov.saveFailed')))
    } finally {
      setBusy(false)
    }
  }

  return (
    <details className="rounded border border-border p-3" data-testid="dunning-timing">
      <summary className="cursor-pointer text-sm font-semibold text-text-primary">{t('ov.timingTitle')}</summary>
      <p className="mt-2 text-xs text-text-secondary">
        {t('ov.timingText')}
      </p>
      <div className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[0, 1, 2].map((i) => (
          <Field key={i} label={t('ov.after', { n: i + 1 })}>
            <input
              aria-label={t('ov.afterAria', { n: i + 1 })}
              inputMode="numeric"
              className={fieldClass}
              value={days[i]}
              disabled={!canEdit}
              onChange={(e) => set(i, e.target.value)}
            />
          </Field>
        ))}
        <Field label={t('ov.interest')}>
          <input aria-label={t('ov.interestAria')} data-plain inputMode="decimal" className={fieldClass} value={rate} disabled={!canEdit} onChange={(e) => setRate(e.target.value)} />
        </Field>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={() => void save()} disabled={!canEdit || busy} title={canEdit ? undefined : noSettings} data-testid="save-timing">
          {busy ? t('quote.saving') : t('common.save')}
        </Button>
        {!canEdit && <span className="text-xs text-text-tertiary">{noSettings}</span>}
        {saved && <span className="text-xs text-status-success">{t('ov.saved')}</span>}
        {error && (
          <span role="alert" className="text-xs text-status-error">
            {error}
          </span>
        )}
      </div>
    </details>
  )
}
