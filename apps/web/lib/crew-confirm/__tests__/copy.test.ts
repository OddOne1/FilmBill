import { describe, it, expect } from 'vitest'
import { COPY, isLang, otherLang } from '../copy'

describe('the crew page words', () => {
  it('has every message in both languages, none empty', () => {
    const en = COPY.en
    const de = COPY.de
    expect(Object.keys(de).sort()).toEqual(Object.keys(en).sort())
    for (const lang of [en, de]) {
      for (const [key, value] of Object.entries(lang)) {
        const text = typeof value === 'function' ? (value as (...a: string[]) => string)('X', 'Y') : value
        expect(text.trim(), key).not.toBe('')
      }
    }
  })

  it('says the person name, the company and the phone where a message takes them', () => {
    expect(COPY.de.hello('Anna')).toContain('Anna')
    expect(COPY.en.askIntro('Acme Film')).toContain('Acme Film')
    expect(COPY.de.callProducer('Max', '+43 1 234')).toContain('+43 1 234')
  })

  it('addresses German readers formally', () => {
    const german = JSON.stringify(Object.values(COPY.de).map((v) => (typeof v === 'function' ? v('X', 'Y') : v)))
    expect(german).toMatch(/\bSie\b|\bIhre\b|\bIhr\b/)
    expect(german).not.toMatch(/\b(du|dein|deine|dir)\b/i)
  })

  it('switches between the two languages', () => {
    expect(otherLang('en')).toBe('de')
    expect(otherLang('de')).toBe('en')
    expect(isLang('de')).toBe(true)
    expect(isLang('fr')).toBe(false)
  })
})
