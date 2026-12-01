'use client'

import * as React from 'react'
import { FileText, Loader2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { designApi, errorText, SAMPLE_SIZES, type PreviewBody, type SampleSize } from './design-api'

/** Where the page comes from: the Design routes (sample data) by default;
 *  a call sheet passes its own (the production's real data, C1). Either way
 *  it is the server's HTML — the browser never draws a sheet. */
export interface PreviewSource {
  preview: (body: PreviewBody) => Promise<{ html: string; warnings?: string[] | null }>
  previewPdf: (body: PreviewBody) => Promise<Blob>
}

const DESIGN_SOURCE: PreviewSource = { preview: designApi.preview, previewPdf: designApi.previewPdf }

/** How long the editor waits after the last change before asking again. */
export const PREVIEW_DEBOUNCE_MS = 400

/** The sheet's width in CSS pixels, with the grey margin around it. */
function frameWidthPx(page: { size?: string; orientation?: string } | undefined): number {
  const [w, h] = page?.size === 'Letter' ? [215.9, 279.4] : [210, 297]
  const mm = page?.orientation === 'landscape' ? h : w
  return Math.ceil(((mm + 14) * 96) / 25.4)
}

/**
 * The preview: the BACKEND's HTML in a sandboxed iframe (D1, SCOPE §7.3).
 *
 * The browser never draws a sheet itself. It sends what is on screen to
 * `POST /documents/preview` and shows the string that comes back — the same
 * string `POST /documents/preview/pdf` sends to Gotenberg — so what you see
 * here is what prints. `sandbox=""` gives the frame no scripts, no forms, no
 * same-origin access: the page is something to look at, nothing else.
 *
 * While a render fails, the last good page stays and the sentence says why.
 */
export function PreviewPane({
  body,
  sampleSize,
  onSampleSize,
  showSampleSize = true,
  source = DESIGN_SOURCE,
  refreshToken,
}: {
  /** What to render, without the sample size; null = nothing to show yet. */
  body: Omit<PreviewBody, 'sample_size'> | null
  sampleSize: SampleSize
  onSampleSize?: (size: SampleSize) => void
  showSampleSize?: boolean
  source?: PreviewSource
  /** A change of the data behind the page (an override, a strip edit): the
   *  same layout renders again. Not sent; only asks. */
  refreshToken?: string | number
}) {
  const [html, setHtml] = React.useState<string | null>(null)
  const [warnings, setWarnings] = React.useState<string[]>([])
  const [error, setError] = React.useState<string | null>(null)
  const [loading, setLoading] = React.useState(false)
  const [pdfBusy, setPdfBusy] = React.useState(false)
  const [pdfError, setPdfError] = React.useState<string | null>(null)
  const [pdfLink, setPdfLink] = React.useState<string | null>(null)
  const sequence = React.useRef(0)
  const box = React.useRef<HTMLDivElement>(null)
  const frameWidth = frameWidthPx(body?.page)
  const [size, setSize] = React.useState({ width: frameWidth, height: 600 })
  React.useEffect(() => {
    const element = box.current
    if (!element || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect
      if (width > 0 && height > 0) setSize({ width, height })
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  const scale = Math.min(1, size.width / frameWidth)

  const request = React.useMemo(
    () => (body ? ({ ...body, sample_size: sampleSize } as PreviewBody) : null),
    [body, sampleSize],
  )
  const key = React.useMemo(() => (request ? JSON.stringify(request) : '') + `#${refreshToken ?? ''}`, [request, refreshToken])

  React.useEffect(() => {
    if (!request) return
    const mine = ++sequence.current
    const timer = window.setTimeout(() => {
      setLoading(true)
      source
        .preview(request)
        .then((response) => {
          if (mine !== sequence.current) return
          setHtml(response.html)
          setWarnings(response.warnings ?? [])
          setError(null)
        })
        .catch((e) => {
          if (mine !== sequence.current) return
          setError(errorText(e, 'The preview could not be rendered. The last good preview is shown.'))
        })
        .finally(() => {
          if (mine === sequence.current) setLoading(false)
        })
    }, PREVIEW_DEBOUNCE_MS)
    return () => window.clearTimeout(timer)
    // `key` stands for `request`: a new object with the same content is no change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])

  const openPdf = async () => {
    if (!request) return
    setPdfBusy(true)
    setPdfError(null)
    setPdfLink(null)
    // Opened first, filled after: a window opened after an await is a popup
    // most browsers block.
    const target = window.open('', '_blank')
    try {
      const blob = await source.previewPdf(request)
      const url = URL.createObjectURL(blob)
      // A blocked popup must not take the editor's own tab to the PDF —
      // that would throw away unsaved work. A link to click instead.
      if (target) target.location.href = url
      else setPdfLink(url)
    } catch (e) {
      target?.close()
      setPdfError(errorText(e, 'The PDF could not be made. Try again; if it keeps failing, tell your administrator.'))
    } finally {
      setPdfBusy(false)
    }
  }

  return (
    <div className="flex h-full flex-col gap-2" data-testid="preview-pane">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-medium text-text-secondary">Preview</span>
        {loading && <Loader2 className="h-3.5 w-3.5 animate-spin text-text-tertiary" aria-label="Updating the preview" />}
        {showSampleSize && (
          <label className="ml-auto flex items-center gap-1.5 text-xs text-text-secondary">
            Sample rows
            <select
              aria-label="Sample rows"
              className="rounded border border-border bg-bg-primary px-1.5 py-0.5 text-xs"
              value={sampleSize}
              onChange={(e) => onSampleSize?.(Number(e.target.value) as SampleSize)}
            >
              {SAMPLE_SIZES.map((size) => (
                <option key={size} value={size}>
                  {size}
                </option>
              ))}
            </select>
          </label>
        )}
        <Button size="sm" variant="secondary" onClick={openPdf} disabled={!request || pdfBusy}>
          <FileText className="mr-1 h-3.5 w-3.5" />
          {pdfBusy ? 'Rendering…' : 'Render PDF preview'}
        </Button>
      </div>
      <p className="text-[11px] text-text-tertiary">
        Page breaks are exact only in the PDF preview; this view shows one long page.
      </p>
      {error && (
        <p role="alert" className="rounded border border-status-error/40 bg-status-error/10 px-2 py-1 text-xs text-status-error">
          {error}
        </p>
      )}
      {pdfLink && (
        <p className="text-xs text-text-secondary">
          Your browser blocked the new window.{' '}
          <a href={pdfLink} target="_blank" rel="noopener noreferrer" className="text-accent underline">
            Open the PDF preview
          </a>
        </p>
      )}
      {pdfError && (
        <p role="alert" className="rounded border border-status-error/40 bg-status-error/10 px-2 py-1 text-xs text-status-error">
          {pdfError}
        </p>
      )}
      {warnings.length > 0 && (
        <ul className="space-y-0.5 text-xs text-status-warning">
          {warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      )}
      <div ref={box} className="relative min-h-[480px] flex-1 overflow-hidden rounded border border-border bg-[#E5E7EB]">
        {html !== null ? (
          // Laid out at a sheet's width and scaled down to the column, so a
          // whole A4 line is visible rather than its left two thirds.
          <iframe
            title="Sheet preview"
            sandbox=""
            srcDoc={html}
            className="absolute left-0 top-0 border-0 bg-transparent"
            style={{
              width: frameWidth,
              height: size.height / scale,
              transform: `scale(${scale})`,
              transformOrigin: 'top left',
            }}
          />
        ) : (
          <div className="flex h-full min-h-[240px] items-center justify-center text-xs text-text-tertiary">
            {body ? 'Rendering the preview…' : 'Nothing to preview yet.'}
          </div>
        )}
      </div>
    </div>
  )
}
