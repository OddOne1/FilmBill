'use client'

import * as React from 'react'
import { api } from '@/lib/api'
import { useT } from '@/components/shared/i18n-provider'
import { Input } from '@/components/ui/input'

type Found = { id: string; name: string }

/**
 * The contact a document concerns: found by name, shown with a way to remove
 * it. Only offered to a person who may see contacts (the lookup would be
 * refused for anybody else).
 */
export function ContactField({
  value,
  disabled,
  onChange,
}: {
  value: Found | null
  disabled?: boolean
  onChange: (party: Found | null) => void
}) {
  const t = useT()
  const [query, setQuery] = React.useState('')
  const [results, setResults] = React.useState<Found[]>([])

  React.useEffect(() => {
    if (!query.trim()) {
      setResults([])
      return
    }
    let live = true
    const handle = setTimeout(() => {
      api
        .get<{ parties?: Found[] }>(`/parties?search=${encodeURIComponent(query.trim())}&limit=8`)
        .then((page) => live && setResults(page.parties ?? []))
        .catch(() => live && setResults([]))
    }, 200)
    return () => {
      live = false
      clearTimeout(handle)
    }
  }, [query])

  if (value) {
    return (
      <div data-testid="vault-contact" className="mt-1 flex items-center gap-3">
        <span className="text-sm text-text-primary">{value.name}</span>
        {!disabled && (
          <button type="button" onClick={() => onChange(null)} className="min-h-[44px] px-1 text-xs text-text-secondary underline underline-offset-2 hover:text-text-primary">
            {t('vault.contact.remove')}
          </button>
        )}
      </div>
    )
  }
  return (
    <div className="mt-1">
      <Input aria-label={t('vault.contact.find')} placeholder={t('vault.contact.pick')} value={query} onChange={(e) => setQuery(e.target.value)} disabled={disabled} />
      {results.length > 0 && (
        <ul className="mt-1 rounded-md border border-border bg-bg-primary">
          {results.map((party) => (
            <li key={party.id}>
              <button
                type="button"
                onClick={() => {
                  onChange({ id: party.id, name: party.name })
                  setQuery('')
                }}
                className="min-h-[44px] w-full px-3 py-2 text-left text-sm hover:bg-bg-hover"
              >
                {party.name}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
