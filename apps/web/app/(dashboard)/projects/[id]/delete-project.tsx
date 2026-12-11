'use client'

import * as React from 'react'
import { useRouter } from 'next/navigation'
import { api, ApiError } from '@/lib/api'
import { DeleteDialog } from '@/components/ui/delete-dialog'
import type { Project } from '@/types'
import { useT } from '@/components/shared/i18n-provider'

type DeleteCheck = { can_delete: boolean; blockers: string[]; removes: string[] }

/**
 * Delete project: only while nothing in it has to be kept. The server says
 * what stands in the way (a finalized document, a released call sheet, a
 * booked cost) and what would go with it; when something stands in the way
 * the window offers Archive instead and says why.
 */
export function DeleteProject({ project, onArchive }: { project: Project; onArchive: () => Promise<void> }) {
  const t = useT()
  const router = useRouter()
  const [check, setCheck] = React.useState<DeleteCheck | null>(null)
  const [open, setOpen] = React.useState(false)
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const start = async () => {
    setBusy(true)
    setError(null)
    try {
      setCheck(await api.get<DeleteCheck>(`/projects/${project.id}/delete-check`))
      setOpen(true)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('projects.deleteCheckFailed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mt-6 border-t border-border pt-4 sm:col-span-2">
      <button
        type="button"
        onClick={() => void start()}
        disabled={busy}
        className="rounded-md border border-border px-3 py-1.5 text-sm text-status-error hover:bg-bg-hover disabled:opacity-50"
        data-testid="delete-project"
      >
        {t('projects.deleteButton')}
      </button>
      <span className="ml-3 text-xs text-text-tertiary">
        {t('projects.deleteHint')}
      </span>
      {error && (
        <p role="alert" className="mt-2 text-xs text-danger">
          {error}
        </p>
      )}
      {check && (
        <DeleteDialog
          open={open}
          onOpenChange={setOpen}
          title={
            check.can_delete
              ? t('projects.deleteTitle', { name: project.name })
              : t('projects.cannotDeleteTitle', { name: project.name })
          }
          description={check.can_delete ? t('projects.deleteText') : t('projects.cannotDeleteText')}
          details={check.removes}
          blocked={check.can_delete ? undefined : check.blockers}
          alternative={project.status === 'archived' ? undefined : { label: t('projects.archiveInstead'), onClick: onArchive }}
          onConfirm={async () => {
            await api.post(`/projects/${project.id}/discard`, {})
            router.push('/projects')
          }}
        />
      )}
    </div>
  )
}
