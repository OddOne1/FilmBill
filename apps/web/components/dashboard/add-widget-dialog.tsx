'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { Button } from '@/components/ui/button'
import { useT } from '@/components/shared/i18n-provider'
import { WIDGET_VIEWS } from '@/lib/dashboard/registry'
import type { DashboardCatalogueEntry } from '@/types'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  catalogue: DashboardCatalogueEntry[]
  onAdd: (entry: DashboardCatalogueEntry) => void
}

/** Lists only what this person may use (the server decides), each with a name
 *  and one sentence. The same widget can be added more than once. */
export function AddWidgetDialog({ open, onOpenChange, catalogue, onAdd }: Props) {
  const t = useT()
  const entries = catalogue.filter((entry) => WIDGET_VIEWS[entry.type])
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-full max-w-md -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-bg-secondary p-6 shadow-xl">
          <Dialog.Title className="text-sm font-semibold text-text-primary">{t('dashboard.addTitle')}</Dialog.Title>
          <Dialog.Description className="mt-1.5 text-sm text-text-tertiary">{t('dashboard.addText')}</Dialog.Description>
          <ul className="mt-4 space-y-2 max-h-[60vh] overflow-y-auto">
            {entries.map((entry) => {
              const view = WIDGET_VIEWS[entry.type]
              const Icon = view.icon
              return (
                <li key={entry.type} className="flex items-start gap-3 rounded-lg border border-border bg-bg-primary p-3">
                  <Icon className="mt-0.5 h-4 w-4 text-text-tertiary" aria-hidden />
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium text-text-primary">{t(view.title)}</p>
                    <p className="text-xs text-text-tertiary">{t(view.description)}</p>
                  </div>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => {
                      onAdd(entry)
                      onOpenChange(false)
                    }}
                    aria-label={t('dashboard.addNamed', { widget: t(view.title) })}
                  >
                    {t('dashboard.add')}
                  </Button>
                </li>
              )
            })}
          </ul>
          <div className="mt-5 flex justify-end">
            <Button variant="ghost" size="sm" onClick={() => onOpenChange(false)}>
              {t('dashboard.cancel')}
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
