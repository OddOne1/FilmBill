/**
 * "Hide amounts" in the top bar. The REAL provider, header, store and
 * formatters: the thing under test is that one tap reaches amounts drawn
 * elsewhere on the page, without losing what is on it.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as React from 'react'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(() => Promise.resolve([])), post: vi.fn(), patch: vi.fn() },
  setActiveLanguage: vi.fn(),
  setActiveCompanyId: vi.fn(),
  ApiError: class extends Error {},
}))
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn(), refresh: vi.fn() }),
  usePathname: () => '/',
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}))
vi.mock('@/components/layout/company-switcher', () => ({ CompanySwitcher: () => null }))
vi.mock('@/components/layout/notification-popover', () => ({ NotificationBell: () => null }))
vi.mock('@/components/layout/user-menu', () => ({ UserMenu: () => null }))

import en from '@/lib/i18n/messages/en.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider, useT } from '@/components/shared/i18n-provider'
import { Header } from '@/components/layout/header'
import { HIDE_AMOUNTS_KEY } from '@/lib/hide-amounts'
import {
  formatAmount,
  formatMargin,
  formatMoney,
  formatQuantity,
  maskAmount,
  NO_VALUE,
  setAmountsHidden,
} from '@/lib/money'

/** A screen: amounts, a margin, a quantity and something half typed. */
function Screen() {
  useT()
  const [typed, setTyped] = React.useState('')
  return (
    <>
      <p data-testid="amounts">
        {formatMoney('7777.77', 'EUR')}|{formatAmount('8888.88')}|{formatMargin('38.5')}|
        {maskAmount('6666.66')}
      </p>
      <p data-testid="other">
        {formatQuantity('3.0000')}|{formatAmount(null)}
      </p>
      <input aria-label="note" value={typed} onChange={(e) => setTyped(e.target.value)} />
    </>
  )
}

function app() {
  return render(
    <I18nProvider locale="en" messages={en as Messages}>
      <Header onSearchOpen={() => {}} />
      <Screen />
    </I18nProvider>,
  )
}

const amounts = () => screen.getByTestId('amounts').textContent
const eye = () => screen.getByRole('button', { name: 'Hide amounts' })

beforeEach(() => window.localStorage.clear())
afterEach(() => {
  setAmountsHidden(false)
  document.documentElement.removeAttribute('data-hide-amounts')
})

describe('hide amounts', () => {
  it('masks every amount on the page with one tap, and brings them back', async () => {
    const user = userEvent.setup()
    app()
    await user.type(screen.getByLabelText('note'), 'half typed')
    expect(amounts()).toBe('€7,777.77|8,888.88|38.5\u00a0%|6666.66')

    await user.click(eye())
    expect(amounts()).toBe('••••|••••|••••\u00a0%|••••')
    // Quantities are not money, and a missing value is still a missing value.
    expect(screen.getByTestId('other').textContent).toBe(`3|${NO_VALUE}`)
    expect(eye()).toHaveAttribute('aria-pressed', 'true')
    // What the stylesheet hangs its blur on.
    expect(document.documentElement).toHaveAttribute('data-hide-amounts')
    // The screen was drawn again, not built again.
    expect(screen.getByLabelText('note')).toHaveValue('half typed')

    await user.click(eye())
    expect(amounts()).toBe('€7,777.77|8,888.88|38.5\u00a0%|6666.66')
    expect(document.documentElement).not.toHaveAttribute('data-hide-amounts')
  })

  it('stays on after a reload', async () => {
    const user = userEvent.setup()
    const first = app()
    await user.click(eye())
    expect(window.localStorage.getItem(HIDE_AMOUNTS_KEY)).toBe('1')
    first.unmount()
    setAmountsHidden(false)

    app()
    expect(amounts()).toBe('••••|••••|••••\u00a0%|••••')
    expect(eye()).toHaveAttribute('aria-pressed', 'true')
  })

  it('follows the switch made in another tab', async () => {
    app()
    window.localStorage.setItem(HIDE_AMOUNTS_KEY, '1')
    React.act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: HIDE_AMOUNTS_KEY }))
    })
    expect(amounts()).toBe('••••|••••|••••\u00a0%|••••')
  })
})
