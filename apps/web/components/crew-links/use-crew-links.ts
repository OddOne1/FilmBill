'use client'

import useSWR from 'swr'
import { api } from '@/lib/api'
import { useCompanyStore } from '@/stores/company-store'
import type { CrewLinkChip } from '@/types'

/**
 * The chips of one project: who was asked, how, and what they answered.
 *
 * One request for the whole project, shared by every strip on the page (SWR
 * keys it). Reading needs `projects.view` and `parties.view`; a member who
 * lacks either gets a 404 and simply sees no chips, so a failure is not an
 * error banner here.
 */
export function useCrewLinks(projectId: string) {
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const { data, mutate } = useSWR<{ chips: CrewLinkChip[] }>(
    companyId ? ['crew-links', projectId, companyId] : null,
    () => api.get<{ chips: CrewLinkChip[] }>(`/projects/${projectId}/crew-links`),
    { shouldRetryOnError: false },
  )
  const byAssignment = new Map<string, CrewLinkChip>((data?.chips ?? []).map((chip) => [chip.assignment_id, chip]))
  return { chipFor: (assignmentId: string) => byAssignment.get(assignmentId) ?? null, loaded: Boolean(data), refresh: () => mutate() }
}
