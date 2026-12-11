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
import { ROW, ROW_LINK } from '@/components/shared/row-link'
import { dunningApi, reminderEmailApi, shortDate, type DunningSettings, type OverdueInvoice } from './invoice-api'

/** The words of this screen, in one place so they can be translated together. */
const WORDS = {
  empty: 'No invoice is overdue. An invoice shows up here the day after its due date, until it is paid or credited.',
  noEdit: 'Sending a reminder needs the invoice editing permission (owner, admin or producer).',
  noSettings: 'Changing the reminder times needs the company settings permission (owner or admin).',
}

const LEVEL_NAMES = ['No reminder yet', 'Reminder 1 sent', 'Reminder 2 sent', 'Reminder 3 sent']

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
  const { can } = usePermissions()
  const [rows, setRows] = React.useState<OverdueInvoice[] | null>(null)
  const [settings, setSettings] = React.useState<DunningSettings | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [sending, setSending] = React.useState<{ row: OverdueInvoice; level: number } | null>(null)
  const [notice, setNotice] = React.useState<string | null>(null)

  const load = React.useCallback(async () => {
    try {
      const data = await dunningApi.overdue()
      setRows(data.invoices)
      setSettings(data.settings)
      setError(null)
    } catch (e) {
      setError(errorText(e, 'The overdue invoices could not be loaded. Reload the page.'))
    }
  }, [])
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
          <table className="w-full text-sm" data-testid="overdue-list">
            <thead>
              <tr className="border-b border-border text-left text-xs text-text-tertiary">
                <th className="py-1.5">Number</th>
                <th>Customer</th>
                <th>Due</th>
                <th className="text-right">Days late</th>
                <th className="text-right">Open</th>
                <th className="pl-4">Reminders</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const level = offeredLevel(r)
                return (
                  <tr key={r.id} className={`border-b border-border ${ROW}`} data-testid="overdue-row">
                    <td className="py-1.5">
                      <Link href={`/invoices/${r.id}`} className={`text-accent hover:underline ${ROW_LINK}`}>
                        {r.number ?? 'Draft'}
                      </Link>
                    </td>
                    <td>{r.customer_name ?? NO_VALUE}</td>
                    <td>{shortDate(r.due_date)}</td>
                    <td className="text-right tabular-nums">{r.days_overdue}</td>
                    <td className="text-right tabular-nums">{formatMoney(r.open, r.currency)}</td>
                    <td className="pl-4 text-xs text-text-secondary">
                      {LEVEL_NAMES[r.level]}
                      {r.last_sent_at ? ` · ${shortDate(r.last_sent_at.slice(0, 10))}` : ''}
                      {r.suggested_level ? (
                        <span className="ml-1 rounded bg-status-warning/15 px-1 text-status-warning" data-testid="reminder-due">
                          Reminder {r.suggested_level} is due
                        </span>
                      ) : null}
                    </td>
                    <td className="text-right">
                      <Button
                        size="sm"
                        variant={r.suggested_level ? 'primary' : 'secondary'}
                        className={cn('h-7 px-2 text-xs')}
                        disabled={!canSend}
                        title={canSend ? undefined : WORDS.noEdit}
                        onClick={() => setSending({ row: r, level })}
                        data-testid="send-reminder"
                      >
                        <Mail className="h-3.5 w-3.5" /> Send reminder {level}…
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
      {sending && (
        <EmailComposer
          key={`${sending.row.id}-${sending.level}`}
          quote={{ id: sending.row.id, number: sending.row.number }}
          open
          onOpenChange={(o) => !o && setSending(null)}
          noun="reminder"
          emailApi={reminderEmailApi(sending.level)}
          description={`This is the invoice's stored PDF, exactly as it was finalized. It goes with reminder ${sending.level}. Check the message and send it. Closing this window sends nothing.`}
          onQueued={() => {
            setSending(null)
            setNotice(`Reminder ${sending.level} for ${sending.row.number ?? 'the invoice'} is queued. The list shows it once the mail server has accepted it.`)
            window.setTimeout(() => void load(), 4000)
          }}
        />
      )}
    </div>
  )
}

/** When reminders become due, and the yearly interest the later ones may name. */
function TimingPanel({ settings, canEdit, onSaved }: { settings: DunningSettings; canEdit: boolean; onSaved: (s: DunningSettings) => void }) {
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
      setError(errorText(e, 'The reminder times could not be saved. Try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <details className="rounded border border-border p-3" data-testid="dunning-timing">
      <summary className="cursor-pointer text-sm font-semibold text-text-primary">Reminder times and interest</summary>
      <p className="mt-2 text-xs text-text-secondary">
        Days after the due date at which reminder 1, 2 and 3 become due. If you enter a yearly interest rate, reminders 2 and 3 name the interest on what is open; it is not charged on any document. Leave it empty to not mention interest.
      </p>
      <div className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[0, 1, 2].map((i) => (
          <Field key={i} label={`Reminder ${i + 1} after (days)`}>
            <input
              aria-label={`Reminder ${i + 1} after days`}
              inputMode="numeric"
              className={fieldClass}
              value={days[i]}
              disabled={!canEdit}
              onChange={(e) => set(i, e.target.value)}
            />
          </Field>
        ))}
        <Field label="Yearly interest (%)">
          <input aria-label="Yearly interest percent" inputMode="decimal" className={fieldClass} value={rate} disabled={!canEdit} onChange={(e) => setRate(e.target.value)} />
        </Field>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={() => void save()} disabled={!canEdit || busy} title={canEdit ? undefined : WORDS.noSettings} data-testid="save-timing">
          {busy ? 'Saving…' : 'Save'}
        </Button>
        {!canEdit && <span className="text-xs text-text-tertiary">{WORDS.noSettings}</span>}
        {saved && <span className="text-xs text-status-success">Saved.</span>}
        {error && (
          <span role="alert" className="text-xs text-status-error">
            {error}
          </span>
        )}
      </div>
    </details>
  )
}
