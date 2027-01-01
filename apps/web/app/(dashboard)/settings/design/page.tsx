'use client'

import * as React from 'react'
import { useUrlParam } from '@/lib/use-url-state'
import { LayoutTemplate } from 'lucide-react'
import { cn } from '@/lib/utils'
import { usePermissions } from '@/hooks/use-permissions'
import { designApi, errorText, type Catalog } from '@/components/design/design-api'
import { ThemesTab } from '@/components/design/themes-tab'
import { DocumentsTab } from '@/components/design/documents-tab'
import { EmailsTab } from '@/components/design/emails-tab'
import { useT } from '@/components/shared/i18n-provider'
import { PhoneHint } from '@/components/shared/phone-hint'

type Tab = 'themes' | 'documents' | 'emails'

/**
 * Settings → Branding → Design (D1): the company's document themes, the
 * layouts of its documents and call sheets (one list, C1 and DD2) and the
 * layouts of the emails they are sent with (DD4).
 *
 * `design.view` (everybody but the tax advisor) shows it; `design.edit`
 * (owner, admin, producer) changes it. Without edit everything is there to
 * look at and the page says why nothing can be changed (rule 17c).
 */
export default function DesignPage() {
  const t = useT()
  const { can, loaded } = usePermissions()
  const canView = loaded && can('design.view')
  const canEdit = loaded && can('design.edit')
  // UI-3 part 5: the tab is held in the address. `layouts` was the call sheet
  // layouts' own tab; its address opens Documents on a call sheet layout.
  const [address, setTab] = useUrlParam<Tab | 'layouts'>('tab', 'themes', { allowed: ['themes', 'layouts', 'documents', 'emails'] })
  const tab: Tab = address === 'layouts' ? 'documents' : address
  const [catalog, setCatalog] = React.useState<Catalog | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const dirty = React.useRef(false)

  React.useEffect(() => {
    if (!canView) return
    designApi
      .catalog()
      .then(setCatalog)
      .catch((e) => setError(errorText(e, t('dz.loadFailed'))))
  }, [canView, t])

  const switchTo = (next: Tab) => {
    if (next === tab) return
    if (dirty.current && !window.confirm(t('dz.leavePage'))) return
    dirty.current = false
    setTab(next)
  }

  return (
    <div className="space-y-5 p-4 md:p-6">
      <PhoneHint />
      <div className="flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-accent-muted">
          <LayoutTemplate className="h-5 w-5 text-accent" />
        </div>
        <div className="flex-1">
          <h1 className="text-lg font-semibold text-text-primary">{t('settings.nav.design')}</h1>
          <p className="text-sm text-text-secondary">
            {t('dz.subtitle')}
          </p>
        </div>
      </div>

      {loaded && !canView && (
        <p className="rounded border border-border bg-bg-secondary px-3 py-2 text-sm text-text-secondary">
          {t('dz.noView')}
        </p>
      )}
      {canView && !canEdit && (
        <p className="rounded border border-border bg-bg-secondary px-3 py-2 text-sm text-text-secondary" data-testid="read-only-note">
          {t('dz.readOnly')}
        </p>
      )}
      {error && (
        <p role="alert" className="text-sm text-status-error">
          {error}
        </p>
      )}

      {canView && (
        <>
          <div role="tablist" aria-label={t('settings.nav.design')} className="flex gap-1 border-b border-border">
            {(
              [
                ['themes', t('dz.tab.themes')],
                ['documents', t('dz.tab.documents')],
                ['emails', t('dz.tab.emails')],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={tab === key}
                onClick={() => switchTo(key)}
                className={cn(
                  '-mb-px border-b-2 px-3 py-1.5 text-sm',
                  tab === key ? 'border-accent font-medium text-text-primary' : 'border-transparent text-text-secondary hover:text-text-primary',
                )}
              >
                {label}
              </button>
            ))}
          </div>
          {tab === 'documents' ? (
            <DocumentsTab
              canEdit={canEdit}
              canEditTexts={loaded && can('quotes.edit')}
              sheetCatalog={catalog}
              openCallSheets={address === 'layouts'}
              onDirtyChange={(d) => (dirty.current = d)}
            />
          ) : tab === 'emails' ? (
            <EmailsTab canEdit={canEdit} onDirtyChange={(d) => (dirty.current = d)} />
          ) : catalog ? (
            <ThemesTab catalog={catalog} canEdit={canEdit} />
          ) : (
            !error && <p className="text-sm text-text-tertiary">{t('common.loading')}</p>
          )}
        </>
      )}
    </div>
  )
}
