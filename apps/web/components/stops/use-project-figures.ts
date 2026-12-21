import * as React from 'react'
import { api } from '@/lib/api'
import type { ProjectFigures } from '@/types'

/**
 * The project's money figures from `GET /projects/{id}/stops/figures`: the
 * one request behind the Overview's money card and the figures per stop.
 * Every number arrives computed; nothing is added or compared here.
 * `reloadKey` changes whenever something that moves figures changed.
 */
export function useProjectFigures(projectId: string, reloadKey = '') {
  const [data, setData] = React.useState<ProjectFigures | null>(null)
  const [failed, setFailed] = React.useState(false)

  React.useEffect(() => {
    let cancelled = false
    api
      .get<ProjectFigures>(`/projects/${projectId}/stops/figures`)
      .then((answer) => {
        if (cancelled) return
        setData(answer)
        setFailed(false)
      })
      .catch(() => {
        if (!cancelled) setFailed(true)
      })
    return () => {
      cancelled = true
    }
  }, [projectId, reloadKey])

  return { data, failed }
}
