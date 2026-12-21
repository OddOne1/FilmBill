/** Tasks (N2): the API calls and their types. */

import { api } from '@/lib/api'
import type { components } from '@/types/api.gen'

type S = components['schemas']

export type Task = S['TaskResponse']
export type TaskList = S['TaskList']
export type TaskPerson = S['TaskPerson']
export type MyTasks = S['MyTasks']
export type TaskUpdateBody = S['TaskUpdate']
export type ProjectReminder = S['ProjectReminderResponse']
export type CompanyReminder = S['CompanyReminderResponse']

export const taskApi = {
  list: (projectId: string) => api.get<TaskList>(`/projects/${projectId}/tasks`),
  people: (projectId: string) => api.get<S['TaskPeople']>(`/projects/${projectId}/tasks/people`),
  create: (projectId: string, body: S['TaskCreate']) => api.post<Task>(`/projects/${projectId}/tasks`, body),
  update: (projectId: string, id: string, body: TaskUpdateBody) => api.patch<Task>(`/projects/${projectId}/tasks/${id}`, body),
  done: (projectId: string, id: string) => api.post<Task>(`/projects/${projectId}/tasks/${id}/done`, {}),
  reopen: (projectId: string, id: string) => api.post<Task>(`/projects/${projectId}/tasks/${id}/reopen`, {}),
  remove: (projectId: string, id: string) => api.post<void>(`/projects/${projectId}/tasks/${id}/remove`, {}),
  starter: (projectId: string) => api.post<S['StarterResult']>(`/projects/${projectId}/tasks/starter`, {}),
  mine: (limit: number, projectId?: string) =>
    api.get<MyTasks>(`/tasks/mine?limit=${limit}${projectId ? `&project_id=${projectId}` : ''}`),
  projectReminder: (projectId: string) => api.get<ProjectReminder>(`/projects/${projectId}/task-reminders`),
  saveProjectReminder: (projectId: string, body: S['ReminderSettingsUpdate']) =>
    api.put<ProjectReminder>(`/projects/${projectId}/task-reminders`, body),
  companyReminder: () => api.get<CompanyReminder>('/company/task-reminders'),
  saveCompanyReminder: (body: S['ReminderSettingsUpdate']) => api.put<CompanyReminder>('/company/task-reminders', body),
}

/** `YYYY-MM-DD` of a local calendar day (no time zone arithmetic: a due date is a date). */
export function isoDay(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${date.getFullYear()}-${month}-${day}`
}

/** The date chips of the task editor: today, tomorrow, the next Friday. */
export function dateChips(now: Date = new Date()): { key: 'today' | 'tomorrow' | 'friday'; value: string }[] {
  const at = (days: number) => {
    const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() + days)
    return isoDay(d)
  }
  // Next Friday is the Friday after today, never today itself.
  const untilFriday = ((5 - now.getDay() + 7) % 7) || 7
  return [
    { key: 'today', value: at(0) },
    { key: 'tomorrow', value: at(1) },
    { key: 'friday', value: at(untilFriday) },
  ]
}
