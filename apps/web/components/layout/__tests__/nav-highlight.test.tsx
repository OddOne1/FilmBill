/**
 * The side menu marks the page you are on. The classes were always there, but
 * Tailwind 3 cannot put an opacity (`/15`) on a plain `var()` colour and wrote
 * no CSS for them, so every entry looked the same. Checking class names would
 * have stayed green: this builds the CSS for the classes the real sidebar
 * renders, with the real config.
 */
import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import postcss, { type Rule } from 'postcss'
import tailwind from 'tailwindcss'
import config from '../../../tailwind.config'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(() => Promise.resolve({})) },
  setActiveCompanyId: vi.fn(),
  ApiError: class extends Error {},
}))
vi.mock('next/navigation', () => ({ usePathname: () => '/projects' }))
vi.mock('@/hooks/use-site-settings', () => ({
  useSiteSettings: () => ({ orgName: 'FilmBill', logoDarkUrl: null, logoLightUrl: null }),
}))

import { Sidebar } from '../sidebar'
import { useCompanyStore } from '@/stores/company-store'
import { useNotificationStore } from '@/stores/notification-store'

/** What an element looks like at rest: the declarations of its own classes,
 *  without hover and screen-size variants. */
async function restingStyle(element: Element): Promise<Record<string, string>> {
  const classes = Array.from(element.classList).filter((c) => !c.includes(':'))
  const built = await postcss([
    tailwind({ ...config, content: [{ raw: classes.join(' '), extension: 'html' }] }),
  ]).process('@tailwind utilities;', { from: undefined })
  const style: Record<string, string> = {}
  built.root.walkRules((rule: Rule) => {
    rule.walkDecls((decl) => {
      style[decl.prop] = decl.value
    })
  })
  return style
}

describe('the side menu highlight', () => {
  it('gives the current page a background and full-strength text, and no other entry', async () => {
    useNotificationStore.setState({ unreadCount: 0, fetchNotifications: vi.fn() } as never)
    useCompanyStore.setState({
      companies: [
        {
          id: 'a',
          legal_name: 'Klientin OG',
          trading_name: null,
          display_name: 'Klientin OG',
          default_currency: 'EUR',
          role: 'owner',
          permissions: ['projects.view'],
          expires_at: null,
        },
      ],
      activeCompanyId: 'a',
      loaded: true,
      error: null,
    })
    render(<Sidebar collapsed={false} onToggle={() => {}} />)

    const current = await restingStyle(screen.getByRole('link', { name: 'Projects' }))
    const other = await restingStyle(screen.getByRole('link', { name: 'Dashboard' }))

    expect(current['background-color']).toContain('var(--nav-text)')
    expect(other['background-color']).toBeUndefined()
    expect(current.color).toBeDefined()
    expect(other.color).toContain('0.75')
    expect(current.color).not.toBe(other.color)
  })
})
