'use client'

import * as React from 'react'
import { Loader2 } from 'lucide-react'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import { designApi, errorText, type MailPreview as Preview, type MailPreviewBody } from './design-api'
import { PREVIEW_DEBOUNCE_MS } from './preview-pane'

/** Widths in pixels of the frame the mail is shown in. */
export const MAIL_WIDTHS = { computer: 680, phone: 390 } as const
type Width = keyof typeof MAIL_WIDTHS

/**
 * The mail as the SERVER builds it, in a sandboxed frame: the browser draws
 * nothing of it itself. The phone width is real, so the mail's own narrow
 * layout applies. No mail program renders quite like a browser, which the note
 * says.
 */
export function MailPreview({ body, controls }: { body: MailPreviewBody; controls?: React.ReactNode }) {
  const t = useT()
  const [preview, setPreview] = React.useState<Preview | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [loading, setLoading] = React.useState(false)
  const [width, setWidth] = React.useState<Width>('computer')
  const sequence = React.useRef(0)
  const key = JSON.stringify(body)

  React.useEffect(() => {
    const mine = ++sequence.current
    const timer = window.setTimeout(() => {
      setLoading(true)
      designApi
        .mailPreview(body)
        .then((response) => {
          if (mine !== sequence.current) return
          setPreview(response)
          setError(null)
        })
        .catch((e) => {
          if (mine === sequence.current) setError(errorText(e, t('dz.p.failed')))
        })
        .finally(() => {
          if (mine === sequence.current) setLoading(false)
        })
    }, PREVIEW_DEBOUNCE_MS)
    return () => window.clearTimeout(timer)
    // `key` stands for `body`: a new object with the same content is no change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])

  return (
    <div className="flex flex-col gap-2" data-testid="mail-preview">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-medium text-text-secondary">{t('br.preview.title')}</span>
        {loading && <Loader2 className="h-3.5 w-3.5 animate-spin text-text-tertiary" aria-label={t('dz.p.updating')} />}
        <div role="radiogroup" aria-label={t('dz.m.width')} className="ml-auto flex gap-1">
          {(Object.keys(MAIL_WIDTHS) as Width[]).map((option) => (
            <button
              key={option}
              type="button"
              role="radio"
              aria-checked={width === option}
              onClick={() => setWidth(option)}
              className={cn(
                'rounded border px-2 py-0.5 text-xs',
                width === option ? 'border-accent text-text-primary' : 'border-border text-text-secondary',
              )}
            >
              {t(`dz.m.width.${option}`)}
            </button>
          ))}
        </div>
      </div>
      <p className="text-[11px] text-text-tertiary">{t('dz.m.previewNote')}</p>
      {error && (
        <p role="alert" className="rounded border border-status-error/40 bg-status-error/10 px-2 py-1 text-xs text-status-error">
          {error}
        </p>
      )}
      {preview && preview.warnings.length > 0 && (
        <ul className="space-y-0.5 text-xs text-status-warning">
          {preview.warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      )}
      {controls}
      {preview && (
        <p className="text-xs text-text-secondary">
          {t('dz.m.subject')} <span className="font-medium text-text-primary">{preview.subject}</span>
        </p>
      )}
      <div className="overflow-x-auto rounded border border-border bg-[#E5E7EB]">
        {preview ? (
          <iframe
          data-document
            title={t('dz.m.frame')}
            sandbox=""
            srcDoc={preview.html}
            className="mx-auto block h-[640px] border-0 bg-white"
            style={{ width: MAIL_WIDTHS[width] }}
          />
        ) : (
          <div className="flex min-h-[240px] items-center justify-center text-xs text-text-tertiary">{t('dz.p.loading')}</div>
        )}
      </div>
    </div>
  )
}
