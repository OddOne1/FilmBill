'use client'

import * as React from 'react'
import { useT } from '@/components/shared/i18n-provider'
import type { components } from '@/types/api.gen'
import { api } from '@/lib/api'
import type { EmailApi, Sendable } from '../quotes/quote-email'

type Sheet = components['schemas']['InvoiceOvertimeSheet']

/**
 * An invoice's send window (DD6d): the approved overtime sheets on the invoice
 * can go with it, ticked unless taken off. Returns the calls to send with and
 * the fields to show in the window.
 */
export function useOvertimeAttachments<T extends Sendable>(docApi: EmailApi<T>, invoiceId: string | null) {
  const t = useT()
  const [sheets, setSheets] = React.useState<Sheet[]>([])
  const [leftOut, setLeftOut] = React.useState<string[]>([])
  const chosen = React.useRef<string[]>([])
  chosen.current = sheets.filter((s) => !leftOut.includes(s.id)).map((s) => s.id)

  React.useEffect(() => {
    setSheets([])
    setLeftOut([])
    if (!invoiceId) return
    let live = true
    Promise.resolve(api.get<Sheet[]>(`/invoices/${invoiceId}/overtime-sheets`))
      .then((list) => live && Array.isArray(list) && setSheets(list))
      // Without the list the invoice still goes out on its own; this never blocks (17c).
      .catch(() => {})
    return () => {
      live = false
    }
  }, [invoiceId])

  // One object per document: the window reads its draft again when this changes.
  const emailApi = React.useMemo<EmailApi<T>>(
    () => ({
      ...docApi,
      sendEmail: (id, body) =>
        docApi.sendEmail(id, chosen.current.length > 0 ? { ...body, overtime_sheet_ids: chosen.current } : body),
    }),
    [docApi],
  )

  const extra =
    sheets.length === 0 ? null : (
      <fieldset data-testid="overtime-attach" className="space-y-1 rounded border border-border p-2 text-xs">
        {sheets.map((sheet) => (
          <label key={sheet.id} className="flex items-center gap-1.5 text-text-primary">
            <input
              type="checkbox"
              checked={!leftOut.includes(sheet.id)}
              onChange={(e) => setLeftOut((out) => (e.target.checked ? out.filter((id) => id !== sheet.id) : [...out, sheet.id]))}
            />
            {t('inv.attachOvertime', { title: sheet.title })}
          </label>
        ))}
      </fieldset>
    )

  return { emailApi, extra }
}
