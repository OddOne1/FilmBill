'use client'

import * as React from 'react'
import { useRouter } from 'next/navigation'
import { api, ApiError } from '@/lib/api'
import { DeleteDialog } from '@/components/ui/delete-dialog'
import type { Project } from '@/types'

type DeleteCheck = { can_delete: boolean; blockers: string[]; removes: string[] }

/**
 * Delete project: only while nothing in it has to be kept. The server says
 * what stands in the way (a finalized document, a released call sheet, a
 * booked cost) and what would go with it; when something stands in the way
 * the window offers Archive instead and says why.
 */
export function DeleteProject({ project, onArchive }: { project: Project; onArchive: () => Promise<void> }) {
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
      setError(err instanceof ApiError ? err.detail : 'Could not check whether the project can be deleted. Try again.')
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
        Delete project…
      </button>
      <span className="ml-3 text-xs text-text-tertiary">
        Only possible while nothing in it has to be kept. Otherwise archive it.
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
          title={check.can_delete ? `Delete “${project.name}”?` : `“${project.name}” cannot be deleted`}
          description={
            check.can_delete
              ? 'The project and everything below is deleted for good. Contacts, locations and the catalog are not touched. Its project number is not used again. The deletion is recorded in the audit log.'
              : 'Deleting would remove records that have to be kept:'
          }
          details={check.removes}
          blocked={check.can_delete ? undefined : check.blockers}
          alternative={project.status === 'archived' ? undefined : { label: 'Archive instead', onClick: onArchive }}
          onConfirm={async () => {
            await api.post(`/projects/${project.id}/discard`, {})
            router.push('/projects')
          }}
        />
      )}
    </div>
  )
}
