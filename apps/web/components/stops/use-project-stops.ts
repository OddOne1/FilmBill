'use client'

import * as React from 'react'
import { api } from '@/lib/api'
import type { ProjectStopList } from '@/types'

/**
 * The stops of one project, loaded once and reloaded after any change
 * (`reload`). `data` is null until the first answer; a failed load leaves it
 * null and sets `failed`, so a screen can say so instead of showing "no stops".
 */
export function useProjectStops(projectId: string, enabled = true, includeRetired = false) {
  const [data, setData] = React.useState<ProjectStopList | null>(null)
  const [failed, setFailed] = React.useState(false)
  const reload = React.useCallback(async () => {
    try {
      const suffix = includeRetired ? '?include_retired=true' : ''
      setData(await api.get<ProjectStopList>(`/projects/${projectId}/stops${suffix}`))
      setFailed(false)
    } catch {
      setFailed(true)
    }
  }, [projectId, includeRetired])
  React.useEffect(() => {
    if (enabled) void reload()
  }, [enabled, reload])
  return { data, failed, reload }
}
