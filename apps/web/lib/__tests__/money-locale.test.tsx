/**
 * Amounts follow the language of the screen, not of the browser, wherever
 * they are formatted (more than eighty call sites pass no locale).
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { render } from '@testing-library/react'

vi.mock('@/lib/api', () => ({ api: { patch: vi.fn() }, setActiveLanguage: vi.fn(), setActiveCompanyId: vi.fn() }))
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn(), refresh: vi.fn() }),
  usePathname: () => '/',
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}))

import de from '@/lib/i18n/messages/de.json'
import en from '@/lib/i18n/messages/en.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { setActiveIntlLocale } from '@/lib/i18n/active-locale'
import { formatAmount, formatMoney, formatQuantity } from '@/lib/money'

function Amounts() {
  return (
    <p data-testid="out">
      {formatAmount('1234567.5')}|{formatMoney('1234.5', 'EUR')}|{formatQuantity('2.5000')}
    </p>
  )
}

afterEach(() => setActiveIntlLocale(undefined))

describe('amounts on a German screen', () => {
  it('use German separators when no locale is passed', () => {
    const { getByTestId } = render(
      <I18nProvider locale="de" messages={de as Messages}>
        <Amounts />
      </I18nProvider>,
    )
    const text = getByTestId('out').textContent ?? ''
    expect(text).toContain('1.234.567,50')
    expect(text).toMatch(/1\.234,50\s*€/)
    expect(text).toContain('2,5')
  })

  it('use English separators on an English screen', () => {
    const { getByTestId } = render(
      <I18nProvider locale="en" messages={en as Messages}>
        <Amounts />
      </I18nProvider>,
    )
    const text = getByTestId('out').textContent ?? ''
    expect(text).toContain('1,234,567.50')
    expect(text).toContain('€1,234.50')
    expect(text).toContain('2.5')
  })

  it('still let a caller choose the locale explicitly', () => {
    setActiveIntlLocale('de-AT')
    expect(formatAmount('1234.5', 'en-GB')).toBe('1,234.50')
  })
})
