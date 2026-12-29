/** Receipts (RC1): the API calls and their types. */

import useSWR from 'swr'
import { api } from '@/lib/api'
import { useCompanyStore } from '@/stores/company-store'
import type { components } from '@/types/api.gen'

type S = components['schemas']

export type Receipt = S['ReceiptOut']
export type ReceiptList = S['ReceiptList']
export type ReceiptVat = S['ReceiptVat']
export type PaidBy = NonNullable<Receipt['paid_by']>

export const PAID_BY: readonly PaidBy[] = ['company_card', 'cash', 'own_pocket']

/** What a file chooser offers. HEIC is left out so that an iPhone hands over a JPEG. */
export const FILE_ACCEPT = 'image/jpeg,image/png,image/webp,application/pdf'

/**
 * Typed money to the wire form: "1.234,50" and "1234.50" both mean 1234.50.
 * Text only, no arithmetic; the server judges the number.
 */
export function toWireAmount(typed: string): string {
  const text = typed.replace(/\s/g, '')
  return text.includes(',') ? text.replace(/\./g, '').replace(',', '.') : text
}

export interface UploadFields {
  amount: string
  projectId: string | null
  note: string
  paidBy: PaidBy | ''
}

export const receiptsApi = {
  upload: (file: File, fields: UploadFields) => {
    const body = new FormData()
    body.append('file', file)
    body.append('amount', toWireAmount(fields.amount))
    if (fields.projectId) body.append('project_id', fields.projectId)
    if (fields.note.trim()) body.append('note', fields.note.trim())
    if (fields.paidBy) body.append('paid_by', fields.paidBy)
    return api.upload<Receipt>('/receipts', body)
  },
  update: (id: string, body: S['ReceiptUpdate']) => api.patch<Receipt>(`/receipts/${id}`, body),
  remove: (id: string) => api.delete<void>(`/receipts/${id}`),
  link: (id: string, download = false) =>
    api.get<S['ReceiptLink']>(`/receipts/${id}/link${download ? '?download=true' : ''}`),
  book: (id: string, body: S['ReceiptBook']) => api.post<Receipt>(`/receipts/${id}/book`, body),
  attach: (id: string, body: S['ReceiptAttach']) => api.post<Receipt>(`/receipts/${id}/attach`, body),
  done: (id: string) => api.post<Receipt>(`/receipts/${id}/done`, {}),
  reopen: (id: string) => api.post<Receipt>(`/receipts/${id}/reopen`, {}),
  paidBack: (id: string, paid_back: boolean) => api.post<Receipt>(`/receipts/${id}/paid-back`, { paid_back }),
}

/** A GET that belongs to the company on screen: the key changes when it does. */
export function useCompanyGet<T>(path: string | null) {
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  return useSWR<T>(companyId && path ? [path, companyId] : null, ([url]: [string]) => api.get<T>(url))
}
