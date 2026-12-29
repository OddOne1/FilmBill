'use client'

import * as React from 'react'
import Link from 'next/link'
import { Camera, FileText, Upload } from 'lucide-react'
import { ApiError } from '@/lib/api'
import { useUrlSearch } from '@/lib/use-url-state'
import { useT } from '@/components/shared/i18n-provider'
import { Button } from '@/components/ui/button'
import type { ProjectPage } from '@/types'
import { FIELD, Labelled, PAID_BY_LABEL } from './receipt-bits'
import { FILE_ACCEPT, PAID_BY, receiptsApi, useCompanyGet, type PaidBy, type ReceiptList } from './receipts-api'

/**
 * Photograph or choose a receipt and send it (RC1). Phone first: the camera
 * button is the file input's own camera capture, so it works in the phone's
 * browser; the same POST is what a later mobile app would call.
 */
export function ReceiptCapture() {
  const t = useT()
  const search = useUrlSearch()
  const preset = search.get('project') ?? ''

  const [file, setFile] = React.useState<File | null>(null)
  const [preview, setPreview] = React.useState<string | null>(null)
  const [projectChoice, setProject] = React.useState<string | null>(null)
  const [amount, setAmount] = React.useState('')
  const [note, setNote] = React.useState('')
  const [paidBy, setPaidBy] = React.useState<PaidBy | ''>('')
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [saved, setSaved] = React.useState(false)
  const camera = React.useRef<HTMLInputElement>(null)
  const chooser = React.useRef<HTMLInputElement>(null)

  const projects = useCompanyGet<ProjectPage>('/projects?limit=200')
  const meta = useCompanyGet<ReceiptList>('/receipts?limit=1')
  const project = projectChoice ?? preset

  React.useEffect(() => {
    if (!file || !file.type.startsWith('image/') || typeof URL.createObjectURL !== 'function') {
      setPreview(null)
      return
    }
    const url = URL.createObjectURL(file)
    setPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [file])

  function pick(event: React.ChangeEvent<HTMLInputElement>) {
    const chosen = event.target.files?.[0]
    event.target.value = ''
    if (chosen) {
      setFile(chosen)
      setError(null)
      setSaved(false)
    }
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    // The button is never dead: a missing thing is said (rule 17c).
    if (!file) return setError(t('receipts.error.noFile'))
    if (!project) return setError(t('receipts.error.noProject'))
    if (!amount.trim()) return setError(t('receipts.error.noAmount'))
    if (!paidBy) return setError(t('receipts.error.noPaidBy'))
    setBusy(true)
    setError(null)
    try {
      await receiptsApi.upload(file, { amount, projectId: project === 'none' ? null : project, note, paidBy })
      setFile(null)
      setAmount('')
      setNote('')
      setSaved(true)
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : t('receipts.error.save'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} noValidate className="mx-auto max-w-md space-y-4">
      {saved && (
        <p role="status" className="rounded-lg bg-status-success/10 p-3 text-sm text-status-success">
          {t('receipts.saved')}{' '}
          <Link href="/receipts" className="underline">
            {t('receipts.seeList')}
          </Link>
        </p>
      )}
      <input ref={camera} type="file" accept="image/*" capture="environment" className="hidden" data-testid="camera-input" onChange={pick} />
      <input ref={chooser} type="file" accept={FILE_ACCEPT} className="hidden" data-testid="file-input" onChange={pick} />
      {file ? (
        <div className="space-y-2 rounded-lg border border-border bg-bg-secondary p-3">
          {preview ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={preview} alt={t('receipts.preview')} data-document className="mx-auto max-h-64 rounded object-contain" />
          ) : (
            <FileText className="mx-auto h-10 w-10 text-text-tertiary" />
          )}
          <p className="truncate text-center text-xs text-text-tertiary">{file.name}</p>
          <div className="flex justify-center">
            <Button type="button" variant="ghost" size="sm" onClick={() => setFile(null)}>
              {t('receipts.changeFile')}
            </Button>
          </div>
        </div>
      ) : (
        <div className="grid gap-2">
          <Button type="button" size="lg" className="h-24 text-base" onClick={() => camera.current?.click()}>
            <Camera className="h-6 w-6" />
            {t('receipts.takePhoto')}
          </Button>
          <Button type="button" variant="secondary" onClick={() => chooser.current?.click()}>
            <Upload className="h-4 w-4" />
            {t('receipts.chooseFile')}
          </Button>
        </div>
      )}

      <Labelled label={t('receipts.field.project')} htmlFor="receipt-project">
        <select id="receipt-project" className={FIELD} value={project} onChange={(e) => setProject(e.target.value)}>
          <option value="" disabled>
            {t('receipts.chooseProject')}
          </option>
          <option value="none">{t('receipts.noProject')}</option>
          {(projects.data?.projects ?? []).map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      </Labelled>

      <Labelled label={t('receipts.field.total')} hint={meta.data ? t('receipts.field.totalHint', { currency: meta.data.currency }) : undefined} htmlFor="receipt-amount">
        <input id="receipt-amount" className={FIELD} inputMode="decimal" autoComplete="off" value={amount} onChange={(e) => setAmount(e.target.value)} />
      </Labelled>

      <Labelled label={t('receipts.field.note')} htmlFor="receipt-note">
        <input id="receipt-note" className={FIELD} value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} />
      </Labelled>

      <Labelled label={t('receipts.field.paidBy')} htmlFor="receipt-paid">
        <select id="receipt-paid" className={FIELD} value={paidBy} onChange={(e) => setPaidBy(e.target.value as PaidBy | '')}>
          <option value="" disabled>
            {t('receipts.paid.choose')}
          </option>
          {PAID_BY.map((key) => (
            <option key={key} value={key}>
              {t(PAID_BY_LABEL[key])}
            </option>
          ))}
        </select>
      </Labelled>

      {error && (
        <p role="alert" className="text-sm text-status-error">
          {error}
        </p>
      )}
      <Button type="submit" size="lg" className="w-full" disabled={busy} title={busy ? t('receipts.uploading') : undefined}>
        {busy ? t('receipts.uploading') : t('receipts.save')}
      </Button>
    </form>
  )
}
