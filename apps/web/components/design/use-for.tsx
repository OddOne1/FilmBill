'use client'

import * as React from 'react'
import { Eye, Plus, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import { errorText, type LetterLanguage } from './design-api'
import { Field, fieldClass } from './fields'

export const docTypeKey = (type: string) => `dz.doc.type.${type}` as MessageKey
const languageKey = (language: LetterLanguage) => `dz.doc.lang.${language}` as MessageKey
const LANGUAGES: LetterLanguage[] = ['de', 'en']
/** One step smaller than the editor's own buttons: these lines are a setting
 *  of the layout, not what is done in it. */
const SMALL = 'h-7 px-2.5 text-xs'

interface Assignment<T> {
  doc_type: T
  language: LetterLanguage | null
  layout_id: string
}

/** A row that is not saved yet: a type being added, or changed, that another
 *  layout is still used for. */
interface Draft<T> {
  type: T | null
  replaces: T | null
  languages: LetterLanguage[]
}

/**
 * What a layout's editor previews. There is no choice of its own for the
 * document: it follows what the layout is used for (the line picked in "used
 * for" when there are several). The language is only a choice when the layout
 * is not used for exactly one.
 */
export function usePreviewChoice<T extends string>(
  types: readonly T[],
  layoutId: string,
  assignments: Assignment<T>[],
  fallback: T,
) {
  const [shown, show] = React.useState<T | null>(null)
  const [picked, setLanguage] = React.useState<LetterLanguage>('de')
  const covered = (type: T) =>
    LANGUAGES.filter((language) => {
      const at = (l: LetterLanguage | null) => assignments.find((a) => a.doc_type === type && a.language === l)
      return (at(language) ?? at(null))?.layout_id === layoutId
    })
  const docType = shown ?? types.find((type) => covered(type).length > 0) ?? fallback
  const languages = covered(docType)
  const oneLanguage = languages.length === 1
  return { docType, language: oneLanguage ? languages[0] : picked, oneLanguage, setLanguage, show }
}

/** The preview's language, directly above the preview. */
export function PreviewLanguage({ value, onChange }: { value: LetterLanguage; onChange: (language: LetterLanguage) => void }) {
  const t = useT()
  return (
    <Field label={t('dz.doc.previewLanguage')}>
      <select
        aria-label={t('dz.doc.previewLanguage')}
        className={cn(fieldClass, 'w-40')}
        value={value}
        onChange={(e) => onChange(e.target.value as LetterLanguage)}
      >
        {LANGUAGES.map((language) => (
          <option key={language} value={language}>
            {t(languageKey(language))}
          </option>
        ))}
      </select>
    </Field>
  )
}

/**
 * Which documents are printed (or, for emails, sent) with this layout: one
 * line per document type, with its languages. A layout chosen for one
 * language wins over one chosen for both; storing "both" is one assignment
 * with no language.
 */
export function UseFor<T extends string>({
  types,
  saved,
  layouts,
  assignments,
  blocked,
  note,
  warning = null,
  preview,
  onPreview,
  standard,
  assign,
  unassign,
  onUsed,
}: {
  types: readonly T[]
  saved: { id: string }
  layouts: { id: string; name: string }[]
  assignments: Assignment<T>[]
  blocked: string | null
  note: string
  /** Something to know while choosing; it does not stop the choosing. */
  warning?: string | null
  /** The type the editor previews, and how a line asks to be it. */
  preview?: T
  onPreview?: (type: T | null) => void
  /** What a document gets when no layout is chosen for it. */
  standard: string
  assign: (id: string, type: T, language: LetterLanguage | null) => Promise<unknown>
  unassign: (type: T, language: LetterLanguage | null) => Promise<unknown>
  onUsed: () => void | Promise<unknown>
}) {
  const t = useT()
  const [busy, setBusy] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [hint, setHint] = React.useState<string | null>(null)
  const [draft, setDraft] = React.useState<Draft<T> | null>(null)

  const at = (type: T, language: LetterLanguage | null) =>
    assignments.find((a) => a.doc_type === type && a.language === language)
  const effective = (type: T, language: LetterLanguage) => at(type, language) ?? at(type, null)
  const uses = (type: T, language: LetterLanguage) => effective(type, language)?.layout_id === saved.id
  const nameOf = (id: string | undefined) => (id ? (layouts.find((l) => l.id === id)?.name ?? standard) : standard)
  const used = types.filter((type) => [null, ...LANGUAGES].some((l) => at(type, l)?.layout_id === saved.id))
  const taken = (type: T) => [null, ...LANGUAGES].some((l) => at(type, l) !== undefined)

  const run = async (what: () => Promise<void>) => {
    setBusy(true)
    setError(null)
    setHint(null)
    try {
      await what()
    } catch (e) {
      setError(errorText(e, t('dz.doc.useFailed')))
    } finally {
      // Whatever went through is what the list must show, so read it again.
      await onUsed()
      setBusy(false)
    }
  }

  /** Makes `languages` of this type use this layout, and no others. The new
   *  assignment is written before an old one is taken away. */
  const write = async (type: T, languages: LetterLanguage[]) => {
    const drop = async (language: LetterLanguage | null, onlyMine: boolean) => {
      const current = at(type, language)
      if (current && (!onlyMine || current.layout_id === saved.id)) await unassign(type, language)
    }
    if (languages.length === LANGUAGES.length) {
      if (at(type, null)?.layout_id !== saved.id) await assign(saved.id, type, null)
      for (const language of LANGUAGES) await drop(language, false)
      return
    }
    const [only] = languages
    if (at(type, only)?.layout_id !== saved.id) await assign(saved.id, type, only)
    await drop(null, true)
    for (const language of LANGUAGES) if (language !== only) await drop(language, true)
  }

  const clear = async (type: T) => {
    for (const language of [null, ...LANGUAGES]) {
      if (at(type, language)?.layout_id === saved.id) await unassign(type, language)
    }
  }

  const commit = (next: Draft<T> & { type: T }) =>
    run(async () => {
      await write(next.type, next.languages)
      if (next.replaces) await clear(next.replaces)
      setDraft(null)
    })

  const keepOne = (type: T) => setHint(t('dz.use.keepOne', { type: t(docTypeKey(type)) }))

  const toggle = (type: T, language: LetterLanguage) => {
    onPreview?.(type)
    const languages = LANGUAGES.filter((l) => (l === language ? !uses(type, l) : uses(type, l)))
    if (!languages.length) keepOne(type)
    else void run(() => write(type, languages))
  }

  const choose = (type: T, replaces: T | null, languages: LetterLanguage[]) => {
    onPreview?.(type)
    const next = { type, replaces, languages }
    // Nobody else has it: nothing to lose, so it is saved straight away.
    if (!taken(type)) void commit(next)
    else setDraft(next)
  }

  const open: Draft<T> | null = draft ?? (used.length === 0 ? { type: null, replaces: null, languages: [...LANGUAGES] } : null)
  const rows = used.filter((type) => type !== open?.replaces && type !== open?.type)
  const disabled = busy || !!blocked
  // With one line there is nothing to pick between.
  const pickable = !!onPreview && rows.length + (open?.type ? 1 : 0) > 1

  const typeSelect = (value: T | null, onPick: (type: T) => void) => (
    <select
      aria-label={value ? t('dz.use.typeOf', { type: t(docTypeKey(value)) }) : t('dz.use.newType')}
      className="h-7 w-48 rounded border border-border bg-bg-primary px-1.5 text-xs text-text-primary"
      value={value ?? ''}
      disabled={disabled}
      onChange={(e) => onPick(e.target.value as T)}
    >
      {!value && <option value="">{t('dz.use.choose')}</option>}
      {types
        .filter((type) => type === value || (!used.includes(type) && type !== open?.type))
        .map((type) => (
          <option key={type} value={type}>
            {t(docTypeKey(type))}
          </option>
        ))}
    </select>
  )

  const languageButton = (type: T | null, language: LetterLanguage, pressed: boolean, onClick: () => void) => (
    <Button
      size="sm"
      className={SMALL}
      variant={pressed ? 'primary' : 'secondary'}
      aria-pressed={pressed}
      aria-label={type ? `${t(docTypeKey(type))}, ${t(languageKey(language))}` : t(languageKey(language))}
      disabled={disabled}
      onClick={onClick}
    >
      {t(languageKey(language))}
    </Button>
  )

  const removeButton = (label: string, onClick: () => void) => (
    <button
      type="button"
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={onClick}
      className="rounded p-1 text-text-tertiary hover:bg-bg-hover hover:text-text-primary disabled:opacity-50"
    >
      <X className="h-4 w-4" />
    </button>
  )

  /** What the languages that are switched off get instead. */
  const others = (type: T, off: LetterLanguage[]) =>
    off.length > 0 && (
      <span className="text-xs text-text-tertiary">
        {off
          .map((l) => t('dz.use.other', { language: t(languageKey(l)), name: nameOf(effective(type, l)?.layout_id) }))
          .join(' · ')}
      </span>
    )

  return (
    <section className="space-y-2 border-b border-border pb-3" data-testid="use-for">
      <h3 className="text-sm font-semibold text-text-primary">{t('dz.doc.useFor')}</h3>
      <p className="text-[11px] text-text-tertiary">{note}</p>
      {blocked && <p className="text-xs text-text-secondary">{blocked}</p>}
      {!blocked && warning && <p className="text-xs text-status-warning">{warning}</p>}
      {error && (
        <p role="alert" className="text-xs text-status-error">
          {error}
        </p>
      )}
      <ul className="space-y-2">
        {rows.map((type) => (
          <li key={type} className="flex flex-wrap items-center gap-2" data-testid={`use-${type}`}>
            {typeSelect(type, (next) => choose(next, type, LANGUAGES.filter((l) => uses(type, l))))}
            {LANGUAGES.map((language) => (
              <React.Fragment key={language}>
                {languageButton(type, language, uses(type, language), () => toggle(type, language))}
              </React.Fragment>
            ))}
            {pickable && (
              <button
                type="button"
                aria-label={t('dz.use.show', { type: t(docTypeKey(type)) })}
                title={t('dz.use.show', { type: t(docTypeKey(type)) })}
                aria-pressed={preview === type}
                onClick={() => onPreview?.(type)}
                className={cn(
                  'rounded p-1 hover:bg-bg-hover hover:text-text-primary',
                  preview === type ? 'bg-bg-tertiary text-accent' : 'text-text-tertiary',
                )}
              >
                <Eye className="h-4 w-4" />
              </button>
            )}
            {removeButton(t('dz.use.remove', { type: t(docTypeKey(type)) }), () => {
              onPreview?.(null)
              void run(() => clear(type))
            })}
            {others(
              type,
              LANGUAGES.filter((l) => !uses(type, l)),
            )}
          </li>
        ))}
        {open && (
          <li className="flex flex-wrap items-center gap-2" data-testid="use-new">
            {typeSelect(open.type, (next) =>
              // A line being changed keeps its languages.
              choose(next, open.replaces, open.languages.length ? open.languages : [...LANGUAGES]),
            )}
            {LANGUAGES.map((language) => (
              <React.Fragment key={language}>
                {languageButton(open.type, language, open.languages.includes(language), () => {
                  const languages = LANGUAGES.filter((l) =>
                    l === language ? !open.languages.includes(l) : open.languages.includes(l),
                  )
                  if (!languages.length) setHint(t('dz.use.keepOneNew'))
                  else {
                    setHint(null)
                    setDraft({ ...open, languages })
                  }
                })}
              </React.Fragment>
            ))}
            {draft &&
              removeButton(t('dz.use.cancel'), () => {
                onPreview?.(null)
                setDraft(null)
                setHint(null)
              })}
            {open.type && (
              // Taking a type from another layout is confirmed, on its own line.
              <span className="flex basis-full flex-wrap items-center gap-2">
                <span className="text-xs text-status-warning">
                  {t('dz.use.takes', {
                    type: t(docTypeKey(open.type)),
                    name: Array.from(new Set(open.languages.map((l) => nameOf(effective(open.type as T, l)?.layout_id)))).join(', '),
                  })}
                </span>
                <Button size="sm" className={SMALL} variant="secondary" disabled={disabled} onClick={() => void commit({ ...open, type: open.type as T })}>
                  {t('dz.use.apply')}
                </Button>
              </span>
            )}
          </li>
        )}
      </ul>
      {hint && (
        <p role="status" className="text-xs text-status-warning">
          {hint}
        </p>
      )}
      {!blocked && !open && used.length < types.length && (
        <Button size="sm" className={SMALL} variant="secondary" disabled={busy} onClick={() => setDraft({ type: null, replaces: null, languages: [...LANGUAGES] })}>
          <Plus className="h-3.5 w-3.5" /> {t('dz.use.add')}
        </Button>
      )}
    </section>
  )
}
