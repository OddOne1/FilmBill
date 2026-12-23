'use client'

import * as React from 'react'
import { quoteApi } from './quote-api'

type Language = 'de' | 'en'

/**
 * The language a New dialog starts with: the server's answer for the chosen
 * project and customer (the project's main language first, then the customer's,
 * then your company's). A language picked by hand stays until the dialog closes.
 */
export function useStartingLanguage(open: boolean, projectId: string, partyId: string) {
  const [language, setLanguage] = React.useState<Language>('de')
  const picked = React.useRef(false)

  React.useEffect(() => {
    if (!open) picked.current = false
  }, [open])

  React.useEffect(() => {
    if (!open) return
    let live = true
    ;(projectId ? quoteApi.options(projectId, partyId) : quoteApi.optionsWithoutProject(partyId))
      .then((o) => {
        if (live && !picked.current && o?.default_language) setLanguage(o.default_language)
      })
      .catch(() => undefined)
    return () => {
      live = false
    }
  }, [open, projectId, partyId])

  const pick = React.useCallback((next: Language) => {
    picked.current = true
    setLanguage(next)
  }, [])

  return [language, pick] as const
}
