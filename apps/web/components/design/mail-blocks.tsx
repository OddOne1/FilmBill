'use client'

import * as React from 'react'
import { ArrowDown, ArrowUp, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { AssetLibrary } from './asset-library'
import { designApi, errorText, type AssetResponse, type MailBlock, type MailBlockSettings, type MailCatalog } from './design-api'
import { Field, fieldClass } from './fields'

type BlockType = MailBlock['type']

export const blockKey = (type: BlockType) => `dz.m.block.${type}` as MessageKey

/** A block as it is compared and saved: settings the server left empty are
 *  not settings. */
export function tidy(blocks: MailBlock[]): MailBlock[] {
  return blocks.map((block) => ({
    id: block.id,
    type: block.type,
    settings: Object.fromEntries(
      Object.entries(block.settings ?? {})
        .filter(([, value]) => value !== null && value !== undefined && value !== '')
        .sort(([a], [b]) => a.localeCompare(b)),
    ) as MailBlockSettings,
  }))
}

export function addBlock(blocks: MailBlock[], type: BlockType): MailBlock[] {
  let n = 1
  while (blocks.some((b) => b.id === `${type}-${n}`)) n += 1
  const block: MailBlock = { id: `${type}-${n}`, type, settings: {} }
  // Above the company details, which stand at the end of a mail.
  const footer = blocks.findIndex((b) => b.type === 'footer')
  return footer < 0 ? [...blocks, block] : [...blocks.slice(0, footer), block, ...blocks.slice(footer)]
}

export function moveBlock(blocks: MailBlock[], index: number, by: -1 | 1): MailBlock[] {
  const to = index + by
  if (to < 0 || to >= blocks.length) return blocks
  const next = [...blocks]
  ;[next[index], next[to]] = [next[to], next[index]]
  return next
}

/**
 * The blocks of an email layout, one under the other: move, remove, add, and
 * what each one holds.
 */
export function MailBlocks({
  blocks,
  catalog,
  canEdit,
  onChange,
}: {
  blocks: MailBlock[]
  catalog: MailCatalog
  canEdit: boolean
  onChange: (blocks: MailBlock[]) => void
}) {
  const t = useT()
  const [assets, setAssets] = React.useState<AssetResponse[]>([])
  const [choosing, setChoosing] = React.useState<string | null>(null)
  const [error, setError] = React.useState<string | null>(null)

  const loadAssets = React.useCallback(async () => {
    try {
      setAssets((await designApi.assets()).assets)
      setError(null)
    } catch (e) {
      setError(errorText(e, t('dz.doc.logo.loadFailed')))
    }
  }, [t])
  const needsAssets = choosing !== null || blocks.some((b) => !!b.settings?.asset_id)
  React.useEffect(() => {
    if (needsAssets) void loadAssets()
  }, [needsAssets, loadAssets])

  const set = (id: string, change: Partial<MailBlockSettings>) =>
    onChange(blocks.map((b) => (b.id === id ? { ...b, settings: { ...b.settings, ...change } } : b)))

  const info = (type: BlockType) => catalog.blocks.find((b) => b.type === type)
  const addable = catalog.blocks.filter((b) => !b.single || !blocks.some((block) => block.type === b.type))

  return (
    <div className="space-y-2" data-testid="mail-blocks">
      {blocks.map((block, index) => {
        const name = t(blockKey(block.type))
        const settings = block.settings ?? {}
        const required = info(block.type)?.required ?? false
        const picture = assets.find((a) => a.id === settings.asset_id)?.original_name
        const [minWidth, maxWidth] = block.type === 'logo' ? catalog.logo_width : catalog.image_width
        return (
          <section key={block.id} aria-label={name} className="space-y-2 rounded border border-border bg-bg-secondary p-3">
            <div className="flex items-center gap-2">
              <h4 className="flex-1 text-sm font-medium text-text-primary">{name}</h4>
              {required && <span className="text-[11px] text-text-tertiary">{t('dz.m.required')}</span>}
              {canEdit && (
                <>
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={t('dz.m.up', { block: name })}
                    disabled={index === 0}
                    title={index === 0 ? t('dz.m.isFirst') : undefined}
                    onClick={() => onChange(moveBlock(blocks, index, -1))}
                  >
                    <ArrowUp className="h-3.5 w-3.5" />
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={t('dz.m.down', { block: name })}
                    disabled={index === blocks.length - 1}
                    title={index === blocks.length - 1 ? t('dz.m.isLast') : undefined}
                    onClick={() => onChange(moveBlock(blocks, index, 1))}
                  >
                    <ArrowDown className="h-3.5 w-3.5" />
                  </Button>
                  {!required && (
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={t('dz.m.remove', { block: name })}
                      onClick={() => onChange(blocks.filter((b) => b.id !== block.id))}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  )}
                </>
              )}
            </div>

            {(block.type === 'message' || block.type === 'summary' || block.type === 'signature') && (
              <p className="text-xs text-text-tertiary">{t(`dz.m.about.${block.type}`)}</p>
            )}

            {(block.type === 'logo' || block.type === 'image') && (
              <div className="flex flex-wrap items-end gap-3">
                <div className="flex flex-wrap items-center gap-2 text-xs text-text-secondary">
                  <span>
                    {settings.asset_id
                      ? picture || t('dz.doc.logo.other')
                      : block.type === 'logo'
                        ? t('dz.doc.logo.main')
                        : t('dz.m.noPicture')}
                  </span>
                  {canEdit && (
                    <>
                      <Button size="sm" variant="secondary" onClick={() => setChoosing(block.id)}>
                        {t('dz.doc.logo.choose')}
                      </Button>
                      {block.type === 'logo' && settings.asset_id && (
                        <Button size="sm" variant="ghost" onClick={() => set(block.id, { asset_id: null })}>
                          {t('dz.doc.logo.useMain')}
                        </Button>
                      )}
                    </>
                  )}
                </div>
                <Field label={t('dz.m.widthPx')} hint={t('dz.m.widthRange', { min: minWidth, max: maxWidth })}>
                  <input
                    type="number"
                    className={`${fieldClass} w-28`}
                    min={minWidth}
                    max={maxWidth}
                    step={10}
                    disabled={!canEdit}
                    value={settings.width ?? (block.type === 'logo' ? catalog.default_logo_width : maxWidth)}
                    onChange={(e) => {
                      const value = Math.round(Number(e.target.value))
                      if (value >= minWidth && value <= maxWidth) set(block.id, { width: value })
                    }}
                  />
                </Field>
              </div>
            )}

            {block.type === 'button' && (
              <div className="grid gap-2 sm:grid-cols-2">
                {(['de', 'en'] as const).map((language) => (
                  <Field key={language} label={t(`dz.m.buttonLabel.${language}`)}>
                    <input
                      className={fieldClass}
                      maxLength={80}
                      disabled={!canEdit}
                      value={settings[`label_${language}`] ?? ''}
                      onChange={(e) => set(block.id, { [`label_${language}`]: e.target.value })}
                    />
                  </Field>
                ))}
                <Field label={t('dz.m.url')} hint={t('dz.m.urlHint')} className="sm:col-span-2">
                  <input
                    className={fieldClass}
                    maxLength={500}
                    disabled={!canEdit}
                    value={settings.url ?? ''}
                    placeholder="https://"
                    onChange={(e) => set(block.id, { url: e.target.value })}
                  />
                </Field>
                <Field label={t('dz.m.colour')}>
                  <select
                    className={fieldClass}
                    disabled={!canEdit}
                    value={settings.colour ?? 'accent'}
                    onChange={(e) => set(block.id, { colour: e.target.value as 'accent' | 'primary' })}
                  >
                    <option value="accent">{t('dz.m.colour.accent')}</option>
                    <option value="primary">{t('dz.m.colour.primary')}</option>
                  </select>
                </Field>
              </div>
            )}

            {block.type === 'text' && (
              <div className="grid gap-2 sm:grid-cols-2">
                {(['de', 'en'] as const).map((language) => (
                  <Field key={language} label={t(`dz.m.text.${language}`)}>
                    <textarea
                      className={`${fieldClass} h-20 py-1`}
                      maxLength={2000}
                      disabled={!canEdit}
                      value={settings[`text_${language}`] ?? ''}
                      onChange={(e) => set(block.id, { [`text_${language}`]: e.target.value })}
                    />
                  </Field>
                ))}
                <p className="text-[11px] text-text-tertiary sm:col-span-2">
                  {t('dz.m.placeholders', { words: '{salutation}, {customer_name}, {number}, {project_name}' })}
                </p>
              </div>
            )}

            {block.type === 'footer' && (
              <div className="space-y-1 text-xs text-text-secondary">
                <p className="text-text-tertiary">{t('dz.m.about.footer')}</p>
                <label className="flex items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={settings.show_bank !== false}
                    disabled={!canEdit}
                    onChange={(e) => set(block.id, { show_bank: e.target.checked ? null : false })}
                  />
                  {t('dz.m.showBank')}
                </label>
              </div>
            )}

            {(['logo', 'image', 'button', 'text'] as BlockType[]).includes(block.type) && (
              <Field label={t('dz.m.align')} className="w-40">
                <select
                  className={fieldClass}
                  disabled={!canEdit}
                  value={settings.align ?? 'left'}
                  onChange={(e) => set(block.id, { align: e.target.value as 'left' | 'center' | 'right' })}
                >
                  {(['left', 'center', 'right'] as const).map((align) => (
                    <option key={align} value={align}>
                      {t(`dz.m.align.${align}`)}
                    </option>
                  ))}
                </select>
              </Field>
            )}
          </section>
        )
      })}

      {canEdit && (
        <select
          aria-label={t('dz.m.add')}
          className={`${fieldClass} w-56`}
          value=""
          onChange={(e) => e.target.value && onChange(addBlock(blocks, e.target.value as BlockType))}
        >
          <option value="">{t('dz.m.add')}</option>
          {addable.map((block) => (
            <option key={block.type} value={block.type}>
              {t(blockKey(block.type))}
            </option>
          ))}
        </select>
      )}
      {error && (
        <p role="alert" className="text-xs text-status-error">
          {error}
        </p>
      )}
      <AssetLibrary
        open={choosing !== null}
        onOpenChange={(open) => !open && setChoosing(null)}
        assets={assets}
        onAssetsChanged={loadAssets}
        onChoose={(asset) => {
          if (choosing) set(choosing, { asset_id: asset.id })
          setChoosing(null)
        }}
        canEdit={canEdit}
      />
    </div>
  )
}
