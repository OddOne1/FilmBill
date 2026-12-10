import { describe, it, expect } from 'vitest'
import en from '../messages/en.json'
import de from '../messages/de.json'
import { LOCALES, placeholdersOf, translate, type Messages } from '..'
import { loadMessages } from '../catalog'

const english = en as Messages
const german = de as Messages

describe('message catalogues', () => {
  it('German has every key English has, and nothing English lacks', () => {
    const missing = Object.keys(english).filter((key) => !(key in german))
    const extra = Object.keys(german).filter((key) => !(key in english))
    expect({ missing, extra }).toEqual({ missing: [], extra: [] })
  })

  it('no message is empty in either language', () => {
    for (const [name, catalogue] of [['en', english], ['de', german]] as const) {
      const empty = Object.entries(catalogue)
        .filter(([, text]) => text.trim() === '')
        .map(([key]) => `${name}:${key}`)
      expect(empty).toEqual([])
    }
  })

  it('a translation keeps the placeholders of its original', () => {
    const wrong = Object.keys(english)
      .filter((key) => key in german)
      .filter(
        (key) =>
          JSON.stringify(placeholdersOf(english[key])) !==
          JSON.stringify(placeholdersOf(german[key])),
      )
    expect(wrong).toEqual([])
  })

  it('a plural message has an "other" form in both languages', () => {
    for (const catalogue of [english, german]) {
      const bases = Object.keys(catalogue)
        .map((key) => key.match(/^(.*)_(zero|one|two|few|many)$/)?.[1])
        .filter((base): base is string => Boolean(base))
      for (const base of bases) expect(catalogue[`${base}_other`]).toBeDefined()
    }
  })

  it('loads the catalogue of each language the app offers', async () => {
    for (const locale of LOCALES) {
      const loaded = await loadMessages(locale)
      expect(loaded['nav.dashboard']).toBe(locale === 'de' ? 'Übersicht' : 'Dashboard')
    }
  })

  it('a German screen text is really German, not the English left in place', () => {
    // Texts that are the same in both languages on purpose (a brand, a loan
    // word) are listed; anything else equal to its English original is a
    // translation somebody forgot.
    const sameOnPurpose = new Set([
      'crumb.branding', 'settings.nav.branding', 'dashboard.shortcutBranding',
      'crumb.design', 'settings.nav.design', 'crumb.budgets', 'crumb.equipment',
      'crumb.import', 'crumb.members', 'settings.nav.team', 'appearance.themeSystem',
      'nav.collapseShort', 'palette.groupNavigation', 'palette.title',
    ])
    const untranslated = Object.keys(english).filter(
      (key) => !sameOnPurpose.has(key) && english[key] === german[key],
    )
    expect(untranslated).toEqual([])
  })

  it('a key that does not exist comes back as itself, never blank', () => {
    expect(translate('de', german, 'no.such.key')).toBe('no.such.key')
  })
})
