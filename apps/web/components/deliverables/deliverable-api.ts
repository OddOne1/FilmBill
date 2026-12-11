/** Deliverables and review rounds (D278): the API calls and their types. */

import { api } from '@/lib/api'
import type { components } from '@/types/api.gen'

type S = components['schemas']

export type Deliverable = S['DeliverableOut']
export type DeliverableRound = S['RoundOut']
export type DeliverableStatus = Deliverable['status']

export const deliverablesApi = {
  list: (projectId: string, includeArchived = false) =>
    api.get<S['DeliverableList']>(`/projects/${projectId}/deliverables${includeArchived ? '?include_archived=true' : ''}`),
  create: (projectId: string, body: S['DeliverableCreate']) => api.post<Deliverable>(`/projects/${projectId}/deliverables`, body),
  update: (id: string, body: S['DeliverableUpdate']) => api.patch<Deliverable>(`/deliverables/${id}`, body),
  sendRound: (id: string, body: S['RoundSend']) => api.post<Deliverable>(`/deliverables/${id}/rounds`, body),
  closeRound: (id: string, number: number, body: S['RoundClose']) => api.post<Deliverable>(`/deliverables/${id}/rounds/${number}/close`, body),
  delivered: (id: string, body: S['DeliveredRequest']) => api.post<Deliverable>(`/deliverables/${id}/delivered`, body),
}
