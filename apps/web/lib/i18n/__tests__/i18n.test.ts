import { describe, it, expect } from 'vitest'
import { intlLocale, matchAcceptLanguage, resolveLocale, translate } from '..'

describe('which language a request is shown in', () => {
  it('prefers the saved choice over the browser', () => {
    expect(resolveLocale('de', 'en-GB,en;q=0.9')).toBe('de')
    expect(resolveLocale('en', 'de-AT,de;q=0.9')).toBe('en')
  })

  it('ignores a cookie value the app does not know', () => {
    expect(resolveLocale('fr', 'de-AT')).toBe('de')
    expect(resolveLocale('', null)).toBe('en')
  })

  it('follows the browser when nothing was chosen', () => {
    expect(resolveLocale(undefined, 'de-AT,de;q=0.9,en;q=0.8')).toBe('de')
    expect(resolveLocale(undefined, 'en-US,en;q=0.9,de;q=0.8')).toBe('en')
  })

  it('weighs by q, not by order, and skips languages it does not have', () => {
    expect(matchAcceptLanguage('fr;q=0.9,de;q=0.8')).toBe('de')
    expect(matchAcceptLanguage('en;q=0.2,de;q=0.9')).toBe('de')
    expect(matchAcceptLanguage('fr,es')).toBeNull()
    expect(matchAcceptLanguage('de;q=0')).toBeNull()
  })

  it('falls back to English with no information at all', () => {
    expect(resolveLocale(undefined, undefined)).toBe('en')
  })

  it('formats numbers and dates the Austrian way in German', () => {
    expect(intlLocale('de')).toBe('de-AT')
    expect(new Intl.NumberFormat(intlLocale('de'), { style: 'currency', currency: 'EUR' }).format(1234.5)).toMatch(/1\.?234,50/)
  })
})

describe('translate', () => {
  const messages = {
    hello: 'Hello {name}',
    'file_one': '{count} file',
    'file_other': '{count} files',
  }

  it('fills placeholders and leaves an unknown one visible', () => {
    expect(translate('en', messages, 'hello', { name: 'Mia' })).toBe('Hello Mia')
    expect(translate('en', messages, 'hello')).toBe('Hello {name}')
  })

  it('uses the du wording only in German with du chosen', () => {
    const de = { greet: 'Ihr Konto', 'greet@du': 'Dein Konto', plain: 'Hallo' }
    expect(translate('de', de, 'greet')).toBe('Ihr Konto')
    expect(translate('de', de, 'greet', undefined, 'sie')).toBe('Ihr Konto')
    expect(translate('de', de, 'greet', undefined, 'du')).toBe('Dein Konto')
    // a message with no du wording reads the same
    expect(translate('de', de, 'plain', undefined, 'du')).toBe('Hallo')
    // English has no du
    expect(translate('en', de, 'greet', undefined, 'du')).toBe('Ihr Konto')
  })

  it('picks the plural form from the count', () => {
    expect(translate('en', messages, 'file', { count: 1 })).toBe('1 file')
    expect(translate('en', messages, 'file', { count: 3 })).toBe('3 files')
    expect(translate('en', messages, 'file', { count: 0 })).toBe('0 files')
  })
})
