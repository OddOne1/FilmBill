'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { AlertTriangle } from 'lucide-react'
import { Button } from './button'
import { ApiError } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'

/**
 * The confirmation before something is deleted.
 *
 * One window for every delete in the app so that they all say the same
 * things in the same order: what is deleted, what goes with it, what stays,
 * and, when it cannot be deleted, why and what to do instead (17c: a button
 * that cannot be used says why). A refusal from the server is shown inside
 * the window, in the server's words.
 */
export function DeleteDialog({
  open,
  onOpenChange,
  title,
  description,
  details,
  blocked,
  alternative,
  confirmLabel,
  onConfirm,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  description: string
  /** What goes with it, one short line each. */
  details?: string[]
  /** Why it cannot be deleted. While there are reasons, there is no Delete button. */
  blocked?: string[]
  /** What to do instead when it cannot be deleted (Archive). */
  alternative?: { label: string; onClick: () => void | Promise<void> }
  confirmLabel?: string
  /** Delete it. A thrown error is shown in the window and nothing closes. */
  onConfirm: () => Promise<void>
}) {
  const t = useT()
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  React.useEffect(() => {
    if (open) setError(null)
  }, [open])

  const run = async (action: () => void | Promise<void>) => {
    setBusy(true)
    setError(null)
    try {
      await action()
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : t('common.retry'))
      setBusy(false)
      return
    }
    setBusy(false)
    onOpenChange(false)
  }

  const cannot = !!blocked && blocked.length > 0

  return (
    <Dialog.Root open={open} onOpenChange={(next) => !busy && onOpenChange(next)}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(30rem,94vw)] -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-bg-secondary p-5 shadow-xl">
          <div className="flex gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-status-error/10">
              <AlertTriangle className="h-4 w-4 text-status-error" />
            </div>
            <div className="min-w-0 flex-1 space-y-2">
              <Dialog.Title className="text-sm font-semibold text-text-primary">{title}</Dialog.Title>
              <Dialog.Description className="text-sm leading-relaxed text-text-secondary">{description}</Dialog.Description>
              {cannot && (
                <ul className="list-disc space-y-1 pl-4 text-sm text-text-primary" data-testid="delete-blockers">
                  {blocked!.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              )}
              {!cannot && details && details.length > 0 && (
                <ul className="list-disc space-y-0.5 pl-4 text-sm text-text-primary" data-testid="delete-details">
                  {details.map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              )}
              {error && (
                <p role="alert" className="text-sm text-status-error">
                  {error}
                </p>
              )}
            </div>
          </div>
          <div className="mt-4 flex items-center justify-end gap-2">
            <Button size="sm" variant="secondary" onClick={() => onOpenChange(false)} disabled={busy}>
              {cannot ? t('common.close') : t('common.cancel')}
            </Button>
            {cannot && alternative && (
              <Button size="sm" onClick={() => void run(alternative.onClick)} loading={busy} data-testid="delete-alternative">
                {alternative.label}
              </Button>
            )}
            {!cannot && (
              <Button
                size="sm"
                variant="destructive"
                loading={busy}
                data-testid="confirm-delete"
                onClick={() => void run(onConfirm)}
              >
                {confirmLabel ?? t('common.delete')}
              </Button>
            )}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
