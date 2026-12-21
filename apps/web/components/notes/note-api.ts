/** Notes and @mentions (N1): the API calls and their types. */

import { api } from '@/lib/api'
import type { components } from '@/types/api.gen'

type S = components['schemas']

export type Note = S['NoteResponse']
export type NotePart = S['NotePart']
export type NotePerson = S['NotePerson']

export interface NoteFilter {
  stopId?: string
  dayId?: string
  projectLevel?: boolean
}

export const noteApi = {
  list: (projectId: string, filter: NoteFilter = {}) => {
    const params = new URLSearchParams()
    if (filter.stopId) params.set('stop_id', filter.stopId)
    if (filter.dayId) params.set('day_id', filter.dayId)
    if (filter.projectLevel) params.set('project_level', 'true')
    const query = params.toString()
    return api.get<S['NoteList']>(`/projects/${projectId}/notes${query ? `?${query}` : ''}`)
  },
  people: (projectId: string, managementOnly: boolean) =>
    api.get<S['NotePeople']>(`/projects/${projectId}/notes/people${managementOnly ? '?management_only=true' : ''}`),
  create: (projectId: string, body: S['NoteCreate']) => api.post<Note>(`/projects/${projectId}/notes`, body),
  update: (projectId: string, id: string, body: S['NoteUpdate']) => api.patch<Note>(`/projects/${projectId}/notes/${id}`, body),
  remove: (projectId: string, id: string) => api.post<void>(`/projects/${projectId}/notes/${id}/remove`, {}),
}

/** A mention typed as `@Name` in the box, and the person it stands for. */
export interface Mention {
  id: string
  name: string
}

/**
 * The text the API stores: each `@Name` the person picked becomes `@[id]`.
 * Longest names first, so "@Anna Maria" is not eaten by "@Anna". A name the
 * person typed by hand (no pick) stays plain text, which the server accepts.
 */
export function toStoredBody(text: string, mentions: readonly Mention[]): string {
  let out = text
  const ordered = [...mentions].sort((a, b) => b.name.length - a.name.length)
  for (const person of ordered) {
    out = out.split(`@${person.name}`).join(`@[${person.id}]`)
  }
  return out
}

/** The reverse, for editing: tokens back to `@Name`, and who they were. */
export function fromParts(parts: readonly NotePart[]): { text: string; mentions: Mention[] } {
  const mentions: Mention[] = []
  const text = parts
    .map((part) => {
      if (part.kind === 'mention' && part.user_id) {
        if (!mentions.some((m) => m.id === part.user_id)) mentions.push({ id: part.user_id, name: part.text })
        return `@${part.text}`
      }
      return part.text
    })
    .join('')
  return { text, mentions }
}
